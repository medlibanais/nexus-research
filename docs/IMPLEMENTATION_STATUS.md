# Implementation Status

_Last updated: 2026-12-02_

## Current phase
Phase 0 — Environment inspection (complete) → Phase 1 foundation in progress.

## Phase 0 findings (verified 2026-12-02)
- Workspace was empty: git repo initialised on `main` with no commits; remote `origin`
  (github.com/medlibanais/nexus-research) has no refs. No prior implementation existed.
- `MASTER_SPEC.md` was located at the user's home directory and copied (unchanged) into the repo root.
- Runtimes: Python 3.13.0, Node 22.20.0, npm 10.9.3, git 2.54. Not installed: uv, pnpm, psql, redis-server.
- Docker CLI 29.8.2 present; Docker Desktop daemon was not running at inspection time (launched manually).
- Network access available (PyPI reachable).
- LangGraph 1.2.25 installed; verified `Send` fan-out runs nodes concurrently, `Annotated` reducers,
  and `Runtime` context injection. Only the in-memory checkpointer ships, see ADR-0005.

## Roadmap
| Phase | Scope | Status |
|------|-------|--------|
| 0 | Environment inspection, roadmap, progress doc | Done |
| 1 | Repo structure, config, backend/frontend foundation, DB models, migrations, auth, Docker, CI | In progress |
| 2 | Provider abstraction, adapters, capabilities, BYOK credentials, connection test, mock provider, settings UI | Not started |
| 3 | Tools (search, safe fetch, extraction, calc, dedupe), source/evidence/claim models, citation validation | Not started |
| 4 | LangGraph orchestration: planner, DAG validation, parallel workers, analysis, verification, synthesis, judge, revision, budgets, cancellation, recovery | Not started |
| 5 | Durable jobs, leases, heartbeats, event persistence, SSE + replay | Not started |
| 6 | Frontend product (navigation, new research, live workspace, report viewer, history, settings, exports) | Not started |
| 7 | Evaluation rubric, deterministic checks, benchmark dataset, single-agent baseline, runner | Not started |
| 8 | Security & reliability review, threat model, failure injection | Not started |
| 9 | Deployment templates, CI, README, diagrams, ADRs, interview guide | Not started |
| 10 | Final acceptance review | Not started |

## Important decisions
See `docs/decisions/` (ADRs). Summary is maintained there.

## Test results
None yet.

## Known issues / blockers
- Docker daemon availability determines whether Postgres/compose/container builds can be verified locally.

## Next actions
- Backend foundation (config, DB models, Alembic, auth) with tests.
