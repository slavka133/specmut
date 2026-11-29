from datetime import UTC, datetime

from pydantic import BaseModel

from specmut.mutator.runner import MutantExecutionResult, MutationRunSummary


class MutationReport(BaseModel):
    generated_at: datetime
    target_app: str
    spec_title: str
    model_used: str
    generated_tests_count: int
    min_score_threshold: float
    passed_threshold: bool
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
        return cls(
            generated_at=datetime.now(UTC),
            target_app=target_app,
            spec_title=spec_title,
            model_used=model_used,
            generated_tests_count=generated_tests_count,
            min_score_threshold=min_score_threshold,
            passed_threshold=passed,
            summary=summary,
        )

    def survived_mutants(self) -> list[MutantExecutionResult]:
        return [res for res in self.summary.results if res.status == "survived"]
