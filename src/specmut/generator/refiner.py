import ast
import re
from pathlib import Path

from pydantic import BaseModel

from specmut.generator.llm_client import LLMClient
from specmut.mutator.runner import MutantExecutionResult
from specmut.openapi.models import OpenAPISpec

FORBIDDEN_CALLS = {
    ("os", "system"),
    ("os", "popen"),
    ("os", "remove"),
    ("os", "unlink"),
    ("shutil", "rmtree"),
    ("subprocess", "run"),
    ("subprocess", "Popen"),
    ("subprocess", "call"),
}


class TestRefinementError(Exception):
    """Raised when generated refinement tests fail syntax or safety validation."""


class RefinementResult(BaseModel):
    added_tests_count: int
    total_tests_count: int
    model_name: str
    new_code_block: str
    merged_code: str
    output_path: Path | None = None


def _strip_markdown_fences(raw: str) -> str:
    text = raw.strip()
    fence_match = re.search(r"```(?:python)?\s*\n(.*?)```", text, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    return text


def _validate_ast_safety(tree: ast.Module) -> None:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec", "__import__"}:
                raise TestRefinementError(f"Forbidden builtin call: {node.func.id}")
            if (
                isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and (node.func.value.id, node.func.attr) in FORBIDDEN_CALLS
            ):
                raise TestRefinementError(
                    f"Forbidden system call: {node.func.value.id}.{node.func.attr}"
                )


def _build_refinement_prompts(
    existing_code: str,
    survived_mutants: list[MutantExecutionResult],
    spec: OpenAPISpec | None = None,
) -> tuple[str, str]:
    system_prompt = (
        "You are a senior Python backend QA engineer specializing in mutation-guided testing.\n"
        "Your task is to write targeted pytest test functions using httpx.Client that KILL "
        "the survived mutants listed below.\n"
        "Rules:\n"
        "1. Output ONLY valid Python code (no markdown fences, no prose explanations).\n"
        "2. Reuse the existing `client` fixture and helpers already defined in the test file. "
        "Do NOT redefine `client` or `reset_state` fixtures.\n"
        "3. Every new test function MUST start with `test_` and have a unique name not present "
        "in the existing suite.\n"
        "4. Assert exact HTTP status codes, response JSON fields, and state invariants so that "
        "the mutated behavior causes the test to fail."
    )

    mutant_blocks: list[str] = []
    for m in survived_mutants:
        mutant_blocks.append(
            f"### Mutant {m.mutant_id} ({m.relative_file}:{m.lineno}) — [{m.operator}]\n"
            f"Description: {m.description}\n"
            f"Diff:\n{m.diff}"
        )

    spec_header = f"OpenAPI Specification Title: {spec.title}\n" if spec is not None else ""
    user_prompt = (
        f"{spec_header}"
        "=== EXISTING TEST SUITE ===\n"
        f"{existing_code.strip()}\n\n"
        "=== SURVIVED MUTANTS TO KILL ===\n"
        + "\n\n".join(mutant_blocks)
        + "\n\nWrite new `def test_...` functions that fail when these mutations are applied."
    )
    return system_prompt, user_prompt


class TestRefiner:
    def __init__(self, client: LLMClient, max_retries: int = 2) -> None:
        self.client = client
        self.max_retries = max(0, max_retries)

    def refine(
        self,
        existing_test_code: str,
        survived_mutants: list[MutantExecutionResult],
        spec: OpenAPISpec | None = None,
    ) -> RefinementResult:
        if not survived_mutants:
            raise TestRefinementError("No survived mutants provided for test refinement.")

        try:
            existing_tree = ast.parse(existing_test_code)
        except SyntaxError as exc:
            raise TestRefinementError(f"Existing test file has invalid syntax: {exc}") from exc

        existing_funcs = {
            node.name
            for node in existing_tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        existing_test_count = sum(1 for name in existing_funcs if name.startswith("test_"))

        sys_prompt, base_user_prompt = _build_refinement_prompts(
            existing_code=existing_test_code,
            survived_mutants=survived_mutants,
            spec=spec,
        )

        last_error = "Unknown generation failure"
        user_prompt = base_user_prompt

        for _attempt in range(self.max_retries + 1):
            raw_output = self.client.generate(sys_prompt, user_prompt)
            candidate_code = _strip_markdown_fences(raw_output)

            try:
                candidate_tree = ast.parse(candidate_code)
                _validate_ast_safety(candidate_tree)
            except (SyntaxError, TestRefinementError) as exc:
                last_error = str(exc)
                user_prompt = (
                    f"{base_user_prompt}\n\n"
                    f"Previous attempt failed validation ({last_error}). "
                    "Return valid, safe Python pytest functions only."
                )
                continue

            new_nodes: list[ast.stmt] = []
            added_tests = 0
            seen_new_names: set[str] = set()

            for node in candidate_tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.name in existing_funcs or node.name in seen_new_names:
                        continue
                    seen_new_names.add(node.name)
                    new_nodes.append(node)
                    if node.name.startswith("test_"):
                        added_tests += 1

            if added_tests == 0:
                last_error = "LLM did not produce any new unique `test_*` functions."
                user_prompt = (
                    f"{base_user_prompt}\n\n"
                    f"Previous attempt failed: {last_error} "
                    "Define at least one new `def test_...` function."
                )
                continue

            new_module = ast.Module(body=new_nodes, type_ignores=[])
            ast.fix_missing_locations(new_module)
            new_code_block = ast.unparse(new_module)

            merged_code = f"{existing_test_code.rstrip()}\n\n\n{new_code_block}\n"
            try:
                ast.parse(merged_code)
            except SyntaxError as exc:
                last_error = f"Merged test suite syntax error: {exc}"
                continue

            return RefinementResult(
                added_tests_count=added_tests,
                total_tests_count=existing_test_count + added_tests,
                model_name=self.client.model_name,
                new_code_block=new_code_block,
                merged_code=merged_code,
            )

        raise TestRefinementError(
            f"Failed to generate valid refinement tests after {self.max_retries + 1} attempts: "
            f"{last_error}"
        )

    def refine_file(
        self,
        test_file: Path,
        survived_mutants: list[MutantExecutionResult],
        spec: OpenAPISpec | None = None,
    ) -> RefinementResult:
        if not test_file.is_file():
            raise TestRefinementError(f"Test file not found: {test_file}")

        existing_code = test_file.read_text(encoding="utf-8")
        result = self.refine(
            existing_test_code=existing_code,
            survived_mutants=survived_mutants,
            spec=spec,
        )
        test_file.write_text(result.merged_code, encoding="utf-8")
        result.output_path = test_file
        return result
