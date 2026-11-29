from pathlib import Path

from specmut.generator.llm_client import MockLLMClient
from specmut.generator.test_generator import TestGenerator
from specmut.mutator.engine import MutationEngine
from specmut.mutator.runner import MutationRunner
from specmut.openapi.parser import load_openapi_spec

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_openapi.json"


def test_engine_discovers_all_operator_types(tmp_path: Path) -> None:
    sample_file = tmp_path / "sample_service.py"
    sample_file.write_text(
        "import logging\n"
        "from fastapi import HTTPException, status\n"
        "logger = logging.getLogger(__name__)\n"
        "def process(x: int, flag: bool) -> bool:\n"
        "    logger.info('x >= 10 check: %s', x + 1)\n"
        "    if not flag:\n"
        "        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)\n"
        "    if x >= 10 and flag:\n"
        "        _ = x + 1\n"
        "        return True\n"
        "    return False\n",
        encoding="utf-8",
    )

    engine = MutationEngine(project_root=tmp_path)
    mutants = engine.generate_mutants([sample_file])
    operators_found = {m.operator for m in mutants}

    assert "guard_removal" in operators_found
    assert "status_code" in operators_found
    assert "boundary_cmp" in operators_found
    assert "bool_logic" in operators_found
    assert "unary_not" in operators_found
    assert "arithmetic" in operators_found
    assert "return_value" in operators_found
    # Ensure logger.info line (line 5) was ignored
    assert all(m.lineno != 5 for m in mutants)


def test_baseline_bug_triage_isolates_failing_tests(tmp_path: Path) -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    engine = MutationEngine(project_root=PROJECT_ROOT)
    mutants = engine.generate_mutants([Path("demo_app/main.py")])[:4]

    suite_file = tmp_path / "test_with_real_bug.py"
    TestGenerator(client=MockLLMClient(mode="full")).generate_to_file(spec, suite_file)
    # Append a test that fails on baseline to verify triage isolates it
    suite_file.write_text(
        suite_file.read_text(encoding="utf-8")
        + "\ndef test_detects_real_bug() -> None:\n    assert 1 == 2\n",
        encoding="utf-8",
    )

    summary = MutationRunner(
        project_root=PROJECT_ROOT,
        app_import="demo_app.main:app",
        test_file=suite_file,
        timeout_seconds=15,
        workers=2,
    ).run_campaign(mutants)

    assert summary.baseline_passed is True
    assert len(summary.baseline_failures) == 1
    assert summary.baseline_failures[0].test_name == "test_detects_real_bug"
    assert summary.total_mutants == 4


def test_runner_compares_naive_vs_full_suite_mutation_score(tmp_path: Path) -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    engine = MutationEngine(project_root=PROJECT_ROOT)
    mutants = engine.generate_mutants([Path("demo_app/main.py")])[:6]

    naive_file = tmp_path / "test_naive.py"
    full_file = tmp_path / "test_full.py"
    TestGenerator(client=MockLLMClient(mode="naive")).generate_to_file(spec, naive_file)
    TestGenerator(client=MockLLMClient(mode="full")).generate_to_file(spec, full_file)

    naive_summary = MutationRunner(
        project_root=PROJECT_ROOT,
        app_import="demo_app.main:app",
        test_file=naive_file,
        timeout_seconds=15,
        workers=3,
    ).run_campaign(mutants)

    full_summary = MutationRunner(
        project_root=PROJECT_ROOT,
        app_import="demo_app.main:app",
        test_file=full_file,
        timeout_seconds=15,
        workers=3,
    ).run_campaign(mutants)

    assert naive_summary.baseline_passed is True
    assert full_summary.baseline_passed is True
    assert full_summary.mutation_score > naive_summary.mutation_score
