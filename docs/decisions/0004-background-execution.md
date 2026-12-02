# ADR-0004: Background execution separated from HTTP

**Status:** accepted

## Context
A research run makes dozens of model and network calls and takes minutes. Tying it to an HTTP
request would lose work on disconnects, deploys and timeouts, and the two could not scale
independently.

## Decision
- `POST /runs` only validates and enqueues.
- The `research_runs` table is the queue:
  - A worker claims a run with a compare-and-swap on `lease_version` that also requires a free lease.
  - The worker holds a time-bounded lease, renewed by heartbeat.
  - Every write is fenced by the lease version; a stale worker gets `LeaseLost` and stops.
- Workers run as a separate process (`python -m app.workers`). An embedded worker exists for
  single-process development and tests.
- Cancellation is a flag that the worker polls every `cancel_poll_seconds`, independently of the
  heartbeat.

## Alternatives
- **Celery, RQ or Arq with a broker:** another moving part, and a second source of truth for job
  state.
- **PostgreSQL `SKIP LOCKED` or `LISTEN/NOTIFY`:** efficient, but the same queue code must also run
  on SQLite in tests. The CAS claim works on both.

## Trade-offs
Polling adds up to `worker_poll_interval_seconds` of start latency and some database load. Execution
is at-least-once, so steps are idempotent and completed tasks are restored rather than re-run.

## Consequences
API and workers scale independently. A crashed worker's run is resumed by another worker after its
lease expires. `tests/test_recovery.py` covers:

- crash recovery;
- stale-writer fencing;
- five concurrent claimers, of which exactly one wins;
- attempt exhaustion;
- graceful shutdown releasing the lease.
