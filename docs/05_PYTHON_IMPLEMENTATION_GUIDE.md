# 05 — Python Implementation Guide
## Streck QC Document Verification System

> Purpose of this file: Reference implementation in Python for the entire system. Every backend module discussed in `03_SYSTEM_ARCHITECTURE.md` appears here with concrete (or near-concrete) code and the reasoning behind structural choices. This is what an engineer would lean on when actually writing code, and what Claude should match when generating new Python in any future session.

---

## 1. Why Python is the recommended starting point

Ethan is a Python developer. The Anthropic SDK's most polished surface — structured outputs via `messages.parse()`, async patterns, Files API helpers — lives in the Python SDK. Most open-source examples for Claude PDF processing are in Python. Iteration speed matters at this stage of the project (we're still validating the core hypothesis).

**The plan:** Build the POC in Python. Once the pipeline is proven, the team can decide whether to port to C# for production (see `06_CSHARP_IMPLEMENTATION_GUIDE.md`) or keep Python.

Either way, the architecture is identical. The same modules, the same interfaces, the same data flow. Only the language changes.

---

## 2. Recommended Project Layout

```
streck-qc-verifier/
├── pyproject.toml
├── README.md
├── .env.example
├── docker-compose.dev.yml
├── Makefile
│
├── config/
│   ├── validation_rules.yaml            # Hot-reloadable rule definitions
│   └── prompts/
│       ├── system.md                    # System prompt (cached)
│       └── extraction.md                # Per-call user prompt template
│
├── app/
│   ├── __init__.py
│   ├── main.py                          # FastAPI entry point
│   ├── config.py                        # Pydantic Settings (env + secrets)
│   │
│   ├── models/                          # Data layer — single source of truth
│   │   ├── extraction.py                # Pydantic models (see file 04)
│   │   ├── db.py                        # SQLAlchemy ORM tables
│   │   └── enums.py                     # FieldStatus, ComparisonType
│   │
│   ├── routers/                         # HTTP entry points
│   │   ├── uploads.py                   # POST /api/verifications
│   │   ├── verifications.py             # GET /api/verifications/{id}
│   │   ├── field_results.py             # PATCH /api/field_results/{id}
│   │   ├── files.py                     # GET /api/files/{job_id}/{type}
│   │   └── debug.py                     # Debug endpoints (non-prod only)
│   │
│   ├── services/                        # Application services
│   │   ├── jobs.py                      # Job lifecycle, state transitions
│   │   ├── extraction.py                # Orchestrates the Claude call
│   │   ├── normalization.py             # Date / numeric / string normalizers
│   │   ├── validation.py                # Rule engine — binary pass/fail
│   │   ├── highlighting.py              # Citation → annotated PDF
│   │   ├── results.py                   # Persist field results, discrepancies
│   │   ├── audit.py                     # Append-only audit log
│   │   ├── notifications.py             # INotificationService + stubs (see file 08)
│   │   └── rule_loader.py               # Hot-reload YAML rules
│   │
│   ├── integrations/                    # External system clients
│   │   ├── anthropic_client.py          # Thin Anthropic SDK wrapper
│   │   └── blob_storage.py              # Azure Blob abstraction
│   │
│   ├── workers/                         # Background processing
│   │   └── extraction_worker.py         # Queue consumer
│   │
│   ├── cli/                             # Developer CLI (see file 07)
│   │   ├── __main__.py
│   │   └── commands/
│   │       ├── extract.py
│   │       ├── highlight.py
│   │       ├── replay.py
│   │       ├── record.py
│   │       ├── compare_prompts.py
│   │       └── rules.py
│   │
│   └── middleware/                      # Cross-cutting concerns
│       ├── context.py                   # job_id contextvars for logging
│       └── auth.py                      # Azure AD JWT validation
│
└── tests/
    ├── fixtures/                        # Golden file fixtures (see file 07)
    │   ├── 01_clean_match/
    │   ├── 02_date_format_normalizes/
    │   └── ...
    ├── unit/
    │   ├── test_normalization.py
    │   ├── test_validation.py
    │   └── test_highlighting.py
    ├── replay/
    │   └── test_replay.py               # Validates against stored raw_responses
    ├── contract/
    │   ├── test_extraction_contract.py  # vcrpy-recorded HTTP
    │   └── cassettes/
    └── integration/
        └── test_live_extraction.py      # Marked `live`, skipped by default
```

**Why this layout:**

- **Separation by concern, not by feature.** Easier to reason about when the system grows.
- **`models/` and `services/` are pure** — they have no HTTP or framework code in them. Makes testing trivial.
- **`integrations/` is the only place that touches external systems.** If we swap blob storage or change SDK versions, only this directory changes.
- **`cli/` shares the same services as the API.** No duplication of business logic between web and CLI surfaces.

---

## 3. Dependencies (`pyproject.toml`)

```toml
[project]
name = "streck-qc-verifier"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    # Web framework
    "fastapi>=0.115",
    "uvicorn[standard]>=0.30",
    "python-multipart>=0.0.9",          # multipart form support for uploads

    # Anthropic SDK
    "anthropic>=0.40",                  # Includes structured outputs + Files API

    # Data + validation
    "pydantic>=2.9",
    "pydantic-settings>=2.5",

    # Database
    "sqlalchemy>=2.0",
    "asyncpg>=0.30",
    "alembic>=1.13",                    # Migrations

    # Queue + async
    "redis>=5.0",
    "rq>=1.16",                         # POC queue; replace with Service Bus client later

    # Blob storage
    "azure-storage-blob>=12.20",
    "azure-identity>=1.18",             # AAD token acquisition

    # YAML rules
    "pyyaml>=6.0",
    "watchdog>=4.0",                    # Hot-reload file watcher

    # Resilience
    "tenacity>=9.0",                    # Retry decorator (≈ Polly in .NET)

    # PDF handling for highlighting
    "pymupdf>=1.24",                    # PyMuPDF / fitz — annotation rendering

    # Logging + tracing
    "structlog>=24.0",
    "opentelemetry-api>=1.27",
    "opentelemetry-sdk>=1.27",
    "opentelemetry-instrumentation-fastapi>=0.48b0",

    # HTTP
    "httpx>=0.27",

    # CLI
    "click>=8.1",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
    "pytest-cov>=5.0",
    "vcrpy>=6.0",                       # HTTP recording for contract tests
    "ruff>=0.6",                        # Linting + formatting
    "mypy>=1.11",                       # Static type checking
    "ipython>=8.0",                     # REPL for debugging
]

[project.scripts]
streck-qc = "app.cli.__main__:cli"

[tool.ruff]
line-length = 120
target-version = "py311"

[tool.mypy]
strict = true
plugins = ["pydantic.mypy"]
```

---

## 4. Application Bootstrap (`app/main.py`)

This is the FastAPI entry point. It wires up middleware, routes, and the DI lifecycle.

```python
"""
FastAPI entry point for the Streck QC Verifier.

Run locally with:
    uvicorn app.main:app --reload --port 8000
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import structlog

from app.config import settings
from app.middleware.context import JobContextMiddleware
from app.routers import uploads, verifications, field_results, files, debug
from app.services.rule_loader import RuleLoader
from app.integrations.anthropic_client import AnthropicClient
from app.integrations.blob_storage import BlobStore

log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown hooks."""
    # Startup
    log.info("app_starting", env=settings.environment)
    app.state.rule_loader = RuleLoader(path="config/validation_rules.yaml")
    app.state.anthropic = AnthropicClient()
    app.state.blob = BlobStore.from_connection_string(settings.azure_storage_conn)
    log.info("app_ready")

    yield

    # Shutdown
    log.info("app_stopping")
    await app.state.blob.close()


app = FastAPI(
    title="Streck QC Verifier",
    version="0.1.0",
    lifespan=lifespan,
)

# Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["*"],
    allow_credentials=True,
)
app.add_middleware(JobContextMiddleware)

# Routes
app.include_router(uploads.router)
app.include_router(verifications.router)
app.include_router(field_results.router)
app.include_router(files.router)

if settings.environment != "production":
    app.include_router(debug.router)


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}
```

### Why FastAPI?

- Async-first, which matches the IO-bound nature of every operation in this system (Claude API, blob storage, database).
- Pydantic integration is native — the schemas in `04_DATA_MODELS_AND_SCHEMAS.md` work without translation.
- OpenAPI generation is automatic — useful when the React frontend team needs a contract.
- The Python team's primary developer (Ethan) is already comfortable with it.

---

## 5. Settings (`app/config.py`)

```python
"""
Pydantic Settings — single source of truth for configuration.

Loaded from .env and environment variables.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Environment
    environment: str = "development"

    # Anthropic
    anthropic_api_key: str
    anthropic_model: str = "claude-sonnet-4-5"
    anthropic_max_tokens: int = 4096
    anthropic_use_files_api: bool = True

    # Database
    database_url: str

    # Queue
    redis_url: str = "redis://localhost:6379/0"

    # Blob storage
    azure_storage_conn: str

    # Auth
    azure_ad_authority: str = ""
    azure_ad_audience: str = ""

    # Notifications (see file 08)
    notifications_enabled: bool = False
    notifications_sender: str = ""
    notifications_recipients: list[str] = []

    # CORS
    cors_origins: list[str] = ["http://localhost:5173"]

    # Logging
    log_level: str = "INFO"
    log_format: str = "json"


settings = Settings()
```

---

## 6. The Anthropic Client Wrapper (`app/integrations/anthropic_client.py`)

This is the **single chokepoint** for all interactions with the Claude API. Every other module calls into this wrapper rather than the raw SDK. That centralization buys us:

- One place to apply retries, prompt caching, structured outputs, telemetry, error handling.
- Easy swap of model versions or SDK versions.
- A clean seam to mock or record for testing.

```python
"""
Anthropic SDK wrapper for the Streck QC Verifier.

Responsibilities:
  - Upload PDFs to the Files API (parallel-safe, returns file_ids)
  - Build the cross-document extraction request with structured output + citations
  - Apply prompt caching to the system prompt and schema
  - Retry transient errors with exponential backoff
  - Return Pydantic-validated CrossDocumentExtraction objects
  - Capture and return usage metadata for accounting
"""
from __future__ import annotations
import asyncio
from pathlib import Path

import anthropic
from anthropic import Anthropic
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)
import structlog
import logging

from app.config import settings
from app.models.extraction import CrossDocumentExtraction

log = structlog.get_logger()
_stdlib_log = logging.getLogger(__name__)


class AnthropicClient:
    """
    Thin async wrapper around the Anthropic SDK.

    Usage:
        client = AnthropicClient()
        po_id  = await client.upload_pdf(po_bytes,  "po.pdf")
        coc_id = await client.upload_pdf(coc_bytes, "coc.pdf")
        extraction, usage = await client.extract_cross_document(po_id, coc_id, prompt)
    """

    # Beta headers we use
    BETAS = [
        "structured-outputs-2025-11-13",
        "files-api-2025-04-14",
    ]

    def __init__(self):
        self.client = Anthropic(api_key=settings.anthropic_api_key)
        self.model = settings.anthropic_model
        self.system_prompt = self._load_system_prompt()

    # --------------------------------------------------------------------- #
    # Files API
    # --------------------------------------------------------------------- #

    async def upload_pdf(self, pdf_bytes: bytes, filename: str) -> str:
        """Upload a PDF to the Files API; returns a reusable file_id."""
        # Anthropic SDK upload is currently sync; offload to thread pool
        def _upload():
            return self.client.beta.files.upload(
                file=(filename, pdf_bytes, "application/pdf"),
                betas=self.BETAS,
            )

        result = await asyncio.to_thread(_upload)
        log.info(
            "file_uploaded",
            file_id=result.id,
            filename=filename,
            size_bytes=len(pdf_bytes),
        )
        return result.id

    async def delete_file(self, file_id: str) -> None:
        """Clean up an uploaded file once we're done with it."""
        def _delete():
            return self.client.beta.files.delete(file_id=file_id, betas=self.BETAS)
        await asyncio.to_thread(_delete)

    # --------------------------------------------------------------------- #
    # Extraction
    # --------------------------------------------------------------------- #

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=30),
        retry=retry_if_exception_type((
            anthropic.RateLimitError,
            anthropic.APIConnectionError,
            anthropic.InternalServerError,
        )),
        before_sleep=before_sleep_log(_stdlib_log, logging.WARNING),
        reraise=True,
    )
    async def extract_cross_document(
        self,
        po_file_id: str,
        coc_file_id: str,
        extraction_prompt: str,
    ) -> tuple[CrossDocumentExtraction, dict]:
        """
        Run the single-call cross-document extraction.

        Returns:
            (extraction, usage)
            extraction: Pydantic-validated CrossDocumentExtraction
            usage: dict with token counts (input, output, cache_read, cache_write)
        """
        def _create():
            return self.client.beta.messages.parse(
                model=self.model,
                max_tokens=settings.anthropic_max_tokens,
                betas=self.BETAS,
                system=[
                    # The system prompt is cached — major savings on repeated calls
                    {
                        "type": "text",
                        "text": self.system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "document",
                                "source": {"type": "file", "file_id": po_file_id},
                                "title": "Production Order",
                                "citations": {"enabled": True},
                            },
                            {
                                "type": "document",
                                "source": {"type": "file", "file_id": coc_file_id},
                                "title": "Certification of Compliance",
                                "citations": {"enabled": True},
                            },
                            {"type": "text", "text": extraction_prompt},
                        ],
                    }
                ],
                output_format=CrossDocumentExtraction,
            )

        response = await asyncio.to_thread(_create)

        usage = {
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
            "cache_read_tokens": getattr(response.usage, "cache_read_input_tokens", 0) or 0,
            "cache_write_tokens": getattr(response.usage, "cache_creation_input_tokens", 0) or 0,
            "model": self.model,
        }

        log.info("extraction_complete", **usage)
        return response.parsed_output, usage

    # --------------------------------------------------------------------- #
    # Helpers
    # --------------------------------------------------------------------- #

    def _load_system_prompt(self) -> str:
        return Path("config/prompts/system.md").read_text()
```

### Why `messages.parse()` with `output_format`

It guarantees the response is a valid `CrossDocumentExtraction`. We never see a JSONDecodeError, never need a "retry on bad JSON" loop, never see `additionalProperties: true` weirdness. The SDK handles schema generation from the Pydantic class.

### Why `asyncio.to_thread`

The Anthropic Python SDK's beta `files` and `messages.parse` endpoints currently use sync HTTP. We use `asyncio.to_thread` to keep the calling code (FastAPI handlers, workers) genuinely async without blocking the event loop. When the SDK adds native async for these endpoints, this layer is the only thing that changes.

### Why prompt caching here

The system prompt and the JSON schema together are ~2,000 tokens. Caching them drops the input cost by ~90% on every call after the first. At scale, this is the difference between "noticeable line item" and "rounding error" in the budget.

---

## 7. The System Prompt (`config/prompts/system.md`)

This is the cached system prompt. It encodes the *behavior we want* from Claude during extraction.

```markdown
You are a biotech quality-control assistant for Streck. You compare two related
manufacturing documents and surface every field-level mismatch for human review.

## Documents

You will receive two PDF documents:

1. **Production Order** — the authoritative manufacturing record. Treat this as
   the source of truth for every field that appears on both documents.
2. **Certification of Compliance (COC)** — issued downstream. Your job is to
   extract its values so they can be compared against the Production Order.

## Extraction rules

For every field defined in the response schema:

- Extract the value **exactly as it appears** on the document. Preserve dates,
  numbers, codes, and identifiers in their original form.
- Provide a `confidence` score (0.0–1.0) reflecting how clearly the value
  appears on the page. If the value is partially obscured, illegible, or
  ambiguous, lower the confidence.
- Provide a `citation` with the page number and the verbatim cited text. The
  cited text must appear verbatim on the page so it can be located by simple
  string search.
- Set `value` to the **normalized form** for comparison:
  - Dates → ISO 8601 (YYYY-MM-DD)
  - Numbers → strip thousands separators, preserve units in `unit_of_measure`
  - Strings → strip leading/trailing whitespace
- Preserve the **verbatim** string as it appears in `raw_value_seen`.
- Set `value` to `null` only if the field is genuinely absent on that document.
  Do not invent or infer.

## What you must not do

- Do not modify, suggest modifications to, or describe modifications to either
  source PDF. You are an extractor, not an editor.
- Do not assign severity, priority, or weight to anything. The validation engine
  produces binary pass/fail outcomes; your job is faithful extraction.
- Do not fabricate citations. Every citation must reference text that actually
  appears on the cited page.
- Do not infer values from context. If a value is not stated, return null and
  explain in `extraction_notes`.

## When documents disagree

If you notice that the same field appears with different values on the two
documents (for example, the COC's expiration date differs from the Production
Order's), extract both faithfully and add a brief note to `extraction_notes`.
The validation engine will catch the mismatch — you do not need to flag it
yourself.

## When quality is poor

If a document appears to be a low-quality scan, photograph, or has substantial
OCR noise, set the confidence on every uncertain field to 0.6 or below and
describe the issue in `extraction_notes`. This signals the downstream system to
route the job to manual review.

## Output

Return only the structured JSON matching the response schema. Do not include
prose explanations outside of `extraction_notes`.
```

---

## 8. The User Prompt (`config/prompts/extraction.md`)

```markdown
Extract every field defined in the response schema from BOTH documents.

The first document is the Production Order. The second is the Certification of
Compliance.

For each field:
- Extract the value as it appears
- Normalize dates to ISO 8601 in the `value` field
- Preserve the original string in `raw_value_seen`
- Provide a citation with page number and verbatim cited text
- Set a confidence score

Return the structured response. No prose preamble.
```

---

## 9. The Normalization Service (`app/services/normalization.py`)

Even though Claude normalizes in the response, we run a backend normalizer as **defense in depth**. If Claude returns something the comparison engine doesn't expect, the normalizer catches it.

```python
"""
Normalization service: canonicalize date and numeric strings for comparison.

Invoked AFTER Claude returns extracted fields. The normalized form populates
the `value` column; `raw_value_seen` is preserved unchanged from Claude's
response.

CRITICAL: This module never modifies source PDFs. It operates only on string
representations of values already extracted from documents.
"""
from __future__ import annotations
from datetime import datetime, date
from decimal import Decimal
import re

# Date formats we recognize, in priority order
DATE_FORMATS = [
    "%Y-%m-%d",          # 2027-03-15 (ISO 8601 — preferred)
    "%m/%d/%Y",          # 03/15/2027 (US)
    "%d/%m/%Y",          # 15/03/2027 (EU — order matters here!)
    "%d-%b-%Y",          # 15-Mar-2027
    "%d-%B-%Y",          # 15-March-2027
    "%b %d, %Y",         # Mar 15, 2027
    "%B %d, %Y",         # March 15, 2027
    "%Y/%m/%d",          # 2027/03/15
    "%d.%m.%Y",          # 15.03.2027
]


def normalize_date(raw: str, *, prefer_locale: str = "US") -> str:
    """
    Convert a date string to ISO 8601.

    Raises ValueError if the string cannot be parsed by any recognized format.

    `prefer_locale` resolves the US/EU ambiguity for slash-separated dates
    where the day is <= 12. Streck's documents are predominantly US-format,
    so we default to US.
    """
    s = raw.strip()
    if not s:
        raise ValueError(f"Empty date string")

    formats = _ordered_formats(prefer_locale)
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue

    raise ValueError(f"Unrecognized date format: {raw!r}")


def _ordered_formats(prefer_locale: str) -> list[str]:
    """Re-order DATE_FORMATS so the preferred locale is tried first."""
    if prefer_locale == "US":
        return DATE_FORMATS  # already US-first
    elif prefer_locale == "EU":
        return ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"] + DATE_FORMATS[3:]
    return DATE_FORMATS


def normalize_numeric(raw: str) -> str:
    """
    Strip thousands separators and whitespace. Returns a canonical numeric string
    without inferring or modifying precision.

        '1,234.56'  -> '1234.56'
        '  42  '    -> '42'
        '1 234,56'  -> '1234.56'  (European-style comma decimal)
    """
    s = raw.strip()
    if not s:
        raise ValueError("Empty numeric string")

    # Detect European-style: '.' as thousands, ',' as decimal
    if re.match(r"^-?\d{1,3}(\.\d{3})+,\d+$", s) or re.match(r"^-?\d+,\d+$", s):
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")  # US-style thousands

    s = re.sub(r"\s+", "", s)

    # Validate it parses
    Decimal(s)
    return s


def normalize_string(raw: str) -> str:
    """Strip whitespace, collapse internal whitespace, casefold."""
    return " ".join(raw.split()).casefold()


def normalize_lot_number(raw: str) -> str:
    """
    Lot numbers should compare strictly. Strip outer whitespace only — do not
    casefold or strip embedded characters; suffixes are meaningful.
    """
    return raw.strip()
```

### Why normalize twice (Claude + backend)?

Belt and suspenders. Claude's normalization is excellent but not deterministic. The backend normalizer is deterministic. If they disagree, we log the disagreement and use the backend's value as the comparison input. This makes the system robust against any individual extraction returning a slightly off normalization.

---

## 10. The Validation Engine (`app/services/validation.py`)

The validation engine is **pure logic** — no I/O, no side effects, fully testable. Given a `CrossDocumentExtraction` and a set of rules, it produces a `ValidationReport` with per-field PASS/FAIL outcomes.

```python
"""
Validation engine: compares the COC against the Production Order field-by-field.

Pure function, no I/O. Input: a CrossDocumentExtraction + rules. Output: a
ValidationReport with one FieldResult per rule, each PASS or FAIL.

The Production Order is always the source of truth.
"""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal

from app.models.enums import FieldStatus, ComparisonType
from app.models.extraction import (
    CrossDocumentExtraction,
    ExtractedField,
    FieldResult,
    ValidationReport,
)
from app.services.normalization import (
    normalize_date,
    normalize_numeric,
    normalize_string,
    normalize_lot_number,
)


class ValidationEngine:
    def __init__(self, rule_loader):
        """`rule_loader` is the hot-reload-aware loader from rule_loader.py."""
        self._rule_loader = rule_loader

    def validate(self, extraction: CrossDocumentExtraction, job_id: str) -> ValidationReport:
        results: list[FieldResult] = []
        po = extraction.production_order.model_dump()
        coc = extraction.coc.model_dump()

        for rule in self._rule_loader.rules:
            field_name = rule["field"]
            po_field = po.get(field_name)
            coc_field = coc.get(field_name)
            result = self._compare(rule, po_field, coc_field)
            results.append(result)

        any_failed = any(r.status == FieldStatus.FAIL for r in results)

        return ValidationReport(
            job_id=job_id,
            overall_status=FieldStatus.FAIL if any_failed else FieldStatus.PASS,
            field_results=results,
            fields_checked=len(results),
            fields_passed=sum(1 for r in results if r.status == FieldStatus.PASS),
            fields_failed=sum(1 for r in results if r.status == FieldStatus.FAIL),
            validated_at=datetime.utcnow(),
        )

    # --------------------------------------------------------------------- #
    # Per-field comparison
    # --------------------------------------------------------------------- #

    def _compare(self, rule: dict, po_field: dict | None, coc_field: dict | None) -> FieldResult:
        field_name = rule["field"]
        comparison = ComparisonType(rule["comparison"])

        # Handle missing fields
        if not po_field or po_field.get("value") is None:
            return self._missing(rule, "production_order", po_field, coc_field)
        if not coc_field or coc_field.get("value") is None:
            return self._missing(rule, "coc", po_field, coc_field)

        po_value = po_field["value"]
        coc_value = coc_field["value"]

        try:
            matches = self._apply_comparison(comparison, po_value, coc_value, rule)
        except (ValueError, ArithmeticError) as exc:
            # Normalization or parsing error → FAIL with explanation
            return FieldResult(
                field_name=field_name,
                status=FieldStatus.FAIL,
                comparison_type=comparison,
                po_value=po_value,
                coc_value=coc_value,
                po_raw_value=po_field.get("raw_value_seen"),
                coc_raw_value=coc_field.get("raw_value_seen"),
                po_citation=po_field.get("citation"),
                coc_citation=coc_field.get("citation"),
                explanation=f"Normalization error during comparison: {exc}",
            )

        status = FieldStatus.PASS if matches else FieldStatus.FAIL
        explanation = self._build_explanation(field_name, po_field, coc_field, matches)

        return FieldResult(
            field_name=field_name,
            status=status,
            comparison_type=comparison,
            po_value=po_value,
            coc_value=coc_value,
            po_raw_value=po_field.get("raw_value_seen"),
            coc_raw_value=coc_field.get("raw_value_seen"),
            po_citation=po_field.get("citation"),
            coc_citation=coc_field.get("citation"),
            explanation=explanation,
        )

    def _apply_comparison(
        self, comparison: ComparisonType, po: str, coc: str, rule: dict
    ) -> bool:
        match comparison:
            case ComparisonType.EXACT:
                return po.strip() == coc.strip()

            case ComparisonType.SEMANTIC:
                return normalize_string(po) == normalize_string(coc)

            case ComparisonType.DATE:
                # Both should already be ISO from Claude; renormalize defensively
                return normalize_date(po) == normalize_date(coc)

            case ComparisonType.NUMERIC:
                return Decimal(normalize_numeric(po)) == Decimal(normalize_numeric(coc))

            case ComparisonType.PREFIX:
                p = normalize_lot_number(po)
                c = normalize_lot_number(coc)
                return p.startswith(c) or c.startswith(p)

            case _:
                raise ValueError(f"Unknown comparison: {comparison}")

    def _missing(self, rule: dict, which: str, po_field, coc_field) -> FieldResult:
        return FieldResult(
            field_name=rule["field"],
            status=FieldStatus.FAIL,
            comparison_type=ComparisonType(rule["comparison"]),
            po_value=(po_field or {}).get("value"),
            coc_value=(coc_field or {}).get("value"),
            po_raw_value=(po_field or {}).get("raw_value_seen"),
            coc_raw_value=(coc_field or {}).get("raw_value_seen"),
            po_citation=(po_field or {}).get("citation"),
            coc_citation=(coc_field or {}).get("citation"),
            explanation=f"Field missing on {which}",
        )

    def _build_explanation(self, field, po_f, coc_f, matches) -> str:
        if matches:
            return f"{field} matches"
        po = po_f.get("value")
        coc = coc_f.get("value")
        po_raw = po_f.get("raw_value_seen")
        coc_raw = coc_f.get("raw_value_seen")
        if po_raw != po or coc_raw != coc:
            return (
                f"{field} differs after normalization: "
                f"PO='{po}' (raw '{po_raw}') vs COC='{coc}' (raw '{coc_raw}')"
            )
        return f"{field} differs: PO='{po}' vs COC='{coc}'"
```

### Why pure?

Pure validation logic has profound testing benefits. Every test is a one-liner: build extraction → call validate → assert. No mocks, no fixtures beyond plain Pydantic objects. The replay test harness (file 07) leverages this — replaying the validation engine against stored raw responses requires zero infrastructure.

### Why `match/case`?

Python 3.10+ structural pattern matching makes the per-rule dispatch much more readable than an if/elif chain. Each `case` is a separate strategy.

---

## 11. The Extraction Service (`app/services/extraction.py`)

The orchestrator. Pulls everything together for one job: fetch PDFs, upload to Anthropic, call extract, run validation, persist results, fire notifications.

```python
"""
Extraction service: orchestrates one full verification job.

This is the unit of work the worker processes. Inputs: a job_id. Outputs:
side effects in the database, blob storage, and notification service.
"""
from __future__ import annotations
import asyncio
import time
from uuid import UUID

import structlog

from app.integrations.anthropic_client import AnthropicClient
from app.integrations.blob_storage import BlobStore
from app.models.db import JobRepo, ExtractionRunRepo, FieldResultRepo
from app.services.audit import AuditService
from app.services.notifications import INotificationService
from app.services.validation import ValidationEngine

log = structlog.get_logger()


class ExtractionService:
    def __init__(
        self,
        anthropic: AnthropicClient,
        blob: BlobStore,
        validator: ValidationEngine,
        job_repo: JobRepo,
        run_repo: ExtractionRunRepo,
        field_result_repo: FieldResultRepo,
        audit: AuditService,
        notifications: INotificationService,
    ):
        self.anthropic = anthropic
        self.blob = blob
        self.validator = validator
        self.job_repo = job_repo
        self.run_repo = run_repo
        self.field_result_repo = field_result_repo
        self.audit = audit
        self.notifications = notifications

    async def process_job(self, job_id: UUID) -> None:
        """
        End-to-end pipeline for one job.

        State transitions: PENDING -> EXTRACTING -> VALIDATING -> PASSED|FAILED
        """
        await self.job_repo.update_status(job_id, "EXTRACTING")
        await self.audit.record(job_id, "system", "EXTRACTION_STARTED")

        job = await self.job_repo.get(job_id)

        # --- 1. Pull PDFs from blob storage (parallel) ---
        po_bytes, coc_bytes = await asyncio.gather(
            self.blob.download(job.po_blob_url),
            self.blob.download(job.coc_blob_url),
        )

        # --- 2. Upload to Anthropic Files API (parallel) ---
        po_file_id, coc_file_id = await asyncio.gather(
            self.anthropic.upload_pdf(po_bytes, "production_order.pdf"),
            self.anthropic.upload_pdf(coc_bytes, "coc.pdf"),
        )

        # --- 3. Run extraction with structured output ---
        t0 = time.monotonic()
        extraction_prompt = self._build_extraction_prompt()
        extraction, usage = await self.anthropic.extract_cross_document(
            po_file_id=po_file_id,
            coc_file_id=coc_file_id,
            extraction_prompt=extraction_prompt,
        )
        latency_ms = int((time.monotonic() - t0) * 1000)

        # --- 4. Persist the raw run ---
        await self.run_repo.insert(
            job_id=job_id,
            model=usage["model"],
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            cache_read_tokens=usage["cache_read_tokens"],
            cache_write_tokens=usage["cache_write_tokens"],
            latency_ms=latency_ms,
            raw_response=extraction.model_dump(),
            parsed_response=extraction.model_dump(),
        )

        # --- 5. Run validation ---
        await self.job_repo.update_status(job_id, "VALIDATING")
        report = self.validator.validate(extraction, job_id=str(job_id))

        # --- 6. Persist field results ---
        await self.field_result_repo.insert_many(job_id, report.field_results)

        # --- 7. Finalize job status ---
        final_status = "FAILED" if report.fields_failed > 0 else "PASSED"
        await self.job_repo.update_status(job_id, final_status)
        await self.job_repo.set_completed(job_id)

        # --- 8. Audit ---
        await self.audit.record(
            job_id,
            "system",
            "EXTRACTION_COMPLETED",
            payload={
                "status": final_status,
                "fields_checked": report.fields_checked,
                "fields_failed": report.fields_failed,
                "latency_ms": latency_ms,
                "usage": usage,
            },
        )

        # --- 9. Notify on failure ---
        if final_status == "FAILED":
            failed_fields = [
                {
                    "field_name": r.field_name,
                    "po_value": r.po_value,
                    "coc_value": r.coc_value,
                }
                for r in report.field_results
                if r.status.value == "FAIL"
            ]
            await self.notifications.send_failure_alert(
                job_id=str(job_id),
                lot_number=extraction.production_order.lot_number.value or "(unknown)",
                failed_fields=failed_fields,
            )

        # --- 10. Cleanup Anthropic Files (optional; they auto-expire) ---
        await asyncio.gather(
            self.anthropic.delete_file(po_file_id),
            self.anthropic.delete_file(coc_file_id),
            return_exceptions=True,  # don't fail the job on cleanup error
        )

        log.info(
            "job_complete",
            job_id=str(job_id),
            status=final_status,
            fields_failed=report.fields_failed,
            latency_ms=latency_ms,
        )

    def _build_extraction_prompt(self) -> str:
        from pathlib import Path
        return Path("config/prompts/extraction.md").read_text()
```

### Flow as pseudocode

```
process_job(job_id):
    mark EXTRACTING
    audit("EXTRACTION_STARTED")

    parallel:
        po_bytes  = blob.download(po_url)
        coc_bytes = blob.download(coc_url)

    parallel:
        po_id  = anthropic.upload_pdf(po_bytes)
        coc_id = anthropic.upload_pdf(coc_bytes)

    extraction, usage = anthropic.extract(po_id, coc_id, prompt)
    persist raw_run(extraction, usage)

    mark VALIDATING
    report = validator.validate(extraction)
    persist field_results(report)

    final = report.any_failed ? FAILED : PASSED
    mark final
    audit("EXTRACTION_COMPLETED")

    if final == FAILED:
        notify_failure(failed_fields)

    cleanup anthropic file_ids
```

---

## 12. The Background Worker (`app/workers/extraction_worker.py`)

```python
"""
Worker process: pulls jobs off the queue and runs the extraction pipeline.
"""
from __future__ import annotations
import asyncio
import structlog

from app.config import settings
from app.services.extraction import ExtractionService
from app.workers.queue import RedisJobQueue

log = structlog.get_logger()


async def main():
    queue = RedisJobQueue.from_url(settings.redis_url)
    service = build_extraction_service()  # DI factory, omitted

    log.info("worker_started")

    while True:
        job_id = await queue.dequeue(timeout=30)
        if job_id is None:
            continue

        try:
            await service.process_job(job_id)
        except Exception as exc:
            log.exception("job_failed", job_id=str(job_id), error=str(exc))
            await queue.send_to_dlq(job_id, reason=str(exc))


if __name__ == "__main__":
    asyncio.run(main())
```

In production, run multiple worker processes (one per Service Bus partition, or a few per machine). The worker is stateless — scale horizontally.

---

## 13. The Upload Endpoint (`app/routers/uploads.py`)

```python
"""
POST /api/verifications
"""
from uuid import uuid4
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, Request, status

from app.middleware.auth import get_current_user
from app.workers.queue import RedisJobQueue
from app.models.db import JobRepo

router = APIRouter(prefix="/api/verifications", tags=["verifications"])

MAX_BYTES = 32 * 1024 * 1024  # Anthropic Files API limit


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def create_verification(
    request: Request,
    po_file: UploadFile = File(..., description="Production Order PDF"),
    coc_file: UploadFile = File(..., description="Certification of Compliance PDF"),
    current_user: str = Depends(get_current_user),
):
    """
    Accept both PDFs, persist to blob storage, create a job, enqueue extraction.
    Returns 202 with a job_id the client polls.
    """
    blob = request.app.state.blob
    job_repo = JobRepo()
    queue = RedisJobQueue.from_url(...)

    # Validate
    for f, label in [(po_file, "production_order"), (coc_file, "coc")]:
        if f.content_type != "application/pdf":
            raise HTTPException(415, f"{label}: must be application/pdf")
        size = await _peek_size(f)
        if size > MAX_BYTES:
            raise HTTPException(413, f"{label}: exceeds 32 MB ({size} bytes)")

    # Generate job ID and persist files (parallel)
    job_id = uuid4()
    po_url = await blob.upload(f"jobs/{job_id}/po.pdf", po_file.file, immutable=True)
    coc_url = await blob.upload(f"jobs/{job_id}/coc.pdf", coc_file.file, immutable=True)

    # Create job and enqueue
    await job_repo.create(
        job_id=job_id,
        submitted_by=current_user,
        po_blob_url=po_url,
        coc_blob_url=coc_url,
    )
    await queue.enqueue(job_id)

    return {
        "job_id": str(job_id),
        "status_url": f"/api/verifications/{job_id}",
    }


async def _peek_size(f: UploadFile) -> int:
    """Get content length without reading the whole stream."""
    f.file.seek(0, 2)  # seek to end
    size = f.file.tell()
    f.file.seek(0)
    return size
```

---

## 14. The Read Endpoint (`app/routers/verifications.py`)

```python
"""
GET /api/verifications/{job_id} — retrieve full status and results.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.middleware.auth import get_current_user
from app.models.db import JobRepo, FieldResultRepo

router = APIRouter(prefix="/api/verifications", tags=["verifications"])


@router.get("/{job_id}")
async def get_verification(
    job_id: UUID,
    _: str = Depends(get_current_user),
):
    job_repo = JobRepo()
    field_repo = FieldResultRepo()

    job = await job_repo.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    field_results = await field_repo.list(job_id)

    return {
        "job": {
            "id": str(job.id),
            "status": job.status,
            "submitted_by": job.submitted_by,
            "submitted_at": job.submitted_at.isoformat(),
            "completed_at": job.completed_at.isoformat() if job.completed_at else None,
            "lot_number": job.lot_number,
        },
        "field_results": [
            {
                "field_name": r.field_name,
                "status": r.status,
                "po_value": r.po_value,
                "coc_value": r.coc_value,
                "po_raw_value": r.po_raw_value,
                "coc_raw_value": r.coc_raw_value,
                "po_citation": r.po_citation,
                "coc_citation": r.coc_citation,
                "explanation": r.explanation,
            }
            for r in field_results
        ],
    }
```

---

## 15. The Override Endpoint (`app/routers/field_results.py`)

```python
"""
PATCH /api/field_results/{result_id} — record a reviewer override.
"""
from uuid import UUID
from pydantic import BaseModel

from fastapi import APIRouter, Depends, HTTPException

from app.middleware.auth import get_current_user
from app.models.db import FieldResultRepo, JobRepo
from app.services.audit import AuditService
from app.services.notifications import INotificationService

router = APIRouter(prefix="/api/field_results", tags=["field_results"])


class OverrideRequest(BaseModel):
    action: str  # COC_INCORRECT | REQUEST_REISSUE | FALSE_POSITIVE | ESCALATE
    notes: str


@router.patch("/{result_id}")
async def override_field_result(
    result_id: UUID,
    body: OverrideRequest,
    current_user: str = Depends(get_current_user),
):
    field_repo = FieldResultRepo()
    job_repo = JobRepo()
    audit = AuditService()
    notif = INotificationService()  # injected in real DI

    result = await field_repo.get(result_id)
    if not result:
        raise HTTPException(404)

    original_status = result.status
    await field_repo.set_resolution(
        result_id=result_id,
        action=body.action,
        notes=body.notes,
        reviewer=current_user,
    )

    job = await job_repo.get(result.job_id)
    await audit.record(
        result.job_id,
        current_user,
        f"OVERRIDE_{body.action}",
        payload={
            "field_name": result.field_name,
            "notes": body.notes,
            "original_status": original_status,
        },
    )

    # Fire override notification (file 08)
    await notif.send_override_alert(
        job_id=str(result.job_id),
        lot_number=job.lot_number or "(unknown)",
        field_name=result.field_name,
        reviewer=current_user,
        original_status=original_status,
        notes=body.notes,
    )

    return {"status": "ok"}
```

---

## 16. The Highlighting Service (`app/services/highlighting.py`)

```python
"""
Citation → annotated PDF copy.

Used by:
  - The review UI (server-side rendering for download)
  - The dev CLI (`streck-qc highlight`)
  - The PR-time fixture comparator

CRITICAL: This operates on a COPY of the PDF written to a new location.
The original source PDF in blob storage is never modified.
"""
from __future__ import annotations
from pathlib import Path

import pymupdf  # PyMuPDF / fitz

from app.models.extraction import ExtractedField


def highlight_pdf_from_extraction(
    source_pdf_bytes: bytes,
    extraction,  # ProductionOrderExtraction | COCExtraction
    output_path: Path,
) -> None:
    """
    Open the source PDF in memory, draw highlights for each cited field, save
    to output_path. The original bytes are not touched.
    """
    doc = pymupdf.open(stream=source_pdf_bytes, filetype="pdf")

    for field_name, field in _iter_fields(extraction):
        if field is None or field.citation is None:
            continue

        page_index = field.citation.page_number - 1
        if page_index < 0 or page_index >= len(doc):
            continue

        page = doc[page_index]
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
    """Yield (field_name, ExtractedField) for every ExtractedField on the model."""
    for name, value in extraction.model_dump().items():
        if isinstance(value, dict) and "field_name" in value:
            yield name, ExtractedField.model_validate(value)
```

---

## 17. The Audit Service (`app/services/audit.py`)

```python
"""
Append-only audit log. Never updates rows; every event is a new INSERT.
"""
from __future__ import annotations
from uuid import UUID
import json

import structlog

log = structlog.get_logger()


class AuditService:
    def __init__(self, db_session_factory):
        self._db = db_session_factory

    async def record(
        self,
        job_id: UUID,
        actor: str,
        action: str,
        payload: dict | None = None,
    ) -> None:
        async with self._db() as session:
            await session.execute(
                """
                INSERT INTO audit_log (job_id, actor, action, payload)
                VALUES (:job_id, :actor, :action, :payload)
                """,
                {
                    "job_id": str(job_id),
                    "actor": actor,
                    "action": action,
                    "payload": json.dumps(payload or {}),
                },
            )
            await session.commit()

        log.info("audit", job_id=str(job_id), actor=actor, action=action)
```

---

## 18. The Hot-Reload Rule Loader (`app/services/rule_loader.py`)

```python
"""
Hot-reloadable validation rules.

Watches config/validation_rules.yaml. On change, parses and atomically swaps
the in-memory rules. The validation engine always reads from `loader.rules`,
so the next job picks up the new rules without restart.
"""
from __future__ import annotations
from pathlib import Path
import threading

import yaml
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import structlog

log = structlog.get_logger()


class RuleLoader(FileSystemEventHandler):
    def __init__(self, path: str):
        self._path = Path(path)
        self._lock = threading.RLock()
        self._rules: list[dict] = []
        self._reload()

        observer = Observer()
        observer.schedule(self, path=str(self._path.parent), recursive=False)
        observer.daemon = True
        observer.start()
        log.info("rule_watcher_started", path=str(self._path))

    @property
    def rules(self) -> list[dict]:
        with self._lock:
            return list(self._rules)

    def on_modified(self, event):
        if Path(event.src_path).name == self._path.name:
            try:
                self._reload()
                log.info("rules_reloaded", path=str(self._path))
            except Exception as exc:
                log.error("rule_reload_failed", error=str(exc))

    def _reload(self):
        data = yaml.safe_load(self._path.read_text())
        with self._lock:
            self._rules = data["rules"]
```

---

## 19. Testing Strategy

Detailed in `07_DEV_EXPERIENCE_AND_TESTING.md`. The short version:

| Layer | Module | What it tests | Cost | When to run |
|---|---|---|---|---|
| Unit | `tests/unit/test_normalization.py` | Pure normalizers | ms | Every save |
| Unit | `tests/unit/test_validation.py` | Validation engine logic | ms | Every save |
| Replay | `tests/replay/test_replay.py` | Validation against stored raw responses | ms | Every save |
| Contract | `tests/contract/test_extraction_contract.py` | Claude API integration with vcrpy cassettes | seconds (first time only) | Every push |
| Integration | `tests/integration/test_live_extraction.py` | Live Claude API | seconds + $ | Nightly or manual |

---

## 20. What Each Module Does — At-a-Glance Summary

| Module | What it does | Why it exists |
|---|---|---|
| `routers/uploads.py` | Accept multipart upload, persist to blob, enqueue | Decouples user-facing latency from extraction time |
| `routers/verifications.py` | Read job status + field results | Frontend polling / SSE source |
| `routers/field_results.py` | Reviewer override + audit + notification | Single place to capture human action on FAILs |
| `routers/files.py` | Stream source PDFs back for the highlight viewer | Avoids exposing blob URLs to the browser |
| `integrations/anthropic_client.py` | Single chokepoint for Claude API | Easy retries, caching, telemetry, mocking |
| `integrations/blob_storage.py` | Azure Blob abstraction | Immutable-blob policy enforcement lives here |
| `services/jobs.py` | Job lifecycle | State machine in code |
| `services/extraction.py` | Pipeline orchestration | The one place that "does a job" end-to-end |
| `services/normalization.py` | Date / numeric / string normalization | Pure functions, exhaustively tested |
| `services/validation.py` | Per-field PASS/FAIL | Pure logic; replay-testable |
| `services/highlighting.py` | Citation → annotated PDF | Powers both production UI and dev CLI |
| `services/results.py` | Persist field results | Single place that writes to `field_results` |
| `services/audit.py` | Append-only audit log | Regulatory traceability |
| `services/notifications.py` | INotificationService + stubs | See file 08 |
| `services/rule_loader.py` | Hot-reload YAML rules | QC tunes rules without redeploy |
| `workers/extraction_worker.py` | Queue consumer | Stateless, horizontally scalable |
| `cli/` | Developer commands | See file 07 |
| `middleware/context.py` | `job_id` in every log line | Traceability |
| `middleware/auth.py` | Azure AD JWT validation | Production auth |

---

## 21. Things to NOT do in Python

- **Don't** put validation rules in code. They live in YAML.
- **Don't** modify the source PDFs. Highlighting writes a copy.
- **Don't** mix HTTP and business logic in routers. Routers call services; services don't know about HTTP.
- **Don't** add severity. Binary only.
- **Don't** retry indefinitely. Cap at 3 attempts; DLQ thereafter.
- **Don't** swallow exceptions in the worker. Log, DLQ, move on.
- **Don't** call the Claude API from anywhere except `AnthropicClient`. One chokepoint.
- **Don't** use synchronous DB calls. SQLAlchemy 2.0 async; AsyncSession everywhere.
- **Don't** ship without the `streck-qc` CLI. The dev loop relies on it (file 07).

---

Continue to `06_CSHARP_IMPLEMENTATION_GUIDE.md` for the C# equivalents, framed for Python developers.
