"""Fake BlobStore — returns canned bytes from a URL → bytes map."""
from __future__ import annotations

from typing import IO


class FakeBlobStore:
    def __init__(self, blobs: dict[str, bytes] | None = None) -> None:
        self._blobs: dict[str, bytes] = dict(blobs or {})

    async def upload(self, path: str, stream: IO[bytes] | bytes, *, container: str = "") -> str:
        data = stream.read() if hasattr(stream, "read") else stream
        url = f"fake://{container or 'sources'}/{path}"
        self._blobs[url] = data
        return url

    async def download(self, blob_url: str) -> bytes:
        return self._blobs.get(blob_url, b"")

    async def close(self) -> None:  # pragma: no cover
        pass
