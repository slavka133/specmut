import ast
import asyncio
import json
import threading
from collections import OrderedDict
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, HTTPException, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from specmut import __version__
from specmut.config import Settings, get_settings
from specmut.generator.llm_client import LLMClient, MockLLMClient, OpenAICompatibleClient
from specmut.generator.refiner import TestRefinementError, TestRefiner
from specmut.generator.source_analyzer import SourceAnalysisError, analyze_source_targets
from specmut.generator.test_generator import TestGenerationError, TestGenerator
from specmut.mutator.engine import MutationEngine
from specmut.mutator.runner import MutantExecutionResult, MutationRunner
from specmut.openapi.parser import OpenAPIParseError, load_openapi_spec
from specmut.reporting.formatters import format_markdown_report, save_reports
from specmut.reporting.models import MutationReport
from specmut.storage import (
    ABComparisonResult,
    JobHistoryStore,
    JobSummaryItem,
    compute_ab_comparison,
)

WEB_DIR = Path(__file__).resolve().parent / "web"

app = FastAPI(
    title="SpecMut Service API",
    version=__version__,
    description="HTTP microservice & Web Console for OpenAPI test generation and AST mutation.",
)

if WEB_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


class RunJobRequest(BaseModel):
    spec_source: str | None = Field(
        default=None,
        description=(
            "URL or local path to openapi.json (optional; infers from target_paths if omitted)"
        ),
    )
    target_paths: list[str] = Field(..., min_length=1, description="Target source files/folders")
    app_import: str = Field(default="demo_app.main:app", description="ASGI target import path")
    run_cmd: str | None = Field(default=None, description="Optional custom server launch command")
    build_cmd: str | None = Field(default=None, description="Optional pre-start build command")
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


class RerunJobRequest(BaseModel):
    sync: bool = Field(default=True, description="Wait for rerun completion in HTTP response")


class RefineJobRequest(BaseModel):
    mutant_ids: list[str] | None = Field(
        default=None,
        description="Specific survived mutant IDs to target; defaults to all survived mutants",
    )
    mock_llm: bool | None = Field(default=None)
    llm_base_url: str | None = Field(default=None)
    llm_api_key: str | None = Field(default=None)
    llm_model: str | None = Field(default=None)


class RefineJobResponse(BaseModel):
    job_id: str
    added_tests_count: int
    total_tests_count: int
    new_code_block: str
    generated_code: str


class JobRecord(BaseModel):
    job_id: str
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    status: Literal["running", "completed", "failed"]
    stage: str = "Queued"
    progress_completed: int = 0
    progress_total: int = 0
    used_mock_llm: bool = True
    parent_job_id: str | None = None
    request_payload: dict[str, Any] | None = None
    error: str | None = None
    generated_code: str | None = None
    markdown_report: str | None = None
    live_results: list[MutantExecutionResult] = Field(default_factory=list)
    report: MutationReport | None = None


class _BoundedJobCache:
    """Thread-safe LRU cache for JobRecord objects that never evicts active runs."""

    def __init__(self, maxsize: int = 32) -> None:
        self.maxsize = maxsize
        self._items: OrderedDict[str, JobRecord] = OrderedDict()
        self._lock = threading.Lock()

    def __contains__(self, job_id: str) -> bool:
        with self._lock:
            return job_id in self._items

    def __getitem__(self, job_id: str) -> JobRecord:
        with self._lock:
            record = self._items[job_id]
            self._items.move_to_end(job_id)
            return record

    def __setitem__(self, job_id: str, record: JobRecord) -> None:
        with self._lock:
            self._items[job_id] = record
            self._items.move_to_end(job_id)
            self._evict_overflow()

    def get(self, job_id: str) -> JobRecord | None:
        with self._lock:
            record = self._items.get(job_id)
            if record is not None:
                self._items.move_to_end(job_id)
            return record

    def pop(self, job_id: str, default: JobRecord | None = None) -> JobRecord | None:
        with self._lock:
            return self._items.pop(job_id, default)

    def _evict_overflow(self) -> None:
        for key in list(self._items.keys()):
            if len(self._items) <= self.maxsize:
                break
            if self._items[key].status != "running":
                del self._items[key]


_JOBS = _BoundedJobCache(maxsize=32)
_STORE_CACHE: tuple[Path, JobHistoryStore] | None = None


def _get_store() -> JobHistoryStore:
    global _STORE_CACHE
    db_path = get_settings().history_db_path.resolve()
    if _STORE_CACHE is None or _STORE_CACHE[0] != db_path:
        _STORE_CACHE = (db_path, JobHistoryStore(db_path))
    return _STORE_CACHE[1]


def _load_job(job_id: str) -> JobRecord | None:
    if job_id in _JOBS:
        return _JOBS[job_id]
    raw_json = _get_store().get_job_json(job_id)
    if raw_json is None:
        return None
    record = JobRecord.model_validate_json(raw_json)
    _JOBS[job_id] = record
    return record


def _count_test_functions(code: str) -> int:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return 0
    return sum(
        1
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    )


def _prepare_job_tests(
    record: JobRecord,
    req: RunJobRequest,
    settings: Settings,
    out_test_path: Path,
    existing_test_code: str | None,
) -> tuple[str, str, int]:
    if existing_test_code is not None:
        record.stage = "Loading refined pytest suite..."
        out_test_path.write_text(existing_test_code, encoding="utf-8")
        record.generated_code = existing_test_code
        title = req.spec_source or Path(req.target_paths[0]).stem
        return title, "refined-suite", _count_test_functions(existing_test_code)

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

    generator = TestGenerator(client=client, max_retries=settings.llm_max_retries)
    if req.spec_source:
        record.stage = "Parsing OpenAPI specification..."
        spec = load_openapi_spec(req.spec_source, timeout=settings.http_timeout)
        record.stage = "Generating pytest + httpx suite..."
        gen_result = generator.generate_to_file(spec, out_test_path)
        record.generated_code = gen_result.code
        return spec.title, gen_result.model_name, gen_result.test_count

    record.stage = "Analyzing source files & inferring routes..."
    bundle = analyze_source_targets(
        [Path(p) for p in req.target_paths],
        project_root=Path(req.project_root),
    )
    record.stage = "Generating code-first pytest + httpx suite..."
    gen_result = generator.generate_from_sources_to_file(bundle, out_test_path)
    record.generated_code = gen_result.code
    return bundle.title, gen_result.model_name, gen_result.test_count


def _execute_pipeline(
    job_id: str,
    req: RunJobRequest,
    existing_test_code: str | None = None,
) -> None:
    settings = get_settings()
    store = _get_store()
    record = _JOBS[job_id]
    try:
        out_test_path = settings.default_output_dir / f"test_{job_id}.py"
        out_test_path.parent.mkdir(parents=True, exist_ok=True)
        spec_title, model_used, tests_count = _prepare_job_tests(
            record=record,
            req=req,
            settings=settings,
            out_test_path=out_test_path,
            existing_test_code=existing_test_code,
        )

        record.stage = "Synthesizing mutants & running baseline..."
        engine = MutationEngine(project_root=Path(req.project_root))
        mutants = engine.generate_mutants([Path(p) for p in req.target_paths])
        if req.max_mutants is not None:
            mutants = mutants[: req.max_mutants]
        record.progress_total = len(mutants)

        def on_mutant_done(res: MutantExecutionResult) -> None:
            record.live_results.append(res)
            record.progress_completed = len(record.live_results)
            record.stage = (
                f"Evaluating mutants ({record.progress_completed}/{record.progress_total})..."
            )

        runner = MutationRunner(
            project_root=Path(req.project_root),
            app_import=req.app_import,
            test_file=out_test_path,
            timeout_seconds=req.timeout_seconds,
            workers=req.workers,
            run_cmd=req.run_cmd,
            build_cmd=req.build_cmd,
        )
        summary = runner.run_campaign(mutants, on_progress=on_mutant_done)
        report = MutationReport.from_run(
            summary=summary,
            target_app=req.run_cmd or req.app_import,
            spec_title=spec_title,
            model_used=model_used,
            generated_tests_count=tests_count,
            min_score_threshold=req.min_score,
        )
        save_reports(report, settings.default_reports_dir / job_id)
        record.markdown_report = format_markdown_report(report)
        record.report = report
        record.stage = "Completed"
        record.status = "completed"
        store.save_job(record)
    except (OpenAPIParseError, SourceAnalysisError, TestGenerationError, Exception) as exc:
        record.status = "failed"
        record.stage = "Failed"
        record.error = str(exc)
        store.save_job(record)


@app.get("/", include_in_schema=False)
def serve_dashboard() -> FileResponse:
    index_file = WEB_DIR / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard UI not found")
    return FileResponse(index_file)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/jobs", response_model=list[JobSummaryItem], tags=["jobs"])
def list_jobs(limit: int = 50) -> list[JobSummaryItem]:
    return _get_store().list_summaries(limit=limit)


@app.get(
    "/jobs/compare/{base_job_id}/{target_job_id}",
    response_model=ABComparisonResult,
    tags=["jobs"],
)
def compare_jobs(base_job_id: str, target_job_id: str) -> ABComparisonResult:
    base_rec = _load_job(base_job_id)
    target_rec = _load_job(target_job_id)
    if base_rec is None or target_rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="One or both jobs missing"
        )
    if base_rec.report is None or target_rec.report is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both jobs must have completed reports to compare",
        )
    return compute_ab_comparison(
        base_job_id=base_job_id,
        target_job_id=target_job_id,
        base_report=base_rec.report,
        target_report=target_rec.report,
    )


@app.post(
    "/jobs/run",
    response_model=JobRecord,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["jobs"],
)
def run_job(req: RunJobRequest, background_tasks: BackgroundTasks) -> JobRecord:
    job_id = f"job_{uuid4().hex[:8]}"
    record = JobRecord(
        job_id=job_id,
        status="running",
        used_mock_llm=req.mock_llm,
        request_payload=req.model_dump(mode="json"),
    )
    _JOBS[job_id] = record
    _get_store().save_job(record)

    if req.sync:
        _execute_pipeline(job_id, req)
        return _JOBS[job_id]

    background_tasks.add_task(_execute_pipeline, job_id, req)
    return record


@app.post(
    "/jobs/{job_id}/rerun",
    response_model=JobRecord,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["jobs"],
)
def rerun_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    req: RerunJobRequest | None = None,
) -> JobRecord:
    parent = _load_job(job_id)
    if parent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if not parent.generated_code or not parent.request_payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parent job lacks generated test code or launch parameters",
        )

    parsed_req = RunJobRequest.model_validate(parent.request_payload)
    sync_mode = req.sync if req is not None else True
    new_job_id = f"job_{uuid4().hex[:8]}"
    record = JobRecord(
        job_id=new_job_id,
        status="running",
        used_mock_llm=parent.used_mock_llm,
        parent_job_id=job_id,
        request_payload=parent.request_payload,
        generated_code=parent.generated_code,
    )
    _JOBS[new_job_id] = record
    _get_store().save_job(record)

    if sync_mode:
        _execute_pipeline(new_job_id, parsed_req, existing_test_code=parent.generated_code)
        return _JOBS[new_job_id]

    background_tasks.add_task(
        _execute_pipeline,
        new_job_id,
        parsed_req,
        parent.generated_code,
    )
    return record


@app.get("/jobs/{job_id}", response_model=JobRecord, tags=["jobs"])
def get_job(job_id: str) -> JobRecord:
    record = _load_job(job_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return record


@app.delete("/jobs/{job_id}", tags=["jobs"])
def delete_job(job_id: str) -> dict[str, bool]:
    _JOBS.pop(job_id, None)
    deleted = _get_store().delete_job(job_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return {"deleted": True}


@app.post("/jobs/{job_id}/refine", response_model=RefineJobResponse, tags=["jobs"])
def refine_job_tests(job_id: str, req: RefineJobRequest) -> RefineJobResponse:
    record = _load_job(job_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if record.report is None or not record.generated_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Job must be completed with generated tests before refinement",
        )

    survived = record.report.survived_mutants()
    if req.mutant_ids:
        wanted = set(req.mutant_ids)
        survived = [m for m in survived if m.mutant_id in wanted]

    if not survived:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No matching survived mutants found in this job",
        )

    settings = get_settings()
    use_mock = record.used_mock_llm if req.mock_llm is None else req.mock_llm
    client: LLMClient
    if use_mock:
        client = MockLLMClient(mode="full")
    else:
        client = OpenAICompatibleClient(
            base_url=req.llm_base_url or settings.llm_base_url,
            api_key=req.llm_api_key or settings.llm_api_key,
            model=req.llm_model or settings.llm_model,
            temperature=settings.llm_temperature,
        )

    try:
        ref_result = TestRefiner(
            client=client,
            max_retries=settings.llm_max_retries,
        ).refine(
            existing_test_code=record.generated_code,
            survived_mutants=survived,
        )
    except TestRefinementError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    record.generated_code = ref_result.merged_code
    _get_store().save_job(record)

    persisted_test_path = settings.default_output_dir / f"test_{job_id}.py"
    if persisted_test_path.is_file():
        persisted_test_path.write_text(ref_result.merged_code, encoding="utf-8")

    return RefineJobResponse(
        job_id=job_id,
        added_tests_count=ref_result.added_tests_count,
        total_tests_count=ref_result.total_tests_count,
        new_code_block=ref_result.new_code_block,
        generated_code=ref_result.merged_code,
    )


@app.get("/jobs/{job_id}/stream", tags=["jobs"])
async def stream_job(job_id: str) -> StreamingResponse:
    if _load_job(job_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    async def event_generator() -> AsyncGenerator[str, None]:
        sent_count = 0
        while True:
            record = _load_job(job_id)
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
