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

   **Wired in P2.B.2.** Per-job AsyncSession opened from the lifespan
   factory, repos constructed per-job, session committed/rolled-back on
   success/failure. `WORKER_BACKEND={memory,redis}` flag (P2.B.4)
   selects queue impl.

## self_heal_worker.py (P3.B.2)

Retries quarantined extraction failures with the validator's error
message appended to the prompt. Two parts:

1. **`run_self_heal_loop(failure_repo, run_process, ...)`** — pure async
   loop. List unfixed failures via `ExtractionFailureRepo.list_unfixed`,
   call `run_process(failure)` for each, increment retry count, mark
   triaged on success or after 3 retries (`MAX_RETRIES`). Sleeps
   `interval_seconds` between ticks, responsive to `stop_event`.

2. **`_main()`** — production entry; opens a per-failure
   `AsyncSession`, constructs `AnthropicClient` + reprompt helper,
   wires signal handlers. Run via `python -m app.workers.self_heal_worker`
   — ops schedules via cron / k8s `CronJob`. **`_main()` reprompt path
   is unverified** until a live or cassette test lands.

## file_cleanup_worker.py (P2.D.4)

Periodic cleanup of stale Anthropic Files API uploads (safety net for
the best-effort post-job cleanup in `ExtractionService`).

1. **`run_file_cleanup_loop(anthropic_client, ...)`** — pure async loop.
   `await anthropic_client.list_files()` → filter older than
   `max_age_days` (default 7, configurable via `FILE_CLEANUP_MAX_AGE_DAYS`)
   → `await anthropic_client.delete_file(file.id)`. Per-file delete
   errors are logged + counted; loop continues. Defensive
   `_coerce_created_at` handles Unix-timestamp, ISO-string, and
   `datetime` SDK shapes.

2. **`_main()`** — production entry; wires `AnthropicClient` +
   signal handlers. Run via `python -m app.workers.file_cleanup_worker`
   on an ops-scheduled cadence (typical: once per day).

## Adding a new worker

1. New file in `app/workers/<name>_worker.py`
2. Pure loop function (parameterized by dependencies) for testability
3. `_main()` wires real deps + signal handlers (SIGINT/SIGTERM with
   try/except for Windows compat)
4. Tests in `tests/unit/test_<worker>.py` using `InMemoryJobQueue` or
   `FakeAnthropicClient` / fake repos depending on the worker
5. Add Makefile target if useful (e.g., `make worker-cleanup`)

## DON'T

- Don't catch and swallow exceptions in `process_job` — let them bubble
  so `run_worker` can DLQ them with full context
- Don't run multiple `run_worker` loops in the same process — scale
  horizontally instead (cleaner shutdown + simpler reasoning)
- Don't share AsyncSessions across jobs — open a fresh one per dequeue
  (avoids stale state, transaction confusion)
