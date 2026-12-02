# CLAUDE.md — Nexus Research

Autonomous multi-agent research platform. The authoritative requirements are in `MASTER_SPEC.md`;
live progress, decisions, and verified test results are in `docs/IMPLEMENTATION_STATUS.md`.
Read both before starting work, and update the status doc after each milestone.

## Layout
- `apps/api` — FastAPI + LangGraph backend (Python 3.12+). Venv at `apps/api/.venv`.
- `apps/web` — Next.js (TypeScript, Tailwind) frontend.
- `evaluations/` — benchmark datasets, fixture corpus, runners, committed results.
- `docs/` — architecture, ADRs (`docs/decisions`), security, deployment.

## Commands (run from `apps/api`)
- Tests: `.venv/Scripts/python -m pytest` (Windows) / `.venv/bin/python -m pytest`
- Lint: `.venv/Scripts/python -m ruff check app tests` and `ruff format --check app tests`
- Types: `.venv/Scripts/python -m mypy app`
- Migrations: `.venv/Scripts/python -m alembic upgrade head`
- Dev API: `.venv/Scripts/python -m uvicorn app.main:app --reload`
- Worker: `.venv/Scripts/python -m app.workers`

## Commands (run from `apps/web`)
- `npm run dev`, `npm run build`, `npm run lint`, `npm run typecheck`, `npm test`

## Rules
- BYOK: never hardcode a provider or key. Agents depend on `app.providers.base.LLMClient` only.
- Credentials never enter workflow state, logs, events, exports or API responses (masked only).
- All retrieved content is untrusted: wrap it in the untrusted-data envelope (`app.agents.prompts`).
- Business logic lives in `services/`, `orchestration/`, `agents/` — not in route handlers.
- Mock/demo output must always be labeled as such (`run.mode == "demo"`).
- Tests use the deterministic mock provider + fixture search. No paid API calls in CI.
- Commits: conventional prefixes (`feat:`, `fix:`, `test:`, `docs:` …). No co-author trailers. Never push without approval.
- Never claim a check passed unless it was actually run; record real outcomes in the status doc.
