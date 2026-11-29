from pathlib import Path

from specmut.generator.llm_client import MockLLMClient
from specmut.generator.test_generator import TestGenerator
from specmut.mutator.proxy_mutator import ProxyMutationEngine, ProxyMutationRunner
from specmut.openapi.parser import load_openapi_spec

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_openapi.json"


def test_proxy_engine_synthesizes_network_mutants() -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    mutants = ProxyMutationEngine().generate_mutants(spec)

    assert len(mutants) >= 15
    assert mutants[0].mutant_id == "NET-001"
    operators = {m.operator for m in mutants}
    assert "proxy_status_200" in operators
    assert "proxy_strip_field" in operators
    assert "proxy_corrupt_type" in operators
    assert "proxy_empty_body" in operators


def test_proxy_runner_kills_weak_assertions(tmp_path: Path) -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    mutants = ProxyMutationEngine().generate_mutants(spec)[:3]

    naive_file = tmp_path / "test_naive.py"
    full_file = tmp_path / "test_full.py"
    TestGenerator(client=MockLLMClient(mode="naive")).generate_to_file(spec, naive_file)
    TestGenerator(client=MockLLMClient(mode="full")).generate_to_file(spec, full_file)

    naive_summary = ProxyMutationRunner(
        test_file=naive_file,
        project_root=PROJECT_ROOT,
        app_import="demo_app.main:app",
        timeout_seconds=15,
    ).run_campaign(mutants)

    full_summary = ProxyMutationRunner(
        test_file=full_file,
        project_root=PROJECT_ROOT,
        app_import="demo_app.main:app",
        timeout_seconds=15,
    ).run_campaign(mutants)

    assert naive_summary.baseline_passed is True
    assert full_summary.baseline_passed is True
    assert full_summary.mutation_score > naive_summary.mutation_score
