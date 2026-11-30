import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from specmut.reporting.models import MutationReport


class JobSummaryItem(BaseModel):
    job_id: str
    created_at: str
    status: str
    spec_title: str
    target_app: str
    model_used: str
    mutation_score: float
    passed_threshold: bool
    total_mutants: int
    killed_mutants: int
    parent_job_id: str | None = None


class ABComparisonResult(BaseModel):
    base_job_id: str
    target_job_id: str
    spec_title: str
    before_score: float
    after_score: float
    delta_score: float
    before_tests: int
    after_tests: int
    before_killed: int
    after_killed: int
    total_mutants: int
    newly_killed_ids: list[str] = Field(default_factory=list)
    regressed_ids: list[str] = Field(default_factory=list)
    still_survived_ids: list[str] = Field(default_factory=list)


def compute_ab_comparison(
    base_job_id: str,
    target_job_id: str,
    base_report: MutationReport,
    target_report: MutationReport,
) -> ABComparisonResult:
    before_score = base_report.summary.mutation_score
    after_score = target_report.summary.mutation_score
    delta_score = round(after_score - before_score, 2)

    base_by_sig: dict[tuple[str, str, int, str], str] = {}
    for res in base_report.summary.results:
        sig = (res.relative_file, res.operator, res.lineno, res.description)
        base_by_sig[sig] = res.status

    newly_killed: list[str] = []
    regressed: list[str] = []
    still_survived: list[str] = []

    for res in target_report.summary.results:
        sig = (res.relative_file, res.operator, res.lineno, res.description)
        prev_status = base_by_sig.get(sig)
        curr_killed = res.status in {"killed", "timeout"}
        prev_killed = prev_status in {"killed", "timeout"}

        if prev_status == "survived" and curr_killed:
            newly_killed.append(res.mutant_id)
        elif prev_killed and res.status == "survived":
            regressed.append(res.mutant_id)
        elif res.status == "survived":
            still_survived.append(res.mutant_id)

    return ABComparisonResult(
        base_job_id=base_job_id,
        target_job_id=target_job_id,
        spec_title=target_report.spec_title,
        before_score=before_score,
        after_score=after_score,
        delta_score=delta_score,
        before_tests=base_report.generated_tests_count,
        after_tests=target_report.generated_tests_count,
        before_killed=base_report.summary.killed,
        after_killed=target_report.summary.killed,
        total_mutants=target_report.summary.total_mutants,
        newly_killed_ids=newly_killed,
        regressed_ids=regressed,
        still_survived_ids=still_survived,
    )


class JobHistoryStore:
    """Thread-safe SQLite persistence for SpecMut job records and reports."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS job_runs (
                    job_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    spec_title TEXT NOT NULL,
                    target_app TEXT NOT NULL,
                    model_used TEXT NOT NULL,
                    mutation_score REAL NOT NULL,
                    passed_threshold INTEGER NOT NULL,
                    total_mutants INTEGER NOT NULL,
                    killed_mutants INTEGER NOT NULL,
                    parent_job_id TEXT,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_job(self, record: Any) -> None:
        report = getattr(record, "report", None)
        created_at = getattr(record, "created_at", None) or datetime.now(UTC).isoformat()
        spec_title = report.spec_title if report else "Pending"
        target_app = report.target_app if report else "unknown"
        model_used = report.model_used if report else "unknown"
        mutation_score = report.summary.mutation_score if report else 0.0
        passed_threshold = int(report.passed_threshold) if report else 0
        total_mutants = report.summary.total_mutants if report else 0
        killed_mutants = report.summary.killed if report else 0
        parent_job_id = getattr(record, "parent_job_id", None)
        payload_json = record.model_dump_json()

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO job_runs (
                    job_id, created_at, status, spec_title, target_app, model_used,
                    mutation_score, passed_threshold, total_mutants, killed_mutants,
                    parent_job_id, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status = excluded.status,
                    spec_title = excluded.spec_title,
                    target_app = excluded.target_app,
                    model_used = excluded.model_used,
                    mutation_score = excluded.mutation_score,
                    passed_threshold = excluded.passed_threshold,
                    total_mutants = excluded.total_mutants,
                    killed_mutants = excluded.killed_mutants,
                    parent_job_id = excluded.parent_job_id,
                    payload_json = excluded.payload_json
                """,
                (
                    record.job_id,
                    created_at,
                    record.status,
                    spec_title,
                    target_app,
                    model_used,
                    mutation_score,
                    passed_threshold,
                    total_mutants,
                    killed_mutants,
                    parent_job_id,
                    payload_json,
                ),
            )
            conn.commit()

    def get_job_json(self, job_id: str) -> str | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM job_runs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if row is None:
                return None
            return str(row["payload_json"])

    def list_summaries(self, limit: int = 50) -> list[JobSummaryItem]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT job_id, created_at, status, spec_title, target_app, model_used,
                       mutation_score, passed_threshold, total_mutants, killed_mutants,
                       parent_job_id
                FROM job_runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            JobSummaryItem(
                job_id=str(r["job_id"]),
                created_at=str(r["created_at"]),
                status=str(r["status"]),
                spec_title=str(r["spec_title"]),
                target_app=str(r["target_app"]),
                model_used=str(r["model_used"]),
                mutation_score=float(r["mutation_score"]),
                passed_threshold=bool(r["passed_threshold"]),
                total_mutants=int(r["total_mutants"]),
                killed_mutants=int(r["killed_mutants"]),
                parent_job_id=str(r["parent_job_id"]) if r["parent_job_id"] else None,
            )
            for r in rows
        ]

    def delete_job(self, job_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM job_runs WHERE job_id = ?", (job_id,))
            conn.commit()
            return cur.rowcount > 0
