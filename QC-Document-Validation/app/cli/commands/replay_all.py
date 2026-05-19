"""streck-qc replay-all — re-run validation across every fixture's stored
raw_response. Zero API cost.
"""
from __future__ import annotations

import json
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from app.models.extraction import CrossDocumentExtraction
from app.services.rule_loader import RuleLoader
from app.services.validation import ValidationEngine

console = Console()


@click.command()
@click.option(
    "--fixtures-dir",
    default="tests/fixtures",
    show_default=True,
    type=click.Path(file_okay=False),
)
@click.option(
    "--rules",
    default="config/validation_rules.yaml",
    show_default=True,
    type=click.Path(exists=True, dir_okay=False),
)
def cmd(fixtures_dir: str, rules: str) -> None:
    """Re-run the validation engine against every fixture's raw_response.json
    and report pass/fail status against expected_report.json."""
    fixtures_root = Path(fixtures_dir)
    if not fixtures_root.exists():
        console.print(f"[yellow]No fixtures directory at {fixtures_root}[/yellow]")
        raise click.exceptions.Exit(code=0)

    fixtures = [p for p in sorted(fixtures_root.iterdir()) if p.is_dir() and (p / "raw_response.json").exists()]
    if not fixtures:
        console.print(f"[yellow]No fixtures found in {fixtures_root}[/yellow]")
        raise click.exceptions.Exit(code=0)

    engine = ValidationEngine(RuleLoader(rules, watch=False))

    table = Table(title="Replay results")
    table.add_column("Fixture", style="cyan")
    table.add_column("Overall (actual)")
    table.add_column("Expected")
    table.add_column("Mismatched fields")
    n_pass = 0
    n_fail = 0
    for fx in fixtures:
        raw = json.loads((fx / "raw_response.json").read_text(encoding="utf-8"))
        extraction = CrossDocumentExtraction.model_validate(raw)
        report = engine.validate(extraction, fx.name)
        expected_path = fx / "expected_report.json"
        if not expected_path.exists():
            table.add_row(fx.name, report.overall_status.value, "—", "no expected_report.json")
            continue

        expected = json.loads(expected_path.read_text(encoding="utf-8"))
        expected_results = {r["field_name"]: r["status"] for r in expected.get("field_results", [])}
        actual_results = {r.field_name: r.status.value for r in report.field_results}

        mismatched = [
            f for f in set(expected_results) | set(actual_results)
            if expected_results.get(f) != actual_results.get(f)
        ]
        if mismatched:
            n_fail += 1
            table.add_row(
                fx.name,
                report.overall_status.value,
                expected.get("overall_status", "—"),
                "[red]" + ", ".join(mismatched) + "[/red]",
            )
        else:
            n_pass += 1
            table.add_row(
                fx.name,
                report.overall_status.value,
                expected.get("overall_status", "—"),
                "[green]match[/green]",
            )

    console.print(table)
    console.print(f"\n[green]{n_pass} fixtures match[/green] / [red]{n_fail} fixtures drifted[/red]")
    if n_fail > 0:
        raise click.exceptions.Exit(code=1)
