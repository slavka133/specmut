from pathlib import Path
from typing import Annotated, Literal, cast

import typer
import uvicorn
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn

from specmut.config import Settings, get_settings
from specmut.generator.llm_client import LLMClient, MockLLMClient, OpenAICompatibleClient
from specmut.generator.refiner import TestRefinementError, TestRefiner
from specmut.generator.source_analyzer import SourceAnalysisError, analyze_source_targets
from specmut.generator.test_generator import GenerationResult, TestGenerationError, TestGenerator
from specmut.mutator.engine import MutationEngine
from specmut.mutator.proxy_mutator import ProxyMutationEngine, ProxyMutationRunner
from specmut.mutator.runner import MutationRunner
from specmut.openapi.parser import OpenAPIParseError, load_openapi_spec
from specmut.openapi.models import OpenAPISpec
from specmut.reporting.formatters import render_console_report, save_reports
from specmut.reporting.models import MutationReport

app = typer.Typer(
    name="specmut",
    help="LLM-powered OpenAPI test generator and AST mutation validator.",
    no_args_is_help=True,
)
console = Console()


def _resolve_llm_client(settings: Settings, mock_llm: bool, mock_mode: str) -> LLMClient:
    if mock_llm:
        if mock_mode not in {"full", "naive"}:
            raise typer.BadParameter("--mock-mode must be either 'full' or 'naive'")
        return MockLLMClient(mode=cast(Literal["full", "naive"], mock_mode))
    return OpenAICompatibleClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        temperature=settings.llm_temperature,
    )


def _generate_tests_for_cli(
    settings: Settings,
    spec: str | None,
    target: list[Path] | None,
    project_root: Path | None,
    out: Path,
    mock_llm: bool,
    mock_mode: str,
) -> tuple[GenerationResult, str]:
    client = _resolve_llm_client(settings, mock_llm=mock_llm, mock_mode=mock_mode)
    generator = TestGenerator(client=client, max_retries=settings.llm_max_retries)
    if spec is not None:
        parsed_spec = load_openapi_spec(spec, timeout=settings.http_timeout)
        return generator.generate_to_file(parsed_spec, out), parsed_spec.title
    if not target:
        raise SourceAnalysisError("Provide either --spec or at least one --target source path.")
    bundle = analyze_source_targets(target, project_root=project_root)
    return generator.generate_from_sources_to_file(bundle, out), bundle.title


@app.command("generate")
def generate_cmd(
    spec: Annotated[
        str | None,
        typer.Option(
            "--spec",
            "-s",
            help="Path or URL to openapi.json (optional if --target is provided)",
        ),
    ] = None,
    target: Annotated[
        list[Path] | None,
        typer.Option(
            "--target",
            "-t",
            help="Target source file(s) or folder for code-first generation without OpenAPI",
        ),
    ] = None,
    project_root: Annotated[
        Path | None,
        typer.Option("--project-root", help="Optional root directory of the target project"),
    ] = None,
    out: Annotated[
        Path,
        typer.Option("--out", "-o", help="Output path for generated pytest file"),
    ] = Path("generated_tests/test_api_generated.py"),
    mock_llm: Annotated[
        bool,
        typer.Option("--mock-llm", help="Use deterministic offline mock LLM"),
    ] = False,
    mock_mode: Annotated[
        str,
        typer.Option("--mock-mode", help="Mock suite mode: 'full' or 'naive'"),
    ] = "full",
) -> None:
    """Generate negative and boundary pytest+httpx tests from OpenAPI or source code."""
    settings = get_settings()
    try:
        result, _ = _generate_tests_for_cli(
            settings=settings,
            spec=spec,
            target=target,
            project_root=project_root,
            out=out,
            mock_llm=mock_llm,
            mock_mode=mock_mode,
        )
    except (OpenAPIParseError, SourceAnalysisError, TestGenerationError) as exc:
        console.print(f"[bold red]Generation error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(
        f"[green]Generated {result.test_count} test functions[/green] "
        f"using [cyan]{result.model_name}[/cyan] -> [bold]{result.output_path}[/bold]"
    )


@app.command("mutate")
def mutate_cmd(
    target: Annotated[
        list[Path],
        typer.Option("--target", "-t", help="Target Python file(s) or directory to mutate"),
    ],
    tests: Annotated[
        Path,
        typer.Option("--tests", help="Path to pytest suite to validate"),
    ],
    app_import: Annotated[
        str,
        typer.Option("--app", help="ASGI app import string (e.g. demo_app.main:app)"),
    ] = "demo_app.main:app",
    run_cmd: Annotated[
        str | None,
        typer.Option("--run-cmd", help="Custom server launch command using {port}"),
    ] = None,
    build_cmd: Annotated[
        str | None,
        typer.Option(
            "--build-cmd",
            help="Optional build command before server start (e.g. C++/TS)",
        ),
    ] = None,
    project_root: Annotated[
        Path,
        typer.Option("--project-root", help="Root directory of the target project"),
    ] = Path("."),
    min_score: Annotated[
        float,
        typer.Option("--min-score", help="Minimum required Mutation Score (0-100)"),
    ] = 80.0,
    timeout: Annotated[
        int,
        typer.Option("--timeout", help="Timeout in seconds per mutant test run"),
    ] = 10,
    workers: Annotated[
        int,
        typer.Option("--workers", "-w", help="Number of parallel sandbox workers"),
    ] = 4,
    report_dir: Annotated[
        Path,
        typer.Option("--report-dir", help="Directory for JSON and Markdown reports"),
    ] = Path("reports"),
) -> None:
    """Run AST mutation testing against an existing API test suite."""
    if not tests.is_file():
        console.print(f"[bold red]Test file not found:[/bold red] {tests}")
        raise typer.Exit(code=1)

    engine = MutationEngine(project_root=project_root)
    mutants = engine.generate_mutants(target)
    if not mutants:
        console.print("[yellow]No AST mutation sites discovered in target files.[/yellow]")
        raise typer.Exit(code=1)

    runner = MutationRunner(
        project_root=project_root,
        app_import=app_import,
        test_file=tests,
        timeout_seconds=timeout,
        workers=workers,
        run_cmd=run_cmd,
        build_cmd=build_cmd,
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        console=console,
    ) as progress:
        task = progress.add_task(f"Running AST mutants ({workers} workers)...", total=len(mutants))
        summary = runner.run_campaign(
            mutants,
            on_progress=lambda _: progress.advance(task, 1),
        )

    report = MutationReport.from_run(
        summary=summary,
        target_app=run_cmd or app_import,
        min_score_threshold=min_score,
    )
    render_console_report(report, console=console)
    json_path, md_path = save_reports(report, report_dir)
    console.print(f"\nSaved reports: [cyan]{json_path}[/cyan], [cyan]{md_path}[/cyan]")

    if not report.passed_threshold:
        raise typer.Exit(code=1)


@app.command("run")
def run_pipeline_cmd(
    target: Annotated[
        list[Path],
        typer.Option("--target", "-t", help="Target source file(s) or directory to mutate"),
    ],
    spec: Annotated[
        str | None,
        typer.Option(
            "--spec",
            "-s",
            help="Path or URL to openapi.json (optional; infers routes from --target if omitted)",
        ),
    ] = None,
    app_import: Annotated[
        str,
        typer.Option("--app", help="ASGI app import string (e.g. demo_app.main:app)"),
    ] = "demo_app.main:app",
    run_cmd: Annotated[
        str | None,
        typer.Option("--run-cmd", help="Custom server launch command using {port}"),
    ] = None,
    build_cmd: Annotated[
        str | None,
        typer.Option(
            "--build-cmd",
            help="Optional build command before server start (e.g. C++/TS)",
        ),
    ] = None,
    project_root: Annotated[
        Path,
        typer.Option("--project-root", help="Root directory of the target project"),
    ] = Path("."),
    out: Annotated[
        Path,
        typer.Option("--out", "-o", help="Output path for generated pytest file"),
    ] = Path("generated_tests/test_api_generated.py"),
    report_dir: Annotated[
        Path,
        typer.Option("--report-dir", help="Directory for JSON and Markdown reports"),
    ] = Path("reports"),
    min_score: Annotated[
        float,
        typer.Option("--min-score", help="Minimum required Mutation Score (0-100)"),
    ] = 80.0,
    timeout: Annotated[
        int,
        typer.Option("--timeout", help="Timeout in seconds per mutant test run"),
    ] = 10,
    workers: Annotated[
        int,
        typer.Option("--workers", "-w", help="Number of parallel sandbox workers"),
    ] = 4,
    mock_llm: Annotated[
        bool,
        typer.Option("--mock-llm", help="Use deterministic offline mock LLM"),
    ] = False,
    mock_mode: Annotated[
        str,
        typer.Option("--mock-mode", help="Mock suite mode: 'full' or 'naive'"),
    ] = "full",
    auto_refine: Annotated[
        int,
        typer.Option(
            "--auto-refine",
            min=0,
            max=5,
            help="Max autonomous refinement rounds to kill survived mutants until --min-score passes",
        ),
    ] = 0,
) -> None:
    """Execute end-to-end pipeline: OpenAPI/Source -> LLM tests -> AST mutation validation."""
    settings = get_settings()
    try:
        gen_res, spec_title = _generate_tests_for_cli(
            settings=settings,
            spec=spec,
            target=target,
            project_root=project_root,
            out=out,
            mock_llm=mock_llm,
            mock_mode=mock_mode,
        )
    except (OpenAPIParseError, SourceAnalysisError, TestGenerationError) as exc:
        console.print(f"[bold red]Pipeline generation failed:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(
        f"[green]Step 1/2:[/green] Generated {gen_res.test_count} tests "
        f"({gen_res.model_name}) -> {gen_res.output_path}"
    )

    engine = MutationEngine(project_root=project_root)
    mutants = engine.generate_mutants(target)
    if not mutants:
        console.print("[yellow]No AST mutation sites discovered in target files.[/yellow]")
        raise typer.Exit(code=1)

    runner = MutationRunner(
        project_root=project_root,
        app_import=app_import,
        test_file=gen_res.output_path,
        timeout_seconds=timeout,
        workers=workers,
        run_cmd=run_cmd,
        build_cmd=build_cmd,
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        console=console,
    ) as progress:
        task = progress.add_task(
            f"Step 2/2: Validating tests ({workers} workers)...",
            total=len(mutants),
        )
        summary = runner.run_campaign(
            mutants,
            on_progress=lambda _: progress.advance(task, 1),
        )

    tests_count = gen_res.test_count
    report = MutationReport.from_run(
        summary=summary,
        target_app=run_cmd or app_import,
        spec_title=spec_title,
        model_used=gen_res.model_name,
        generated_tests_count=tests_count,
        min_score_threshold=min_score,
    )

    parsed_spec: OpenAPISpec | None = None
    if spec is not None:
        parsed_spec = load_openapi_spec(spec, timeout=settings.http_timeout)

    for round_idx in range(1, auto_refine + 1):
        survived = report.survived_mutants()
        if report.passed_threshold or not survived or not report.summary.baseline_passed:
            break

        console.print(
            f"\n[yellow]Auto-refine round {round_idx}/{auto_refine}:[/yellow] "
            f"targeting {len(survived)} survived mutant(s)..."
        )
        refine_client = _resolve_llm_client(settings, mock_llm=mock_llm, mock_mode="full")
        refiner = TestRefiner(client=refine_client, max_retries=settings.llm_max_retries)
        try:
            ref_res = refiner.refine_file(
                test_file=gen_res.output_path,
                survived_mutants=survived,
                spec=parsed_spec,
            )
        except TestRefinementError as exc:
            console.print(f"[bold red]Auto-refine stopped:[/bold red] {exc}")
            break

        if ref_res.added_tests_count == 0:
            console.print("[yellow]No unique tests added; stopping auto-refine.[/yellow]")
            break

        tests_count = ref_res.total_tests_count
        console.print(
            f"[green]Added {ref_res.added_tests_count} test(s)[/green] "
            f"(total: {tests_count}). Re-running mutation suite..."
        )
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total}"),
            console=console,
        ) as progress:
            re_task = progress.add_task(
                f"Auto-refine {round_idx}: Validating ({workers} workers)...",
                total=len(mutants),
            )
            summary = runner.run_campaign(
                mutants,
                on_progress=lambda _: progress.advance(re_task, 1),
            )
        report = MutationReport.from_run(
            summary=summary,
            target_app=run_cmd or app_import,
            spec_title=spec_title,
            model_used=f"{gen_res.model_name}+refine",
            generated_tests_count=tests_count,
            min_score_threshold=min_score,
        )

    render_console_report(report, console=console)
    json_path, md_path = save_reports(report, report_dir)
    console.print(f"\nSaved reports: [cyan]{json_path}[/cyan], [cyan]{md_path}[/cyan]")

    if not report.passed_threshold:
        raise typer.Exit(code=1)


@app.command("proxy-mutate")
def proxy_mutate_cmd(
    tests: Annotated[
        Path,
        typer.Option("--tests", help="Path to pytest suite to validate"),
    ],
    spec: Annotated[
        str | None,
        typer.Option(
            "--spec",
            "-s",
            help="Path or URL to openapi.json (optional if --target is provided)",
        ),
    ] = None,
    target: Annotated[
        list[Path] | None,
        typer.Option("--target", "-t", help="Optional target source file(s) to infer routes from"),
    ] = None,
    target_url: Annotated[
        str | None,
        typer.Option("--target-url", help="Base URL of an already running API (Go/Node/Java/etc.)"),
    ] = None,
    app_import: Annotated[
        str,
        typer.Option("--app", help="ASGI app import string if --target-url is not given"),
    ] = "demo_app.main:app",
    run_cmd: Annotated[
        str | None,
        typer.Option("--run-cmd", help="Custom server launch command using {port}"),
    ] = None,
    project_root: Annotated[
        Path,
        typer.Option("--project-root", help="Working directory for the target server"),
    ] = Path("."),
    min_score: Annotated[
        float,
        typer.Option("--min-score", help="Minimum required Mutation Score (0-100)"),
    ] = 80.0,
    timeout: Annotated[
        int,
        typer.Option("--timeout", help="Timeout in seconds per mutant test run"),
    ] = 10,
    workers: Annotated[
        int,
        typer.Option("--workers", "-w", help="Number of parallel proxy workers"),
    ] = 4,
    report_dir: Annotated[
        Path,
        typer.Option("--report-dir", help="Directory for JSON and Markdown reports"),
    ] = Path("reports"),
) -> None:
    """Run black-box HTTP-proxy fault mutation testing against any REST API."""
    if not tests.is_file():
        console.print(f"[bold red]Test file not found:[/bold red] {tests}")
        raise typer.Exit(code=1)

    settings = get_settings()
    try:
        if spec is not None:
            parsed_spec = load_openapi_spec(spec, timeout=settings.http_timeout)
        elif target:
            parsed_spec = analyze_source_targets(target, project_root=project_root).inferred_spec
        else:
            raise SourceAnalysisError("Provide either --spec or --target for route discovery.")
    except (OpenAPIParseError, SourceAnalysisError) as exc:
        console.print(f"[bold red]Specification error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    mutants = ProxyMutationEngine().generate_mutants(parsed_spec)
    if not mutants:
        console.print("[yellow]No mutable endpoints discovered in OpenAPI spec.[/yellow]")
        raise typer.Exit(code=1)

    runner = ProxyMutationRunner(
        test_file=tests,
        target_url=target_url,
        project_root=project_root,
        app_import=app_import,
        run_cmd=run_cmd,
        timeout_seconds=timeout,
        workers=workers,
    )

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        console=console,
    ) as progress:
        task = progress.add_task("Running HTTP-proxy fault mutants...", total=len(mutants))
        summary = runner.run_campaign(
            mutants,
            on_progress=lambda _: progress.advance(task, 1),
        )

    target_label = target_url or run_cmd or app_import
    report = MutationReport.from_run(
        summary=summary,
        target_app=target_label,
        spec_title=parsed_spec.title,
        min_score_threshold=min_score,
    )
    render_console_report(report, console=console)
    json_path, md_path = save_reports(report, report_dir)
    console.print(f"\nSaved reports: [cyan]{json_path}[/cyan], [cyan]{md_path}[/cyan]")

    if not report.passed_threshold:
        raise typer.Exit(code=1)


@app.command("refine")
def refine_cmd(
    report: Annotated[
        Path,
        typer.Option("--report", "-r", help="Path to report.json from a previous mutation run"),
    ] = Path("reports/report.json"),
    tests: Annotated[
        Path,
        typer.Option("--tests", help="Path to existing pytest suite to append tests to"),
    ] = Path("generated_tests/test_api_generated.py"),
    spec: Annotated[
        str | None,
        typer.Option("--spec", "-s", help="Optional path or URL to openapi.json"),
    ] = None,
    mutant_id: Annotated[
        list[str] | None,
        typer.Option("--mutant-id", "-m", help="Specific survived mutant ID(s) to target"),
    ] = None,
    mock_llm: Annotated[
        bool,
        typer.Option("--mock-llm", help="Use deterministic offline mock LLM"),
    ] = False,
) -> None:
    """Generate targeted pytest cases to kill survived mutants from a report."""
    if not report.is_file():
        console.print(f"[bold red]Report file not found:[/bold red] {report}")
        raise typer.Exit(code=1)

    parsed_report = MutationReport.model_validate_json(report.read_text(encoding="utf-8"))
    survived = parsed_report.survived_mutants()
    if mutant_id:
        wanted = set(mutant_id)
        survived = [m for m in survived if m.mutant_id in wanted]

    if not survived:
        console.print("[green]No matching survived mutants to refine.[/green]")
        return

    settings = get_settings()
    parsed_spec = None
    if spec:
        try:
            parsed_spec = load_openapi_spec(spec, timeout=settings.http_timeout)
        except OpenAPIParseError as exc:
            console.print(f"[bold red]OpenAPI error:[/bold red] {exc}")
            raise typer.Exit(code=1) from exc

    client = _resolve_llm_client(settings, mock_llm=mock_llm, mock_mode="full")
    refiner = TestRefiner(client=client, max_retries=settings.llm_max_retries)

    try:
        res = refiner.refine_file(test_file=tests, survived_mutants=survived, spec=parsed_spec)
    except TestRefinementError as exc:
        console.print(f"[bold red]Refinement error:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(
        f"[green]Appended {res.added_tests_count} targeted test(s)[/green] "
        f"(total: {res.total_tests_count}) -> [bold]{res.output_path}[/bold]"
    )


@app.command("serve")
def serve_cmd(
    host: Annotated[str, typer.Option("--host", help="Bind host")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Bind port")] = 8080,
) -> None:
    """Start SpecMut as an HTTP microservice."""
    uvicorn.run("specmut.api:app", host=host, port=port)
