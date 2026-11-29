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
        "from fastapi import HTTPException, status\n"
        "def process(x: int, flag: bool) -> int:\n"
        "    if not flag:\n"
        "        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)\n"
        "    if x >= 10 and flag:\n"
        "        return x + 1\n"
        "    return 0\n",
        encoding="utf-8",
    )

    engine = MutationEngine(project_root=tmp_path)
    mutants = engine.generate_mutants([sample_file])
    operators_found = {m.operator for m in mutants}

    assert "guard_removal" in operators_found
    assert "status_code" in operators_found
    assert "boundary_cmp" in operators_found
    assert "bool_logic" in operators_found
    assert "arithmetic" in operators_found
    assert all(m.diff.startswith("--- a/sample_service.py") for m in mutants)


def test_engine_generates_mutants_for_demo_app() -> None:
    engine = MutationEngine(project_root=PROJECT_ROOT)
    mutants = engine.generate_mutants([Path("demo_app/main.py"), Path("demo_app/service.py")])

    assert len(mutants) >= 20
    assert mutants[0].mutant_id == "MUT-001"


def test_runner_compares_naive_vs_full_suite_mutation_score(tmp_path: Path) -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    engine = MutationEngine(project_root=PROJECT_ROOT)
    mutants = engine.generate_mutants([Path("demo_app/main.py")])[:4]

    naive_file = tmp_path / "test_naive.py"
    full_file = tmp_path / "test_full.py"
    TestGenerator(client=MockLLMClient(mode="naive")).generate_to_file(spec, naive_file)
    TestGenerator(client=MockLLMClient(mode="full")).generate_to_file(spec, full_file)

    naive_summary = MutationRunner(
        project_root=PROJECT_ROOT,
        app_import="demo_app.main:app",
        test_file=naive_file,
        timeout_seconds=15,
    ).run_campaign(mutants)

    full_summary = MutationRunner(
        project_root=PROJECT_ROOT,
        app_import="demo_app.main:app",
        test_file=full_file,
        timeout_seconds=15,
    ).run_campaign(mutants)

    assert naive_summary.baseline_passed is True
    assert full_summary.baseline_passed is True
    assert full_summary.mutation_score > naive_summary.mutation_score
