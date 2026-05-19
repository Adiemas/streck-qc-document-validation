"""Per-request context for structured logging.

A `job_id_var` ContextVar lets services and integrations add the current
job to every log line emitted during a request — critical for production
debugging (docs/07 §9.1). The middleware also sets a `request_id_var`.
"""
from __future__ import annotations

import contextvars
import uuid
from typing import Any

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

# Module-level ContextVars — services elsewhere import and `.set()` these.
job_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "job_id", default=None
)
request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)
user_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("user", default=None)


class JobContextMiddleware(BaseHTTPMiddleware):
    """Sets request_id on every inbound request; propagates to logs."""

    async def dispatch(self, request: Request, call_next):
        token = request_id_var.set(str(uuid.uuid4()))
        try:
            response = await call_next(request)
            return response
        finally:
            request_id_var.reset(token)


def add_context(_logger: Any, _name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """structlog processor — injects job_id/request_id/user into every event."""
    if (jid := job_id_var.get()) is not None:
        event_dict.setdefault("job_id", jid)
    if (rid := request_id_var.get()) is not None:
        event_dict.setdefault("request_id", rid)
    if (u := user_var.get()) is not None:
        event_dict.setdefault("user", u)
    return event_dict


def configure_logging() -> None:
    """Configure structlog to use JSON output + the context injector."""
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            add_context,
            structlog.processors.JSONRenderer(),
        ]
    )
