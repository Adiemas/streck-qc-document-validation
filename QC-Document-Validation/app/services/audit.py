"""Append-only audit log.

Every event is a new INSERT — rows are never updated or deleted (NFR-8).
The service is async to play with the rest of the request pipeline.
"""
from __future__ import annotations

from typing import Any, Optional
from uuid import UUID

import structlog

from app.models.db import AuditRepo

log = structlog.get_logger()


class AuditService:
    """Wraps the AuditRepo with structured logging.

    The service deliberately does NOT own its own transaction — the caller's
    Unit-of-Work boundary commits or rolls back this event alongside the
    rest of its work, so the audit log can never desync from job state.
    """

    def __init__(self, repo: AuditRepo) -> None:
        self._repo = repo

    async def record(
        self,
        job_id: Optional[UUID],
        actor: str,
        action: str,
        payload: Optional[dict[str, Any]] = None,
    ) -> None:
        await self._repo.insert(
            job_id=job_id,
            actor=actor,
            action=action,
            payload=payload or {},
        )
        log.info(
            "audit",
            job_id=str(job_id) if job_id else None,
            actor=actor,
            action=action,
        )
