import json
from pathlib import Path

from rich.console import Console
from typer.testing import CliRunner

from specmut.cli import app as cli_app
from specmut.generator.llm_client import MockLLMClient
from specmut.generator.test_generator import TestGenerator
from specmut.mutator.runner import BaselineFailure, MutantExecutionResult, MutationRunSummary
from specmut.openapi.parser import load_openapi_spec
from specmut.reporting.formatters import render_console_report
from specmut.reporting.models import MutationReport

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_openapi.json"
runner = CliRunner()


def _create_mini_service(base_dir: Path) -> tuple[Path, Path, Path]:
    app_file = base_dir / "mini_app.py"
    app_file.write_text(
        (
            "from fastapi import FastAPI, HTTPException\n"
            "app = FastAPI()\n\n"
            "@app.get('/health')\n"
            "def health():\n"
            "    return {'status': 'ok'}\n\n"
            "@app.get('/check/{val}')\n"
            "def check_val(val: int):\n"
            "    if val < 10:\n"
            "        raise HTTPException(status_code=400, detail='too small')\n"
            "    return {'ok': True, 'val': val + 1}\n"
        ),
        encoding="utf-8",
    )

    spec_file = base_dir / "mini_openapi.json"
    spec_data = {
        "openapi": "3.0.3",
        "info": {"title": "Mini Check API", "version": "1.0.0"},
        "paths": {
            "/check/{val}": {
                "get": {
                    "parameters": [
                        {
                            "name": "val",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "integer"},
                        }
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }
    spec_file.write_text(json.dumps(spec_data), encoding="utf-8")

    test_file = base_dir / "test_mini.py"
    test_file.write_text(
        (
            "import os\n"
            "import httpx\n\n"
            "def test_check_endpoint():\n"
            "    base = os.environ['TARGET_BASE_URL']\n"
            "    with httpx.Client(base_url=base) as c:\n"
            "        assert c.get('/check/5').status_code == 400\n"
            "        r = c.get('/check/10')\n"
            "        assert r.status_code == 200\n"
            "        assert r.json()['val'] == 11\n"
        ),
        encoding="utf-8",
    )
    return app_file, spec_file, test_file


def test_multi_chunk_test_generation(tmp_path: Path) -> None:
    spec = load_openapi_spec(FIXTURE_PATH)
    large_spec = spec.model_copy(update={"endpoints": spec.endpoints * 2})
    out_file = tmp_path / "chunked_tests.py"

    result = TestGenerator(client=MockLLMClient(mode="full")).generate_to_file(
        large_spec,
        out_file,
    )
    assert out_file.is_file()
    assert result.test_count >= 6


def test_console_report_rendering_with_baseline_failures() -> None:
    summary = MutationRunSummary(
        baseline_passed=True,
        baseline_output="1 failed, 5 passed",
        baseline_failures=[
            BaselineFailure(test_name="test_broken_endpoint", message="AssertionError: 500 != 200")
        ],
        total_mutants=2,
        killed=1,
        survived=1,
        timeout=0,
        errors=0,
        mutation_score=50.0,
        results=[
            MutantExecutionResult(
                mutant_id="MUT-001",
                relative_file="app.py",
                operator="status_code",
                description="Replace 400 with 200",
                lineno=10,
                status="killed",
                duration_sec=0.1,
                diff="- 400\n+ 200",
            ),
            MutantExecutionResult(
                mutant_id="MUT-002",
                relative_file="app.py",
                operator="arithmetic",
                description="Mutate + -> -",
                lineno=12,
                status="survived",
                duration_sec=0.1,
                diff="- val + 1\n+ val - 1",
            ),
        ],
    )
    report = MutationReport.from_run(summary=summary, target_app="mini_app:app")
    console = Console(record=True, width=120)
    render_console_report(report, console=console)
    rendered = console.export_text()
    assert "SpecMut Mutation Validation Report" in rendered
    assert "Real Bugs Found in Target Code" in rendered
    assert "MUT-002" in rendered


def test_cli_commands_end_to_end(tmp_path: Path) -> None:
    app_file, spec_file, test_file = _create_mini_service(tmp_path)
    gen_out = tmp_path / "generated.py"
    rep_dir = tmp_path / "reports"

    # 1. generate command
    gen_res = runner.invoke(
        cli_app,
        [
            "generate",
            "--spec",
            str(FIXTURE_PATH),
            "--out",
            str(gen_out),
            "--mock-llm",
            "--mock-mode",
            "naive",
        ],
    )
    assert gen_res.exit_code == 0
    assert gen_out.is_file()

    # 2. mutate command on mini service
    mut_res = runner.invoke(
        cli_app,
        [
            "mutate",
            "--target",
            str(app_file),
            "--tests",
            str(test_file),
            "--app",
            "mini_app:app",
            "--project-root",
            str(tmp_path),
            "--workers",
            "2",
            "--min-score",
            "80",
            "--report-dir",
            str(rep_dir),
        ],
    )
    assert mut_res.exit_code == 0
    assert (rep_dir / "report.json").is_file()

    # 3. proxy-mutate command on mini service
    proxy_rep_dir = tmp_path / "proxy_reports"
    proxy_res = runner.invoke(
        cli_app,
        [
            "proxy-mutate",
            "--spec",
            str(spec_file),
            "--tests",
            str(test_file),
            "--app",
            "mini_app:app",
            "--project-root",
            str(tmp_path),
            "--workers",
            "2",
            "--min-score",
            "10",
            "--report-dir",
            str(proxy_rep_dir),
        ],
    )
    assert proxy_res.exit_code == 0

    # 4. run pipeline command (expecting exit code 1 when min-score=100 is not met by naive suite)
    run_rep_dir = tmp_path / "run_reports"
    run_res = runner.invoke(
        cli_app,
        [
            "run",
            "--spec",
            str(FIXTURE_PATH),
            "--target",
            "demo_app/service.py",
            "--app",
            "demo_app.main:app",
            "--out",
            str(gen_out),
            "--report-dir",
            str(run_rep_dir),
            "--min-score",
            "100",
            "--workers",
            "2",
            "--mock-llm",
            "--mock-mode",
            "naive",
        ],
    )
    assert run_res.exit_code == 1
    assert (run_rep_dir / "report.json").is_file()

    # 5. refine command closing survived mutants from run_reports/report.json
    ref_res = runner.invoke(
        cli_app,
        [
            "refine",
            "--report",
            str(run_rep_dir / "report.json"),
            "--tests",
            str(gen_out),
            "--spec",
            str(FIXTURE_PATH),
            "--mock-llm",
        ],
    )
    assert ref_res.exit_code == 0
