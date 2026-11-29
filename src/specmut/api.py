import asyncio
import json
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from specmut import __version__
from specmut.config import get_settings
from specmut.generator.llm_client import LLMClient, MockLLMClient, OpenAICompatibleClient
from specmut.generator.test_generator import TestGenerationError, TestGenerator
from specmut.mutator.engine import MutationEngine
from specmut.mutator.runner import MutantExecutionResult, MutationRunner
from specmut.openapi.parser import OpenAPIParseError, load_openapi_spec
from specmut.reporting.formatters import format_markdown_report, save_reports
from specmut.reporting.models import MutationReport

WEB_DIR = Path(__file__).resolve().parent / "web"

app = FastAPI(
    title="SpecMut Service API",
    version=__version__,
    description="HTTP microservice & Web Console for OpenAPI test generation and AST mutation.",
)

if WEB_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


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
    llm_base_url: str | None = Field(default=None)
    llm_api_key: str | None = Field(default=None)
    llm_model: str | None = Field(default=None)
    sync: bool = Field(default=True, description="Wait for job completion in HTTP response")


class JobRecord(BaseModel):
    job_id: str
    status: Literal["running", "completed", "failed"]
    stage: str = "Queued"
    progress_completed: int = 0
    progress_total: int = 0
    error: str | None = None
    generated_code: str | None = None
    markdown_report: str | None = None
    live_results: list[MutantExecutionResult] = Field(default_factory=list)
    report: MutationReport | None = None


_JOBS: dict[str, JobRecord] = {}


def _execute_pipeline(job_id: str, req: RunJobRequest) -> None:
    settings = get_settings()
    record = _JOBS[job_id]
    try:
        record.stage = "Parsing OpenAPI specification..."
        spec = load_openapi_spec(req.spec_source, timeout=settings.http_timeout)

        record.stage = "Generating pytest + httpx suite..."
        client: LLMClient
        if req.mock_llm:
            client = MockLLMClient(mode=req.mock_mode)
        else:
            client = OpenAICompatibleClient(
                base_url=req.llm_base_url or settings.llm_base_url,
                api_key=req.llm_api_key or settings.llm_api_key,
                model=req.llm_model or settings.llm_model,
                temperature=settings.llm_temperature,
            )

        out_test_path = settings.default_output_dir / f"test_{job_id}.py"
        gen_result = TestGenerator(
            client=client, max_retries=settings.llm_max_retries
        ).generate_to_file(spec, out_test_path)
        record.generated_code = gen_result.code

        record.stage = "Synthesizing AST mutants & running baseline..."
        engine = MutationEngine(project_root=Path(req.project_root))
        mutants = engine.generate_mutants([Path(p) for p in req.target_paths])
        if req.max_mutants is not None:
            mutants = mutants[: req.max_mutants]
        record.progress_total = len(mutants)

        def on_mutant_done(res: MutantExecutionResult) -> None:
            record.live_results.append(res)
            record.progress_completed = len(record.live_results)
            record.stage = (
                f"Evaluating AST mutants ({record.progress_completed}/{record.progress_total})..."
            )

        runner = MutationRunner(
            project_root=Path(req.project_root),
            app_import=req.app_import,
            test_file=gen_result.output_path,
            timeout_seconds=req.timeout_seconds,
            workers=req.workers,
            run_cmd=req.run_cmd,
        )
        summary = runner.run_campaign(mutants, on_progress=on_mutant_done)
        report = MutationReport.from_run(
            summary=summary,
            target_app=req.app_import,
            spec_title=spec.title,
            model_used=gen_result.model_name,
            generated_tests_count=gen_result.test_count,
            min_score_threshold=req.min_score,
        )
        save_reports(report, settings.default_reports_dir / job_id)
        record.markdown_report = format_markdown_report(report)
        record.report = report
        record.stage = "Completed"
        record.status = "completed"
    except (OpenAPIParseError, TestGenerationError, Exception) as exc:
        record.status = "failed"
        record.stage = "Failed"
        record.error = str(exc)


@app.get("/", include_in_schema=False)
def serve_dashboard() -> FileResponse:
    index_file = WEB_DIR / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard UI not found")
    return FileResponse(index_file)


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


@app.get("/jobs/{job_id}/stream", tags=["jobs"])
async def stream_job(job_id: str) -> StreamingResponse:
    if job_id not in _JOBS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    async def event_generator() -> AsyncGenerator[str, None]:
        sent_count = 0
        while True:
            record = _JOBS.get(job_id)
            if record is None:
                break

            while sent_count < len(record.live_results):
                item = record.live_results[sent_count]
                sent_count += 1
                payload = json.dumps(
                    {
                        "type": "mutant",
                        "completed": sent_count,
                        "total": record.progress_total,
                        "stage": record.stage,
                        "mutant": item.model_dump(mode="json"),
                    }
                )
                yield f"data: {payload}\n\n"

            if record.status in {"completed", "failed"}:
                done_payload = json.dumps(
                    {
                        "type": "done",
                        "job": record.model_dump(mode="json"),
                    }
                )
                yield f"data: {done_payload}\n\n"
                break

            status_payload = json.dumps(
                {
                    "type": "status",
                    "stage": record.stage,
                    "completed": sent_count,
                    "total": record.progress_total,
                }
            )
            yield f"data: {status_payload}\n\n"
            await asyncio.sleep(0.2)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
