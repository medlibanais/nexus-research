# Implementation Status

_Last updated: 2026-12-02_

## Current phase
Backend (Phases 1–5 backend scope) implemented and verified. Next: frontend (Phase 6).

## Phase 0 findings (verified 2026-12-02)
- Workspace was empty: git repo initialised on `main` with no commits; remote `origin`
  (github.com/medlibanais/nexus-research) has no refs. No prior implementation existed.
- `MASTER_SPEC.md` was located at the user's home directory and copied (unchanged) into the repo root.
- Runtimes: Python 3.13.0, Node 22.20.0, npm 10.9.3, git 2.54. Not installed: uv, pnpm, psql, redis-server.
- Docker CLI 29.8.2 present; daemon running (used for a local PostgreSQL 16 container).
- LangGraph 1.2.25 installed; verified `Send` fan-out runs nodes concurrently, `Annotated` reducers,
  and `Runtime` context injection. Only the in-memory checkpointer ships, so checkpointing is
  application-level (persisted run/task/evidence state) — ADR-0005 to be written.

## Roadmap
| Phase | Scope | Status |
|------|-------|--------|
| 0 | Environment inspection, roadmap, progress doc | Done |
| 1 | Config, DB models, Alembic migrations, auth (sessions, CSRF), API app | Backend done; Docker + CI pending (Phase 9) |
| 2 | Provider abstraction, OpenAI/Anthropic/Gemini/OpenAI-compatible adapters, capabilities, BYOK credentials, connection test, mock provider | Backend done; settings UI pending |
| 3 | Fixture/Tavily/Brave search, SSRF-safe fetch, extraction, calculator, dedupe, evidence store, citation validation | Done |
| 4 | LangGraph orchestration: planner, DAG validation, parallel workers, analysis, verification, synthesis, judge, revision, budgets, cancellation | Done |
| 5 | Durable jobs (DB queue, CAS claim, leases, heartbeats, fencing), crash recovery, event persistence, SSE + replay | Done |
| 6 | Frontend product (Next.js) + Playwright E2E | Not started |
| 7 | Benchmark dataset, single-agent baseline (mock handler exists), runner, committed results | Not started |
| 8 | Security & reliability review, threat model doc | Not started (many controls implemented + tested, see below) |
| 9 | Dockerfiles, compose, GitHub Actions, README, diagrams, ADRs, interview guide | Not started |
| 10 | Final acceptance review | Not started |

## Important decisions (ADR files in `docs/decisions/` still to be written)
- **Job queue = `research_runs` table.** Claim is compare-and-swap on `lease_version`; the same
  version fences every write (`LeaseLost`). At-least-once execution; completed tasks are restored,
  not re-run, on resume. Exceeding `job_max_attempts` fails the run with partial results.
- **Application-level checkpointing** (no durable LangGraph checkpointer available).
- **Run mode:** `demo` whenever any model is the mock provider or search is the fixture corpus;
  mock LLM + real search is rejected. Demo output carries a visible notice in reports/exports.
- **Credentials:** saved keys AES-256-GCM with AAD `saved:{user}:{config}` and versioned keys
  (rotation); session-only keys in memory (embedded worker) or encrypted in Redis. Responses expose
  a 4-char hint only. Logout clears session keys.
- **Egress:** DNS validated and IP pinned per request (Host/SNI preserved), redirects re-validated,
  private/loopback/link-local/CGNAT/metadata denied; local endpoints only via explicit allow-list.
- **Rubric:** weights grounding 25, completeness 20, citations 20, depth 15, sources 10, clarity 5,
  uncertainty 5; pass ≥ 80; hard failures (fabricated citations, unsupported critical claims) override.
- **Timestamps:** `UTCDateTime` column type guarantees tz-aware UTC on SQLite and PostgreSQL.

## Test results (actually run, 2026-12-02)
- `pytest` (SQLite): **132 passed** in 26.5s.
- `pytest` with `NEXUS_TEST_DATABASE_URL` → PostgreSQL 16 (Docker): **132 passed** in 40.9s.
  - 15 workflow tests (full demo run, real parallelism, dependency waves, fabricated-citation
    stripping + revision, bounded revision → best_effort, cyclic plan re-plan, worker failure,
    malformed-output repair, rate-limit retry, auth failure, budget exhaustion, prompt-injection
    neutralisation, cancel running/queued).
  - 16 API tests (auth/logout/fixation, cookie flags, weak password, brute-force limit, CSRF, error
    envelope, demo setup, cross-user isolation on every run/provider route, credential masking +
    encryption at rest, real connection test via mocked transport, SSRF on custom endpoints, SSE
    stream + Last-Event-ID replay, export hygiene, history/search/duplicate/delete, validation/413).
  - 6 durability tests (crash mid-run → lease expiry → resume without re-running completed tasks,
    stale-writer fencing, concurrent claim by 5 workers → exactly one, attempt exhaustion, idempotent
    creation, graceful shutdown releases lease).
  - 95 unit tests (SSRF/DNS rebinding/redirects/size+type limits, crypto/AAD/rotation, log
    redaction, production config guards, injection filter, quote verification, DAG validation,
    scheduling, reducer merge, lifecycle, budgets, citations, rubric, calculator, adapters, error
    normalization, structured-output repair, retries, fallbacks, tool permissions, evidence store).
- Alembic on PostgreSQL: `upgrade head` → `alembic check` (no drift) → `downgrade base` → `upgrade head` all succeeded.
- `ruff check` + `ruff format --check`: clean. `mypy --strict app`: no issues (79 files).

## Bugs found and fixed during verification
- Two workers could claim the same queued run (claim CAS did not require a free lease) — fixed.
- Naive vs aware datetime comparison on SQLite crashed credential expiry — fixed via `UTCDateTime`.
- structlog `add_logger_name` incompatible with `PrintLogger` — fixed.

## Known issues / blockers
- No real-provider (paid) calls have been made; adapters are verified against mocked HTTP only.
  Live verification needs user-supplied keys (`pytest -m live`, never in CI).
- `requirements.lock` not yet generated.

## Next actions
1. Frontend (Next.js): auth, settings/providers, new research, live workspace (SSE), report viewer,
   history, exports; Playwright E2E against the demo mode.
2. Evaluation runner + baseline + committed deterministic results.
3. Dockerfiles, compose, CI, README, ADRs, threat model, architecture diagrams.
