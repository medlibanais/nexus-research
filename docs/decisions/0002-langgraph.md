# ADR-0002: LangGraph as the workflow engine

**Status:** accepted

## Context
The workflow has conditional routing (revision, graceful stops), dynamic parallel fan-out (one
worker per ready task) and dependency waves. Each step must be inspectable and testable on its own.

## Decision
Model the workflow as a LangGraph `StateGraph` in `app/orchestration/graph.py`:

- one node per step;
- `Send` for parallel task fan-out;
- `Annotated` reducers to merge parallel results;
- conditional edges for scheduling, revision and stops;
- `Runtime` context to inject services, which are never stored in state.

## Alternatives
- **Hand-written asyncio orchestration:** full control, but routing and fan-out logic would be
  re-implemented and harder to visualise.
- **Heavier agent frameworks with built-in memory and agent chat:** more implicit behaviour, harder
  to constrain and test.

## Trade-offs
LangGraph's durable checkpointers are not used (see ADR-0005), so the library provides control flow
and parallelism, not persistence. The design relies on 1.x APIs (`Runtime`, `Send`, reducers), which
were exercised against the installed version (1.2.25) before being used.

## Consequences
The workflow diagram in `docs/architecture.md` is derived from the actual edges. Nodes are tested
with the deterministic mock provider, and `tests/test_workflow.py` checks that parallel tasks really
run concurrently.
