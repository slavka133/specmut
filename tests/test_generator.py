from pathlib import Path

import pytest

from specmut.generator.llm_client import MockLLMClient
from specmut.generator.sanitizer import CodeSanitizationError, sanitize_generated_code
from specmut.generator.test_generator import TestGenerationError, TestGenerator
from specmut.openapi.parser import load_openapi_spec

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_openapi.json"


class FlakyLLMClient:
    def __init__(self, responses: list[str]) -> None:
        self.model_name = "flaky-test-model"
        self._responses = list(responses)
        self.calls = 0

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        idx = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        return self._responses[idx]


def test_sanitizer_extracts_fenced_code() -> None:
    raw = "Here are your tests:\n```python\ndef test_ok():\n    assert 1 == 1\n```\nDone!"
    code, count = sanitize_generated_code(raw)
    assert count == 1
    assert code.startswith("def test_ok():")


def test_sanitizer_blocks_unsafe_imports_and_calls() -> None:
    unsafe_import = "import subprocess\ndef test_evil():\n    assert True\n"
    with pytest.raises(CodeSanitizationError, match="Forbidden import"):
        sanitize_generated_code(unsafe_import)

    unsafe_call = "import os\ndef test_evil():\n    os.system('echo 1')\n"
    with pytest.raises(CodeSanitizationError, match="Forbidden call"):
        sanitize_generated_code(unsafe_call)


def test_sanitizer_requires_test_functions() -> None:
    no_tests = "def helper():\n    return 42\n"
    with pytest.raises(CodeSanitizationError, match="no `test_\\*`"):
        sanitize_generated_code(no_tests)


def test_generator_retries_on_syntax_error(tmp_path: Path) -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    client = FlakyLLMClient(
        [
            "def test_broken(:\n    pass",
            "def test_fixed():\n    assert 2 + 2 == 4",
        ]
    )
    generator = TestGenerator(client=client, max_retries=2)
    out_file = tmp_path / "test_generated.py"

    result = generator.generate_to_file(spec, out_file)
    assert result.attempts == 2
    assert result.test_count == 1
    assert result.model_name == "flaky-test-model"
    assert out_file.is_file()


def test_generator_raises_after_exhausting_retries(tmp_path: Path) -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    client = FlakyLLMClient(["not valid python ???"])
    generator = TestGenerator(client=client, max_retries=1)

    with pytest.raises(TestGenerationError):
        generator.generate_to_file(spec, tmp_path / "fail.py")


def test_mock_llm_client_generates_valid_suites(tmp_path: Path) -> None:
    spec = load_openapi_spec(FIXTURE_PATH)

    full_generator = TestGenerator(client=MockLLMClient(mode="full"))
    full_out = tmp_path / "test_full_suite.py"
    full_result = full_generator.generate_to_file(spec, full_out)

    assert full_result.attempts == 1
    assert full_result.model_name == "mock-llm-full"
    assert full_result.test_count == 9
    assert full_out.is_file()

    naive_generator = TestGenerator(client=MockLLMClient(mode="naive"))
    naive_out = tmp_path / "test_naive_suite.py"
    naive_result = naive_generator.generate_to_file(spec, naive_out)

    assert naive_result.attempts == 1
    assert naive_result.model_name == "mock-llm-naive"
    assert naive_result.test_count == 6
    assert naive_out.is_file()
