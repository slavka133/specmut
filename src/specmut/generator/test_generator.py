import ast
from pathlib import Path

from pydantic import BaseModel

from specmut.generator.llm_client import LLMClient
from specmut.generator.prompts import (
    SOURCE_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    build_generation_prompt,
    build_repair_prompt,
    build_source_generation_prompt,
)
from specmut.generator.sanitizer import CodeSanitizationError, sanitize_generated_code
from specmut.generator.source_analyzer import SourceBundle
from specmut.openapi.models import OpenAPISpec
from specmut.openapi.parser import chunk_openapi_spec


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

    def _run_generation_loop(
        self,
        system_prompt: str,
        initial_prompt: str,
    ) -> tuple[str, int, int]:
        prompt = initial_prompt
        last_error = "Unknown generation failure"

        for attempt in range(1, self.max_retries + 2):
            raw_output = self.client.generate(system_prompt, prompt)
            try:
                clean_code, test_count = sanitize_generated_code(raw_output)
                return clean_code, test_count, attempt
            except CodeSanitizationError as exc:
                last_error = str(exc)
                prompt = build_repair_prompt(raw_output, last_error)

        raise TestGenerationError(
            f"Failed to generate valid pytest suite after {self.max_retries + 1} attempts: "
            f"{last_error}"
        )

    def _generate_chunk(self, spec: OpenAPISpec) -> tuple[str, int, int]:
        return self._run_generation_loop(SYSTEM_PROMPT, build_generation_prompt(spec))

    def generate_from_sources_to_file(
        self,
        source_bundle: SourceBundle,
        output_path: Path,
    ) -> GenerationResult:
        clean_code, test_count, attempts = self._run_generation_loop(
            SOURCE_SYSTEM_PROMPT,
            build_source_generation_prompt(source_bundle.to_prompt_context()),
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(clean_code, encoding="utf-8")
        return GenerationResult(
            output_path=output_path,
            model_name=self.client.model_name,
            attempts=attempts,
            test_count=test_count,
            code=clean_code,
        )

    def generate_to_file(self, spec: OpenAPISpec, output_path: Path) -> GenerationResult:
        chunks = chunk_openapi_spec(spec, max_endpoints_per_chunk=8)

        if len(chunks) == 1:
            clean_code, test_count, attempts = self._generate_chunk(chunks[0])
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(clean_code, encoding="utf-8")
            return GenerationResult(
                output_path=output_path,
                model_name=self.client.model_name,
                attempts=attempts,
                test_count=test_count,
                code=clean_code,
            )

        chunk_outputs = [self._generate_chunk(chunk) for chunk in chunks]
        base_tree = ast.parse(chunk_outputs[0][0])
        seen_names = {
            node.name
            for node in base_tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

        for extra_code, _, _ in chunk_outputs[1:]:
            extra_tree = ast.parse(extra_code)
            for node in extra_tree.body:
                if (
                    isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and node.name.startswith("test_")
                    and node.name not in seen_names
                ):
                    seen_names.add(node.name)
                    base_tree.body.append(node)

        ast.fix_missing_locations(base_tree)
        merged_code = ast.unparse(base_tree) + "\n"
        total_tests = sum(
            1
            for node in base_tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test_")
        )
        total_attempts = sum(item[2] for item in chunk_outputs)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(merged_code, encoding="utf-8")
        return GenerationResult(
            output_path=output_path,
            model_name=self.client.model_name,
            attempts=total_attempts,
            test_count=total_tests,
            code=merged_code,
        )
