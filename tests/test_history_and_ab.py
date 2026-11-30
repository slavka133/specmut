from pathlib import Path

from fastapi.testclient import TestClient

from specmut.api import app as api_app
from specmut.storage import JobHistoryStore

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_openapi.json"


def test_sqlite_persistence_and_ab_rerun_flow(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    db_file = tmp_path / "test_history.db"
    monkeypatch.setenv("SPECMUT_HISTORY_DB_PATH", str(db_file))
    monkeypatch.setenv("SPECMUT_DEFAULT_OUTPUT_DIR", str(tmp_path / "gen"))
    monkeypatch.setenv("SPECMUT_DEFAULT_REPORTS_DIR", str(tmp_path / "rep"))

    client = TestClient(api_app)

    # 1. Run baseline campaign with weak (naive) suite
    run_resp = client.post(
        "/jobs/run",
        json={
            "spec_source": str(FIXTURE_PATH),
            "target_paths": ["demo_app/main.py"],
            "app_import": "demo_app.main:app",
            "mock_llm": True,
            "mock_mode": "naive",
            "max_mutants": 4,
            "min_score": 80.0,
            "sync": True,
        },
    )
    assert run_resp.status_code == 202
    base_job = run_resp.json()
    base_id = base_job["job_id"]
    assert base_job["status"] == "completed"

    # 2. Verify SQLite persisted the run across a fresh store instance
    fresh_store = JobHistoryStore(db_file)
    summaries = fresh_store.list_summaries()
    assert any(s.job_id == base_id for s in summaries)

    # 3. Refine survived mutants and rerun campaign
    ref_resp = client.post(f"/jobs/{base_id}/refine", json={"mock_llm": True})
    assert ref_resp.status_code == 200

    rerun_resp = client.post(f"/jobs/{base_id}/rerun", json={"sync": True})
    assert rerun_resp.status_code == 202
    rerun_job = rerun_resp.json()
    rerun_id = rerun_job["job_id"]
    assert rerun_job["parent_job_id"] == base_id

    # 4. Compare A/B results
    cmp_resp = client.get(f"/jobs/compare/{base_id}/{rerun_id}")
    assert cmp_resp.status_code == 200
    ab = cmp_resp.json()
    assert ab["after_tests"] > ab["before_tests"]
    assert ab["after_score"] >= ab["before_score"]
