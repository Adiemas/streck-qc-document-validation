"""Citation → annotated PDF copy.

Used by:
  - The web review UI (server-side rendering for download)
  - The dev CLI (`streck-qc highlight`)
  - The PR-time fixture comparator

CRITICAL invariant (ADR-007): this operates on a COPY of the PDF written
to a new location. The original source PDF in blob storage is never
modified.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Union

import pymupdf

from app.models.extraction import (
    COCExtraction,
    ExtractedField,
    ProductionOrderExtraction,
)

# Yellow used by Adobe / browser highlight defaults.
_YELLOW_RGB = (1.0, 1.0, 0.0)


ExtractionSide = Union[ProductionOrderExtraction, COCExtraction]


def highlight_pdf_from_extraction(
    source_pdf_bytes: bytes,
    extraction: ExtractionSide,
    output_path: Path,
) -> None:
    """Open `source_pdf_bytes` in memory, draw highlights for each cited
    field, save to `output_path`. The input bytes are not touched; `output_path`
    is a new file.

    For every field with a `citation`:
      - Find the cited_text on the cited page (page.search_for)
      - Draw a yellow highlight over each occurrence
      - Attach a margin note with the field name + value + raw + confidence
    """
    doc = pymupdf.open(stream=source_pdf_bytes, filetype="pdf")
    try:
        for field_name, field in _iter_fields(extraction):
            if field is None or field.citation is None:
                continue
            page_index = field.citation.page_number - 1
            if not (0 <= page_index < len(doc)):
                continue
            page = doc[page_index]
            rects = page.search_for(field.citation.cited_text)
            for rect in rects:
                annot = page.add_highlight_annot(rect)
                annot.set_colors(stroke=_YELLOW_RGB)
                annot.set_info(
                    title=field_name,
                    content=(
                        f"{field_name}\n"
                        f"value: {field.value}\n"
                        f"raw:   {field.raw_value_seen}\n"
                        f"confidence: {field.confidence:.2f}"
                    ),
                )
                annot.update()
        doc.save(str(output_path))
    finally:
        doc.close()


def _iter_fields(
    extraction: ExtractionSide,
) -> Iterator[tuple[str, ExtractedField | None]]:
    """Yield (field_name, ExtractedField) for every ExtractedField on the model."""
    for name, value in extraction.model_dump().items():
        if isinstance(value, dict) and "field_name" in value:
            yield name, ExtractedField.model_validate(value)
        elif value is None:
            yield name, None
