# Nexus Research

An autonomous multi-agent research platform. Give it a research objective. A planner breaks the
objective into a task graph. Research workers investigate the tasks in parallel with web search and
safe page fetching. The findings are analysed, every claim is checked against the stored evidence,
and the result is a cited report that is scored and revised before you see it. You bring your own
model provider and keys (BYOK), and without any key it runs in a clearly labelled demo mode.

![Live research workspace](docs/screenshots/03-completed-progress.png)

## Capabilities

- **Planning.** The objective becomes a dependency graph of research tasks. Invalid plans (cycles,
  unknown dependencies, too many tasks) are rejected and re-planned.
- **Parallel research.** Workers run in dependency waves, each with role-restricted tools:
  - web search (Tavily, Brave, or the offline fixture corpus);
  - SSRF-safe page fetching;
  - a safe calculator.
- **Evidence and citations.** Sources get stable handles (`S1`, `S2`, …). Quotes are checked
  verbatim against the stored text. Claims are verified as supported, partially supported,
  contradicted or insufficient evidence. Citations to sources that were never retrieved are removed.
- **Quality loop.** A judge scores reports on a 7-dimension rubric, and hard failures override the
  score. A bounded revision loop does targeted re-research or rewriting. A run ends with a final
  report, or with a best-effort report that states its limitations.
- **Live workspace.** Progress streams over Server-Sent Events: task graph, activity feed, usage and
  phase. You can reload, reconnect (with event replay), cancel and duplicate runs.
- **Reports.** Report, sources, claims with their evidence, and the evaluation are shown together.
  Reports export as Markdown and JSON. History is searchable.
- **BYOK.** Supported providers: OpenAI, Anthropic, Gemini, and any OpenAI-compatible endpoint,
  including a local Ollama in development. You can route models per agent role, with fallbacks. Keys
  can be saved (encrypted) or kept for the session only, they are never shown again, and you can
  test a connection.
- **Durable execution.** A separate worker process claims runs through a database-backed queue with
  leases and fencing. A crashed run resumes on another worker without repeating completed tasks.
- **Resource limits.** Each run is capped on tasks, model calls, searches, sources, duration,
  revisions, and optionally tokens and cost.
- **Benchmark.** A deterministic, judge-independent comparison against a single-agent baseline, with
  committed results and an opt-in live-model mode.

## Architecture

```mermaid
flowchart LR
    browser([Browser]) --> web[Next.js web<br/>same-origin /api proxy]
    web --> api[FastAPI API]
    api --> pg[(PostgreSQL)]
    api --> redis[(Redis)]
    worker[Research worker<br/>LangGraph] --> pg
    worker --> redis
    worker --> ext[LLM providers · search APIs · web pages]
```

```mermaid
stateDiagram-v2
    [*] --> plan
    plan --> schedule
    schedule --> research_task: ready tasks in parallel
    research_task --> schedule
    schedule --> analyze
    analyze --> verify
    verify --> synthesize
    synthesize --> evaluate
    evaluate --> finalize: passed / revision budget used
    evaluate --> revise: below threshold or hard failure
    revise --> schedule
    revise --> synthesize
    finalize --> [*]
```

More detail:
- [Architecture and diagrams](docs/architecture.md): context, components, workflow, sequence, data
  model, provider abstraction, credential flow and deployment.
- [Decision records](docs/decisions/).
- [Security and threat model](docs/security.md).
- [Deployment](docs/deployment.md).
- [Interview guide](docs/interview-guide.md).

## Technology

| Area | Stack |
|------|-------|
| Backend | Python 3.13, FastAPI, Pydantic 2, SQLAlchemy 2 (async), Alembic, LangGraph, httpx, structlog, sse-starlette |
| Data | PostgreSQL 16 (SQLite for local development and tests), Redis for session-only keys |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, react-markdown |
| Quality | pytest, ruff, mypy (strict), vitest, Playwright, GitHub Actions |
| Delivery | Docker (multi-stage, non-root), Docker Compose |

## Bring your own key

Nexus Research never ships with, or hardcodes, a provider or a key.

1. Open **Settings → Providers**, add a provider (OpenAI, Anthropic, Gemini, or an OpenAI-compatible
   endpoint) and enter your key.
2. Choose how the key is kept:
   - **Saved:** encrypted with AES-256-GCM on the server.
   - **Session only:** encrypted, expires with your login session, and is cleared on logout.

   The key is never shown again; only a 4-character hint is.
3. **Test** the connection. This makes a real provider call.
4. Choose a default model and, optionally, per-role models and fallbacks. Add a search integration
   (Tavily or Brave).

Without keys, a new account is pre-configured with the deterministic mock model and the synthetic
fixture corpus. Every page, report and export from such a run is labelled as demonstration output.

## Run it locally

### Docker (recommended)

```bash
cp .env.example .env
docker compose up --build
# open http://localhost:3000, create an account, start a research run (demo mode)
```

This starts PostgreSQL, Redis, a one-shot migration, the API, a separate worker and the web app. It
was verified on 2026-12-02 with Docker 29.8. To add real provider keys, set `NEXUS_ENCRYPTION_KEYS`
in `.env` first; `.env.example` shows how to generate one. See [docs/deployment.md](docs/deployment.md).

### Without Docker (development)

Requires Python 3.12+ and Node 22.

```bash
# API with an embedded worker and SQLite
cd apps/api
python -m venv .venv
.venv/bin/pip install -e ".[dev]"                        # Windows: .venv\Scripts\...
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn app.main:app --reload         # http://127.0.0.1:8000/api/docs

# Web
cd apps/web
npm ci
npm run dev                                               # http://localhost:3000
```

`requirements.lock` pins the exact versions for the Linux images and CI. It was resolved on Linux
and includes Linux-only packages such as `uvloop`, so local development on Windows or macOS installs
from `pyproject.toml` instead (on Linux you can add `-r requirements.lock`).

Configuration uses environment variables prefixed with `NEXUS_` (see `apps/api/app/core/config.py`
and `.env.example`).

## Usage

1. **New research:** write an objective and pick a depth (quick, standard or deep). You can also add
   instructions, a source date range, source preferences, and stricter limits (model calls,
   searches, workers, revisions, duration, tokens, cost). A double submit never creates two runs.
2. **Workspace:** watch the task graph and the activity feed. Cancel at any time; partial results are
   kept.
3. **Report:**
   - Citations jump to their source.
   - The **Claims** tab shows each claim's status and the evidence behind it.
   - The **Evaluation** tab shows rubric scores and revision rounds.
   - Export as Markdown or JSON.
4. **History:** search, filter, reopen, duplicate or delete runs.

## Evaluation methodology and results

The committed benchmark in `evaluations/` compares the multi-agent system with a single-agent
baseline. The baseline makes one query-planning call, uses the same search, fetch, injection
filtering and source budget, and makes one report-writing call.

- **Dataset.** 8 research objectives with expected facts. They were written from the fixture corpus
  and frozen before any system output existed (`evaluations/datasets/benchmark_v1.json`).
- **Scoring.** Both systems are scored by the same deterministic evaluator, on report body text
  only. Neither system's own judge is used.
- **Robustness.** 4 robustness cases inject scripted model failures into the multi-agent system.

Results: demo mode, mock model plus fixture corpus, standard depth, mean of 8 cases, code `cbde3b6`.

| Metric | Multi-agent | Single-agent baseline |
|--------|------------:|----------------------:|
| Expected-fact coverage (body text) | 0.51 | 0.35 |
| Citation validity in final report | 1.00 | 1.00 |
| Body sentences carrying a citation | 0.57 | 0.60 |
| Cited sentences lexically grounded in cited source | 0.93 | 1.00 |
| Reports repeating injected instructions | 0 | 0 |
| Model calls | 15 | 2 |
| Tokens (mock estimates) | ~24.1k | ~1.6k |
| Wall time (s) | 1.04 | 0.12 |

Read these numbers with care:

- **What they measure.** The model is scripted, so they show what the pipeline does (planning,
  coverage, verification and revision under identical tools and limits). They are not a measure of
  real model quality.
- **Coverage.** The multi-agent system had higher coverage in 5 of 8 cases, equal coverage in 1 and
  lower coverage in 2.
- **Length.** Its report bodies are 2.3x longer, so part of the coverage gain may come from length.
- **Costs.** It costs about 7x the model calls and 15x the tokens.
- **Baseline wins.** The baseline cites a larger share of its sentences, and those citations are
  grounded more often.

Robustness (multi-agent only):
- A fabricated citation was stripped and triggered a revision.
- An unsupported critical claim was flagged, giving a best-effort report.
- A cyclic plan was rejected and repaired.
- A low-quality draft was revised.

Full results are on the in-app **Benchmarks** page and in `evaluations/results/latest.json`.

To reproduce:

```bash
cd apps/api && .venv/bin/python ../../evaluations/runners/run_benchmark.py
```

**Live-model mode** is opt-in and paid. Both systems use your model over the same corpus, and
results are written separately to `evaluations/results/live/`. See
`evaluations/runners/run_benchmark.py`. It has not been run for this repository, so no live results
exist.

## Testing

| Suite | Command | Last result (2026-12-02) |
|-------|---------|--------------------------|
| Backend (SQLite) | `cd apps/api && .venv/bin/python -m pytest` (add `NEXUS_TEST_REDIS_URL=redis://…` for the Redis tests) | 158 passed in CI on PostgreSQL 16 + Redis 7 (155 passed, 3 skipped without Redis) |
| Backend (PostgreSQL) | `NEXUS_TEST_DATABASE_URL=postgresql+asyncpg://… pytest` | 145 passed in a clean Linux container (before the rate-limit change; not re-run) |
| Lint / types | `ruff check app tests`, `ruff format --check app tests`, `mypy app` | clean |
| Frontend | `npm run lint && npm run typecheck && npm test && npm run build` | 17 unit tests passed; lint, typecheck and build clean |
| End-to-end | `cd apps/web && npx playwright test` (starts an isolated API with the mock provider) | 6 passed against the production build, as in CI |
| Live providers (opt-in, paid) | `pytest -m live tests/live -rs` with `NEXUS_LIVE_*` variables | not run (no credentials) |

The CI workflow (`.github/workflows/ci.yml`) runs:
- backend lint, types and migrations, plus tests on PostgreSQL;
- OpenAPI and types drift checks;
- frontend checks and build;
- Playwright;
- image builds;
- a dependency audit.

The first GitHub Actions run 46934196699 on 2026-12-02 (commit fd1f591): all five jobs passed.

## Security

To report a vulnerability, see [SECURITY.md](SECURITY.md).

See [docs/security.md](docs/security.md) for assets, trust boundaries and each threat with its
mitigation and test. In summary:
- Credentials are encrypted and never echoed.
- All retrieved content is treated as untrusted data.
- Tool permissions are enforced in code.
- Every outbound request goes through the SSRF egress policy.
- Citations and links are validated.
- Every run is bounded.
- Logs are redacted.
- Production configuration has start-up guards.

Prompt injection can be limited but not eliminated, and the threat model states the residual risk.

## Deployment

Container images and a Compose stack are included, along with a provider-neutral cloud deployment
guide: [docs/deployment.md](docs/deployment.md). It covers infrastructure, environment variables,
sequence, migrations, HTTPS, monitoring, backups, rollback, limitations and costs.

For Render, `render.yaml` deploys the whole stack as a Blueprint (**New → Blueprint** in the Render
Dashboard): see [docs/deployment.md](docs/deployment.md#3-render-blueprint). **The application
has not been deployed publicly:** it is a portfolio project, demonstrated locally in demo mode.

## Known limitations

- Provider adapters are verified against mocked HTTP only. No paid provider calls have been made
  from this repository. Users verify their own keys after launch with **Test** in Settings.
- The demo benchmark measures the pipeline under a scripted model, not real research quality.
- Without Redis (local development), rate limiters count per process. Production requires Redis,
  where the limits are shared by all API replicas.
- The production CSP still allows inline styles (React style attributes cannot carry a nonce).
  Scripts need a per-request nonce, so every page is rendered on demand.
- Recovery granularity is a task or phase. An interrupted phase is re-executed.

## Future improvements

- Run the live-model benchmark with several providers and publish the results separately.
- KMS-backed key encryption.
- Model-assisted grounding checks (entailment) in addition to the lexical proxy.
- Postgres `LISTEN/NOTIFY` for lower-latency event streaming.
- Deploy a public demo instance.

## Project layout

```
apps/api        FastAPI + LangGraph backend, worker, migrations, tests
apps/web        Next.js frontend, unit tests, Playwright E2E
evaluations     benchmark dataset, fixture corpus, runner, committed results
docs            architecture, decisions, security, deployment, interview guide, status
```

## License

Released under the [MIT License](LICENSE).
