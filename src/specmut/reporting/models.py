from collections import defaultdict
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from specmut.mutator.runner import MutantExecutionResult, MutationRunSummary


class OperatorStats(BaseModel):
    operator: str
    total: int
    killed: int
    survived: int
    score: float


class MutationReport(BaseModel):
    generated_at: datetime
    target_app: str
    spec_title: str
    model_used: str
    generated_tests_count: int
    min_score_threshold: float
    passed_threshold: bool
    operator_breakdown: list[OperatorStats] = Field(default_factory=list)
    summary: MutationRunSummary

    @classmethod
    def from_run(
        cls,
        summary: MutationRunSummary,
        target_app: str,
        spec_title: str = "Unknown API",
        model_used: str = "existing-suite",
        generated_tests_count: int = 0,
        min_score_threshold: float = 80.0,
    ) -> "MutationReport":
        passed = summary.baseline_passed and (summary.mutation_score >= min_score_threshold)

        grouped: dict[str, list[MutantExecutionResult]] = defaultdict(list)
        for item in summary.results:
            grouped[item.operator].append(item)

        breakdown: list[OperatorStats] = []
        for op_name in sorted(grouped):
            items = grouped[op_name]
            op_killed = sum(1 for r in items if r.status in {"killed", "timeout"})
            op_survived = sum(1 for r in items if r.status == "survived")
            op_valid = sum(1 for r in items if r.status != "error")
            op_score = round((op_killed / op_valid) * 100.0, 2) if op_valid > 0 else 0.0
            breakdown.append(
                OperatorStats(
                    operator=op_name,
                    total=len(items),
                    killed=op_killed,
                    survived=op_survived,
                    score=op_score,
                )
            )

        return cls(
            generated_at=datetime.now(UTC),
            target_app=target_app,
            spec_title=spec_title,
            model_used=model_used,
            generated_tests_count=generated_tests_count,
            min_score_threshold=min_score_threshold,
            passed_threshold=passed,
            operator_breakdown=breakdown,
            summary=summary,
        )

    def survived_mutants(self) -> list[MutantExecutionResult]:
        return [res for res in self.summary.results if res.status == "survived"]
