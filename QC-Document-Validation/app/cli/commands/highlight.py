"""streck-qc highlight — annotate a PDF from a stored extraction JSON.

V1 stub: full DB-backed lookup (`streck-qc highlight <job_id>`) lands when
the DB session factory is wired into the CLI. For now, accepts an explicit
extraction.json path so it can run without DB.
"""
from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console

from app.models.extraction import CrossDocumentExtraction
from app.services.highlighting import highlight_pdf_from_extraction

console = Console()


@click.command()
@click.argument("extraction_json", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--po-pdf",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    required=True,
)
@click.option(
    "--coc-pdf",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    required=True,
)
@click.option(
    "--out",
    default="./out",
    type=click.Path(path_type=Path),
    show_default=True,
)
def cmd(extraction_json: Path, po_pdf: Path, coc_pdf: Path, out: Path) -> None:
    """Render annotated PDFs from a stored CrossDocumentExtraction JSON."""
    out.mkdir(parents=True, exist_ok=True)
    extraction = CrossDocumentExtraction.model_validate_json(
        extraction_json.read_text(encoding="utf-8")
    )
    highlight_pdf_from_extraction(
        po_pdf.read_bytes(), extraction.production_order, out / "po_annotated.pdf"
    )
    highlight_pdf_from_extraction(
        coc_pdf.read_bytes(), extraction.coc, out / "coc_annotated.pdf"
    )
    console.print(f"[green][OK][/green] Wrote annotated PDFs to {out}/")
