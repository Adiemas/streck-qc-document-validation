"""streck-qc extract — run extraction on a local PO/COC pair.

Uses the real AnthropicClient by default (costs tokens). For tests and
demos without an API key, --from-json reads a pre-saved CrossDocumentExtraction
JSON file and skips the live call.
"""
from __future__ import annotations

import asyncio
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
@click.argument("po_path", type=click.Path(exists=True, path_type=Path))
@click.argument("coc_path", type=click.Path(exists=True, path_type=Path))
@click.option("--out", default="./out", type=click.Path(path_type=Path), show_default=True)
@click.option("--no-highlight", is_flag=True, help="Skip annotated PDF generation")
@click.option("--no-validate", is_flag=True, help="Extract only; skip validation pass")
@click.option(
    "--from-json",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="Load a pre-saved CrossDocumentExtraction JSON instead of calling Claude",
)
def cmd(
    po_path: Path,
    coc_path: Path,
    out: Path,
    no_highlight: bool,
    no_validate: bool,
    from_json: Path | None,
) -> None:
    """Run extraction on a PO/COC pair; write report + annotated PDFs."""
    out.mkdir(parents=True, exist_ok=True)
    asyncio.run(_run(po_path, coc_path, out, no_highlight, no_validate, from_json))


async def _run(
    po_path: Path,
    coc_path: Path,
    out: Path,
    no_highlight: bool,
    no_validate: bool,
    from_json: Path | None,
) -> None:
    if from_json is not None:
        console.print(f"[dim]Loading extraction from[/dim] {from_json}")
        extraction = CrossDocumentExtraction.model_validate_json(
            from_json.read_text(encoding="utf-8")
        )
    else:
        # Real extraction path — imports AnthropicClient lazily so --from-json
        # works without an API key configured.
        from app.integrations.anthropic_client import AnthropicClient

        client = AnthropicClient()
        console.print(f"[dim]Uploading[/dim] {po_path.name} and {coc_path.name}...")
        po_id, coc_id = await asyncio.gather(
            client.upload_pdf(po_path.read_bytes(), po_path.name),
            client.upload_pdf(coc_path.read_bytes(), coc_path.name),
        )
        console.print("[dim]Calling Claude...[/dim]")
        prompt = Path("config/prompts/extraction.md").read_text(encoding="utf-8")
        extraction, usage = await client.extract_cross_document(po_id, coc_id, prompt)
        console.print(
            f"[dim]Usage:[/dim] in={usage['input_tokens']} out={usage['output_tokens']} "
            f"cache_read={usage['cache_read_tokens']}"
        )

    extraction_path = out / "extraction.json"
    extraction_path.write_text(extraction.model_dump_json(indent=2), encoding="utf-8")
    console.print(f"[green][OK][/green] Wrote {extraction_path}")

    if not no_validate:
        engine = ValidationEngine(RuleLoader("config/validation_rules.yaml", watch=False))
        report = engine.validate(extraction, "local")
        report_path = out / "report.json"
        report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        _print_results(report)

    if not no_highlight:
        from app.services.highlighting import highlight_pdf_from_extraction

        highlight_pdf_from_extraction(
            po_path.read_bytes(), extraction.production_order, out / "po_annotated.pdf"
        )
        highlight_pdf_from_extraction(
            coc_path.read_bytes(), extraction.coc, out / "coc_annotated.pdf"
        )
        console.print(f"[green][OK][/green] Annotated PDFs at {out}/")


def _print_results(report) -> None:
    table = Table(title=f"Field Results — {report.overall_status.value}")
    table.add_column("Field", style="cyan")
    table.add_column("Status")
    table.add_column("PO value")
    table.add_column("COC value")
    for r in report.field_results:
        style = "green" if r.status.value == "PASS" else "red"
        table.add_row(
            r.field_name,
            f"[{style}]{r.status.value}[/{style}]",
            r.po_value or "",
            r.coc_value or "",
        )
    console.print(table)
    console.print(
        f"\n{report.fields_passed} passed, {report.fields_failed} failed of {report.fields_checked}"
    )
