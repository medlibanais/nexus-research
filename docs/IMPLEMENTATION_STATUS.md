# Implementation Status

_Last updated: 2026-12-02_

## Current phase
Phases 0–10 are complete as far as possible without external resources. The final delivery report is
in [DELIVERY_REPORT.md](DELIVERY_REPORT.md).

**This is a portfolio project, and no public deployment is planned (owner decision, 2026-12-02).** It is
demonstrated locally (`docker compose up --build`, demo mode with no keys) and through the repository,
README, screenshots and CI. The Render Blueprint stays in the repository to show the app is ready to
deploy, but it has not been applied.

**No live provider run was made.** The application is BYOK: every user brings their own provider
key, and the owner supplies none. Anyone running it with a real key verifies that key first with the
**Test** button under Settings → Providers, which makes one small real call and reports a normalised
success or error.

## Follow-up work (2026-12-02, Linux cloud session)
An independent review found one failing backend test on a machine without DNS. These changes
followed:

| Item | Change | Status |
|------|--------|--------|
| 1 | DNS failures get their own error: a retryable network error for providers and a fetch `error`, not "invalid configuration" or "blocked". API tests inject a stub resolver, so they never need real DNS. | Done |
| 4 | Root `SECURITY.md`: private reporting, scope, link to the threat model | Done |
| 5a | Nonce-based CSP: `src/proxy.ts` issues a fresh nonce per request, so `script-src` no longer allows `'unsafe-inline'`. Every page is now rendered per request. | Done |
| 5b | Rate limits shared through Redis with a Lua script, falling back to an in-process count if Redis fails | Done |
| 5c | CI actions moved to their latest majors (all Node 24). The backend job also runs against Redis. | Done: CI run 46939112983 on `8c35f46`, all 5 jobs passed, backend 154 passed on PostgreSQL + Redis, no Node 20 warning. CI run 46940737823 on `51ed91e` (Render changes): all 5 jobs passed, backend **158 passed** |
| 2 | Live provider verification | Deferred to after launch by design: verified through users' own keys (BYOK), starting with the connection test in Settings. No pre-launch live run. The opt-in `pytest -m live` suite remains available. |
| 3 | Live-model benchmark | Not planned. It is optional, for the project write-up only, and would bill whoever's key runs it. Demo-mode results stay the published benchmark. |
| 6 | Public deployment | Render chosen. `render.yaml` Blueprint added. It is schema-validated and the configuration was run locally (deployment.md §3). Not deployed: none is planned for this portfolio project. |

**Checks actually run in this session (Linux, Python 3.13, Node 22)**
- Backend at `51ed91e`: **158 passed** in CI (PostgreSQL 16 + Redis 7); locally 155 passed and 3 skipped
  without Redis. Earlier, at `8c35f46`: 154 passed locally on SQLite with a local
  Redis 7 (`NEXUS_TEST_REDIS_URL`), and 151 passed, 3 skipped without it.
- Before the fix: 144 passed, 1 failed (`test_credentials_are_masked_encrypted_and_deletable`,
  real DNS lookup).
- ruff check and format clean; `mypy --strict` reports no issues in 81 files; no OpenAPI drift.
- Frontend: vitest **17 passed**; `tsc`, eslint and `next build` clean.
- Playwright against the production build (`CI=1`, as in CI): **6 passed**, including a new test that
  checks the CSP nonce, a fresh nonce per request, and no CSP violations across sign-up, a run,
  settings and benchmarks. Run with the preinstalled Chromium 1243, not the version pinned by
  `@playwright/test` 1.65.2. Every `<script>` on `/login` carried the nonce (12 of 12).
- **Not run in this session:** PostgreSQL, Docker image builds, Compose, and the updated CI workflow.

## Phase 0 findings (verified 2026-12-02)
- **Starting point.** The workspace was empty. A git repository was initialised on `main`; the remote
  `origin` (github.com/medlibanais/nexus-research) had no refs. `main` was pushed on 2026-12-02 after the owner approved.
- **Spec.** `MASTER_SPEC.md` was copied unchanged into the repository root.
- **Runtimes.** Python 3.13.0, Node 22.20.0, npm 10.9.3, git 2.54 and Docker 29.8.2.
- **LangGraph 1.2.25.**
  - `Send` fan-out, `Annotated` reducers and `Runtime` context injection were verified.
  - Only the in-memory checkpointer ships with it, so checkpointing is application-level
    (ADR-0005).

## Roadmap
| Phase | Scope | Status |
|------|-------|--------|
| 0 | Environment inspection, roadmap, progress doc | Done |
| 1 | Config, DB models, Alembic migrations, auth (sessions, CSRF), API app | Done |
| 2 | Provider abstraction, OpenAI/Anthropic/Gemini/OpenAI-compatible adapters, BYOK credentials, connection test, mock provider, settings UI | Done (adapters verified against mocked HTTP only) |
| 3 | Fixture/Tavily/Brave search, SSRF-safe fetch, extraction, calculator, dedupe, evidence store, citation validation | Done |
| 4 | LangGraph orchestration: planner, DAG validation, parallel workers, analysis, verification, synthesis, judge, revision, budgets, cancellation | Done |
| 5 | Durable jobs, crash recovery, event persistence, SSE + replay | Done |
| 6 | Frontend + Playwright E2E | Done |
| 7 | Frozen dataset, single-agent baseline, deterministic evaluator, runner, committed demo results, results page, opt-in live-model mode | Done (live mode not executed: needs keys) |
| 8 | Security review, threat model (`docs/security.md`), dependency audit | Done |
| 9 | Dockerfiles, compose, GitHub Actions, README, diagrams, ADRs, deployment guide, interview guide, screenshots | Done (no public deployment) |
| 10 | Acceptance review and delivery report | Done |

## Important decisions
The ADRs are in [`docs/decisions/`](decisions/) (0001–0010). Key points:
- **Job queue.** The `research_runs` table, with a CAS claim on `lease_version` that requires a free
  lease, and fenced writes.
- **Checkpointing** is application-level.
- **Run mode.** A run is `demo` whenever the mock model or the fixture corpus is used, and demo output
  is labelled everywhere.
- **Credentials.**
  - Saved keys use AES-256-GCM with AAD and versioned keys.
  - Session-only keys live in memory with the embedded worker, or encrypted in Redis with separate
    workers.
  - Without an encryption key, no provider key is stored at all.
- **Egress.** DNS is validated and the IP pinned, redirects are re-validated, and private and
  metadata addresses are denied.
- **Proxy trust.** uvicorn trusts `X-Forwarded-For` only from private-network proxies; the edge must
  append the client IP.

## Test results (actually run, 2026-12-02)

**Backend tests**
- Local Windows installs use `pip install -e ".[dev]"`; `requirements.lock` is Linux-only (it includes
  `uvloop`).
- SQLite, Windows: **145 passed**, 6 live tests deselected.
- PostgreSQL 16 in a clean `python:3.13-slim` container, reproducing the CI backend job:
  - locked install plus `.[dev]`;
  - the migration round trip (`upgrade` → `alembic check` → `downgrade base` → `upgrade`);
  - **145 passed**;
  - no OpenAPI drift.
- Linux lint and types, same container: ruff check and format clean, and `mypy --strict` reported no
  issues in 81 files.
- Live provider tests (`pytest -m live`): all 6 skipped because no credentials are present. They
  have **not** been run against real providers.

**Frontend tests**
- vitest: **13 passed**.
- `tsc`, `eslint` and `next build` clean.

**End-to-end and stack checks**
- Playwright (Chromium, real API, mock provider): **5 passed**, both against `next dev` and against a
  production build with `next start` and the CSP active, which is the CI mode.
- Docker Compose stack (postgres, redis, migrate, api, worker, web):
  - every service started and passed its health check;
  - a demo run created through the web proxy was executed by the separate worker container;
  - SSE delivered 43 events, the first after 0.01 s;
  - `docker compose stop worker` logged `worker_stopping` and exited cleanly.
- Production web build: the screenshot capture reported no CSP violations. The only console error was
  the expected 401 before sign-in.
- Mobile viewport (Pixel 7): no horizontal overflow on new research, settings or benchmarks.

**Other checks**
- Dependency audit: `pip-audit -r requirements.lock` reported no known vulnerabilities; `npm audit`
  reported 0.
- GitHub Actions: run 46934196699 on 2026-12-02 (commit fd1f591): all five jobs passed. GitHub warned that the pinned action versions used the deprecated Node.js 20
  runtime; they currently run on Node.js 24.

## Benchmark (demo mode, `evaluations/results/latest.json`, code cbde3b6)

8 cases at standard depth, scored by the same deterministic evaluator for both systems. Mean values,
multi-agent vs baseline:

| Metric | Multi-agent | Baseline |
|--------|------------:|---------:|
| Fact coverage | 0.51 | 0.35 |
| Citation validity | 1.0 | 1.0 |
| Grounded cited sentences | 0.93 | 1.00 |
| Cited-sentence ratio | 0.57 | 0.60 |
| Injection leaks | 0 | 0 |
| Model calls | 15 | 2 |
| Tokens (mock) | ~24.1k | ~1.6k |
| Wall time | 1.04 s | 0.12 s |

- Fact coverage was higher in 5 cases, equal in 1 and lower in 2. Multi-agent report bodies were
  2.3x longer.
- Robustness (multi-agent only): all 4 behaved as expected.
- Determinism was checked with two full runs: they were identical except ±3 tokens.
- Re-run on the final code: every non-timing, non-token metric, case and robustness result matches the
  committed file, so it was not regenerated.

## Bugs found and fixed during verification
- Token counts in `usage.updated` events were redacted as secrets, which made the UI show NaN. Found
  from the compose screenshots.
- `pip install ".[dev]"` failed on a clean checkout because setuptools package discovery was
  ambiguous. Found by the Linux CI reproduction.
- **`X-Forwarded-For` spoofing.** With `--forwarded-allow-ips *`, clients could choose the IP used
  by the login and registration limits. Found by a proxy check.
- Redis stored session keys in plaintext when no encryption key was configured. Found during the
  threat review.
- CSV list settings such as `NEXUS_CORS_ORIGINS` failed to parse from the environment, and a blank
  encryption key satisfied the production guard. Found by `docker compose up`.
- An explicit mock latency of 0 was replaced by the configured value.
- The benchmark scorer detached trailing citations. Found before the recorded run and disclosed.
- **Earlier phases:**
  - cancellation latency (an E2E find);
  - a stale provider base URL in the settings form;
  - a blank `/api/docs` page under CSP;
  - a double claim of queued runs;
  - naive/aware datetime comparisons on SQLite;
  - an incompatibility in the structlog processor.

## Known issues
- No real provider calls have been made before launch. Adapters are verified against mocked HTTP only.
  The first live use is by users with their own keys, so a provider-specific bug would first show up
  as a failed connection test in Settings. Watch for these after launch.
- Rate limits fall back to per-replica counting while Redis is unreachable.
- The production web CSP allows inline styles (scripts need the per-request nonce).
- ESLint 9 is pinned until `eslint-config-next` supports ESLint 10.

## Local resources left running (owner's decision to remove)
- The Docker Compose stack `nexus-research` is running. Its `pgdata` volume holds test accounts.
  - Stop with `docker compose down`.
  - Delete the data with `docker compose down -v`.
- The dev PostgreSQL container `nexus-pg-dev` (port 55432) holds the database `nexus_ci_check`.
  Remove it with `docker rm -f nexus-pg-dev`.
