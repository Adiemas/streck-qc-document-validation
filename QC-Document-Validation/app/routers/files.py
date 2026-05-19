"""GET /api/files/{job_id}/{type} — stream source PDF for the highlight viewer.

Reads from the immutable-sources blob; never modifies it.
"""
from __future__ import annotations

import io
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.dependencies import get_blob_store, get_job_repo
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/api/files", tags=["files"])


@router.get("/{job_id}/{doc_type}")
async def stream_source_pdf(
    job_id: UUID,
    doc_type: str,
    _: str = Depends(get_current_user),
    job_repo=Depends(get_job_repo),
    blob=Depends(get_blob_store),
):
    if doc_type not in ("po", "coc"):
        raise HTTPException(404, f"unknown doc_type {doc_type!r}; expected 'po' or 'coc'")

    job = await job_repo.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    blob_url = job.po_blob_url if doc_type == "po" else job.coc_blob_url
    pdf_bytes = await blob.download(blob_url)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{doc_type}_{job_id}.pdf"',
        },
    )
