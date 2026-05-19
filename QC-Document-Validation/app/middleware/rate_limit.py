"""Per-user, per-minute token-bucket rate limit (P3.D.1).

Applied to write methods (POST/PATCH/PUT/DELETE) at the ASGI middleware
layer. GETs pass through untouched — they're cheap, and the upload
endpoint is the throttling target we actually care about.

Identity is resolved in this order:

1. ``user_var`` ContextVar set by ``app/middleware/context.py`` (when a
   route's dependency calls ``get_current_user``).
2. ``Authorization`` header value (read directly off the request, since
   the ContextVar is only populated by routes that opted into the auth
   dependency — the middleware runs before the route).
3. ``X-Forwarded-For`` first hop.
4. ``request.client.host`` — the raw socket peer.

Production should swap ``InMemoryRateLimitStore`` for a Redis-backed
store; the ``RateLimitStore`` Protocol nails down the seam. Out of
scope for this change.
"""
from __future__ import annotations

import time
from typing import Protocol

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.config import Settings
from app.middleware.context import user_var

# HTTP methods that consume bucket tokens. GET / HEAD / OPTIONS pass
# through untouched — see module docstring.
_THROTTLED_METHODS: frozenset[str] = frozenset({"POST", "PATCH", "PUT", "DELETE"})

# Buckets older than this many minutes are evicted from the in-memory
# store on every ``hit`` call to keep the dict bounded.
_BUCKET_TTL_MINUTES: int = 2


class RateLimitStore(Protocol):
    """The seam an alternative (Redis, Memcached, ...) implementation
    needs to satisfy. ``hit`` is the only operation we use today.
    """

    async def hit(
        self, key: str, limit_per_minute: int
    ) -> tuple[bool, int]:
        """Account for one request against ``key``'s current-minute bucket.

        Returns ``(allowed, remaining)`` — ``allowed`` is False once the
        bucket hits zero; ``remaining`` is the quota left in the bucket
        AFTER this hit was accounted for (so a fresh bucket with limit
        60 returns ``(True, 59)`` on the first call).
        """
        ...


class InMemoryRateLimitStore:
    """Dict-of-dicts token bucket keyed by ``(actor, minute_bucket)``.

    ``minute_bucket = int(time.time() // 60)`` — increments every wall-clock
    minute, so buckets roll over naturally. Old buckets are pruned
    defensively inside ``hit`` so the dict can't grow unbounded.

    Not durable, not multi-process — production wants Redis. See
    module docstring.
    """

    def __init__(self) -> None:
        self._buckets: dict[tuple[str, int], int] = {}

    def _current_minute(self) -> int:
        return int(time.time() // 60)

    async def hit(
        self, key: str, limit_per_minute: int
    ) -> tuple[bool, int]:
        minute = self._current_minute()

        # Defensive sweep: evict any bucket older than _BUCKET_TTL_MINUTES.
        # Cheap O(n) over current keys, fine while n stays in the
        # hundreds of active users we expect for an internal Streck app.
        stale_cutoff = minute - _BUCKET_TTL_MINUTES
        stale = [
            k for k in self._buckets if k[1] < stale_cutoff
        ]
        for k in stale:
            del self._buckets[k]

        bucket_key = (key, minute)
        count = self._buckets.get(bucket_key, 0)
        if count >= limit_per_minute:
            return False, 0
        self._buckets[bucket_key] = count + 1
        return True, limit_per_minute - (count + 1)


def _resolve_actor(request: Request) -> str:
    """Best-effort identity resolution for the bucket key.

    See module docstring for the precedence order.
    """
    if (u := user_var.get()) is not None:
        return u
    auth = request.headers.get("authorization")
    if auth:
        return auth
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    if request.client is not None:
        return request.client.host
    return "anonymous"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Token-bucket rate limiter for write methods.

    Registered in ``app/main.py`` AFTER ``JobContextMiddleware`` so the
    request_id ContextVar is set; the user_var ContextVar is populated
    inside the route by the ``get_current_user`` dependency, so by the
    time the bucket check happens (on the way in) it usually isn't yet
    available — we fall through to the Authorization header /
    X-Forwarded-For / peer address in ``_resolve_actor``.

    Increments ``rate_limit_throttled_total{path,method}`` on the
    metrics registry when present (``app.state.metrics``) on every 429.
    """

    def __init__(
        self,
        app,
        *,
        store: RateLimitStore,
        settings: Settings,
    ) -> None:
        super().__init__(app)
        self._store = store
        self._settings = settings

    async def dispatch(self, request: Request, call_next):
        if not self._settings.rate_limit_enabled:
            return await call_next(request)
        if request.method not in _THROTTLED_METHODS:
            return await call_next(request)

        key = _resolve_actor(request)
        allowed, _remaining = await self._store.hit(
            key, self._settings.rate_limit_per_minute
        )
        if allowed:
            return await call_next(request)

        # Increment the throttle counter if a metrics registry is
        # attached. The middleware is constructed before the lifespan
        # fires, so ``app.state.metrics`` may be absent in early-startup
        # / lifespan-less tests — fail silent in that case.
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.incr(
                "rate_limit_throttled_total",
                labels={
                    "path": request.url.path,
                    "method": request.method,
                },
            )

        return _throttled_response()


def _throttled_response() -> Response:
    return JSONResponse(
        status_code=429,
        content={
            "error": "rate limit exceeded",
            "retry_after_seconds": 60,
        },
        headers={"Retry-After": "60"},
    )
