import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import AsyncGenerator, Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TextIO

import httpx
import uvicorn
from pydantic import BaseModel, Field
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from specmut.mutator.runner import MutantExecutionResult, MutationRunSummary
from specmut.mutator.sandbox import (
    BaselineFailure,
    MutantStatus,
    build_uvicorn_command,
    cleanup_directory,
    find_free_port,
    run_pytest_command,
    split_command,
    terminate_process_tree,
    wait_for_server,
)
from specmut.openapi.models import OpenAPISpec

ProxyFaultOperator = Literal[
    "proxy_status_200",
    "proxy_status_500",
    "proxy_strip_field",
    "proxy_corrupt_type",
    "proxy_empty_body",
]

EXCLUDED_PROXY_PREFIXES = ("/_test", "/openapi.json", "/docs", "/redoc")


class ProxyMutantSpec(BaseModel):
    mutant_id: str
    method: str
    path_template: str
    path_regex: str
    operator: ProxyFaultOperator
    description: str
    diff: str
    target_fields: list[str] = Field(default_factory=list)


@dataclass
class _ProxyWorkerSlot:
    proxy_url: str
    proxy_server: uvicorn.Server
    proxy_thread: threading.Thread
    upstream_proc: subprocess.Popen[str] | None = None
    upstream_log: TextIO | None = None
    tmp_dir: Path | None = None


def _path_template_to_regex(path_template: str) -> str:
    escaped = re.escape(path_template)
    pattern = re.sub(r"\\\{[^}]+\\\}", r"[^/]+", escaped)
    return f"^{pattern}$"


def _routes_from_endpoints(endpoints: Any) -> list[tuple[str, str]]:
    if not isinstance(endpoints, list):
        return []
    routes: list[tuple[str, str]] = []
    for ep in endpoints:
        if isinstance(ep, dict):
            method = str(ep.get("method", "")).upper()
            path = str(ep.get("path", ""))
            if method and path:
                routes.append((method, path))
    return routes


def _routes_from_paths(paths: Any) -> list[tuple[str, str]]:
    if not isinstance(paths, dict):
        return []
    allowed = {"GET", "POST", "PUT", "PATCH", "DELETE"}
    routes: list[tuple[str, str]] = []
    for path, methods in paths.items():
        if not isinstance(methods, dict):
            continue
        for method in methods:
            m_up = str(method).upper()
            if m_up in allowed:
                routes.append((m_up, str(path)))
    return routes


def _extract_routes(spec: OpenAPISpec) -> list[tuple[str, str]]:
    dumped = spec.model_dump()
    routes = _routes_from_endpoints(dumped.get("endpoints")) or _routes_from_paths(
        dumped.get("paths")
    )
    seen: set[tuple[str, str]] = set()
    unique: list[tuple[str, str]] = []
    for method, path in routes:
        if path == "/health" or any(path.startswith(prefix) for prefix in EXCLUDED_PROXY_PREFIXES):
            continue
        pair = (method, path)
        if pair not in seen:
            seen.add(pair)
            unique.append(pair)
    return unique


def _extract_response_target_fields(spec: OpenAPISpec) -> dict[tuple[str, str], list[str]]:
    field_map: dict[tuple[str, str], list[str]] = {}
    for ep in spec.endpoints:
        ordered: list[str] = []
        for resp in ep.responses:
            if 200 <= resp.status_code < 300:
                req = [f.name for f in resp.fields if f.required and f.name != "body"]
                opt = [f.name for f in resp.fields if not f.required and f.name != "body"]
                for name in [*req, *opt]:
                    if name not in ordered:
                        ordered.append(name)
        field_map[(ep.method.upper(), ep.path)] = ordered
    return field_map


class ProxyMutationEngine:
    """Synthesizes language-agnostic HTTP response fault mutants from an OpenAPI spec."""

    def generate_mutants(self, spec: OpenAPISpec) -> list[ProxyMutantSpec]:
        routes = _extract_routes(spec)
        target_fields_map = _extract_response_target_fields(spec)
        mutants: list[ProxyMutantSpec] = []
        counter = 1

        fault_templates: list[tuple[ProxyFaultOperator, str, str]] = [
            (
                "proxy_status_200",
                "Downgrade 4xx error responses to HTTP 200 OK",
                "- HTTP/1.1 4xx Client Error\n+ HTTP/1.1 200 OK",
            ),
            (
                "proxy_status_500",
                "Inject HTTP 500 Internal Server Error response",
                '- HTTP/1.1 2xx Success\n+ HTTP/1.1 500 Internal Server Error {"detail":"fault"}',
            ),
            (
                "proxy_strip_field",
                "Remove a primary field from JSON response payload",
                '- {"id": "...", "status": "...", ...}\n+ {"status": "..."}  # omitted key',
            ),
            (
                "proxy_corrupt_type",
                "Corrupt primary JSON field value type to null",
                '- {"field": <value>}\n+ {"field": null}',
            ),
            (
                "proxy_empty_body",
                "Replace JSON response body with empty object {}",
                '- {"id": "...", ...}\n+ {}',
            ),
        ]

        for method, path in routes:
            regex = _path_template_to_regex(path)
            target_fields = target_fields_map.get((method, path), [])
            for operator, desc, diff_snippet in fault_templates:
                mutant_id = f"NET-{counter:03d}"
                counter += 1
                full_diff = (
                    f"--- upstream {method} {path}\n+++ mutated {method} {path}\n{diff_snippet}"
                )
                mutants.append(
                    ProxyMutantSpec(
                        mutant_id=mutant_id,
                        method=method,
                        path_template=path,
                        path_regex=regex,
                        operator=operator,
                        description=f"[{method} {path}] {desc}",
                        diff=full_diff,
                        target_fields=target_fields,
                    )
                )

        return mutants


def _mutate_json_payload(
    parsed: Any,
    operator: ProxyFaultOperator,
    target_fields: list[str] | None = None,
) -> bytes | None:
    if isinstance(parsed, dict) and parsed:
        keys = list(parsed.keys())
        target_key = next((f for f in (target_fields or []) if f in parsed), keys[0])
        if operator == "proxy_strip_field":
            del parsed[target_key]
        elif operator == "proxy_corrupt_type":
            parsed[target_key] = None
        return json.dumps(parsed).encode("utf-8")

    if (
        isinstance(parsed, list)
        and parsed
        and operator in {"proxy_strip_field", "proxy_empty_body"}
    ):
        return b"[]"

    return None


def _mutate_http_response(
    status_code: int,
    body: bytes,
    headers: dict[str, str],
    operator: ProxyFaultOperator,
    target_fields: list[str] | None = None,
) -> tuple[int, bytes, dict[str, str]]:
    clean_headers = {
        k: v
        for k, v in headers.items()
        if k.lower() not in {"content-length", "content-encoding", "transfer-encoding"}
    }

    if operator == "proxy_status_200":
        new_status = 200 if 400 <= status_code < 500 else status_code
        return new_status, body, clean_headers

    if operator == "proxy_status_500":
        payload = json.dumps({"detail": "SpecMut injected 500 fault"}).encode("utf-8")
        clean_headers["content-type"] = "application/json"
        return 500, payload, clean_headers

    if operator == "proxy_empty_body":
        clean_headers["content-type"] = "application/json"
        return status_code, b"{}", clean_headers

    try:
        parsed = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return status_code, body, clean_headers

    mutated_bytes = _mutate_json_payload(parsed, operator, target_fields=target_fields)
    if mutated_bytes is not None:
        clean_headers["content-type"] = "application/json"
        return status_code, mutated_bytes, clean_headers

    return status_code, body, clean_headers


def _create_proxy_asgi_app(upstream_base_url: str) -> Starlette:
    state: dict[str, Any] = {"mutant": None}
    shared_client = httpx.AsyncClient(trust_env=False, timeout=15.0)

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncGenerator[None, None]:
        try:
            yield
        finally:
            await shared_client.aclose()

    async def ping(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    async def set_mutant(request: Request) -> JSONResponse:
        payload = await request.json()
        state["mutant"] = payload.get("mutant")
        return JSONResponse({"configured": state["mutant"] is not None})

    async def forward(request: Request) -> Response:
        target_url = f"{upstream_base_url}{request.url.path}"
        if request.url.query:
            target_url = f"{target_url}?{request.url.query}"

        req_headers = {
            k: v for k, v in request.headers.items() if k.lower() not in {"host", "content-length"}
        }
        req_body = await request.body()

        upstream_resp = await shared_client.request(
            method=request.method,
            url=target_url,
            headers=req_headers,
            content=req_body,
        )

        status_code = upstream_resp.status_code
        resp_body = upstream_resp.content
        resp_headers = dict(upstream_resp.headers)

        active = state["mutant"]
        if (
            isinstance(active, dict)
            and request.method.upper() == active.get("method")
            and re.match(str(active.get("path_regex", "")), request.url.path)
        ):
            raw_fields = active.get("target_fields")
            target_fields = [str(f) for f in raw_fields] if isinstance(raw_fields, list) else None
            status_code, resp_body, resp_headers = _mutate_http_response(
                status_code=status_code,
                body=resp_body,
                headers=resp_headers,
                operator=active["operator"],
                target_fields=target_fields,
            )

        return Response(content=resp_body, status_code=status_code, headers=resp_headers)

    routes = [
        Route("/__specmut_control__/ping", ping, methods=["GET"]),
        Route("/__specmut_control__/set", set_mutant, methods=["POST"]),
        Route("/", forward, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]),
        Route(
            "/{path:path}",
            forward,
            methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        ),
    ]
    return Starlette(routes=routes, lifespan=lifespan)


def _start_proxy_listener(upstream_url: str) -> tuple[uvicorn.Server, threading.Thread, str] | None:
    proxy_port = find_free_port()
    proxy_url = f"http://127.0.0.1:{proxy_port}"
    proxy_app = _create_proxy_asgi_app(upstream_url)
    config = uvicorn.Config(proxy_app, host="127.0.0.1", port=proxy_port, log_level="error")
    proxy_server = uvicorn.Server(config)
    proxy_thread = threading.Thread(target=proxy_server.run, daemon=True)
    proxy_thread.start()

    with httpx.Client(trust_env=False, timeout=1.0) as ctrl:
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline:
            try:
                if ctrl.get(f"{proxy_url}/__specmut_control__/ping").status_code == 200:
                    return proxy_server, proxy_thread, proxy_url
            except httpx.HTTPError:
                time.sleep(0.05)

    proxy_server.should_exit = True
    proxy_thread.join(timeout=2.0)
    return None


def _close_slot(slot: _ProxyWorkerSlot) -> None:
    slot.proxy_server.should_exit = True
    slot.proxy_thread.join(timeout=3.0)
    if slot.upstream_proc is not None:
        terminate_process_tree(slot.upstream_proc)
    if slot.upstream_log is not None:
        slot.upstream_log.close()
    if slot.tmp_dir is not None:
        cleanup_directory(slot.tmp_dir)


class ProxyMutationRunner:
    """Runs pytest suites through parallel fault-injecting reverse HTTP proxies."""

    def __init__(
        self,
        test_file: Path,
        target_url: str | None = None,
        project_root: Path | None = None,
        app_import: str = "demo_app.main:app",
        run_cmd: str | None = None,
        health_path: str = "/health",
        timeout_seconds: int = 10,
        workers: int = 4,
    ) -> None:
        self.test_file = test_file.resolve()
        self.target_url = target_url.rstrip("/") if target_url else None
        self.project_root = (project_root if project_root is not None else Path(".")).resolve()
        self.app_import = app_import
        self.run_cmd = run_cmd
        self.health_path = health_path
        self.timeout_seconds = timeout_seconds
        self.workers = max(1, workers)

    def _build_upstream_command(self, port: int) -> list[str]:
        if self.run_cmd:
            return split_command(self.run_cmd, sys.executable, self.app_import, port=port)
        return build_uvicorn_command(sys.executable, self.app_import, port)

    def _create_slot(self) -> _ProxyWorkerSlot | str:
        upstream_proc: subprocess.Popen[str] | None = None
        upstream_log: TextIO | None = None
        tmp_dir: Path | None = None

        if self.target_url:
            upstream_url = self.target_url
        else:
            upstream_port = find_free_port()
            upstream_url = f"http://127.0.0.1:{upstream_port}"
            tmp_dir = Path(tempfile.mkdtemp(prefix="specmut_upstream_"))
            log_path = tmp_dir / "upstream.log"
            upstream_log = log_path.open("w", encoding="utf-8")
            env = os.environ.copy()
            env["PYTHONPATH"] = str(self.project_root)
            upstream_proc = subprocess.Popen(
                self._build_upstream_command(upstream_port),
                cwd=self.project_root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=upstream_log,
                stderr=subprocess.STDOUT,
                text=True,
            )
            if not wait_for_server(upstream_url, self.health_path, upstream_proc):
                terminate_process_tree(upstream_proc)
                upstream_log.flush()
                err_log = log_path.read_text(encoding="utf-8", errors="replace")
                upstream_log.close()
                cleanup_directory(tmp_dir)
                return f"Upstream server failed to start:\n{err_log}"

        started_proxy = _start_proxy_listener(upstream_url)
        if started_proxy is None:
            if upstream_proc is not None:
                terminate_process_tree(upstream_proc)
            if upstream_log is not None:
                upstream_log.close()
            if tmp_dir is not None:
                cleanup_directory(tmp_dir)
            return "Fault proxy failed to bind local port"

        proxy_server, proxy_thread, proxy_url = started_proxy
        return _ProxyWorkerSlot(
            proxy_url=proxy_url,
            proxy_server=proxy_server,
            proxy_thread=proxy_thread,
            upstream_proc=upstream_proc,
            upstream_log=upstream_log,
            tmp_dir=tmp_dir,
        )

    def _run_pytest_against_proxy(
        self,
        proxy_url: str,
        excluded_test_names: list[str] | None = None,
        collect_junit: bool = False,
    ) -> tuple[MutantStatus, str, int, list[BaselineFailure]]:
        tmp_path = Path(tempfile.mkdtemp(prefix="specmut_proxy_"))
        try:
            junit_path = tmp_path / "junit.xml"
            env = os.environ.copy()
            env["TARGET_BASE_URL"] = proxy_url
            env["SPECMUT_TARGET_URL"] = proxy_url
            env["NO_PROXY"] = "127.0.0.1,localhost"
            env["no_proxy"] = "127.0.0.1,localhost"

            return run_pytest_command(
                test_file=self.test_file,
                cwd=self.project_root,
                env=env,
                timeout_seconds=self.timeout_seconds,
                junit_path=junit_path,
                excluded_test_names=excluded_test_names,
                collect_junit=collect_junit,
                use_asgi_plugin=False,
            )
        finally:
            cleanup_directory(tmp_path)

    def _evaluate_with_slot_pool(
        self,
        slot_queue: queue.Queue[_ProxyWorkerSlot],
        mutant: ProxyMutantSpec,
        excluded_names: list[str],
    ) -> MutantExecutionResult:
        slot = slot_queue.get()
        try:
            started = time.perf_counter()
            with httpx.Client(trust_env=False, timeout=2.0) as ctrl:
                ctrl.post(
                    f"{slot.proxy_url}/__specmut_control__/set",
                    json={"mutant": mutant.model_dump()},
                )
            status, out, _, _ = self._run_pytest_against_proxy(
                slot.proxy_url,
                excluded_test_names=excluded_names,
                collect_junit=False,
            )
            elapsed = round(time.perf_counter() - started, 3)
            return MutantExecutionResult(
                mutant_id=mutant.mutant_id,
                relative_file=f"{mutant.method} {mutant.path_template}",
                operator=mutant.operator,
                description=mutant.description,
                lineno=0,
                status=status,
                duration_sec=elapsed,
                diff=mutant.diff,
                output=out,
            )
        finally:
            slot_queue.put(slot)

    def run_campaign(
        self,
        mutants: list[ProxyMutantSpec],
        on_progress: Callable[[MutantExecutionResult], None] | None = None,
    ) -> MutationRunSummary:
        slots: list[_ProxyWorkerSlot] = []
        try:
            first_slot = self._create_slot()
            if isinstance(first_slot, str):
                return MutationRunSummary(
                    baseline_passed=False,
                    baseline_output=first_slot,
                    total_mutants=len(mutants),
                    killed=0,
                    survived=0,
                    timeout=0,
                    errors=0,
                    mutation_score=0.0,
                    results=[],
                )
            slots.append(first_slot)

            with httpx.Client(trust_env=False, timeout=2.0) as ctrl:
                ctrl.post(f"{first_slot.proxy_url}/__specmut_control__/set", json={"mutant": None})
            base_status, base_out, total_cases, failures = self._run_pytest_against_proxy(
                first_slot.proxy_url,
                collect_junit=True,
            )
            failed_unique = {f.test_name for f in failures}
            baseline_ok = (
                base_status not in {"error", "timeout"}
                and total_cases > 0
                and len(failed_unique) < total_cases
            )
            if not baseline_ok:
                return MutationRunSummary(
                    baseline_passed=False,
                    baseline_output=base_out,
                    baseline_failures=failures,
                    total_mutants=len(mutants),
                    killed=0,
                    survived=0,
                    timeout=0,
                    errors=0,
                    mutation_score=0.0,
                    results=[],
                )

            target_workers = min(self.workers, max(1, len(mutants)))
            for _ in range(target_workers - 1):
                extra = self._create_slot()
                if not isinstance(extra, str):
                    slots.append(extra)

            slot_queue: queue.Queue[_ProxyWorkerSlot] = queue.Queue()
            for slot in slots:
                slot_queue.put(slot)

            excluded = [f.test_name for f in failures]
            ordered_results: dict[str, MutantExecutionResult] = {}

            with ThreadPoolExecutor(max_workers=len(slots)) as pool:
                future_map = {
                    pool.submit(
                        self._evaluate_with_slot_pool,
                        slot_queue,
                        mutant,
                        excluded,
                    ): mutant
                    for mutant in mutants
                }
                for future in as_completed(future_map):
                    res = future.result()
                    ordered_results[res.mutant_id] = res
                    if on_progress is not None:
                        on_progress(res)

            results = [
                ordered_results[m.mutant_id] for m in mutants if m.mutant_id in ordered_results
            ]
            killed = sum(1 for r in results if r.status in {"killed", "timeout"})
            survived = sum(1 for r in results if r.status == "survived")
            timeout = sum(1 for r in results if r.status == "timeout")
            errors = sum(1 for r in results if r.status == "error")
            valid = len(results) - errors
            score = round((killed / valid) * 100.0, 2) if valid > 0 else 0.0

            return MutationRunSummary(
                baseline_passed=True,
                baseline_output=base_out,
                baseline_failures=failures,
                total_mutants=len(results),
                killed=killed,
                survived=survived,
                timeout=timeout,
                errors=errors,
                mutation_score=score,
                results=results,
            )
        finally:
            for slot in slots:
                _close_slot(slot)
