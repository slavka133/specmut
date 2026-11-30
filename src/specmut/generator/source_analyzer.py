import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from specmut.openapi.models import OpenAPISpec
from specmut.openapi.parser import parse_openapi_dict

ANALYZABLE_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".cpp",
    ".cc",
    ".cxx",
    ".hpp",
    ".h",
}

IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".benchmarks",
    "node_modules",
    "dist",
    "build",
}

_FLASK_ROUTE_RE = re.compile(
    r"""@\w+\.route\(\s*["']([^"']+)["'](?:[^)]*methods\s*=\s*\[([^\]]+)\])?""",
)
_FASTAPI_OR_EXPRESS_RE = re.compile(
    r"""(?:@?\w+)\.(get|post|put|delete|patch)\(\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_NODE_PATH_EQ_RE = re.compile(
    r"""path\s*===?\s*["'](/[^"']*)["']""",
)
_FLASK_PARAM_RE = re.compile(r"<(?:[a-zA-Z_]+:)?([a-zA-Z_][a-zA-Z0-9_]*)>")


class SourceAnalysisError(Exception):
    pass


@dataclass(frozen=True)
class SourceBundle:
    title: str
    files: list[tuple[str, str]]
    inferred_spec: OpenAPISpec
    total_chars: int

    def to_prompt_context(self) -> str:
        routes = [f"- {ep.method} {ep.path}" for ep in self.inferred_spec.endpoints]
        routes_block = "\n".join(routes) if routes else "- (No explicit HTTP decorators detected)"
        file_sections = [
            f"### FILE: {rel_path}\n```text\n{numbered_src}\n```"
            for rel_path, numbered_src in self.files
        ]
        return (
            f"APPLICATION: {self.title}\n"
            f"INFERRED ROUTES:\n{routes_block}\n\n"
            f"SOURCE CODE TO TEST:\n\n" + "\n\n".join(file_sections)
        )


def _normalize_route_path(raw_path: str) -> str:
    normalized = _FLASK_PARAM_RE.sub(r"{\1}", raw_path.strip())
    if not normalized.startswith("/"):
        normalized = f"/{normalized}"
    return normalized


def _extract_routes_from_text(source: str) -> list[tuple[str, str]]:
    discovered: list[tuple[str, str]] = []

    for match in _FLASK_ROUTE_RE.finditer(source):
        path = _normalize_route_path(match.group(1))
        raw_methods = match.group(2)
        if raw_methods:
            methods = [
                m.strip().strip("\"'").upper()
                for m in raw_methods.split(",")
                if m.strip().strip("\"'")
            ]
        else:
            methods = ["GET"]
        for method in methods:
            if (method, path) not in discovered:
                discovered.append((method, path))

    for match in _FASTAPI_OR_EXPRESS_RE.finditer(source):
        method = match.group(1).upper()
        path = _normalize_route_path(match.group(2))
        if (method, path) not in discovered:
            discovered.append((method, path))

    for match in _NODE_PATH_EQ_RE.finditer(source):
        path = _normalize_route_path(match.group(1))
        if ("GET", path) not in discovered:
            discovered.append(("GET", path))

    return [
        (method, path)
        for method, path in discovered
        if not path.startswith("/_test") and path != "/health"
    ]


def _build_inferred_openapi(title: str, routes: list[tuple[str, str]]) -> OpenAPISpec:
    paths: dict[str, dict[str, Any]] = {}
    for method, route_path in routes:
        m_lower = method.lower()
        if m_lower not in {"get", "post", "put", "delete", "patch"}:
            continue
        ok_status = "201" if m_lower == "post" else "200"
        paths.setdefault(route_path, {})[m_lower] = {
            "summary": f"Source-inferred {method} {route_path}",
            "responses": {
                ok_status: {"description": "Successful response"},
                "400": {"description": "Client or validation error"},
            },
        }

    return parse_openapi_dict(
        {
            "openapi": "3.0.3",
            "info": {"title": title, "version": "1.0.0"},
            "paths": paths,
        }
    )


def _collect_source_files(target_paths: Sequence[Path]) -> list[Path]:
    collected: list[Path] = []
    seen: set[Path] = set()

    for raw_target in target_paths:
        target = raw_target.resolve()
        if target.is_file():
            if target not in seen:
                seen.add(target)
                collected.append(target)
        elif target.is_dir():
            for candidate in sorted(target.rglob("*")):
                if any(part in IGNORED_DIRS for part in candidate.parts):
                    continue
                if candidate.name.startswith("test_") or candidate.name.endswith("_test.py"):
                    continue
                if (
                    candidate.is_file()
                    and candidate.suffix.lower() in ANALYZABLE_EXTENSIONS
                    and candidate not in seen
                ):
                    seen.add(candidate)
                    collected.append(candidate)

    return collected


def _format_numbered_source(raw_text: str, remaining_budget: int) -> str:
    numbered_lines = [
        f"{idx:4d} | {line}" for idx, line in enumerate(raw_text.splitlines(), start=1)
    ]
    joined = "\n".join(numbered_lines)
    if len(joined) <= remaining_budget:
        return joined
    if remaining_budget <= 80:
        return ""
    return joined[: remaining_budget - 40] + "\n... [truncated due to context budget]"


def analyze_source_targets(
    target_paths: Sequence[Path],
    project_root: Path | None = None,
    max_total_chars: int = 28_000,
) -> SourceBundle:
    files = _collect_source_files(target_paths)
    if not files:
        raise SourceAnalysisError("No readable target source files found for test generation.")

    root_resolved = project_root.resolve() if project_root is not None else None
    all_routes: list[tuple[str, str]] = []
    bundled_files: list[tuple[str, str]] = []
    total_chars = 0

    for file_path in files:
        raw_text = file_path.read_text(encoding="utf-8", errors="replace")
        for route in _extract_routes_from_text(raw_text):
            if route not in all_routes:
                all_routes.append(route)

        remaining = max_total_chars - total_chars
        if remaining <= 0:
            break

        numbered = _format_numbered_source(raw_text, remaining)
        if not numbered:
            break

        if root_resolved is not None and file_path.is_relative_to(root_resolved):
            label = file_path.relative_to(root_resolved).as_posix()
        else:
            label = file_path.name

        bundled_files.append((label, numbered))
        total_chars += len(numbered)

    title_base = root_resolved.name if root_resolved is not None else files[0].stem
    title = f"{title_base} (Source-Inferred)"
    inferred_spec = _build_inferred_openapi(title, all_routes)

    return SourceBundle(
        title=title,
        files=bundled_files,
        inferred_spec=inferred_spec,
        total_chars=total_chars,
    )
