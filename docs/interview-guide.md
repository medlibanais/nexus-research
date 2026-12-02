# Technical interview guide

A concise walkthrough of Nexus Research for technical discussions. Every statement describes the
code in this repository. The project has no production users or traffic, and the only benchmark
numbers are the committed demo results described below.

## The problem

Research questions with several sub-topics need many sources, careful attribution and honesty about
gaps. Single-pass LLM answers cover one angle and cite loosely. Nothing checks whether a citation
exists or supports the sentence it is attached to.

Nexus Research turns an objective into a plan and researches the parts in parallel. It verifies
claims against stored evidence, validates every citation in code, scores the report and revises it,
all within hard resource limits and using the user's own provider keys.

## Architecture in one minute

- **Web.** Next.js serves the UI and proxies `/api/*` to FastAPI on the same origin, so cookies stay
  first-party and no CORS is needed.
- **API.** Handles auth, validation, provider configuration and run creation, and streams events
  over SSE. Route handlers are thin; logic lives in `services/`.
- **Worker.** A separate process claims runs from the `research_runs` table, which doubles as the
  queue, and executes a LangGraph state machine.
- **Data.** PostgreSQL holds runs, plan, tasks, sources, evidence, claims, reports, evaluations,
  events and usage. Redis holds encrypted, TTL-bound session-only keys.

## Agent responsibilities

| Agent | Input → output | Guard rails |
|-------|----------------|-------------|
| Planner | objective → task DAG | Cycles, unknown dependencies and size are validated in code. An invalid plan is sent back to the planner with the problems; a plan that is still invalid fails the run with an explanation. |
| Research worker (one per task) | task → queries → search → fetch → evidence with quotes | Tools are allowed per role in code. Every call is budget-gated. Quotes are checked verbatim against the source text. |
| Analyst | task findings → cross-task analysis | Calculator only. |
| Verifier | claims + linked evidence → status per claim | No tools; uses only stored evidence. |
| Synthesizer | analysis + verified claims → report with `[S#]` citations | Citations and links validated; references rendered by code. |
| Judge | report → rubric scores (7 dimensions, pass ≥ 80) | Hard failures (fabricated citation, unsupported critical claim) override the score. |

## Parallel execution

When tasks have no unmet dependencies, `schedule` returns one LangGraph `Send` per ready task. They
run concurrently, bounded by `max_concurrent_workers` and a global model-call semaphore. Their
results merge through `Annotated` reducers, and control returns to `schedule`. Dependent tasks run
in later "waves". `test_independent_tasks_run_in_parallel` checks the timing, and
`test_dependent_task_waits_for_dependencies` checks the ordering.

## State management

- **Graph state** holds identifiers, task status and summaries, never credentials or clients.
  Services are injected through LangGraph's `Runtime` context.
- **Persistence.** Every node persists its results to relational tables as it goes, which is
  application-level checkpointing (ADR-0005).
- **Resume.** A resumed run enters the graph at `schedule` and rebuilds state from the database.

## Evaluation methodology

- **Online.** The judge scores each report, and the score drives revision.
- **Offline benchmark** (`evaluations/`):
  - The dataset has 8 objectives. Expected facts were written from the fixture corpus and frozen
    before any system ran.
  - Both systems are scored by the same deterministic evaluator on body text only, so methodology,
    references and notices are excluded.
  - Metrics: fact coverage, citation validity, cited and grounded sentence ratios, injection leaks,
    model calls, tokens, search requests and wall time.
  - Neither system's own judge is used. The tool and limit settings are identical for both.
- **Methodology guards:**
  - The mock handlers were frozen before the run. The one change made to the baseline handler
    (removing its 6-source cap, so both systems share the source budget) is disclosed in the results.
  - A scorer bug found in a pre-run trial was fixed identically for both systems and disclosed.
  - Determinism was checked by running twice: all non-timing metrics were identical apart from
    ±3 tokens.

## Baseline comparison: what the numbers say

In demo mode the multi-agent system covers more expected facts: 0.51 against 0.35 on average,
higher in 5 of 8 cases. The rest of the comparison is less flattering:

- it uses about 7x the model calls, 15x the tokens and 9x the wall time;
- its report bodies are 2.3x longer, so part of the coverage gain may be length;
- the baseline cites a slightly larger share of its sentences, and grounds them better (1.00 against
  0.93).

Citation validity is 1.0 for both, because the same validation runs on both outputs. Since the model
is scripted, these numbers show pipeline behaviour, not model quality. The opt-in live-model mode
exists for real comparisons; it has not been run here.

## Failure recovery

| Failure | Behaviour | Test |
|---------|-----------|------|
| Worker crash | The lease expires and another worker claims the run. Completed tasks are restored, not re-run. | `test_crashed_worker_run_is_recovered_and_reuses_completed_tasks` |
| Zombie worker | Writes are fenced by `lease_version`. The stale worker gets `LeaseLost` and stops. | `test_stale_worker_writes_are_fenced` |
| Duplicate claims | A CAS claim that requires a free lease: of 5 concurrent claimers, exactly 1 wins. | `test_duplicate_delivery_only_one_worker_claims` |
| Crash loop | After `job_max_attempts`, the run fails with partial results kept. | `test_run_interrupted_too_often_is_failed_with_partials` |
| Provider 429 or timeout | Retried with backoff, then the configured fallback model is used. | `test_rate_limit_is_retried` |
| Bad structured output | Schema validation errors are sent back to the model for one repair round; if the output is still invalid, the step fails with a malformed-output error. | `test_malformed_output_is_repaired` |
| Authentication error | The run fails fast with an actionable message; the error is not retried. | `test_authentication_error_fails_run_with_actionable_message` |
| One task fails | The other tasks continue, and the report lists the gap. | `test_worker_failure_preserves_other_results` |
| Budget exhausted | A graceful stop with a partial report, status `completed_with_limitations`. | `test_budget_exhaustion_stops_gracefully` |
| SIGTERM | The worker stops claiming, gives active runs a grace period, then releases leases. | `test_graceful_shutdown_releases_lease`; manual `docker compose stop worker` |

## Security model

- **Credentials.** AES-GCM with AAD binding and key rotation. Never echoed. Never in state, logs,
  events or exports. No plaintext fallback in Redis.
- **Untrusted content.** All retrieved and user content goes inside an escaped JSON envelope,
  instruction-like sentences are filtered out, and tool permissions are enforced in code.
- **Egress.** DNS is validated and the IP pinned, redirects are re-validated, and private and
  metadata addresses are denied.
- **Web.** Cookie sessions with CSRF tokens, Argon2 hashing and rate limits. Strict CSP and
  security headers, and Markdown rendered without raw HTML.
- **Residual risk.** Prompt injection is mitigated by limiting impact, not by detection. See
  `docs/security.md`.

## Scalability

- **API and workers** scale horizontally and independently. Claims are atomic, so adding workers
  needs no coordination.
- **Main bottlenecks** are provider rate limits and per-user budgets, not CPU.
- **Database load** comes from the queue poll, the SSE poll (0.5 s per open stream) and event
  writes. Next steps would be `LISTEN/NOTIFY` (or `SKIP LOCKED`) and a shared rate-limit store.

## Known limitations

- Adapters are tested against mocked HTTP only; live tests are opt-in and have not been run.
- The lexical grounding metric is a proxy, not entailment.
- Recovery granularity is a task or phase, not a single call.
- Rate limits fall back to per-replica counting while Redis is down. The production CSP allows
  inline styles, but scripts need a per-request nonce.

## Questions an interviewer might ask

**Why multi-agent instead of one agent with tools?**
To make coverage, verification and judging explicit, testable steps, and to research sub-topics in
parallel. The cost is real: the benchmark shows about 7x the model calls and a longer wall time. The
baseline exists to keep this honest.

**How do you stop the model from inventing citations?**
The model only ever sees source handles. Code removes any citation to a handle that was not
retrieved and any unknown link, records the removal, and the judge treats it as a hard failure. The
reference list is generated from stored sources.

**What happens if a worker dies mid-run?**
Its lease expires and another worker claims the run with a CAS on `lease_version`. Completed tasks
and evidence are restored from the database, and only unfinished work runs again. Any late write
from the old worker is rejected by the fence.

**Why SSE and not WebSockets?**
Updates flow one way, from server to browser. SSE proxies easily, reconnects automatically, and
`Last-Event-ID` plus persisted, sequenced events gives exact replay.

**Why not LangGraph's checkpointer?**
The core package only ships an in-memory saver. The relational state is needed anyway for the UI,
exports and history, so it doubles as the checkpoint. The trade-off is coarser recovery granularity.

**How do you keep user API keys safe from prompt injection?**
Agents have no access to keys or environment variables. Keys are resolved inside the provider call.
Agents also cannot call arbitrary URLs: fetches go through the egress policy, and custom endpoints
are validated.

**How do you bound cost?**
Each run carries `RunLimits`, checked before every model and tool call, with part of the call budget
reserved for the final phases. A limit stops the run gracefully with a partial report.

**How would you evaluate it with real models?**
Use the live-model mode, which runs the same frozen dataset and corpus with your model for both
systems. Run it several times because outputs are not deterministic, and report variance. Add
entailment-based grounding and human spot checks.

**What would you change for production at scale?**
- A shared rate-limit store and a KMS for the encryption key.
- Nonce-based CSP.
- `LISTEN/NOTIFY` for events.
- Per-tenant quotas.
- OpenTelemetry tracing across the API, worker and providers.
