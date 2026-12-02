# ADR-0005: State recovery through application-level checkpointing

**Status:** accepted

## Context
Runs must survive worker crashes and restarts without repeating paid work. The core LangGraph
package (1.2) ships only an in-memory checkpointer. A durable checkpointer would add another
dependency and a second persistence model next to the relational one the API already queries.

## Decision
- Persist domain state in the relational schema as it is produced: plan, tasks and their status,
  sources, evidence, claims, reports, evaluations, usage and events.
- On resume, the graph starts at `schedule` instead of `plan` and rebuilds its state from the
  database. Completed tasks and their evidence are restored; unfinished tasks are queued again.
- Workflow state holds identifiers and summaries, never credentials or live clients.

## Alternatives
- **A LangGraph PostgreSQL checkpointer:** resumes in the middle of a node, but duplicates state in
  opaque blobs, couples the schema to the library, and the UI would still need the relational model.

## Trade-offs
Recovery works at the level of a task or a phase, not a single model call. An interrupted task, or
an interrupted post-research phase (analysis, verification or synthesis), is executed again. The
resume logic must be kept in step with the state shape, which the recovery tests enforce.

## Consequences
`tests/test_recovery.py` kills a worker mid-run and checks that another worker resumes without
re-running completed tasks. `job_max_attempts` bounds crash loops, ending the run with partial
results.
