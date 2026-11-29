import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel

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
    startup_timeout: float = 8.0,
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


class MutationRunner:
    def __init__(
        self,
        project_root: Path,
        app_import: str,
        test_file: Path,
        timeout_seconds: int = 10,
        health_path: str = "/health",
    ) -> None:
        self.project_root = project_root.resolve()
        self.app_import = app_import
        self.test_file = test_file.resolve()
        self.timeout_seconds = timeout_seconds
        self.health_path = health_path

    def _run_isolated_suite(
        self,
        override_file: tuple[str, str] | None = None,
    ) -> tuple[MutantStatus, str]:
        with tempfile.TemporaryDirectory(prefix="specmut_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            sandbox_root = tmp_path / "workspace"
            server_log_path = tmp_path / "uvicorn.log"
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

            with server_log_path.open("w", encoding="utf-8") as log_file:
                server_proc = subprocess.Popen(
                    [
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
                    ],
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
                        return "error", f"Target server failed to start:\n{err_text}"

                    try:
                        proc = subprocess.run(
                            [
                                sys.executable,
                                "-m",
                                "pytest",
                                str(self.test_file),
                                "-x",
                                "-q",
                                f"--timeout={self.timeout_seconds}",
                            ],
                            cwd=sandbox_root,
                            env=env,
                            stdin=subprocess.DEVNULL,
                            capture_output=True,
                            text=True,
                            timeout=self.timeout_seconds + 5,
                        )
                    except subprocess.TimeoutExpired:
                        return "timeout", f"Pytest exceeded {self.timeout_seconds}s timeout"

                    combined_out = (proc.stdout + "\n" + proc.stderr).strip()
                    if proc.returncode == 0:
                        return "survived", combined_out
                    return "killed", combined_out
                finally:
                    if server_proc.poll() is None:
                        server_proc.terminate()
                        try:
                            server_proc.wait(timeout=3.0)
                        except subprocess.TimeoutExpired:
                            server_proc.kill()

    def run_baseline(self) -> tuple[bool, str]:
        status, output = self._run_isolated_suite(override_file=None)
        return (status == "survived"), output

    def evaluate_mutant(self, mutant: MutantSpec) -> MutantExecutionResult:
        started = time.perf_counter()
        status, output = self._run_isolated_suite(
            override_file=(mutant.relative_file, mutant.mutated_source)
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
        baseline_passed, baseline_output = self.run_baseline()
        results: list[MutantExecutionResult] = []

        for mutant in mutants:
            res = self.evaluate_mutant(mutant)
            results.append(res)
            if on_progress is not None:
                on_progress(res)

        killed = sum(1 for r in results if r.status in {"killed", "timeout"})
        survived = sum(1 for r in results if r.status == "survived")
        timeout = sum(1 for r in results if r.status == "timeout")
        errors = sum(1 for r in results if r.status == "error")

        effective_total = len(results) - errors
        score = round((killed / effective_total) * 100.0, 2) if effective_total > 0 else 0.0

        return MutationRunSummary(
            baseline_passed=baseline_passed,
            baseline_output=baseline_output,
            total_mutants=len(results),
            killed=killed,
            survived=survived,
            timeout=timeout,
            errors=errors,
            mutation_score=score,
            results=results,
        )
