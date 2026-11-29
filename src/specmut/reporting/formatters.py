from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from specmut.reporting.models import MutationReport


def render_console_report(report: MutationReport, console: Console | None = None) -> None:
    out = console or Console()
    summary = report.summary

    status_badge = (
        "[bold green]PASS[/bold green]" if report.passed_threshold else "[bold red]FAIL[/bold red]"
    )
    baseline_badge = (
        "[green]PASSED[/green]" if summary.baseline_passed else "[bold red]FAILED[/bold red]"
    )

    header_text = (
        f"Target App: [bold]{report.target_app}[/bold] | Spec: [bold]{report.spec_title}[/bold]\n"
        f"Generator: [cyan]{report.model_used}[/cyan] | Baseline: {baseline_badge} | "
        f"Quality Gate (>={report.min_score_threshold:.1f}%): {status_badge}"
    )
    out.print(Panel(header_text, title="SpecMut Mutation Validation Report", expand=False))

    metrics = Table(show_header=True, header_style="bold magenta")
    metrics.add_column("Total Mutants", justify="right")
    metrics.add_column("Killed", justify="right", style="green")
    metrics.add_column("Survived", justify="right", style="red")
    metrics.add_column("Timeout", justify="right", style="yellow")
    metrics.add_column("Errors", justify="right", style="dim")
    metrics.add_column("Mutation Score", justify="right", style="bold cyan")

    metrics.add_row(
        str(summary.total_mutants),
        str(summary.killed),
        str(summary.survived),
        str(summary.timeout),
        str(summary.errors),
        f"{summary.mutation_score:.2f}%",
    )
    out.print(metrics)

    survived = report.survived_mutants()
    if survived:
        out.print(f"\n[bold red]Survived Mutants ({len(survived)}):[/bold red]")
        for item in survived:
            out.print(
                f"\n[yellow]{item.mutant_id}[/yellow] "
                f"({item.relative_file}:{item.lineno}) — {item.description}"
            )
            if item.diff:
                out.print(Syntax(item.diff, "diff", theme="monokai", line_numbers=False))


def format_json_report(report: MutationReport) -> str:
    return report.model_dump_json(indent=2) + "\n"


def format_markdown_report(report: MutationReport) -> str:
    s = report.summary
    gate_label = "PASSED" if report.passed_threshold else "FAILED"
    baseline_label = "PASSED" if s.baseline_passed else "FAILED"

    lines: list[str] = [
        "# SpecMut Mutation Validation Report",
        "",
        f"- **Target App:** `{report.target_app}`",
        f"- **OpenAPI Spec:** {report.spec_title}",
        f"- **Generator Model:** `{report.model_used}`",
        f"- **Baseline Run:** {baseline_label}",
        f"- **Quality Gate (>={report.min_score_threshold:.1f}%):** **{gate_label}**",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Total Mutants | {s.total_mutants} |",
        f"| Killed | {s.killed} |",
        f"| Survived | {s.survived} |",
        f"| Timeout | {s.timeout} |",
        f"| Errors | {s.errors} |",
        f"| **Mutation Score** | **{s.mutation_score:.2f}%** |",
        "",
    ]

    survived = report.survived_mutants()
    if survived:
        lines.extend(["## Survived Mutants (Test Gaps)", ""])
        for item in survived:
            lines.append(
                f"### `{item.mutant_id}` — `{item.relative_file}:{item.lineno}` ({item.operator})"
            )
            lines.append(f"{item.description}")
            if item.diff:
                lines.extend(["", "```diff", item.diff, "```", ""])
    else:
        lines.extend(["## Survived Mutants", "", "All generated mutants were killed.", ""])

    return "\n".join(lines)


def save_reports(report: MutationReport, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "report.json"
    md_path = output_dir / "report.md"

    json_path.write_text(format_json_report(report), encoding="utf-8")
    md_path.write_text(format_markdown_report(report), encoding="utf-8")
    return json_path, md_path
