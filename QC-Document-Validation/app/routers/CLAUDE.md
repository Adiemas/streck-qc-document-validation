# CLAUDE.md — HTTP routers

Thin layer. Routers translate HTTP ↔ services. No business logic.

## Pattern

```python
from fastapi import APIRouter, Depends
from app.dependencies import get_some_service
from app.middleware.auth import get_current_user

router = APIRouter(prefix="/api/x", tags=["x"])


@router.post("...")
async def handler(
    body: RequestModel,
    user: str = Depends(get_current_user),
    service=Depends(get_some_service),
):
    result = await service.do_work(body, actor=user)
    return {"id": result.id, ...}
```

## Current routes (15 registered)

| Method | Path | Router | Notes |
|---|---|---|---|
| `GET` | `/health` | `main.py` | Liveness check |
| `POST` | `/api/verifications` | `uploads.py` | Upload 2 PDFs, return 202 + job_id |
| `GET` | `/api/verifications/{id}` | `verifications.py` | Status + real field_results from `FieldResultRepo.list` |
| `GET` | `/api/verifications/{id}/report.pdf` | `verifications.py` | Auditor PDF — summary + per-field + annotated PO/COC (P3.C.3) |
| `GET` | `/api/jobs` | `jobs.py` | Review queue: `?status=...&limit=...&offset=...` via `JobRepo.list` (P2.E.2) |
| `POST` | `/api/jobs/{id}/reissue` | `jobs.py` | Bulk-resolve open discrepancies + `REISSUE_REQUESTED` audit event (P2.E.4) |
| `PATCH` | `/api/field_results/{id}` | `field_results.py` | Reviewer override; resolves Discrepancy via `DiscrepancyRepo.get_by_field_result` (404 if no FAIL row exists for that result_id) |
| `GET` | `/api/files/{job_id}/{po\|coc}` | `files.py` | Stream source PDF |
| `GET` | `/metrics` | `metrics.py` | Prometheus 0.0.4 scrape; `include_in_schema=False` (P3.D.4) |
| `GET` | `/debug/jobs/{id}/trace` | `debug.py` | Full state: run.raw_response + parsed_response + field_results + audit_log (P2.E.5) |
| `POST` | `/debug/jobs/{id}/replay` | `debug.py` | Re-runs current YAML rules against stored `parsed_response` (P2.E.6) |
| `GET` | `/openapi.json`, `/docs`, `/redoc` | FastAPI | Auto-generated |

## Middleware (request execution order)

```
client → JobContextMiddleware → RateLimitMiddleware (P3.D.1) → CORSMiddleware → app
```

Starlette dispatches `add_middleware` calls in **reverse order** of
registration on the way in, so the LAST middleware registered in
`main.py` ends up outermost. Today's registration order in `main.py`
is `CORS → RateLimit → JobContext`, which means `JobContext` is hit
first on inbound requests and `request_id` is set before the rate-limit
check runs.

`RateLimitMiddleware` enforces per-user token-bucket on `POST`/`PATCH`/
`PUT`/`DELETE`; `GET` always passes. Actor key resolution: `user_var`
ContextVar (rarely populated at middleware time) → `Authorization`
header → `X-Forwarded-For` → `request.client.host`. Disable for tests
via `settings.rate_limit_enabled = False`.

## Adding a new route

1. Create `routers/<name>.py` (or extend existing)
2. Use `APIRouter(prefix=..., tags=[...])`
3. Depend on services via `Depends(get_*)` from `dependencies.py`
4. Import + `app.include_router(...)` in `app/main.py`
5. Add TestClient tests in `tests/unit/test_routers.py` using
   `app.dependency_overrides`

## Authn

- `get_current_user` from `middleware/auth.py`
- **V1 dev-mode bypass:** returns `"dev@streck.local"` when
  `AZURE_AD_AUTHORITY` env var is empty (so dev/test work without IDP)
- **V2 (P5.A.1):** real JWT validation against Azure AD

## Validation

- Request bodies → Pydantic models (FastAPI auto-validates → 422 on bad input)
- Path/query params → typed function args (e.g., `job_id: UUID`)
- Don't validate manually in the handler — let Pydantic + FastAPI do it

## Status codes

- `200` — successful GET / PATCH
- `202` — successful POST that enqueues async work (uploads)
- `404` — entity not found
- `415` — wrong content-type (PDF only)
- `413` — payload too large (32MB Anthropic limit)
- `422` — validation error (Pydantic / FastAPI)
- `5xx` — never raise these manually; let exceptions bubble for the global handler

## ORM-vs-Pydantic defensive shaping

Routers should be defensive about whether their repo dep returns ORM rows
(production: real SQLAlchemy repos) or Pydantic models (tests: fakes).
See the `_to_dict` helper in `verifications.py` for the pattern: use
`getattr` with `hasattr(x, "value")` to handle both enum-string and
plain-string `status` / `comparison_type` shapes. Don't assume one or
the other in the router body.

## DON'T

- Don't put service logic in routers
- Don't bypass `dependencies.py` to instantiate things inline
- Don't make sync calls — async all the way down
- Don't put validation in routers (Pydantic handles it)
- Don't return raw ORM rows — translate to a response dict/model

## Tests

`tests/unit/test_routers.py` shows the full pattern:
- `TestClient(app)` for HTTP simulation
- `app.dependency_overrides[get_*] = lambda: Fake()` for service fakes
- Stash fakes on the client object for introspection (`c.fakes`)
