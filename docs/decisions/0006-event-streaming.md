# ADR-0006: Server-Sent Events backed by persisted events

**Status:** accepted

## Context
The workspace shows live progress: agents, tasks, sources, claims and scores. Events come from a
worker process the browser cannot reach directly, and clients reconnect after tab sleep or network
changes.

## Decision
- Every event is written to `research_events` with a per-run, monotonically increasing `seq`.
- The API streams events as named SSE events with `id = seq`. On reconnect, the browser's
  `Last-Event-ID` resumes exactly after the last delivered event.
- While a stream is open, the API polls the table every 0.5 s.
- The web proxy disables compression so events are not buffered. Delivery through the proxy was
  verified to be incremental.

## Alternatives
- **WebSockets:** bidirectional, which is not needed here, and harder to proxy and to resume.
- **Redis pub/sub:** lower latency, but lossy for disconnected clients, and replay would still need
  storage.

## Trade-offs
Events can lag by up to 0.5 s, and each open stream costs one small query per interval. Stored events
take space, bounded per run by the budget, but they also serve as an audit log.

## Consequences
Replay and history come at no extra cost: a finished run renders from the same events. The frontend
reducer de-duplicates events by id, so reconnects are idempotent.
