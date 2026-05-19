"""streck-qc record — capture a new fixture from a live PO/COC pair.

Runs extraction (live API), saves raw_response.json, expected_extraction.json,
expected_report.json, and copies the PDFs into tests/fixtures/<name>/.
"""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import click
from rich.console import Console

from app.services.rule_loader import RuleLoader
from app.services.validation import ValidationEngine

console = Console()


@click.command()
@click.argument("po_path", type=click.Path(exists=True, path_type=Path))
@click.argument("coc_path", type=click.Path(exists=True, path_type=Path))
@click.option("--name", required=True, help="Fixture directory name, e.g. 04_clean_match_new_template")
@click.option(
    "--fixtures-dir",
    default="tests/fixtures",
    show_default=True,
    type=click.Path(file_okay=False, path_type=Path),
)
def cmd(po_path: Path, coc_path: Path, name: str, fixtures_dir: Path) -> None:
    """Capture a new fixture from a live extraction."""
    fixture_dir = fixtures_dir / name
    if fixture_dir.exists():
        console.print(f"[red][FAIL][/red] Fixture {fixture_dir} already exists; pick a new name.")
        raise click.exceptions.Exit(code=1)
    fixture_dir.mkdir(parents=True)
    asyncio.run(_run(po_path, coc_path, fixture_dir))


async def _run(po_path: Path, coc_path: Path, fixture_dir: Path) -> None:
    from app.integrations.anthropic_client import AnthropicClient

    shutil.copy(po_path, fixture_dir / "po.pdf")
    shutil.copy(coc_path, fixture_dir / "coc.pdf")

    client = AnthropicClient()
    console.print("[dim]Calling Claude...[/dim]")
    po_id, coc_id = await asyncio.gather(
        client.upload_pdf(po_path.read_bytes(), po_path.name),
        client.upload_pdf(coc_path.read_bytes(), coc_path.name),
    )
    prompt = Path("config/prompts/extraction.md").read_text(encoding="utf-8")
    extraction, usage = await client.extract_cross_document(po_id, coc_id, prompt)

    (fixture_dir / "raw_response.json").write_text(extraction.model_dump_json(indent=2), encoding="utf-8")
    (fixture_dir / "expected_extraction.json").write_text(
        extraction.model_dump_json(indent=2), encoding="utf-8"
    )

    engine = ValidationEngine(RuleLoader("config/validation_rules.yaml", watch=False))
    report = engine.validate(extraction, job_id=fixture_dir.name)
    (fixture_dir / "expected_report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")

    (fixture_dir / "README.md").write_text(
        f"# Fixture {fixture_dir.name}\n\n"
        f"Captured via `streck-qc record`.\n"
        f"Source PDFs: {po_path.name} + {coc_path.name}\n\n"
        f"Usage on capture: input={usage['input_tokens']} output={usage['output_tokens']} "
        f"cache_read={usage['cache_read_tokens']}\n\n"
        f"Edit this README to document the scenario.\n",
        encoding="utf-8",
    )

    await asyncio.gather(
        client.delete_file(po_id), client.delete_file(coc_id), return_exceptions=True
    )

    console.print(f"[green][OK][/green] Fixture saved: {fixture_dir}/")
