"""streck-qc replay — re-run validation against a stored raw_response file."""
from __future__ import annotations

import json
from pathlib import Path

import click
from rich.console import Console

from app.models.extraction import CrossDocumentExtraction
from app.services.rule_loader import RuleLoader
from app.services.validation import ValidationEngine

console = Console()


@click.command()
@click.argument("raw_response", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--rules",
    default="config/validation_rules.yaml",
    show_default=True,
    type=click.Path(exists=True, dir_okay=False),
)
@click.option("--out", default="./out/replay_report.json", show_default=True)
def cmd(raw_response: str, rules: str, out: str) -> None:
    """Replay the validation engine against a single raw Claude response."""
    raw = json.loads(Path(raw_response).read_text(encoding="utf-8"))
    extraction = CrossDocumentExtraction.model_validate(raw)
    engine = ValidationEngine(RuleLoader(rules, watch=False))
    report = engine.validate(extraction, job_id="replay")
    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    console.print(f"[green][OK][/green] {report.overall_status.value} — wrote {out}")
    failed = [r.field_name for r in report.field_results if r.status.value == "FAIL"]
    if failed:
        console.print(f"[red]Failed fields:[/red] {', '.join(failed)}")
        raise click.exceptions.Exit(code=1)
