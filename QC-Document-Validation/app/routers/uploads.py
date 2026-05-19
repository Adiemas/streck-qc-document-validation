"""POST /api/verifications — upload two PDFs, return 202 + job_id."""
from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.dependencies import (
    get_blob_store,
    get_job_queue,
    get_job_repo,
)
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/api/verifications", tags=["verifications"])

# Anthropic Files API hard limit (docs/05 §13).
MAX_BYTES = 32 * 1024 * 1024


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def create_verification(
    po_file: UploadFile = File(..., description="Production Order PDF"),
    coc_file: UploadFile = File(..., description="Certification of Compliance PDF"),
    current_user: str = Depends(get_current_user),
    blob=Depends(get_blob_store),
    job_repo=Depends(get_job_repo),
    queue=Depends(get_job_queue),
):
    """Accept both PDFs, persist to blob, create a job, enqueue extraction."""
    for f, label in [(po_file, "production_order"), (coc_file, "coc")]:
        if f.content_type and f.content_type != "application/pdf":
            raise HTTPException(415, f"{label}: must be application/pdf")

    # Generate job ID before reading files so the blob URLs include it
    job_id = uuid4()

    po_bytes = await po_file.read()
    coc_bytes = await coc_file.read()

    for data, label in [(po_bytes, "production_order"), (coc_bytes, "coc")]:
        if len(data) > MAX_BYTES:
            raise HTTPException(
                413, f"{label}: exceeds 32 MB ({len(data)} bytes)"
            )

    po_url = await blob.upload(f"jobs/{job_id}/po.pdf", po_bytes)
    coc_url = await blob.upload(f"jobs/{job_id}/coc.pdf", coc_bytes)

    await job_repo.create(
        job_id=job_id,
        submitted_by=current_user,
        po_blob_url=po_url,
        coc_blob_url=coc_url,
    )
    await queue.enqueue(job_id)

    return {
        "job_id": str(job_id),
        "status": "PENDING",
        "status_url": f"/api/verifications/{job_id}",
    }
