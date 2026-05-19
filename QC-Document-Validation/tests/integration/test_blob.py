"""Azurite round-trip integration test (P2.C.2).

Boots a throwaway Azurite container via `testcontainers`, constructs the
real `BlobStore` against it, and verifies upload/download round-trips with
both synthetic bytes and a real fixture PDF.

This is a *real* integration test (it exercises the Azure Blob SDK against
a live emulator), but it does NOT cost money — Azurite is free and local.
That's why it lives under `tests/integration/` *without* the `@live`
marker. It IS marked `@integration` so `make test` skips it by default.

Skips cleanly if Docker is not available on the host (e.g. CI runners
without a Docker daemon, or a dev box that hasn't started Docker Desktop).

Run with: `make test-integration` or `pytest tests/integration -v`.
"""
from __future__ import annotations

from pathlib import Path

import pytest

# Skip the whole module if docker/testcontainers aren't installed.
# `testcontainers[azurite]` is a dev dep, but `docker` not being importable
# (or the daemon being down) is a hard skip.
docker = pytest.importorskip("docker")
azurite_mod = pytest.importorskip("testcontainers.azurite")

from app.integrations.blob_storage import (  # noqa: E402
    ANNOTATED_CONTAINER,
    SOURCES_CONTAINER,
    BlobStore,
)

AzuriteContainer = azurite_mod.AzuriteContainer

# Every test in this module is an integration test.
pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def azurite_container():
    """Spin up a single Azurite container for the whole module (~3s startup).

    If Docker isn't running on the host, `container.start()` raises — we
    catch and skip the entire module so the test suite still completes
    cleanly on machines without Docker.
    """
    # Both the constructor (creates a docker client) and start() can fail if
    # the Docker daemon isn't reachable. Wrap both.
    try:
        container = AzuriteContainer()
        container.start()
    except Exception as exc:  # docker daemon down, no docker socket, etc.
        pytest.skip(f"Docker not available for Azurite container: {exc}")

    try:
        yield container
    finally:
        try:
            container.stop()
        except Exception:
            pass


@pytest.fixture(scope="module")
def azurite_conn_str(azurite_container) -> str:
    return azurite_container.get_connection_string()


@pytest.fixture
async def blob_store(azurite_conn_str: str):
    """Real `BlobStore` pointed at the test Azurite, with both containers
    created. Function-scoped so each test gets a fresh client (avoids
    cross-test event-loop bleed in azure-storage-blob.aio)."""
    store = BlobStore.from_connection_string(azurite_conn_str)
    await store.ensure_containers()
    try:
        yield store
    finally:
        await store.close()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_upload_download_roundtrip_bytes(blob_store: BlobStore) -> None:
    """Bytes uploaded come back identically on download."""
    # ~1KB of PDF-ish bytes (header + filler + trailer). Doesn't need to be
    # a valid PDF — we're testing blob bytes, not parsing.
    payload = b"%PDF-1.7\n" + (b"abcdefghij" * 100) + b"\n%%EOF"
    assert len(payload) > 900

    url = await blob_store.upload(
        "jobs/test-roundtrip-bytes/po.pdf",
        payload,
        container=SOURCES_CONTAINER,
    )

    assert SOURCES_CONTAINER in url

    downloaded = await blob_store.download(url)
    assert downloaded == payload


async def test_upload_download_roundtrip_real_pdf(blob_store: BlobStore) -> None:
    """A real fixture PDF round-trips byte-for-byte."""
    fixture_path = (
        Path(__file__).parent.parent
        / "fixtures"
        / "01_synthetic_clean_match"
        / "po.pdf"
    )
    assert fixture_path.exists(), f"missing fixture: {fixture_path}"

    payload = fixture_path.read_bytes()
    assert payload.startswith(b"%PDF"), "fixture should be a real PDF"

    url = await blob_store.upload(
        "jobs/test-roundtrip-real-pdf/po.pdf",
        payload,
        container=SOURCES_CONTAINER,
    )

    downloaded = await blob_store.download(url)
    assert downloaded == payload
    assert len(downloaded) == len(payload)


async def test_ensure_containers_is_idempotent(azurite_conn_str: str) -> None:
    """Calling `ensure_containers()` twice doesn't raise on the second pass.

    Containers already exist from the module-scoped Azurite (the
    `blob_store` fixture created them); calling again should swallow the
    `ResourceExistsError` per the implementation contract.
    """
    store = BlobStore.from_connection_string(azurite_conn_str)
    try:
        # Both calls should complete without raising.
        await store.ensure_containers()
        await store.ensure_containers()
    finally:
        await store.close()


async def test_url_parsing_round_trip(blob_store: BlobStore) -> None:
    """`_container_from_url` and `_blob_path_from_url` recover the original
    container + path from an Azurite-shaped URL produced by `upload()`."""
    container = ANNOTATED_CONTAINER
    blob_path = "jobs/test-url-parse/annotated_coc.pdf"
    payload = b"%PDF-1.7\n" + b"x" * 64 + b"\n%%EOF"

    url = await blob_store.upload(blob_path, payload, container=container)

    # Azurite URL shape: http://host:port/devstoreaccount1/<container>/<blob>
    assert "devstoreaccount1" in url
    assert container in url

    assert BlobStore._container_from_url(url) == container
    assert BlobStore._blob_path_from_url(url) == blob_path
