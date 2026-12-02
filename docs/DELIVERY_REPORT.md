# Final delivery report: Nexus Research

_Date: 2026-12-02. Every result below was actually run. Where something was not run, this report
says so._

## 1. Project summary
Nexus Research is an autonomous multi-agent research platform:

- A planner turns an objective into a task DAG.
- Research workers investigate the tasks in parallel using search and SSRF-safe fetching.
- An analyst combines the findings, and a verifier checks each claim against stored evidence.
- A synthesizer writes a cited report, and a judge scores it.
- Bounded revision improves the report before delivery.

Users bring their own providers and keys. Without keys, everything works in a labelled demo mode.

## 2. Implemented functionality
- **Accounts.** Accounts and sessions, with CSRF protection, Argon2 hashing and rate limits.
- **Providers (BYOK).**
  - OpenAI, Anthropic, Gemini and any OpenAI-compatible endpoint.
  - Search through Tavily or Brave, or the offline fixture corpus with the mock model.
  - Keys can be saved (encrypted) or kept for the session only.
  - Real connection tests, model listing, and per-role routing with fallbacks.
- **Research workflow.** The full multi-agent workflow in LangGraph, with resource limits,
  cancellation and partial-failure handling.
- **Durable execution.** A separate worker process with a database queue, leases, fencing and crash
  recovery.
- **Live updates.** SSE with replay, and a live workspace UI.
- **Run views.** Report, sources, claims with their evidence, evaluation, Markdown/JSON export,
  history (search, filter, duplicate, delete) and settings.
- **Benchmark.** A deterministic benchmark against a single-agent baseline, with committed results,
  an in-app results page and an opt-in live-model mode.
- **Delivery.** Docker images and a Compose stack, a GitHub Actions workflow, and documentation.

## 3. Final architecture
See [architecture.md](architecture.md), which has eight Mermaid diagrams derived from the code.

The browser talks to Next.js, which proxies on the same origin to FastAPI. FastAPI uses PostgreSQL
and Redis. Separate workers run the LangGraph workflow and call the providers and the web through an
egress policy.

## 4. Technology stack
- **Backend.** Python 3.13, FastAPI, Pydantic 2, SQLAlchemy 2 (async), Alembic, LangGraph 1.2,
  httpx, structlog and sse-starlette.
- **Data.** PostgreSQL 16 and Redis 7.
- **Frontend.** Next.js 16, React 19, TypeScript and Tailwind CSS 4.
- **Quality.** pytest, ruff, mypy (strict), vitest and Playwright.
- **Delivery.** Docker and GitHub Actions.

## 5. Important engineering decisions
There are ten ADRs in [decisions/](decisions/):
- multi-agent design;
- LangGraph;
- provider abstraction;
- database job queue;
- application-level checkpointing;
- SSE over persisted events;
- citation grounding;
- credential protection;
- resource limits;
- container deployment.

## 6. Repository structure
```
apps/api        backend: app/{api,agents,auth,core,evaluation,evidence,models,net,orchestration,
                providers,repositories,schemas,services,tools,workers}, migrations, tests (+ tests/live)
apps/web        frontend: src/{app,components,lib}, e2e
evaluations     datasets, fixtures/corpus, runners, baselines (pointer), results
docs            architecture, decisions, security, deployment, interview guide, status, this report
.github         CI workflow
```

## 7. Local startup
Run `cp .env.example .env && docker compose up --build`, then open http://localhost:3000. This was
verified. A non-Docker development setup is described in the README.

## 8. Provider configuration
1. Set `NEXUS_ENCRYPTION_KEYS` in `.env`. Without it, the server stores no provider keys.
2. Go to **Settings → Providers**, add a provider and enter the key.
3. Test the connection.
4. Choose a default model and any per-role models, then add Tavily or Brave for search.

## 9. Demonstration mode
New accounts are pre-configured with the mock model and the fixture corpus. Runs, reports, exports
and the workspace carry demo labels. No credentials or network access to providers are needed.

## 10. Actual test results
These come from [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

| Check | Result |
|-------|--------|
| Backend tests, SQLite | 145 passed |
| Backend tests, PostgreSQL 16 (clean Linux container) | 145 passed |
| Lint, format and strict types (Windows and Linux) | clean |
| Migration round trip and drift check (PostgreSQL) | passed |
| Frontend unit tests (vitest) | 13 passed |
| Frontend lint, typecheck and production build | clean |
| Playwright E2E (dev server and production build) | 5 passed |
| Docker Compose end-to-end demo run, worker graceful stop | passed |
| `pip-audit` / `npm audit` | no known vulnerabilities / 0 |
| Live provider tests | not run (no credentials); 6 skipped |
| CI on GitHub (run 46934196699) | all 5 jobs passed |

## 11. Actual evaluation results
The demo benchmark (mock model and fixture corpus, 8 cases, code `cbde3b6`) compares the
multi-agent system with the baseline.

- **Where the multi-agent system is ahead:** fact coverage, 0.51 against 0.35.
- **Where the two are equal:**
  - citation validity, 1.0 for both;
  - injection leaks, 0 for both.
- **Where the baseline is ahead:**
  - grounded cited sentences, 1.00 against 0.93;
  - model calls, 2 against 15;
  - tokens, about 1.6k against 24.1k;
  - wall time, 0.12 s against 1.04 s.

The four robustness cases behaved as expected. These results measure pipeline behaviour under a
scripted model, not real model quality. No live-model results exist.

## 12. Security controls
See [security.md](security.md). Each threat in spec §17 is mapped to its mitigation and test:
- key encryption and masking;
- user isolation;
- the CSRF and session controls;
- the untrusted-data envelope and tool permissions;
- the SSRF egress policy;
- Markdown and link safety, and the CSP;
- limits and rate limits;
- log redaction;
- production configuration guards;
- the dependency audit.

## 13. Deployment readiness
Images, Compose, CI and a provider-neutral deployment guide are ready, see
[deployment.md](deployment.md). The guide covers infrastructure, environment, sequence, migrations,
HTTPS, egress, monitoring, backups, rollback, limitations and costs. **The application is not
deployed publicly.**

## 14. Status classification

**Implemented and verified**
- Every item in section 2 in demo mode, verified with the mock provider and the fixture corpus:
  - by the automated tests;
  - by the E2E tests;
  - on the Compose stack.
- Migrations on PostgreSQL.
- Container builds.
- The GitHub Actions workflow (run 46934196699 on 2026-12-02 (commit fd1f591): all five jobs passed).
- The security controls listed above.

**Implemented but not externally verified**
- The OpenAI, Anthropic, Gemini and OpenAI-compatible adapters, and Tavily and Brave search. They
  were tested against mocked HTTP only.
- The live-model benchmark mode. Its plumbing was tested with the mock provider.
- The cloud deployment guide. It has not been carried out.

**Partially implemented**
- Cost tracking. Costs are estimated only when the user enters per-model prices in the provider
  configuration (`params.pricing`). No built-in price table ships, because prices change. Otherwise,
  including in demo mode, the cost is shown as unknown and tokens are still counted. The
  `max_estimated_cost_usd` limit only applies when prices are configured.

**Deferred by design**
- Live provider verification. The app is BYOK, and users verify their own keys after launch
  through the connection test in Settings. No pre-launch live run was made.
- Live-model benchmark results. Optional, and not planned.

**Intentionally not done (portfolio project)**
- Public deployment. The Render Blueprint is ready but has not been applied, and none is planned.

**Intentionally excluded**
- A durable LangGraph checkpointer (see ADR-0005).
- Paid infrastructure.
- Any automatic push or deploy.

## Addendum: follow-up work (2026-12-02)
The tables above are the original delivery snapshot. Since then:
- a nonce-based CSP replaced inline-script allowance;
- rate limits are shared through Redis;
- CI actions moved to Node 24 releases;
- DNS failures are no longer reported as policy blocks;
- a root `SECURITY.md` was added.

Current test counts: backend 158 passed (PostgreSQL + Redis, CI), vitest 17 passed, Playwright 6 passed. The
details are in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md#follow-up-work-2026-12-02-linux-cloud-session).

## 15. Remaining manual actions (owner)
1. None required: this is a portfolio project, demonstrated locally in demo mode.
2. Optional: to deploy later, follow `docs/deployment.md` §3 (Render Blueprint), then watch for failed
   provider connection tests, which are the first live check of each adapter.
3. Clean up the local resources: the Compose stack and volume, and the `nexus-pg-dev` container.

## 16. Recommended future improvements
- Live-model benchmarks across providers, with variance reporting.
- Entailment-based grounding checks.
- KMS-backed encryption.
- `LISTEN/NOTIFY` for event streaming.
- OpenTelemetry tracing.
- Per-tenant quotas.
