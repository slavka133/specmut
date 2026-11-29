from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, status
from pydantic import BaseModel, Field

from specmut import __version__
from specmut.config import get_settings
from specmut.generator.llm_client import LLMClient, MockLLMClient, OpenAICompatibleClient
from specmut.generator.test_generator import TestGenerationError, TestGenerator
from specmut.mutator.engine import MutationEngine
from specmut.mutator.runner import MutationRunner
from specmut.openapi.parser import OpenAPIParseError, load_openapi_spec
from specmut.reporting.formatters import save_reports
from specmut.reporting.models import MutationReport

app = FastAPI(
    title="SpecMut Service API",
    version=__version__,
    description="HTTP microservice for OpenAPI test generation and AST mutation validation.",
)


class RunJobRequest(BaseModel):
    spec_source: str = Field(..., description="URL or local path to openapi.json")
    target_paths: list[str] = Field(..., min_length=1, description="Target Python files/folders")
    app_import: str = Field(default="demo_app.main:app", description="ASGI target import path")
    run_cmd: str | None = Field(default=None, description="Optional custom server launch command")
    project_root: str = Field(default=".", description="Target project root directory")
    min_score: float = Field(default=80.0, ge=0.0, le=100.0)
    timeout_seconds: int = Field(default=10, ge=1, le=120)
    workers: int = Field(default=4, ge=1, le=16)
    mock_llm: bool = Field(default=False)
    mock_mode: Literal["full", "naive"] = Field(default="full")
    max_mutants: int | None = Field(default=None, ge=1)
    sync: bool = Field(default=True, description="Wait for job completion in HTTP response")


class JobRecord(BaseModel):
    job_id: str
    status: Literal["running", "completed", "failed"]
    error: str | None = None
    report: MutationReport | None = None


_JOBS: dict[str, JobRecord] = {}


def _execute_pipeline(job_id: str, req: RunJobRequest) -> None:
    settings = get_settings()
    try:
        spec = load_openapi_spec(req.spec_source, timeout=settings.http_timeout)
        client: LLMClient
        if req.mock_llm:
            client = MockLLMClient(mode=req.mock_mode)
        else:
            client = OpenAICompatibleClient(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
                temperature=settings.llm_temperature,
            )

        out_test_path = settings.default_output_dir / f"test_{job_id}.py"
        gen_result = TestGenerator(
            client=client, max_retries=settings.llm_max_retries
        ).generate_to_file(spec, out_test_path)

        engine = MutationEngine(project_root=Path(req.project_root))
        mutants = engine.generate_mutants([Path(p) for p in req.target_paths])
        if req.max_mutants is not None:
            mutants = mutants[: req.max_mutants]

        runner = MutationRunner(
            project_root=Path(req.project_root),
            app_import=req.app_import,
            test_file=gen_result.output_path,
            timeout_seconds=req.timeout_seconds,
            workers=req.workers,
            run_cmd=req.run_cmd,
        )
        summary = runner.run_campaign(mutants)
        report = MutationReport.from_run(
            summary=summary,
            target_app=req.app_import,
            spec_title=spec.title,
            model_used=gen_result.model_name,
            generated_tests_count=gen_result.test_count,
            min_score_threshold=req.min_score,
        )
        save_reports(report, settings.default_reports_dir / job_id)
        _JOBS[job_id] = JobRecord(job_id=job_id, status="completed", report=report)
    except (OpenAPIParseError, TestGenerationError, Exception) as exc:
        _JOBS[job_id] = JobRecord(job_id=job_id, status="failed", error=str(exc))


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post(
    "/jobs/run", response_model=JobRecord, status_code=status.HTTP_202_ACCEPTED, tags=["jobs"]
)
def run_job(req: RunJobRequest, background_tasks: BackgroundTasks) -> JobRecord:
    job_id = f"job_{uuid4().hex[:8]}"
    record = JobRecord(job_id=job_id, status="running")
    _JOBS[job_id] = record

    if req.sync:
        _execute_pipeline(job_id, req)
        return _JOBS[job_id]

    background_tasks.add_task(_execute_pipeline, job_id, req)
    return record


@app.get("/jobs/{job_id}", response_model=JobRecord, tags=["jobs"])
def get_job(job_id: str) -> JobRecord:
    record = _JOBS.get(job_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return record
