import json
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from specmut.api import app as api_app
from specmut.cli import app as cli_app
from specmut.mutator.runner import MutantExecutionResult, MutationRunSummary
from specmut.reporting.formatters import format_json_report, format_markdown_report, save_reports
from specmut.reporting.models import MutationReport

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_openapi.json"


def _sample_summary() -> MutationRunSummary:
    return MutationRunSummary(
        baseline_passed=True,
        baseline_output="9 passed",
        total_mutants=2,
        killed=1,
        survived=1,
        timeout=0,
        errors=0,
        mutation_score=50.0,
        results=[
            MutantExecutionResult(
                mutant_id="MUT-001",
                relative_file="demo_app/service.py",
                operator="boundary_cmp",
                description="Mutate comparison (>= -> >)",
                lineno=42,
                status="killed",
                duration_sec=0.8,
                diff=(
                    "--- a/demo_app/service.py\n"
                    "+++ b/demo_app/service.py\n"
                    "- if x >= 1:\n"
                    "+ if x > 1:"
                ),
            ),
            MutantExecutionResult(
                mutant_id="MUT-002",
                relative_file="demo_app/service.py",
                operator="guard_removal",
                description="Remove guard raise when (recipient.is_frozen)",
                lineno=68,
                status="survived",
                duration_sec=0.7,
                diff="--- a/demo_app/service.py\n+++ b/demo_app/service.py\n- raise Err\n+ pass",
            ),
        ],
    )


def test_report_formatting_and_persistence(tmp_path: Path) -> None:
    report = MutationReport.from_run(
        summary=_sample_summary(),
        target_app="demo_app.main:app",
        spec_title="Demo Wallet API",
        model_used="mock-llm-full",
        generated_tests_count=9,
        min_score_threshold=80.0,
    )

    assert report.passed_threshold is False
    assert len(report.survived_mutants()) == 1

    json_payload = json.loads(format_json_report(report))
    assert json_payload["summary"]["mutation_score"] == 50.0

    md_text = format_markdown_report(report)
    assert "# SpecMut Mutation Validation Report" in md_text
    assert "MUT-002" in md_text

    json_path, md_path = save_reports(report, tmp_path / "reports")
    assert json_path.is_file()
    assert md_path.is_file()


def test_cli_generate_command(tmp_path: Path) -> None:
    runner = CliRunner()
    out_file = tmp_path / "generated.py"
    result = runner.invoke(
        cli_app,
        [
            "generate",
            "--spec",
            str(FIXTURE_PATH),
            "--out",
            str(out_file),
            "--mock-llm",
            "--mock-mode",
            "full",
        ],
    )
    assert result.exit_code == 0, result.stdout
    assert out_file.is_file()
    assert "Generated 9 test functions" in result.stdout


def test_web_dashboard_and_api_job_flow() -> None:
    client = TestClient(api_app)

    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert "SpecMut" in home_resp.text

    css_resp = client.get("/static/styles.css")
    assert css_resp.status_code == 200

    js_resp = client.get("/static/app.js")
    assert js_resp.status_code == 200

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "ok"

    job_resp = client.post(
        "/jobs/run",
        json={
            "spec_source": str(FIXTURE_PATH),
            "target_paths": ["demo_app/main.py"],
            "app_import": "demo_app.main:app",
            "mock_llm": True,
            "mock_mode": "full",
            "max_mutants": 2,
            "min_score": 50.0,
            "sync": True,
        },
    )
    assert job_resp.status_code == 202
    body = job_resp.json()
    assert body["status"] == "completed"
    assert body["report"]["summary"]["total_mutants"] == 2
    assert body["generated_code"] is not None
    assert body["markdown_report"] is not None
