from pathlib import Path

from pydantic import BaseModel

from specmut.generator.llm_client import LLMClient
from specmut.generator.prompts import (
    SYSTEM_PROMPT,
    build_generation_prompt,
    build_repair_prompt,
)
from specmut.generator.sanitizer import CodeSanitizationError, sanitize_generated_code
from specmut.openapi.models import OpenAPISpec


class TestGenerationError(Exception):
    pass


class GenerationResult(BaseModel):
    output_path: Path
    model_name: str
    attempts: int
    test_count: int
    code: str


class TestGenerator:
    def __init__(self, client: LLMClient, max_retries: int = 2) -> None:
        self.client = client
        self.max_retries = max_retries

    def generate_to_file(self, spec: OpenAPISpec, output_path: Path) -> GenerationResult:
        prompt = build_generation_prompt(spec)
        last_error = "Unknown generation failure"
        raw_output = ""

        for attempt in range(1, self.max_retries + 2):
            raw_output = self.client.generate(SYSTEM_PROMPT, prompt)
            try:
                clean_code, test_count = sanitize_generated_code(raw_output)
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(clean_code, encoding="utf-8")
                return GenerationResult(
                    output_path=output_path,
                    model_name=self.client.model_name,
                    attempts=attempt,
                    test_count=test_count,
                    code=clean_code,
                )
            except CodeSanitizationError as exc:
                last_error = str(exc)
                prompt = build_repair_prompt(raw_output, last_error)

        raise TestGenerationError(
            f"Failed to generate valid pytest suite after {self.max_retries + 1} attempts: "
            f"{last_error}"
        )
