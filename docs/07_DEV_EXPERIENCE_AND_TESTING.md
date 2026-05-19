# 07 — Developer Experience & Testing
## Streck QC Document Verification System

> Purpose of this file: This is where the quality-of-life tooling lives — the CLI, fixtures, replay harness, PDF highlight viewer, mocking strategy, hot-reload setup, local dev environment, observability hooks, and CI/CD patterns that make the system **fast to build, easy to debug, and safe to change**. Future Claude sessions should treat the patterns in this file as canonical when generating dev tooling, test code, or CI configuration.

---

## 1. Two Guiding Principles

### 1.1 Citations are a development tool, not just an audit tool

The same `citations` field that lets QC reviewers verify extracted values **also makes prompt iteration tractable**. Every workflow in this file uses citations to make extraction quality *visible*: you don't have to read JSON to know if Claude read the right region — you look at the annotated PDF.

If you find yourself debugging extraction by squinting at JSON, you're missing the highlight viewer.

### 1.2 Tests should not require live API calls by default

A change to validation rules, schema, UI, normalization, or the highlighter should be testable in seconds without spending tokens. Live API tests are reserved for prompt and model changes — and even then they're gated behind a `live` marker.

The unit tests + replay tests should run in **under 5 seconds** on a developer laptop.

---

## 2. The Dev Loop We're Optimizing For

```mermaid
flowchart LR
    Edit[Edit code or prompt] --> Run[streck-qc extract<br/>on fixture pair]
    Run --> Inspect[Open annotated PDFs<br/>see what was cited]
    Inspect --> Decide{Looks right?}
    Decide -->|No| Edit
    Decide -->|Yes| Test[streck-qc replay-all<br/>or pytest replay/]
    Test --> Pass{All pass?}
    Pass -->|No| Edit
    Pass -->|Yes| Commit[Commit + push]
    Commit --> CI[CI runs full suite<br/>+ optional live smoke test]
```

The inner cycle (Edit → Run → Inspect) should be **under 30 seconds**. The outer cycle (... → Commit → CI) should be **under 5 minutes**.

If either gets slower, that's a tooling bug to fix.

---

## 3. The Dev CLI — `streck-qc`

The CLI is the single entry point developers reach for. Same surface in both Python and C#; pick the implementation matching your runtime.

### 3.1 Commands

| Command | What it does | Calls Claude? |
|---|---|---|
| `streck-qc extract <po.pdf> <coc.pdf>` | Run full extraction on a local pair, write report.json + annotated PDFs | **Yes** |
| `streck-qc highlight <job_id>` | Render annotated PDFs from citations of a stored job (DB) | No |
| `streck-qc replay <job_id>` | Re-run validation engine against the stored raw response | No |
| `streck-qc replay-all` | Re-run validation on every stored extraction (regression check) | No |
| `streck-qc record <po.pdf> <coc.pdf> --name <fixture>` | Run extraction live, save as a test fixture | **Yes** |
| `streck-qc compare-prompts <prompt_a> <prompt_b> --fixtures <dir>` | A/B two prompts across fixtures | **Yes** |
| `streck-qc rules check` | Validate `validation_rules.yaml` schema + syntax | No |
| `streck-qc rules diff <a> <b>` | Diff two rule files field-by-field | No |
| `streck-qc rules test` | Run all replay tests; show field-level pass/fail matrix | No |
| `streck-qc db status` | Show counts of jobs by status | No |
| `streck-qc db dump <job_id>` | Full state dump for a single job (extraction + results + audit) | No |

### 3.2 Example output — `streck-qc extract`

```
$ streck-qc extract tests/fixtures/03_real_mismatch/po.pdf tests/fixtures/03_real_mismatch/coc.pdf

╭─ Streck QC Verifier ─ Extraction ───────────────────╮
│ PO:  tests/fixtures/03_real_mismatch/po.pdf         │
│ COC: tests/fixtures/03_real_mismatch/coc.pdf        │
╰──────────────────────────────────────────────────────╯

⠋ Uploading PDFs to Anthropic Files API...
✓ po.pdf  → file_01ABCxyz (842,193 bytes)
✓ coc.pdf → file_01DEFuvw (412,055 bytes)

⠹ Calling Claude (claude-sonnet-4-5)...
✓ Extraction complete (8.3s, 12,847 in / 1,204 out / 11,800 cache_read)

⠙ Running validation...
✓ Validation complete

╭─ Results ───────────────────────────────────────────╮
│   lot_number       PASS    "12345-A"                │
│   product_code     PASS    "ABC-100"                │
│   product_name     PASS                             │
│   manufacture_date PASS    2026-05-15               │
│ ✗ expiration_date  FAIL    PO=2027-03-15            │
│                            COC=2027-03-25           │
│   completion_date  PASS    2026-05-15               │
│   quantity         PASS    1000                     │
│   unit             PASS    vials                    │
│   po_number        PASS    "PO-12345"               │
╰──────────────────────────────────────────────────────╯

  Overall: FAIL  (1 of 9 fields failed)

✓ Wrote out/extraction.json
✓ Wrote out/report.json
✓ Wrote out/po_annotated.pdf  ← open this to see what Claude read
✓ Wrote out/coc_annotated.pdf

  Open the annotated PDFs to visually confirm extraction quality.
```

### 3.3 Python CLI implementation

```python
# app/cli/__main__.py
import click

from app.cli.commands import (
    extract, highlight, replay, replay_all,
    record, compare_prompts, rules, db
)


@click.group()
@click.version_option("0.1.0")
def cli():
    """Streck QC verifier — developer CLI."""


cli.add_command(extract.cmd, name="extract")
cli.add_command(highlight.cmd, name="highlight")
cli.add_command(replay.cmd, name="replay")
cli.add_command(replay_all.cmd, name="replay-all")
cli.add_command(record.cmd, name="record")
cli.add_command(compare_prompts.cmd, name="compare-prompts")
cli.add_command(rules.cmd, name="rules")
cli.add_command(db.cmd, name="db")

if __name__ == "__main__":
    cli()
```

```python
# app/cli/commands/extract.py
import asyncio
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from app.integrations.anthropic_client import AnthropicClient
from app.services.validation import ValidationEngine
from app.services.rule_loader import RuleLoader
from app.services.highlighting import highlight_pdf_from_extraction

console = Console()


@click.command()
@click.argument("po_path", type=click.Path(exists=True, path_type=Path))
@click.argument("coc_path", type=click.Path(exists=True, path_type=Path))
@click.option("--out", default="./out", type=click.Path(path_type=Path),
              help="Output directory")
@click.option("--no-highlight", is_flag=True,
              help="Skip annotated PDF generation")
@click.option("--no-validate", is_flag=True,
              help="Extract only; skip validation pass")
def cmd(po_path: Path, coc_path: Path, out: Path,
        no_highlight: bool, no_validate: bool):
    """Run extraction on a PO/COC pair; produce report + annotated PDFs."""
    asyncio.run(_run(po_path, coc_path, out, no_highlight, no_validate))


async def _run(po_path: Path, coc_path: Path, out: Path,
               no_highlight: bool, no_validate: bool):
    out.mkdir(parents=True, exist_ok=True)
    client = AnthropicClient()

    # Upload + extract
    console.print(f"[dim]Uploading[/dim] {po_path.name} and {coc_path.name}...")
    po_id, coc_id = await asyncio.gather(
        client.upload_pdf(po_path.read_bytes(), po_path.name),
        client.upload_pdf(coc_path.read_bytes(), coc_path.name),
    )

    console.print("[dim]Calling Claude...[/dim]")
    prompt = Path("config/prompts/extraction.md").read_text()
    extraction, usage = await client.extract_cross_document(po_id, coc_id, prompt)

    # Write JSON
    (out / "extraction.json").write_text(extraction.model_dump_json(indent=2))

    # Validation
    if not no_validate:
        rule_loader = RuleLoader("config/validation_rules.yaml")
        report = ValidationEngine(rule_loader).validate(extraction, "local")
        (out / "report.json").write_text(report.model_dump_json(indent=2))
        _print_results(report)

    # Highlight
    if not no_highlight:
        highlight_pdf_from_extraction(
            po_path.read_bytes(), extraction.production_order, out / "po_annotated.pdf")
        highlight_pdf_from_extraction(
            coc_path.read_bytes(), extraction.coc, out / "coc_annotated.pdf")
        console.print(f"[green]✓[/green] Annotated PDFs at {out}/")

    # Cleanup files (optional — they auto-expire)
    await asyncio.gather(
        client.delete_file(po_id),
        client.delete_file(coc_id),
        return_exceptions=True,
    )


def _print_results(report):
    """Pretty-print a ValidationReport using rich."""
    table = Table(title="Field Results")
    table.add_column("Field", style="cyan")
    table.add_column("Status")
    table.add_column("PO value")
    table.add_column("COC value")
    for r in report.field_results:
        style = "green" if r.status.value == "PASS" else "red"
        table.add_row(r.field_name, f"[{style}]{r.status.value}[/{style}]",
                      r.po_value or "", r.coc_value or "")
    console.print(table)
```

### 3.4 C# CLI implementation

```csharp
// Streck.QC.Cli/Program.cs
using System.CommandLine;
using Microsoft.Extensions.DependencyInjection;
using Streck.QC.Cli.Commands;

// Build a service provider
var services = new ServiceCollection();
// register Anthropic client, validator, rule loader, highlighter, etc.
var sp = services.BuildServiceProvider();

var root = new RootCommand("Streck QC Verifier — Developer CLI")
{
    ExtractCommand.Build(sp),
    HighlightCommand.Build(sp),
    ReplayCommand.Build(sp),
    ReplayAllCommand.Build(sp),
    RecordCommand.Build(sp),
    ComparePromptsCommand.Build(sp),
    RulesCommand.Build(sp),
    DbCommand.Build(sp),
};

await root.InvokeAsync(args);
```

```csharp
// Streck.QC.Cli/Commands/ExtractCommand.cs
public static class ExtractCommand
{
    public static Command Build(IServiceProvider sp)
    {
        var poArg = new Argument<FileInfo>("po-pdf");
        var cocArg = new Argument<FileInfo>("coc-pdf");
        var outOpt = new Option<DirectoryInfo>("--out", () => new DirectoryInfo("./out"));
        var noHighlightOpt = new Option<bool>("--no-highlight");

        var cmd = new Command("extract", "Run extraction on a PO/COC pair");
        cmd.AddArgument(poArg);
        cmd.AddArgument(cocArg);
        cmd.AddOption(outOpt);
        cmd.AddOption(noHighlightOpt);

        cmd.SetHandler(async (po, coc, outDir, noHi) =>
        {
            outDir.Create();
            var client = sp.GetRequiredService<IAnthropicClient>();
            var validator = sp.GetRequiredService<IValidationEngine>();
            var highlighter = sp.GetRequiredService<IHighlightService>();

            var poId  = await client.UploadPdfAsync(await File.ReadAllBytesAsync(po.FullName), po.Name);
            var cocId = await client.UploadPdfAsync(await File.ReadAllBytesAsync(coc.FullName), coc.Name);
            var prompt = await File.ReadAllTextAsync("config/prompts/extraction.md");
            var (extraction, usage) = await client.ExtractCrossDocumentAsync(poId, cocId, prompt);

            await File.WriteAllTextAsync(
                Path.Combine(outDir.FullName, "extraction.json"),
                JsonSerializer.Serialize(extraction, JsonOpts.Pretty));

            var report = validator.Validate(extraction, Guid.NewGuid());
            await File.WriteAllTextAsync(
                Path.Combine(outDir.FullName, "report.json"),
                JsonSerializer.Serialize(report, JsonOpts.Pretty));

            if (!noHi)
            {
                await highlighter.AnnotateAsync(po, extraction.ProductionOrder,
                    Path.Combine(outDir.FullName, "po_annotated.pdf"));
                await highlighter.AnnotateAsync(coc, extraction.Coc,
                    Path.Combine(outDir.FullName, "coc_annotated.pdf"));
            }

            ReportRenderer.PrintToConsole(report, usage);
        }, poArg, cocArg, outOpt, noHighlightOpt);

        return cmd;
    }
}
```

---

## 4. Citation-Driven PDF Highlighting

The single highest-leverage development tool in the system. Turns Claude's citations into a *visual* artifact you can scan in seconds.

### 4.1 What it produces

For every extracted field, the highlighter:

1. Locates the citation's `cited_text` on the cited page (by `page.search_for(text)`)
2. Draws a yellow highlight rectangle over that region
3. Adds a margin annotation: `field_name = value\nraw: raw_value_seen\nconfidence: 0.95`

Output: a copy of the PDF saved next to the run output. The original blob is never touched.

### 4.2 Visual example

```
                       ┌─────────────────────────────────┐
                       │ STRECK PRODUCTION ORDER         │
                       │                                 │
                       │ Lot Number:                     │
              ╭────────┤  ▓▓▓▓▓▓▓▓▓▓                    │  ◄── yellow highlight
              │        │   12345-A                       │      with margin note:
              │        │                                 │      "lot_number = 12345-A
              │        │ Product Code: ABC-100           │       raw: 12345-A
              │        │ ▓▓▓▓▓▓▓▓▓                       │       confidence: 0.99"
              │        │                                 │
              │        │ Expiration: 03/15/2027          │
              │        │  ▓▓▓▓▓▓▓▓▓▓▓▓                   │
              ╰────────┤                                 │
                       │ ...                             │
                       └─────────────────────────────────┘
```

Each yellow region is one cited field. Hovering reveals the annotation; the JSON's `citation.cited_text` exactly matches the highlighted region.

### 4.3 Python implementation (PyMuPDF)

```python
# app/services/highlighting.py
"""
Citation → annotated PDF copy.

Used by:
  - The web review UI (server-side rendering for download)
  - The dev CLI (`streck-qc highlight`)
  - The PR-time fixture comparator

CRITICAL: This operates on a COPY of the PDF, written to a new location.
The original source PDF in blob storage is never modified.
"""
from pathlib import Path
import pymupdf  # PyMuPDF / fitz

from app.models.extraction import ExtractedField


def highlight_pdf_from_extraction(
    source_pdf_bytes: bytes,
    extraction,  # ProductionOrderExtraction | COCExtraction
    output_path: Path,
) -> None:
    doc = pymupdf.open(stream=source_pdf_bytes, filetype="pdf")
    for field_name, field in _iter_fields(extraction):
        if not field or not field.citation:
            continue

        page_idx = field.citation.page_number - 1
        if not (0 <= page_idx < len(doc)):
            continue

        page = doc[page_idx]
        rects = page.search_for(field.citation.cited_text)
        for rect in rects:
            annot = page.add_highlight_annot(rect)
            annot.set_colors(stroke=(1.0, 1.0, 0.0))  # yellow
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

    doc.save(output_path)
    doc.close()


def _iter_fields(extraction):
    for name, value in extraction.model_dump().items():
        if isinstance(value, dict) and "field_name" in value:
            yield name, ExtractedField.model_validate(value)
```

### 4.4 C# implementation (PdfPig + iText7)

```csharp
// Streck.QC.Application/Highlighting/HighlightService.cs
using iText.Kernel.Pdf;
using iText.Kernel.Pdf.Annot;
using iText.Kernel.Colors;
using iText.Kernel.Geom;

namespace Streck.QC.Application.Highlighting;

public interface IHighlightService
{
    Task AnnotateAsync(FileInfo source, object extraction, string outputPath, CancellationToken ct = default);
}

public sealed class HighlightService : IHighlightService
{
    public async Task AnnotateAsync(FileInfo source, object extraction, string outputPath, CancellationToken ct = default)
    {
        await Task.Run(() =>
        {
            using var reader = new PdfReader(source.FullName);
            using var writer = new PdfWriter(outputPath);
            using var pdfDoc = new PdfDocument(reader, writer);

            foreach (var (name, field) in IterFields(extraction))
            {
                if (field?.Citation is null) continue;

                var page = pdfDoc.GetPage(field.Citation.PageNumber);
                var rects = LocateTextOnPage(page, field.Citation.CitedText);

                foreach (var rect in rects)
                {
                    var quadPoints = new[]
                    {
                        rect.GetLeft(),  rect.GetTop(),
                        rect.GetRight(), rect.GetTop(),
                        rect.GetLeft(),  rect.GetBottom(),
                        rect.GetRight(), rect.GetBottom()
                    };
                    var annot = new PdfTextMarkupAnnotation(rect, PdfName.Highlight, quadPoints);
                    annot.SetColor(ColorConstants.YELLOW);
                    annot.SetTitle(new PdfString(name));
                    annot.SetContents(
                        $"{name}\nvalue: {field.Value}\nraw: {field.RawValueSeen}\nconfidence: {field.Confidence:F2}");
                    page.AddAnnotation(annot);
                }
            }
        }, ct);
    }

    private IEnumerable<(string, ExtractedField?)> IterFields(object extraction)
    {
        foreach (var prop in extraction.GetType().GetProperties())
        {
            if (prop.PropertyType == typeof(ExtractedField))
            {
                yield return (ToSnake(prop.Name), prop.GetValue(extraction) as ExtractedField);
            }
        }
    }

    private List<Rectangle> LocateTextOnPage(PdfPage page, string text)
    {
        // Use PdfPig or iText's TextExtractionStrategy to find text bounds.
        // Multiple text-extraction strategies exist; pick the one that
        // returns word/glyph-level bounding boxes.
        return new List<Rectangle>();
    }

    private static string ToSnake(string s) =>
        string.Concat(s.Select((c, i) => i > 0 && char.IsUpper(c) ? $"_{char.ToLower(c)}" : char.ToLower(c).ToString()));
}
```

### 4.5 In-browser viewer (React + pdf.js)

```tsx
// web/src/components/PdfHighlightViewer.tsx
import { useEffect, useRef } from "react";
import * as pdfjsLib from "pdfjs-dist";

type Citation = {
  document_type: string;
  page_number: number;
  cited_text: string;
};

type Props = {
  pdfUrl: string;
  citations: { field_name: string; citation: Citation; value: string }[];
};

export function PdfHighlightViewer({ pdfUrl, citations }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    async function render() {
      const pdf = await pdfjsLib.getDocument(pdfUrl).promise;
      if (cancelled || !containerRef.current) return;
      containerRef.current.innerHTML = "";

      for (let pageNum = 1; pageNum <= pdf.numPages; pageNum++) {
        const page = await pdf.getPage(pageNum);
        const viewport = page.getViewport({ scale: 1.5 });
        const canvas = document.createElement("canvas");
        canvas.width = viewport.width;
        canvas.height = viewport.height;
        containerRef.current.appendChild(canvas);

        const ctx = canvas.getContext("2d")!;
        await page.render({ canvasContext: ctx, viewport }).promise;

        // Overlay highlights for citations on this page
        const textContent = await page.getTextContent();
        const pageCitations = citations.filter(c => c.citation.page_number === pageNum);

        for (const { citation, field_name, value } of pageCitations) {
          const items = textContent.items.filter((it: any) =>
            it.str && citation.cited_text.includes(it.str.trim())
          );
          for (const item of items) {
            drawHighlight(ctx, item, viewport, `${field_name} = ${value}`);
          }
        }
      }
    }
    render();
    return () => { cancelled = true; };
  }, [pdfUrl, citations]);

  return <div ref={containerRef} className="pdf-highlight-viewer" />;
}

function drawHighlight(ctx: CanvasRenderingContext2D, item: any, viewport: any, tooltip: string) {
  const tx = pdfjsLib.Util.transform(viewport.transform, item.transform);
  const x = tx[4];
  const y = tx[5] - item.height;
  ctx.fillStyle = "rgba(255, 255, 0, 0.4)";
  ctx.fillRect(x, y, item.width, item.height);
  // Tooltip handling: overlay an invisible div with native title attribute
}
```

---

## 5. Fixture System — Golden Files

Fixtures are pairs of (PO PDF, COC PDF) + the expected extraction result + the expected validation report. They power the entire test suite without requiring live API calls.

### 5.1 Directory layout

```
tests/fixtures/
├── 01_clean_match/
│   ├── po.pdf
│   ├── coc.pdf
│   ├── raw_response.json          # Captured from a real Claude call
│   ├── expected_extraction.json   # The Pydantic-validated extraction
│   ├── expected_report.json       # The ValidationReport
│   └── README.md                  # Why this fixture exists, scenario notes
│
├── 02_date_format_normalizes_to_match/
│   ├── po.pdf                     # Contains "03/15/2027"
│   ├── coc.pdf                    # Contains "15-Mar-2027"
│   ├── raw_response.json
│   ├── expected_extraction.json
│   ├── expected_report.json       # Expects PASS — proves normalization works
│   └── README.md
│
├── 03_real_mismatch_lot_number/
│   └── ...                        # Expects FAIL on lot_number field
│
├── 04_missing_field_on_coc/
│   └── ...                        # Expects FAIL with "field missing on coc"
│
├── 05_scanned_pdf_lower_quality/
│   └── ...                        # Lower confidence; tests confidence handling
│
├── 06_new_coc_template_variant/
│   └── ...                        # Captured after a template change
│
└── ...
```

### 5.2 The `README.md` template inside each fixture

```markdown
# Fixture 03 — Real Mismatch (Lot Number)

## Scenario
A real-world case where the production order says lot `12345-A` but the COC
template stripped the `-A` suffix, leaving `12345`. This is a true mismatch
the validator should catch.

## Expected behavior
- `lot_number` field should FAIL (exact comparison; suffix is meaningful)
- All other fields should PASS

## Source
- Captured 2026-04-15 by recording a live extraction with `streck-qc record`
- PDF anonymized: customer name redacted, lot/product retained

## Maintainer notes
- If we change `lot_number` comparison from `exact` to `prefix`,
  this fixture's expected report should be regenerated.
```

### 5.3 Capturing a new fixture

```bash
$ streck-qc record \
    /path/to/real_po.pdf \
    /path/to/real_coc.pdf \
    --name 07_summer_2026_template_variant

✓ Created tests/fixtures/07_summer_2026_template_variant/
✓ Copied PDFs (po.pdf, coc.pdf)
⠹ Calling Claude for extraction...
✓ Saved raw_response.json
✓ Saved expected_extraction.json
✓ Saved expected_report.json

Edit tests/fixtures/07_summer_2026_template_variant/README.md to document
the scenario, then commit.
```

### 5.4 Versioning

- **Commit small PDFs** to the repo (after anonymization).
- **For large PDFs** (> 1 MB each), use Git LFS or a private blob store with SHA-256 checksums in the repo.
- **Tag fixtures by schema version** if you make breaking schema changes: `tests/fixtures/v1/`, `tests/fixtures/v2/`.

---

## 6. Testing Pyramid

```mermaid
flowchart TB
    subgraph Pyramid["Test Layers — How Often / What Cost"]
        direction TB
        Unit["Unit tests<br/>Normalizer, validator, highlighter logic<br/>~ms each • no API • runs constantly"]
        Replay["Replay tests<br/>Validation against stored raw_responses<br/>~ms each • no API • runs on every save"]
        Contract["Contract tests<br/>vcrpy / WireMock recordings<br/>~10ms each • no API in CI • runs on every push"]
        Integration["Integration tests<br/>Live Claude API on small fixtures<br/>~seconds + $ each • runs nightly or manual"]
        E2E["End-to-end<br/>Full pipeline, real PDFs, real Claude<br/>~minutes • gated • runs pre-release"]
    end

    Unit -.->|Most tests live here| Pyramid
    E2E -.->|Smallest layer — gated| Pyramid
```

### 6.1 Unit tests — pure functions

```python
# tests/unit/test_normalization.py
import pytest
from app.services.normalization import normalize_date, normalize_numeric


@pytest.mark.parametrize("raw,expected", [
    ("03/15/2027",      "2027-03-15"),
    ("15-Mar-2027",     "2027-03-15"),
    ("March 15, 2027",  "2027-03-15"),
    ("2027-03-15",      "2027-03-15"),
    ("2027/03/15",      "2027-03-15"),
])
def test_date_normalization(raw, expected):
    assert normalize_date(raw) == expected


@pytest.mark.parametrize("garbage", ["", "next Tuesday", "Q3 2027", "13/15/2027"])
def test_unparseable_dates_raise(garbage):
    with pytest.raises(ValueError):
        normalize_date(garbage)


@pytest.mark.parametrize("raw,expected", [
    ("1,234.56", "1234.56"),
    ("  42  ",   "42"),
    ("1 234,56", "1234.56"),
])
def test_numeric_normalization(raw, expected):
    assert normalize_numeric(raw) == expected
```

```python
# tests/unit/test_validation.py
from app.models.extraction import (
    CrossDocumentExtraction, ProductionOrderExtraction, COCExtraction,
    ExtractedField, Citation,
)
from app.services.validation import ValidationEngine
from tests.unit.builders import build_extraction


def test_matching_expiration_date_yields_no_failures(rule_loader):
    extraction = build_extraction(
        po_overrides={"expiration_date": "2027-03-15"},
        coc_overrides={"expiration_date": "2027-03-15"},
    )
    report = ValidationEngine(rule_loader).validate(extraction, "test")
    failed = [r for r in report.field_results if r.status.value == "FAIL"]
    assert not any(r.field_name == "expiration_date" for r in failed)


def test_date_format_difference_normalizes_to_match(rule_loader):
    """The KEY test — different date formats should normalize and match."""
    extraction = build_extraction(
        po_overrides={"expiration_date": "2027-03-15"},   # ISO from Claude
        coc_overrides={"expiration_date": "2027-03-15"},  # ISO from Claude
    )
    # In practice, Claude normalizes in `value`; raw_value_seen preserves the variant
    extraction.coc.expiration_date.raw_value_seen = "15-Mar-2027"
    report = ValidationEngine(rule_loader).validate(extraction, "test")
    expdate = next(r for r in report.field_results if r.field_name == "expiration_date")
    assert expdate.status.value == "PASS"


def test_real_mismatch_yields_fail(rule_loader):
    extraction = build_extraction(
        po_overrides={"expiration_date": "2027-03-15"},
        coc_overrides={"expiration_date": "2027-03-25"},  # off by 10 days
    )
    report = ValidationEngine(rule_loader).validate(extraction, "test")
    expdate = next(r for r in report.field_results if r.field_name == "expiration_date")
    assert expdate.status.value == "FAIL"
```

### 6.2 Replay tests — golden-file driven

```python
# tests/replay/test_replay.py
"""
Replays every fixture's raw_response through the current validation engine
and asserts the resulting report matches the expected_report.

Catches regressions in validation logic instantly, without API calls.
"""
from pathlib import Path
import json
import pytest

from app.models.extraction import CrossDocumentExtraction
from app.services.rule_loader import RuleLoader
from app.services.validation import ValidationEngine


FIXTURES = sorted([p for p in Path("tests/fixtures").iterdir() if p.is_dir()])


@pytest.fixture(scope="session")
def engine():
    loader = RuleLoader("config/validation_rules.yaml")
    return ValidationEngine(loader)


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda p: p.name)
def test_replay_matches_expected_report(fixture: Path, engine):
    raw = json.loads((fixture / "raw_response.json").read_text())
    expected = json.loads((fixture / "expected_report.json").read_text())
    extraction = CrossDocumentExtraction.model_validate(raw)

    report = engine.validate(extraction, fixture.name)

    actual_results = {r.field_name: r.status.value for r in report.field_results}
    expected_results = {r["field_name"]: r["status"] for r in expected["field_results"]}

    assert actual_results == expected_results, (
        f"Mismatch in {fixture.name}: "
        f"actual={actual_results}, expected={expected_results}"
    )
```

### 6.3 Contract tests — vcrpy-recorded

```python
# tests/contract/test_extraction_contract.py
"""
Contract tests against the real Anthropic API, recorded with vcrpy.

First run: makes a real call, saves the response to a cassette.
Subsequent runs: replays from cassette. Zero tokens spent in CI.

To re-record: delete the cassette file or run with --vcr-record-mode=new_episodes.
"""
from pathlib import Path
import vcr
import pytest

from app.integrations.anthropic_client import AnthropicClient


my_vcr = vcr.VCR(
    cassette_library_dir="tests/contract/cassettes",
    filter_headers=["x-api-key", "anthropic-api-key"],  # never commit secrets
    record_mode="once",
)


@my_vcr.use_cassette("clean_match.yaml")
@pytest.mark.asyncio
async def test_clean_match_returns_passing_extraction():
    client = AnthropicClient()
    po_bytes = Path("tests/fixtures/01_clean_match/po.pdf").read_bytes()
    coc_bytes = Path("tests/fixtures/01_clean_match/coc.pdf").read_bytes()

    po_id = await client.upload_pdf(po_bytes, "po.pdf")
    coc_id = await client.upload_pdf(coc_bytes, "coc.pdf")
    extraction, usage = await client.extract_cross_document(po_id, coc_id, "Extract.")

    assert extraction.production_order.lot_number.value == extraction.coc.lot_number.value
    assert extraction.production_order.lot_number.confidence > 0.8
```

### 6.4 Integration tests — live, gated

```python
# tests/integration/test_live_extraction.py
"""
Live integration tests. Marked 'live' so they're skipped by default.
Run with:  pytest -m live
"""
import pytest
from pathlib import Path
from app.integrations.anthropic_client import AnthropicClient


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_extraction_does_not_crash():
    client = AnthropicClient()
    po_bytes = Path("tests/fixtures/01_clean_match/po.pdf").read_bytes()
    coc_bytes = Path("tests/fixtures/01_clean_match/coc.pdf").read_bytes()
    po_id = await client.upload_pdf(po_bytes, "po.pdf")
    coc_id = await client.upload_pdf(coc_bytes, "coc.pdf")
    extraction, _ = await client.extract_cross_document(po_id, coc_id, "Extract.")
    assert extraction.production_order is not None
    assert extraction.coc is not None
```

In `pytest.ini`:

```ini
[pytest]
markers =
    live: requires real Anthropic API key (skipped by default)
asyncio_mode = auto
```

In CI, run `pytest -m "not live"` always; run `pytest -m live` on a nightly schedule.

---

## 7. Hot-Reload for Validation Rules

QC will want to tweak `validation_rules.yaml` without restarting the app. The `RuleLoader` (file 05 Python, file 06 C#) watches the file with `watchdog` / `FileSystemWatcher`. On change, it reloads and atomically swaps the in-memory rules.

**Validation in the loader** prevents bad YAML from breaking the running app:

```python
# In RuleLoader._reload(), before swapping:
data = yaml.safe_load(self._path.read_text())

# Validate structure
assert "rules" in data, "Missing 'rules' key"
assert isinstance(data["rules"], list), "'rules' must be a list"
for rule in data["rules"]:
    assert "field" in rule and "comparison" in rule
    assert rule["comparison"] in {"exact", "semantic", "date", "numeric", "prefix"}

# Only after validation passes, do the atomic swap:
with self._lock:
    self._rules = data["rules"]
```

If validation fails, log loudly but **don't crash** — keep using the previous rules. QC fixes the YAML, save again, hot-reload picks up the fix.

---

## 8. Local Development Setup

### 8.1 `docker-compose.dev.yml`

```yaml
services:
  postgres:
    image: postgres:16
    environment:
      POSTGRES_USER: streck
      POSTGRES_PASSWORD: streck
      POSTGRES_DB: streckqc
    ports: ["5432:5432"]
    volumes: ["./.docker/pg:/var/lib/postgresql/data"]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U streck"]
      interval: 5s

  redis:
    image: redis:7
    ports: ["6379:6379"]

  azurite:
    image: mcr.microsoft.com/azure-storage/azurite
    ports: ["10000:10000", "10001:10001", "10002:10002"]
    command: "azurite --blobHost 0.0.0.0 --queueHost 0.0.0.0 --tableHost 0.0.0.0"
```

### 8.2 `Makefile`

```makefile
.PHONY: dev worker test test-replay test-contract test-live cli rules-check fixtures clean

dev:
	docker compose -f docker-compose.dev.yml up -d
	uvicorn app.main:app --reload

worker:
	python -m app.workers.extraction_worker

test:
	pytest tests/unit tests/replay -m "not live" -v

test-replay:
	pytest tests/replay -v

test-contract:
	pytest tests/contract -v

test-live:
	pytest -m live -v

rules-check:
	streck-qc rules check

# Example: make cli ARGS="extract tests/fixtures/01_clean_match/po.pdf tests/fixtures/01_clean_match/coc.pdf"
cli:
	python -m app.cli $(ARGS)

fixtures:
	@ls -1 tests/fixtures/

clean:
	rm -rf out/ .pytest_cache/ __pycache__/
```

### 8.3 `.env.example`

```bash
# Copy to .env and fill in.

# Environment
ENVIRONMENT=development
LOG_LEVEL=DEBUG

# Anthropic
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-sonnet-4-5
ANTHROPIC_MAX_TOKENS=4096

# Database
DATABASE_URL=postgresql+asyncpg://streck:streck@localhost:5432/streckqc

# Queue
REDIS_URL=redis://localhost:6379/0

# Blob (Azurite for local dev)
AZURE_STORAGE_CONN=DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://localhost:10000/devstoreaccount1;

# Auth (local dev — disable Azure AD validation)
AZURE_AD_AUTHORITY=
AZURE_AD_AUDIENCE=

# Notifications (V1 stub)
NOTIFICATIONS_ENABLED=false
NOTIFICATIONS_SENDER=
NOTIFICATIONS_RECIPIENTS=

# CORS
CORS_ORIGINS=["http://localhost:5173"]
```

### 8.4 The `dotnet watch` equivalent (C# devs)

```bash
# Same instant-feedback loop as uvicorn --reload
dotnet watch run --project src/Streck.QC.Api
dotnet test --filter "Category!=Live" --logger console
dotnet run --project src/Streck.QC.Cli -- extract tests/fixtures/01_clean_match/po.pdf tests/fixtures/01_clean_match/coc.pdf
```

---

## 9. Observability for Debugging

### 9.1 Structured logging with `job_id` context

```python
# app/middleware/context.py
import contextvars
from starlette.middleware.base import BaseHTTPMiddleware
import structlog

job_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("job_id", default=None)
user_var:   contextvars.ContextVar[str | None] = contextvars.ContextVar("user",   default=None)


class JobContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        # Bind request_id, user from JWT, etc.
        return await call_next(request)


def add_context(_, __, event_dict):
    if jid := job_id_var.get():
        event_dict["job_id"] = jid
    if user := user_var.get():
        event_dict["user"] = user
    return event_dict


structlog.configure(processors=[
    structlog.processors.TimeStamper(fmt="iso"),
    add_context,
    structlog.processors.JSONRenderer(),
])
```

Now every log line in a job's lifecycle carries the same `job_id`. Filtering production logs by `job_id` gives you the entire trace of one job in chronological order.

### 9.2 Debug endpoints (non-prod only)

```python
# app/routers/debug.py
"""
Endpoints for debugging. NOT mounted in production.
Gated by environment check in main.py.
"""
from uuid import UUID
from fastapi import APIRouter, HTTPException, Request

from app.models.db import JobRepo, ExtractionRunRepo, FieldResultRepo, AuditRepo
from app.models.extraction import CrossDocumentExtraction
from app.services.validation import ValidationEngine

router = APIRouter(prefix="/debug", tags=["debug"])


@router.get("/jobs/{job_id}/trace")
async def trace_job(job_id: UUID):
    """Dump every intermediate state for one job."""
    job = await JobRepo().get(job_id)
    if not job:
        raise HTTPException(404)
    run = await ExtractionRunRepo().get_for_job(job_id)
    fields = await FieldResultRepo().list(job_id)
    audit = await AuditRepo().list(job_id)
    return {
        "job":             job.model_dump(),
        "raw_response":    run.raw_response if run else None,
        "parsed_response": run.parsed_response if run else None,
        "tokens": {
            "input":      run.input_tokens if run else 0,
            "output":     run.output_tokens if run else 0,
            "cache_read": run.cache_read_tokens if run else 0,
            "cache_write": run.cache_write_tokens if run else 0,
        },
        "field_results":   [f.model_dump() for f in fields],
        "audit_log":       [a.model_dump() for a in audit],
    }


@router.post("/jobs/{job_id}/replay")
async def replay_job(job_id: UUID, request: Request):
    """Re-run validation with current rules against the stored raw_response."""
    run = await ExtractionRunRepo().get_for_job(job_id)
    if not run:
        raise HTTPException(404)
    extraction = CrossDocumentExtraction.model_validate(run.raw_response)
    engine = ValidationEngine(rule_loader=request.app.state.rule_loader)
    report = engine.validate(extraction, str(job_id))
    return {"replayed_report": report.model_dump()}
```

These two endpoints are gold for prod debugging. `trace` gives you everything; `replay` lets you test rule changes against any historical job.

### 9.3 OpenTelemetry spans

```python
# Inside ExtractionService.process_job:
from opentelemetry import trace

tracer = trace.get_tracer(__name__)

with tracer.start_as_current_span("extract.job", attributes={"job_id": str(job_id)}):
    with tracer.start_as_current_span("extract.fetch_pdfs"):
        po_bytes, coc_bytes = await asyncio.gather(...)
    with tracer.start_as_current_span("extract.upload_to_anthropic"):
        po_id, coc_id = await asyncio.gather(...)
    with tracer.start_as_current_span("extract.claude_call") as span:
        extraction, usage = await self.anthropic.extract_cross_document(...)
        span.set_attribute("anthropic.input_tokens", usage["input_tokens"])
        span.set_attribute("anthropic.output_tokens", usage["output_tokens"])
    with tracer.start_as_current_span("extract.validate"):
        report = self.validator.validate(extraction, ...)
    with tracer.start_as_current_span("extract.persist"):
        await self.run_repo.insert(...)
```

This produces a waterfall view in Application Insights / Datadog / whatever Streck uses, showing where time goes per stage. Critical when "why is this job slow?" comes up.

---

## 10. CI / CD Pipeline

### 10.1 GitHub Actions (Python)

```yaml
# .github/workflows/test.yml
name: CI

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main, develop]

jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: streckqc_test
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
        ports: [5432:5432]
      redis:
        image: redis:7
        ports: [6379:6379]

    steps:
      - uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install
        run: |
          pip install -e ".[dev]"

      - name: Lint
        run: ruff check app/ tests/

      - name: Type check
        run: mypy app/

      - name: Validate rules YAML
        run: streck-qc rules check

      - name: Unit tests
        run: pytest tests/unit -v --cov=app --cov-report=xml

      - name: Replay tests
        run: pytest tests/replay -v

      - name: Contract tests (cassettes only — no API key)
        run: pytest tests/contract -v
        env:
          ANTHROPIC_API_KEY: dummy-key-for-replay-only

      - name: Snapshot drift check
        run: python scripts/check_fixture_drift.py

      - name: Upload coverage
        uses: codecov/codecov-action@v4
        with:
          file: ./coverage.xml
```

### 10.2 Azure DevOps Pipelines (C#)

```yaml
# azure-pipelines.yml
trigger:
  branches: { include: [main, develop] }

pool:
  vmImage: ubuntu-latest

variables:
  buildConfiguration: 'Release'

steps:
  - task: UseDotNet@2
    inputs:
      version: '9.0.x'

  - task: DotNetCoreCLI@2
    displayName: Restore
    inputs:
      command: restore
      projects: '**/*.csproj'

  - task: DotNetCoreCLI@2
    displayName: Build
    inputs:
      command: build
      arguments: '--configuration $(buildConfiguration)'

  - task: DotNetCoreCLI@2
    displayName: Unit + Replay tests
    inputs:
      command: test
      arguments: '--configuration $(buildConfiguration) --filter "Category!=Live" --logger trx --collect:"XPlat Code Coverage"'

  - task: PublishTestResults@2
    condition: succeededOrFailed()
    inputs:
      testResultsFormat: VSTest
      testResultsFiles: '**/*.trx'
```

### 10.3 Nightly live smoke test

A separate scheduled pipeline runs `pytest -m live` (or `dotnet test --filter Category=Live`) against a tiny set of fixtures once per night. Catches model/prompt drift before users do.

### 10.4 PR comment bot — snapshot drift

A bot comments on PRs showing field-by-field result deltas across the fixture set. Makes prompt and rule changes obvious in review:

```
🟡 Snapshot drift detected — 2 fixtures changed

Fixture 02_date_format_normalizes:
  expiration_date:  PASS → PASS  (no change)
  lot_number:       PASS → FAIL  ⚠ regression

Fixture 05_scanned_pdf:
  product_name:     FAIL → PASS  ✨ improvement
```

The implementation:
1. CI runs the validation engine against every fixture's `raw_response.json`
2. Compares the resulting reports against `expected_report.json`
3. Posts a comment summarizing deltas

When deliberate (e.g., you changed a rule), regenerate the fixtures with `streck-qc record` and commit.

---

## 11. Production Debugging Tools

These are not just for dev — they're for when a real production job is misbehaving.

### 11.1 Job replay UI

A button on the job detail page: **"Re-run with current code"**. Pulls the stored raw response from the original Claude call, runs it through the *current* validation engine, and shows the diff vs the original result.

Used for:
- Validating that a rule change fixes a historical case
- Investigating why a job was marked FAILED last week
- Demoing fixes to QC stakeholders without re-spending tokens

### 11.2 Citation comparator

When the same lot is verified twice, compare the citations between runs. If Claude is reading from different regions on retries, that's a signal of either prompt instability or document ambiguity.

```python
# app/cli/commands/compare_citations.py
@click.command()
@click.argument("job_id_a", type=str)
@click.argument("job_id_b", type=str)
def cmd(job_id_a, job_id_b):
    """Compare citations between two jobs (same lot, different runs)."""
    a = load_job(job_id_a)
    b = load_job(job_id_b)
    for field_name in fields_in_both(a, b):
        cite_a = get_citation(a, field_name)
        cite_b = get_citation(b, field_name)
        if cite_a.cited_text != cite_b.cited_text:
            console.print(f"[yellow]Drift in {field_name}:")
            console.print(f"  A: {cite_a.cited_text!r}")
            console.print(f"  B: {cite_b.cited_text!r}")
```

### 11.3 Failed-extraction triage queue

Schema-validation failures land in `extraction_failures`. A small UI lets a dev:

1. See the raw response that failed parsing
2. See the schema that rejected it
3. Manually correct the response and replay validation
4. Mark the case as "fixture-worthy" — adds it to the test set so it can't regress

---

## 12. Sprint 1 QoL Deliverables (Suggested Sequence)

Time-box dev tooling early in the project. Priority order:

1. **`streck-qc extract` CLI — week 1.** Unblocks all manual testing.
2. **PyMuPDF highlight viewer (CLI) — week 1.** Turns extraction quality into a 2-second visual check.
3. **5 hand-crafted fixtures — week 2.** Covers clean match, date normalization, real mismatch, missing field, scanned PDF.
4. **Replay test harness — week 2.** Locks in regression safety. Sub-second feedback on rule changes.
5. **`streck-qc record` CLI — week 2.** Fixture capture as a one-line command.
6. **vcrpy setup for contract tests — week 3.** Lets CI run without an API key.
7. **Hot-reload for `validation_rules.yaml` — week 3.** Demoable to QC.
8. **CI pipeline (unit + replay) — week 3.** Gate merges on test pass.
9. **`streck-qc replay-all` — week 3.** One-command regression check.
10. **Debug endpoints (`/debug/jobs/{id}/trace`, `/replay`) — week 4.** Production debugging foundation.

By end of sprint 1, the team can: pick up a new PO/COC pair, run `streck-qc extract`, eyeball the annotated PDFs, confirm or correct via `streck-qc record`, and ship a passing CI in under 5 minutes.

---

## 13. Common Anti-Patterns to Avoid

These have caused pain in similar projects. Don't repeat them here.

| Anti-pattern | Why it's bad |
|---|---|
| Skipping the highlight viewer and reading JSON | Wastes 80% of debugging time |
| Inlining test data instead of using fixtures | Tests become unmaintainable; can't replay |
| Mocking the Anthropic SDK directly in tests | Brittle; couples tests to SDK internals. Use vcrpy at the HTTP layer instead. |
| Running live tests on every CI build | Burns money; slow; flaky |
| Hard-coding rules in code instead of YAML | Forces a redeploy for every rule tweak |
| Logging without `job_id` context | Production debugging becomes impossible |
| One giant test file | Slow test runs; hard to find what you're looking for |
| Re-recording cassettes for unrelated changes | Drift; cassettes should be stable across unrelated edits |

---

## 14. What Each Block Does — At-a-Glance Summary

| Block | Purpose | Why it's the QoL win |
|---|---|---|
| `cli/extract.py` | One-command extraction + highlight | Fastest path from "edit prompt" to "see what changed" |
| `services/highlighting.py` | Citation → annotated PDF | Makes extraction quality *visible*; catches "Claude is reading the wrong field" in seconds |
| `tests/fixtures/` | Captured real-document pairs | Tests run without API; regressions caught instantly |
| `tests/replay/test_replay.py` | Validation logic ÷ saved responses | Sub-second feedback on rule changes |
| `cli/record.py` | Capture new fixture from live run | Turns "this case broke prod" into a test in 1 command |
| `services/rule_loader.py` | Hot-reload YAML rules | QC can tune without redeploy |
| `routers/debug.py` | Full job state dump | Root-cause any failed extraction in one HTTP call |
| `cli/compare-prompts` | A/B prompts on fixtures | Quantifies prompt changes; ends "did this prompt actually help?" debates |
| Snapshot drift bot | PR comment with before/after | Makes prompt/rule changes reviewable |

---

Continue to `08_NOTIFICATIONS.md` for the Outlook email notification setup.
