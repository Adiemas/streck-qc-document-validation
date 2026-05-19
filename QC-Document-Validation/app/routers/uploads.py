"""POST /api/verifications — upload two PDFs, return 202 + job_id."""
from __future__ import annotations

import hashlib
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile, status

from app.dependencies import (
    get_blob_store,
    get_idempotency_store,
    get_job_queue,
    get_job_repo,
)
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/api/verifications", tags=["verifications"])

# Anthropic Files API hard limit (docs/05 §13).
MAX_BYTES = 32 * 1024 * 1024


def _fingerprint(po_bytes: bytes, coc_bytes: bytes) -> str:
    """SHA-256 over ``po_bytes || coc_bytes``. Length-prefixed to avoid
    boundary collisions where two different (po, coc) pairs concatenate
    to the same byte string.
    """
    h = hashlib.sha256()
    h.update(len(po_bytes).to_bytes(8, "big"))
    h.update(po_bytes)
    h.update(len(coc_bytes).to_bytes(8, "big"))
    h.update(coc_bytes)
    return h.hexdigest()


@router.post("")
async def create_verification(
    po_file: UploadFile = File(..., description="Production Order PDF"),
    coc_file: UploadFile = File(..., description="Certification of Compliance PDF"),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: str = Depends(get_current_user),
    blob=Depends(get_blob_store),
    job_repo=Depends(get_job_repo),
    queue=Depends(get_job_queue),
    idempotency_store=Depends(get_idempotency_store),
):
    """Accept both PDFs, persist to blob, create a job, enqueue extraction.

    If the caller sends an ``Idempotency-Key`` header (P3.D.2):
      * same key + same content  → 200 with the prior ``job_id``
      * same key + different content → 409
      * absent header → today's behavior unchanged (always 202)
    """
    for f, label in [(po_file, "production_order"), (coc_file, "coc")]:
        if f.content_type and f.content_type != "application/pdf":
            raise HTTPException(415, f"{label}: must be application/pdf")

    po_bytes = await po_file.read()
    coc_bytes = await coc_file.read()

    for data, label in [(po_bytes, "production_order"), (coc_bytes, "coc")]:
        if len(data) > MAX_BYTES:
            raise HTTPException(
                413, f"{label}: exceeds 32 MB ({len(data)} bytes)"
            )

    # Idempotency check happens AFTER size/content-type validation: a
    # malformed request shouldn't burn a key slot, and we want the
    # caller to get the same 413/415 on retry as on the first try.
    fingerprint = _fingerprint(po_bytes, coc_bytes)
    if idempotency_key:
        prior = await idempotency_store.get(idempotency_key)
        if prior is not None:
            if prior.fingerprint != fingerprint:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "Idempotency-Key reused with different request body",
                )
            return _response_body(prior.job_id, status_code=status.HTTP_200_OK)

    # Generate job ID after the idempotency check so we don't burn UUIDs
    # on duplicate calls.
    job_id = uuid4()

    po_url = await blob.upload(f"jobs/{job_id}/po.pdf", po_bytes)
    coc_url = await blob.upload(f"jobs/{job_id}/coc.pdf", coc_bytes)

    await job_repo.create(
        job_id=job_id,
        submitted_by=current_user,
        po_blob_url=po_url,
        coc_blob_url=coc_url,
    )
    await queue.enqueue(job_id)

    if idempotency_key:
        await idempotency_store.put(idempotency_key, fingerprint, job_id)

    return _response_body(job_id, status_code=status.HTTP_202_ACCEPTED)


def _response_body(job_id, *, status_code: int):
    """Build the standard JSON body with the right HTTP status code.

    202 for new jobs, 200 for idempotent replays. Body shape is identical
    so clients don't need to special-case.
    """
    from fastapi.responses import JSONResponse

    return JSONResponse(
        status_code=status_code,
        content={
            "job_id": str(job_id),
            "status": "PENDING",
            "status_url": f"/api/verifications/{job_id}",
        },
    )
