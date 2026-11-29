import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from specmut.mutator.engine import MutantSpec

MutantStatus = Literal["killed", "survived", "timeout", "error"]

IGNORE_PATTERNS = shutil.ignore_patterns(
    ".venv",
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "generated_tests",
    "reports",
)


class BaselineFailure(BaseModel):
    test_name: str
    message: str


class MutantExecutionResult(BaseModel):
    mutant_id: str
    relative_file: str
    operator: str
    description: str
    lineno: int
    status: MutantStatus
    duration_sec: float
    diff: str
    output: str = ""


class MutationRunSummary(BaseModel):
    baseline_passed: bool
    baseline_output: str
    baseline_failures: list[BaselineFailure] = Field(default_factory=list)
    total_mutants: int
    killed: int
    survived: int
    timeout: int
    errors: int
    mutation_score: float
    results: list[MutantExecutionResult]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def _wait_for_server(
    base_url: str,
    health_path: str,
    server_proc: subprocess.Popen[str],
    startup_timeout: float = 10.0,
) -> bool:
    deadline = time.monotonic() + startup_timeout
    url = f"{base_url}{health_path}"
    with httpx.Client(trust_env=False, timeout=0.5) as client:
        while time.monotonic() < deadline:
            if server_proc.poll() is not None:
                return False
            try:
                resp = client.get(url)
                if resp.status_code < 500:
                    return True
            except httpx.HTTPError:
                time.sleep(0.05)
    return False


def _parse_junit_baseline(junit_path: Path) -> tuple[int, list[BaselineFailure]]:
    if not junit_path.is_file():
        return 0, []

    tree = ET.parse(junit_path)
    root = tree.getroot()
    total_cases = 0
    failures: list[BaselineFailure] = []

    for case in root.iter("testcase"):
        total_cases += 1
        raw_name = case.attrib.get("name", "unknown_test")
        base_name = raw_name.split("[", 1)[0]

        fail_node = case.find("failure")
        err_node = case.find("error")
        issue = fail_node if fail_node is not None else err_node
        if issue is not None:
            msg = issue.attrib.get("message") or (issue.text or "").strip().splitlines()[0]
            failures.append(BaselineFailure(test_name=base_name, message=msg[:300]))

    return total_cases, failures


class MutationRunner:
    def __init__(
        self,
        project_root: Path,
        app_import: str,
        test_file: Path,
        timeout_seconds: int = 10,
        health_path: str = "/health",
        workers: int = 4,
        run_cmd: str | None = None,
    ) -> None:
        self.project_root = project_root.resolve()
        self.app_import = app_import
        self.test_file = test_file.resolve()
        self.timeout_seconds = timeout_seconds
        self.health_path = health_path
        self.workers = max(1, workers)
        self.run_cmd = run_cmd

    def _build_server_command(self, port: int) -> list[str]:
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

    def _run_isolated_suite(
        self,
        override_file: tuple[str, str] | None = None,
        excluded_test_names: list[str] | None = None,
        collect_junit: bool = False,
    ) -> tuple[MutantStatus, str, int, list[BaselineFailure]]:
        with tempfile.TemporaryDirectory(prefix="specmut_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            sandbox_root = tmp_path / "workspace"
            server_log_path = tmp_path / "server.log"
            junit_path = tmp_path / "junit.xml"
            shutil.copytree(self.project_root, sandbox_root, ignore=IGNORE_PATTERNS)

            if override_file is not None:
                rel_path, content = override_file
                target_file = sandbox_root / rel_path
                target_file.write_text(content, encoding="utf-8")

            port = _find_free_port()
            base_url = f"http://127.0.0.1:{port}"
            env = os.environ.copy()
            env["PYTHONPATH"] = str(sandbox_root)
            env["TARGET_BASE_URL"] = base_url
            env["SPECMUT_TARGET_URL"] = base_url
            env["NO_PROXY"] = "127.0.0.1,localhost"
            env["no_proxy"] = "127.0.0.1,localhost"

            server_cmd = self._build_server_command(port)

            with server_log_path.open("w", encoding="utf-8") as log_file:
                server_proc = subprocess.Popen(
                    server_cmd,
                    cwd=sandbox_root,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    text=True,
                )

                try:
                    if not _wait_for_server(base_url, self.health_path, server_proc):
                        server_proc.terminate()
                        try:
                            server_proc.wait(timeout=2.0)
                        except subprocess.TimeoutExpired:
                            server_proc.kill()
                        log_file.flush()
                        err_text = server_log_path.read_text(encoding="utf-8", errors="replace")
                        return "error", f"Target server failed to start:\n{err_text}", 0, []

                    pytest_args = [
                        sys.executable,
                        "-m",
                        "pytest",
                        str(self.test_file),
                        "-q",
                        f"--timeout={self.timeout_seconds}",
                    ]
                    if not collect_junit:
                        pytest_args.append("-x")
                    else:
                        pytest_args.append(f"--junitxml={junit_path}")

                    if excluded_test_names:
                        unique_names = sorted(set(excluded_test_names))
                        expr = "not (" + " or ".join(unique_names) + ")"
                        pytest_args.extend(["-k", expr])

                    try:
                        proc = subprocess.run(
                            pytest_args,
                            cwd=sandbox_root,
                            env=env,
                            stdin=subprocess.DEVNULL,
                            capture_output=True,
                            text=True,
                            timeout=self.timeout_seconds + 8,
                        )
                    except subprocess.TimeoutExpired:
                        return (
                            "timeout",
                            f"Pytest exceeded {self.timeout_seconds}s timeout",
                            0,
                            [],
                        )

                    combined_out = (proc.stdout + "\n" + proc.stderr).strip()
                    total_cases, baseline_failures = (
                        _parse_junit_baseline(junit_path) if collect_junit else (0, [])
                    )

                    if proc.returncode == 0:
                        return "survived", combined_out, total_cases, baseline_failures
                    return "killed", combined_out, total_cases, baseline_failures
                finally:
                    if server_proc.poll() is None:
                        server_proc.terminate()
                        try:
                            server_proc.wait(timeout=3.0)
                        except subprocess.TimeoutExpired:
                            server_proc.kill()

    def run_baseline(self) -> tuple[bool, str, list[BaselineFailure]]:
        status, output, total_cases, failures = self._run_isolated_suite(
            override_file=None,
            collect_junit=True,
        )
        if status in {"error", "timeout"}:
            return False, output, failures
        if total_cases == 0:
            return False, output, failures
        failed_unique = {f.test_name for f in failures}
        if len(failed_unique) >= total_cases:
            return False, output, failures
        return True, output, failures

    def evaluate_mutant(
        self,
        mutant: MutantSpec,
        excluded_test_names: list[str] | None = None,
    ) -> MutantExecutionResult:
        started = time.perf_counter()
        status, output, _, _ = self._run_isolated_suite(
            override_file=(mutant.relative_file, mutant.mutated_source),
            excluded_test_names=excluded_test_names,
            collect_junit=False,
        )
        elapsed = round(time.perf_counter() - started, 3)

        return MutantExecutionResult(
            mutant_id=mutant.mutant_id,
            relative_file=mutant.relative_file,
            operator=mutant.operator,
            description=mutant.description,
            lineno=mutant.lineno,
            status=status,
            duration_sec=elapsed,
            diff=mutant.diff,
            output=output,
        )

    def run_campaign(
        self,
        mutants: list[MutantSpec],
        on_progress: Callable[[MutantExecutionResult], None] | None = None,
    ) -> MutationRunSummary:
        baseline_passed, baseline_output, baseline_failures = self.run_baseline()
        if not baseline_passed:
            return MutationRunSummary(
                baseline_passed=False,
                baseline_output=baseline_output,
                baseline_failures=baseline_failures,
                total_mutants=len(mutants),
                killed=0,
                survived=0,
                timeout=0,
                errors=0,
                mutation_score=0.0,
                results=[],
            )

        excluded_names = [f.test_name for f in baseline_failures]
        ordered_results: dict[str, MutantExecutionResult] = {}

        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            future_map = {
                pool.submit(self.evaluate_mutant, mutant, excluded_names): mutant
                for mutant in mutants
            }
            for future in as_completed(future_map):
                res = future.result()
                ordered_results[res.mutant_id] = res
                if on_progress is not None:
                    on_progress(res)

        results = [ordered_results[m.mutant_id] for m in mutants if m.mutant_id in ordered_results]
        killed = sum(1 for r in results if r.status in {"killed", "timeout"})
        survived = sum(1 for r in results if r.status == "survived")
        timeout = sum(1 for r in results if r.status == "timeout")
        errors = sum(1 for r in results if r.status == "error")

        effective_total = len(results) - errors
        score = round((killed / effective_total) * 100.0, 2) if effective_total > 0 else 0.0

        return MutationRunSummary(
            baseline_passed=True,
            baseline_output=baseline_output,
            baseline_failures=baseline_failures,
            total_mutants=len(results),
            killed=killed,
            survived=survived,
            timeout=timeout,
            errors=errors,
            mutation_score=score,
            results=results,
        )
