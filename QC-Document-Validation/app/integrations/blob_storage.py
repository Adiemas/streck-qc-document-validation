"""Async Azure Blob Storage abstraction.

Two containers per docs/03 §3.15:
  - streck-qc-sources   immutable-blob policy; original PDFs
  - streck-qc-annotated standard policy; annotated copies

The immutable-blob policy is configured at the container level (out of band);
this client does not enforce immutability beyond uploading to the right
container. Source PDFs are NEVER modified by app code (ADR-007).

For local dev, point AZURE_STORAGE_CONN at Azurite.
"""
from __future__ import annotations

from typing import IO

import structlog
from azure.storage.blob.aio import BlobServiceClient

log = structlog.get_logger()


# Default container names — overridable per-environment if needed.
SOURCES_CONTAINER = "streck-qc-sources"
ANNOTATED_CONTAINER = "streck-qc-annotated"


class BlobStore:
    """Thin async wrapper over `azure-storage-blob`.

    Only the surface the rest of the app needs lives here:
      - upload(path, stream, container)   -> blob URL
      - download(blob_url) -> bytes
      - close()
    """

    def __init__(self, service_client: BlobServiceClient) -> None:
        self._svc = service_client

    @classmethod
    def from_connection_string(cls, conn: str) -> "BlobStore":
        return cls(BlobServiceClient.from_connection_string(conn))

    async def ensure_containers(self) -> None:
        """Idempotent — creates the two default containers if absent.

        Useful in local dev (Azurite). In production, containers + immutable
        policies are managed by infra-as-code, so this is a no-op safety net.
        """
        for name in (SOURCES_CONTAINER, ANNOTATED_CONTAINER):
            container = self._svc.get_container_client(name)
            try:
                await container.create_container()
                log.info("blob_container_created", container=name)
            except Exception:  # ResourceExistsError on second run
                pass

    async def upload(
        self,
        path: str,
        stream: IO[bytes] | bytes,
        *,
        container: str = SOURCES_CONTAINER,
    ) -> str:
        """Upload bytes to `container/path`; return the blob URL.

        `path` is the in-container path (e.g. `jobs/<uuid>/po.pdf`).
        """
        client = self._svc.get_blob_client(container=container, blob=path)
        data = stream.read() if hasattr(stream, "read") else stream
        await client.upload_blob(data, overwrite=False)
        url = client.url
        log.info("blob_uploaded", url=url, size_bytes=len(data))
        return url

    async def download(self, blob_url: str) -> bytes:
        """Stream a blob from its full URL into memory."""
        # The Blob SDK lets us derive a client from a URL.
        client = self._svc.get_blob_client(
            container=self._container_from_url(blob_url),
            blob=self._blob_path_from_url(blob_url),
        )
        downloader = await client.download_blob()
        return await downloader.readall()

    async def close(self) -> None:
        await self._svc.close()

    # ------------------------------------------------------------------ #
    # URL parsing helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _container_from_url(url: str) -> str:
        """Extract container name from an Azure Blob URL.

        Handles both the standard `https://<acct>.blob.core.windows.net/<container>/<path>`
        and Azurite's `http://host:port/<account>/<container>/<path>` forms.
        """
        from urllib.parse import urlparse

        parts = urlparse(url).path.lstrip("/").split("/", 2)
        # Azurite: account / container / blob; Azure prod: container / blob
        if len(parts) >= 3 and "devstoreaccount" in parts[0]:
            return parts[1]
        return parts[0]

    @staticmethod
    def _blob_path_from_url(url: str) -> str:
        from urllib.parse import urlparse

        parts = urlparse(url).path.lstrip("/").split("/", 2)
        if len(parts) >= 3 and "devstoreaccount" in parts[0]:
            return parts[2]
        return "/".join(parts[1:])
