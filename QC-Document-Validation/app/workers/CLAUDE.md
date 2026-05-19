# CLAUDE.md — Background workers

## queue.py

`JobQueue` ABC with three implementations:

| Class | Backend | Use |
|---|---|---|
| `InMemoryJobQueue` | `asyncio.Event` + `deque` | Dev, tests, single-process |
| `RedisJobQueue` | `redis.asyncio` BLPOP/RPUSH | Multi-worker scaling |
| `AzureServiceBusJobQueue` | (P5.D.6) | Production target per ADR-018 |

Contract per `docs/03` §3.6:
- `enqueue(job_id)` — push
- `dequeue(timeout)` — blocking pop; returns `None` on timeout
- `send_to_dlq(job_id, reason)` — push to DLQ
- `close()` — shutdown

When adding `AzureServiceBusJobQueue` (P5.D.6), the interface stays
stable — the workers don't change, only the wiring in `main.py` does.

## extraction_worker.py

Two parts:

1. **`run_worker(queue, process_job, ...)`** — pure async loop. Dequeues,
   calls `process_job(job_id)`, routes exceptions to DLQ, exits on
   `stop_event`. **This is tested.**

2. **`_main()`** — the production entry point. Wires real deps and
   starts the loop.

   **V1 status:** `_main()` raises `RuntimeError` on the first dequeued
   job because the per-job AsyncSession lifecycle isn't wired. **P2.B.2
   in ROADMAP is the fix** — open a fresh session per dequeued job,
   construct repos with it, pass into a fresh `ExtractionService`.

## Adding a new worker

1. New file in `app/workers/<name>_worker.py`
2. Pure loop function (parameterized by dependencies) for testability
3. `_main()` wires real deps + signal handlers (SIGINT/SIGTERM with
   try/except for Windows compat)
4. Tests in `tests/unit/test_<worker>.py` using `InMemoryJobQueue`
5. Add Makefile target if useful (e.g., `make worker-cleanup`)

## DON'T

- Don't catch and swallow exceptions in `process_job` — let them bubble
  so `run_worker` can DLQ them with full context
- Don't run multiple `run_worker` loops in the same process — scale
  horizontally instead (cleaner shutdown + simpler reasoning)
- Don't share AsyncSessions across jobs — open a fresh one per dequeue
  (avoids stale state, transaction confusion)
