import os
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel

MutantStatus = Literal["killed", "survived", "timeout", "error"]


class BaselineFailure(BaseModel):
    test_name: str
    message: str


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def cleanup_directory(path: Path, retries: int = 5, base_delay: float = 0.08) -> None:
    """Remove a directory tree reliably on Windows even if AV/OS briefly locks files."""
    if not path.exists():
        return

    def _on_rm_error(
        func: Callable[[str], Any],
        target_path: str,
        _exc: BaseException,
    ) -> None:
        try:
            os.chmod(target_path, stat.S_IWRITE)
            func(target_path)
        except OSError:
            pass

    for attempt in range(retries):
        try:
            shutil.rmtree(path, onexc=_on_rm_error)
            if not path.exists():
                return
        except OSError:
            pass
        time.sleep(base_delay * (attempt + 1))

    shutil.rmtree(path, ignore_errors=True)


def terminate_process_tree(proc: subprocess.Popen[str]) -> None:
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


def split_command(raw_cmd: str, python_exe: str, app_import: str, port: int = 0) -> list[str]:
    formatted = raw_cmd.format(
        python=python_exe,
        app_import=app_import,
        port=port,
    )
    parts = shlex.split(formatted, posix=(os.name != "nt"))
    return [p.strip('"').strip("'") for p in parts]


def build_uvicorn_command(python_exe: str, app_import: str, port: int) -> list[str]:
    return [
        python_exe,
        "-m",
        "uvicorn",
        app_import,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--log-level",
        "error",
    ]


def wait_for_server(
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


def parse_junit_baseline(junit_path: Path) -> tuple[int, list[BaselineFailure]]:
    if not junit_path.is_file():
        return 0, []

    tree = ET.parse(junit_path)  # nosec B314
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


def run_pytest_command(
    test_file: Path,
    cwd: Path,
    env: dict[str, str],
    timeout_seconds: int,
    junit_path: Path,
    excluded_test_names: list[str] | None = None,
    collect_junit: bool = False,
    use_asgi_plugin: bool = False,
) -> tuple[MutantStatus, str, int, list[BaselineFailure]]:
    pytest_args = [
        sys.executable,
        "-m",
        "pytest",
        str(test_file),
        "-q",
        f"--timeout={timeout_seconds}",
    ]
    if use_asgi_plugin:
        pytest_args.extend(["-p", "specmut.mutator.asgi_plugin"])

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
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_seconds + 8,
        )
    except subprocess.TimeoutExpired:
        return "timeout", f"Pytest exceeded {timeout_seconds}s timeout", 0, []

    combined_out = (proc.stdout + "\n" + proc.stderr).strip()
    if use_asgi_plugin and proc.returncode in {2, 3, 4}:
        return "error", f"ASGI app failed to load:\n{combined_out}", 0, []

    total_cases, baseline_failures = parse_junit_baseline(junit_path) if collect_junit else (0, [])
    if proc.returncode == 0:
        return "survived", combined_out, total_cases, baseline_failures
    return "killed", combined_out, total_cases, baseline_failures
