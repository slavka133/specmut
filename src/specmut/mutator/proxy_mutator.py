import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import httpx
import uvicorn
from pydantic import BaseModel
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from specmut.mutator.runner import (
    BaselineFailure,
    MutantExecutionResult,
    MutantStatus,
    MutationRunSummary,
    _find_free_port,
    _parse_junit_baseline,
    _wait_for_server,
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


class ProxyMutationEngine:
    """Synthesizes language-agnostic HTTP response fault mutants from an OpenAPI spec."""

    def generate_mutants(self, spec: OpenAPISpec) -> list[ProxyMutantSpec]:
        routes = _extract_routes(spec)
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
                "Remove a top-level field from JSON response payload",
                '- {"id": "...", "status": "...", ...}\n+ {"status": "..."}  # omitted key',
            ),
            (
                "proxy_corrupt_type",
                "Corrupt JSON field value types to null",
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
                    )
                )

        return mutants


def _mutate_http_response(
    status_code: int,
    body: bytes,
    headers: dict[str, str],
    operator: ProxyFaultOperator,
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

    if isinstance(parsed, dict) and parsed:
        keys = list(parsed.keys())
        target_key = keys[-1]
        if operator == "proxy_strip_field":
            del parsed[target_key]
        elif operator == "proxy_corrupt_type":
            parsed[target_key] = None
        clean_headers["content-type"] = "application/json"
        return status_code, json.dumps(parsed).encode("utf-8"), clean_headers

    if (
        isinstance(parsed, list)
        and parsed
        and operator in {"proxy_strip_field", "proxy_empty_body"}
    ):
        clean_headers["content-type"] = "application/json"
        return status_code, b"[]", clean_headers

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
            status_code, resp_body, resp_headers = _mutate_http_response(
                status_code=status_code,
                body=resp_body,
                headers=resp_headers,
                operator=active["operator"],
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


def _terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=3.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=2.0)


class ProxyMutationRunner:
    """Runs pytest suites through a fault-injecting reverse HTTP proxy."""

    def __init__(
        self,
        test_file: Path,
        target_url: str | None = None,
        project_root: Path = Path("."),
        app_import: str = "demo_app.main:app",
        run_cmd: str | None = None,
        health_path: str = "/health",
        timeout_seconds: int = 10,
    ) -> None:
        self.test_file = test_file.resolve()
        self.target_url = target_url.rstrip("/") if target_url else None
        self.project_root = project_root.resolve()
        self.app_import = app_import
        self.run_cmd = run_cmd
        self.health_path = health_path
        self.timeout_seconds = timeout_seconds

    def _build_upstream_command(self, port: int) -> list[str]:
        if self.run_cmd:
            formatted = self.run_cmd.format(
                python=sys.executable,
                app_import=self.app_import,
                port=port,
            )
            parts = shlex.split(formatted, posix=(os.name != "nt"))
            return [p.strip('"').strip("'") for p in parts]

        return [
            sys.executable,
            "-m",
            "uvicorn",
            self.app_import,
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "error",
        ]

    def _run_pytest_against_proxy(
        self,
        proxy_url: str,
        excluded_test_names: list[str] | None = None,
        collect_junit: bool = False,
    ) -> tuple[MutantStatus, str, int, list[BaselineFailure]]:
        with tempfile.TemporaryDirectory(prefix="specmut_proxy_") as tmp_dir:
            junit_path = Path(tmp_dir) / "junit.xml"
            env = os.environ.copy()
            env["TARGET_BASE_URL"] = proxy_url
            env["SPECMUT_TARGET_URL"] = proxy_url
            env["NO_PROXY"] = "127.0.0.1,localhost"
            env["no_proxy"] = "127.0.0.1,localhost"

            pytest_args = [
                sys.executable,
                "-m",
                "pytest",
                str(self.test_file),
                "-q",
                f"--timeout={self.timeout_seconds}",
            ]
            if collect_junit:
                pytest_args.append(f"--junitxml={junit_path}")
            else:
                pytest_args.append("-x")

            if excluded_test_names:
                unique_names = sorted(set(excluded_test_names))
                expr = "not (" + " or ".join(unique_names) + ")"
                pytest_args.extend(["-k", expr])

            try:
                proc = subprocess.run(
                    pytest_args,
                    cwd=self.project_root,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_seconds + 8,
                )
            except subprocess.TimeoutExpired:
                return "timeout", f"Pytest exceeded {self.timeout_seconds}s timeout", 0, []

            combined = (proc.stdout + "\n" + proc.stderr).strip()
            total_cases, failures = _parse_junit_baseline(junit_path) if collect_junit else (0, [])
            status: MutantStatus = "survived" if proc.returncode == 0 else "killed"
            return status, combined, total_cases, failures

    def run_campaign(
        self,
        mutants: list[ProxyMutantSpec],
        on_progress: Callable[[MutantExecutionResult], None] | None = None,
    ) -> MutationRunSummary:
        upstream_proc: subprocess.Popen[str] | None = None
        upstream_log_handle = None
        tmp_log_dir = tempfile.TemporaryDirectory(
            prefix="specmut_upstream_",
            ignore_cleanup_errors=True,
        )

        try:
            if self.target_url:
                upstream_url = self.target_url
            else:
                upstream_port = _find_free_port()
                upstream_url = f"http://127.0.0.1:{upstream_port}"
                log_path = Path(tmp_log_dir.name) / "upstream.log"
                upstream_log_handle = log_path.open("w", encoding="utf-8")
                env = os.environ.copy()
                env["PYTHONPATH"] = str(self.project_root)
                upstream_proc = subprocess.Popen(
                    self._build_upstream_command(upstream_port),
                    cwd=self.project_root,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=upstream_log_handle,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                if not _wait_for_server(upstream_url, self.health_path, upstream_proc):
                    upstream_log_handle.flush()
                    err_log = log_path.read_text(encoding="utf-8", errors="replace")
                    return MutationRunSummary(
                        baseline_passed=False,
                        baseline_output=f"Upstream server failed to start:\n{err_log}",
                        total_mutants=len(mutants),
                        killed=0,
                        survived=0,
                        timeout=0,
                        errors=0,
                        mutation_score=0.0,
                        results=[],
                    )

            proxy_port = _find_free_port()
            proxy_url = f"http://127.0.0.1:{proxy_port}"
            proxy_app = _create_proxy_asgi_app(upstream_url)
            config = uvicorn.Config(
                proxy_app,
                host="127.0.0.1",
                port=proxy_port,
                log_level="error",
            )
            proxy_server = uvicorn.Server(config)
            proxy_thread = threading.Thread(target=proxy_server.run, daemon=True)
            proxy_thread.start()

            try:
                with httpx.Client(trust_env=False, timeout=1.0) as ctrl:
                    deadline = time.monotonic() + 6.0
                    ready = False
                    while time.monotonic() < deadline:
                        try:
                            if ctrl.get(f"{proxy_url}/__specmut_control__/ping").status_code == 200:
                                ready = True
                                break
                        except httpx.HTTPError:
                            time.sleep(0.05)

                    if not ready:
                        return MutationRunSummary(
                            baseline_passed=False,
                            baseline_output="Fault proxy failed to bind local port",
                            total_mutants=len(mutants),
                            killed=0,
                            survived=0,
                            timeout=0,
                            errors=0,
                            mutation_score=0.0,
                            results=[],
                        )

                    ctrl.post(f"{proxy_url}/__specmut_control__/set", json={"mutant": None})
                    base_status, base_out, total_cases, failures = self._run_pytest_against_proxy(
                        proxy_url,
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

                    excluded = [f.test_name for f in failures]
                    results: list[MutantExecutionResult] = []

                    for mutant in mutants:
                        started = time.perf_counter()
                        ctrl.post(
                            f"{proxy_url}/__specmut_control__/set",
                            json={"mutant": mutant.model_dump()},
                        )
                        status, out, _, _ = self._run_pytest_against_proxy(
                            proxy_url,
                            excluded_test_names=excluded,
                            collect_junit=False,
                        )
                        elapsed = round(time.perf_counter() - started, 3)
                        res = MutantExecutionResult(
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
                        results.append(res)
                        if on_progress is not None:
                            on_progress(res)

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
                proxy_server.should_exit = True
                proxy_thread.join(timeout=3.0)
        finally:
            if upstream_proc is not None:
                _terminate_process_tree(upstream_proc)
            if upstream_log_handle is not None:
                upstream_log_handle.close()
            tmp_log_dir.cleanup()
