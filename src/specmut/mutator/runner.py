import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from pydantic import BaseModel, Field

from specmut.mutator.engine import MutantSpec
from specmut.mutator.sandbox import (
    BaselineFailure as BaselineFailure,
)
from specmut.mutator.sandbox import (
    MutantStatus as MutantStatus,
)
from specmut.mutator.sandbox import (
    build_uvicorn_command,
    cleanup_directory,
    find_free_port,
    run_pytest_command,
    split_command,
    terminate_process_tree,
    wait_for_server,
)

IGNORE_PATTERNS = shutil.ignore_patterns(
    ".venv",
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    "generated_tests",
    "reports",
    "*.db",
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
    baseline_failures: list[BaselineFailure] = Field(default_factory=list)
    total_mutants: int
    killed: int
    survived: int
    timeout: int
    errors: int
    mutation_score: float
    results: list[MutantExecutionResult]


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
        build_cmd: str | None = None,
        in_process_asgi: bool = True,
    ) -> None:
        self.project_root = project_root.resolve()
        self.app_import = app_import
        self.test_file = test_file.resolve()
        self.timeout_seconds = timeout_seconds
        self.health_path = health_path
        self.workers = max(1, workers)
        self.run_cmd = run_cmd
        self.build_cmd = build_cmd
        self.in_process_asgi = in_process_asgi and (run_cmd is None)

    def _build_server_command(self, port: int) -> list[str]:
        if self.run_cmd:
            return split_command(self.run_cmd, sys.executable, self.app_import, port=port)
        return build_uvicorn_command(sys.executable, self.app_import, port)

    def _run_via_external_server(
        self,
        sandbox_root: Path,
        server_log_path: Path,
        junit_path: Path,
        env: dict[str, str],
        excluded_test_names: list[str] | None,
        collect_junit: bool,
    ) -> tuple[MutantStatus, str, int, list[BaselineFailure]]:
        port = find_free_port()
        base_url = f"http://127.0.0.1:{port}"
        env["TARGET_BASE_URL"] = base_url
        env["SPECMUT_TARGET_URL"] = base_url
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
                if not wait_for_server(base_url, self.health_path, server_proc):
                    terminate_process_tree(server_proc)
                    log_file.flush()
                    err_text = server_log_path.read_text(encoding="utf-8", errors="replace")
                    return "error", f"Target server failed to start:\n{err_text}", 0, []

                return run_pytest_command(
                    test_file=self.test_file,
                    cwd=sandbox_root,
                    env=env,
                    timeout_seconds=self.timeout_seconds,
                    junit_path=junit_path,
                    excluded_test_names=excluded_test_names,
                    collect_junit=collect_junit,
                    use_asgi_plugin=False,
                )
            finally:
                terminate_process_tree(server_proc)

    def _run_isolated_suite(
        self,
        override_file: tuple[str, str] | None = None,
        excluded_test_names: list[str] | None = None,
        collect_junit: bool = False,
    ) -> tuple[MutantStatus, str, int, list[BaselineFailure]]:
        tmp_path = Path(tempfile.mkdtemp(prefix="specmut_"))
        try:
            sandbox_root = tmp_path / "workspace"
            server_log_path = tmp_path / "server.log"
            junit_path = tmp_path / "junit.xml"
            shutil.copytree(self.project_root, sandbox_root, ignore=IGNORE_PATTERNS)

            if override_file is not None:
                rel_path, content = override_file
                (sandbox_root / rel_path).write_text(content, encoding="utf-8")

            env = os.environ.copy()
            src_root = Path(__file__).resolve().parents[2]
            env["PYTHONPATH"] = f"{sandbox_root}{os.pathsep}{src_root}"
            env["NO_PROXY"] = "127.0.0.1,localhost"
            env["no_proxy"] = "127.0.0.1,localhost"

            if self.build_cmd:
                build_cmd = split_command(self.build_cmd, sys.executable, self.app_import)
                build_proc = subprocess.run(
                    build_cmd,
                    cwd=sandbox_root,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if build_proc.returncode != 0:
                    build_err = (build_proc.stdout + "\n" + build_proc.stderr).strip()
                    return "error", f"Build command failed:\n{build_err}", 0, []

            if self.in_process_asgi:
                base_url = "http://specmut.local"
                env["TARGET_BASE_URL"] = base_url
                env["SPECMUT_TARGET_URL"] = base_url
                env["SPECMUT_ASGI_APP"] = self.app_import
                return run_pytest_command(
                    test_file=self.test_file,
                    cwd=sandbox_root,
                    env=env,
                    timeout_seconds=self.timeout_seconds,
                    junit_path=junit_path,
                    excluded_test_names=excluded_test_names,
                    collect_junit=collect_junit,
                    use_asgi_plugin=True,
                )

            return self._run_via_external_server(
                sandbox_root=sandbox_root,
                server_log_path=server_log_path,
                junit_path=junit_path,
                env=env,
                excluded_test_names=excluded_test_names,
                collect_junit=collect_junit,
            )
        finally:
            cleanup_directory(tmp_path)

    def run_baseline(self) -> tuple[bool, str, list[BaselineFailure]]:
        status, output, total_cases, failures = self._run_isolated_suite(
            override_file=None,
            collect_junit=True,
        )
        if status in {"error", "timeout"} or total_cases == 0:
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
