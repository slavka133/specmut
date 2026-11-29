from pathlib import Path

from fastapi.testclient import TestClient

from specmut.api import app as api_app
from specmut.generator.llm_client import MockLLMClient
from specmut.generator.refiner import TestRefiner
from specmut.generator.test_generator import TestGenerator
from specmut.mutator.runner import MutantExecutionResult
from specmut.openapi.parser import load_openapi_spec

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_openapi.json"


def test_refiner_appends_unique_tests_and_validates_ast(tmp_path: Path) -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    test_file = tmp_path / "test_suite.py"
    initial = TestGenerator(client=MockLLMClient(mode="naive")).generate_to_file(spec, test_file)

    survived = [
        MutantExecutionResult(
            mutant_id="MUT-007",
            relative_file="demo_app/service.py",
            operator="boundary_cmp",
            description="Mutate comparison (>= -> >)",
            lineno=55,
            status="survived",
            duration_sec=0.4,
            diff=(
                "--- a/demo_app/service.py\n"
                "+++ b/demo_app/service.py\n"
                "- if amount >= 1000:\n"
                "+ if amount > 1000:"
            ),
        )
    ]

    refiner = TestRefiner(client=MockLLMClient(mode="full"))
    refined = refiner.refine_file(test_file=test_file, survived_mutants=survived, spec=spec)

    assert refined.added_tests_count == 1
    assert refined.total_tests_count == initial.test_count + 1
    updated_text = test_file.read_text(encoding="utf-8")
    assert "def test_refined_strict_error_and_boundary_assertions" in updated_text


def test_api_refine_endpoint_updates_job_suite() -> None:
    client = TestClient(api_app)
    run_resp = client.post(
        "/jobs/run",
        json={
            "spec_source": str(FIXTURE_PATH),
            "target_paths": ["demo_app/main.py"],
            "app_import": "demo_app.main:app",
            "mock_llm": True,
            "mock_mode": "naive",
            "max_mutants": 3,
            "min_score": 50.0,
            "sync": True,
        },
    )
    assert run_resp.status_code == 202
    job = run_resp.json()
    job_id = job["job_id"]

    refine_resp = client.post(f"/jobs/{job_id}/refine", json={"mock_llm": True})
    assert refine_resp.status_code == 200
    body = refine_resp.json()
    assert body["added_tests_count"] >= 1
    assert "test_refined_strict_error_and_boundary_assertions" in body["generated_code"]
