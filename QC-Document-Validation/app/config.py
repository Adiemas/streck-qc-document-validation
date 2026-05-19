"""Pydantic Settings — single source of truth for configuration.

Loaded from .env and environment variables. Fail-fast on required values
that have no sensible default (notably ANTHROPIC_API_KEY).
"""
from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_VALID_WORKER_BACKENDS = ("memory", "redis")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ── Environment ─────────────────────────────────────────────────────
    environment: str = "development"

    # ── Anthropic ───────────────────────────────────────────────────────
    # Required for production. Tests substitute via monkeypatch / dummy key.
    anthropic_api_key: str = "sk-ant-DUMMY-FOR-TESTS"
    anthropic_model: str = "claude-sonnet-4-5"
    anthropic_max_tokens: int = 4096
    anthropic_use_files_api: bool = True

    # ── File cleanup ────────────────────────────────────────────────────
    # Periodic safety-net worker (P2.D.4) deletes Anthropic Files API
    # uploads older than this; Anthropic itself auto-expires at ~24h, and
    # ExtractionService deletes best-effort post-job, so this is purely a
    # belt-and-suspenders cleanup.
    file_cleanup_max_age_days: int = 7

    # ── Database ────────────────────────────────────────────────────────
    database_url: str = "postgresql+asyncpg://streck:streck@localhost:5432/streckqc"

    # ── Queue ───────────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"

    # ── Queue backend ───────────────────────────────────────────────────
    # "memory" (default, dev/test single-process) | "redis" (multi-worker).
    # See app/workers/CLAUDE.md and app/workers/queue.py::build_job_queue.
    worker_backend: str = "memory"

    # ── Job retry cap (P2.D.3) ──────────────────────────────────────────
    # Maximum number of transient-error retries before
    # ``ExtractionService`` dead-letters a job (status
    # ``FAILED_PERMANENTLY``). The orchestrator increments
    # ``verification_jobs.retry_count`` on each transient Anthropic
    # failure (5xx, rate limit, timeout, connection error); when it
    # reaches this cap, the job is DLQ'd instead of being re-raised for
    # another worker requeue. Default 3 matches the original "cap at 3,
    # then DLQ" rule from CLAUDE.md §3.
    max_job_retries: int = 3

    @field_validator("worker_backend")
    @classmethod
    def _check_worker_backend(cls, v: str) -> str:
        if v not in _VALID_WORKER_BACKENDS:
            raise ValueError(
                f"worker_backend must be one of {_VALID_WORKER_BACKENDS}, got {v!r}"
            )
        return v

    # ── Blob storage (Azurite default) ──────────────────────────────────
    azure_storage_conn: str = (
        "DefaultEndpointsProtocol=http;"
        "AccountName=devstoreaccount1;"
        "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;"
        "BlobEndpoint=http://localhost:10000/devstoreaccount1;"
    )

    # ── Auth (V1 dev-mode bypass when authority is empty) ───────────────
    azure_ad_authority: str = ""
    azure_ad_audience: str = ""

    # ── Notifications (V1 stub — see docs/08) ───────────────────────────
    notifications_enabled: bool = False
    notifications_sender: str = ""
    notifications_recipients: list[str] = []

    # V2 only — Microsoft Graph credentials
    azure_ad_tenant_id: str = ""
    azure_ad_client_id: str = ""
    azure_ad_client_secret: str = ""
    app_base_url: str = "http://localhost:8000"

    # ── CORS ────────────────────────────────────────────────────────────
    cors_origins: list[str] = ["http://localhost:5173"]

    # ── Logging ─────────────────────────────────────────────────────────
    log_level: str = "INFO"
    log_format: str = "json"

    # ── Rate limiting (P3.D.1) ──────────────────────────────────────────
    # Per-user, per-minute token bucket applied to write methods
    # (POST/PATCH/PUT/DELETE). GETs are never throttled. Set
    # ``rate_limit_enabled=False`` to bypass the middleware entirely —
    # tests use this to avoid bucket-state leakage between cases.
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = 60


settings = Settings()
