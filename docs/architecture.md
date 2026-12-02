# Architecture

Diagrams are Mermaid and describe the code as implemented. File references point to the modules
that implement each part. Decisions behind the design are in [`docs/decisions`](decisions/).

## 1. System context

```mermaid
flowchart LR
    user([Researcher<br/>browser])
    subgraph nexus[Nexus Research]
        web[Web UI<br/>Next.js]
        api[API<br/>FastAPI]
        worker[Research worker<br/>LangGraph]
        db[(PostgreSQL)]
        redis[(Redis<br/>session keys, rate limits)]
    end
    llm[LLM providers<br/>OpenAI · Anthropic · Gemini ·<br/>OpenAI-compatible · mock]
    search[Search APIs<br/>Tavily · Brave · fixture corpus]
    webpages[Public web pages]

    user -- HTTPS, cookie session --> web
    web -- /api/* same-origin proxy --> api
    api --> db
    api --> redis
    worker --> db
    worker --> redis
    worker -- user's own API key --> llm
    worker -- user's own API key --> search
    worker -- SSRF-safe fetch --> webpages
    api -- connection tests / model lists --> llm
```

The user brings their own provider keys (BYOK). Without any key the product still works end to end
in a clearly labelled demo mode (mock model + synthetic fixture corpus).

## 2. Components

```mermaid
flowchart TB
    subgraph web[apps/web]
        pages[Pages: research, workspace, history,<br/>settings, benchmarks]
        uselive[useRun hook<br/>REST + EventSource]
    end
    subgraph api[apps/api/app]
        routes[api/v1 routers<br/>thin: validation + auth]
        services[services/<br/>research · providers · credentials · exports]
        auth[auth/<br/>sessions · CSRF · argon2]
        orch[orchestration/<br/>graph · budget · events · task_graph · lifecycle]
        agents[agents/<br/>planner · researcher · analyst ·<br/>verifier · synthesizer · judge]
        tools[tools/<br/>web_search · fetch_page · calculator]
        evidence[evidence/<br/>store · citations · normalize]
        providers[providers/<br/>LLMProvider adapters · LLMClient]
        net[net/<br/>egress policy · IP pinning]
        workers[workers/<br/>runner: claim · lease · heartbeat<br/>executor: run graph]
        evaluation[evaluation/<br/>rubric · baseline · benchmark]
        models[models/ + migrations/]
    end
    pages --> routes
    uselive --> routes
    routes --> services
    routes --> auth
    services --> models
    workers --> orch
    orch --> agents
    agents --> providers
    agents --> tools
    agents --> evidence
    tools --> net
    providers --> net
    evaluation --> agents
```

Business logic lives in `services/`, `orchestration/` and `agents/`; route handlers only validate,
authorize and delegate. Agents depend on `LLMClient` (`app/providers/client.py`) and never on a
concrete provider.

## 3. Multi-agent workflow (LangGraph state machine)

Derived from the edges in `app/orchestration/graph.py`.

```mermaid
stateDiagram-v2
    [*] --> plan: new run
    [*] --> schedule: resumed run (plan already persisted)
    plan --> schedule
    schedule --> research_task: ready tasks (parallel fan-out via Send)
    research_task --> schedule: dependency waves
    schedule --> analyze: all tasks done
    analyze --> verify
    verify --> synthesize
    synthesize --> evaluate
    analyze --> finalize: stop (cancel / budget / failure)
    verify --> finalize: stop
    synthesize --> finalize: stop
    evaluate --> finalize: passed, or revision budget used up
    evaluate --> revise: below threshold or hard failure
    revise --> schedule: targeted follow-up research
    revise --> synthesize: rewrite only
    finalize --> [*]
```

| Agent | Module | Responsibility |
|-------|--------|----------------|
| Planner | `agents/planner.py` | Objective → task DAG (questions, dependencies, priorities); plan validated for cycles, unknown dependencies and size, repaired or re-planned if invalid. |
| Research workers | `agents/researcher.py` | One per task, run in parallel: query generation, search, fetch, evidence extraction with verbatim quotes. Tools limited per role. |
| Analyst | `agents/analyst.py` | Cross-task synthesis of findings, contradictions and gaps. |
| Verifier | `agents/verifier.py` | Claim-by-claim status (supported, partially supported, contradicted, insufficient evidence) against stored evidence; quotes checked against source text. |
| Synthesizer | `agents/synthesizer.py` | Report with inline `[S#]` citations; citations validated, unknown handles and unsafe links removed. |
| Judge | `agents/judge.py` + `evaluation/rubric.py` | Rubric scoring (7 weighted dimensions, pass ≥ 80) with hard failures (fabricated citation, unsupported critical claim) that override the score. |
| Revision | `graph.py: revise_node` | Bounded rounds of targeted research or rewriting; ends in a final or best-effort report. |

## 4. Research execution sequence

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant W as Web (Next.js)
    participant A as API
    participant DB as PostgreSQL
    participant K as Worker
    participant P as LLM / search providers

    B->>W: POST /api/v1/runs (objective, depth)
    W->>A: proxied request (cookie + X-CSRF-Token)
    A->>A: validate routing, credentials, limits; decide mode (demo / live)
    A->>DB: insert research_run (status=queued)
    A-->>B: 201 run
    B->>A: GET /runs/{id}/events/stream (SSE, Last-Event-ID)
    loop every poll interval
        K->>DB: claim (compare-and-swap on lease_version, free lease only)
    end
    K->>DB: status=planning, events, plan, tasks
    par parallel research tasks
        K->>P: search / fetch / model calls (budget-gated)
        K->>DB: sources, evidence, task results, events
    end
    K->>P: analysis, verification, synthesis, judge
    K->>DB: claims, report, evaluation, usage, events
    loop heartbeat + cancel poll
        K->>DB: renew lease (fenced by lease_version), check cancel_requested
    end
    A->>DB: read new events (seq > last)
    A-->>B: SSE events (id = seq)
    K->>DB: status=completed, final report
    A-->>B: run.completed
```

If the worker dies, its lease expires and another worker claims the run; completed tasks and stored
evidence are restored from the database instead of being re-run (application-level checkpointing,
[ADR-0005](decisions/0005-state-recovery.md)).

## 5. Data model

```mermaid
erDiagram
    users ||--o{ auth_sessions : has
    users ||--|| user_settings : has
    users ||--o{ provider_configs : owns
    provider_configs ||--o| stored_credentials : "encrypted key"
    users ||--o{ research_runs : owns
    research_runs ||--o| research_plans : has
    research_runs ||--o{ research_tasks : has
    research_tasks ||--o{ task_dependencies : "depends on"
    research_runs ||--o{ research_events : emits
    research_runs ||--o{ sources : retrieved
    sources ||--o{ evidence_items : yields
    research_runs ||--o{ claims : asserts
    claims ||--o{ claim_evidence : "supported by"
    evidence_items ||--o{ claim_evidence : supports
    research_runs ||--o{ reports : produces
    reports ||--o{ evaluations : "scored by"
    research_runs ||--o{ usage_records : meters
```

`research_runs` doubles as the job queue (status, lease owner, lease expiry, `lease_version`,
attempt count, `cancel_requested`). Every child table cascades on delete, so deleting a run or a user
removes all derived data. Timestamps use the `UTCDateTime` type (tz-aware UTC on every backend).

## 6. Provider abstraction

```mermaid
classDiagram
    class LLMProvider {
        <<abstract>>
        +capabilities(model) ProviderCapabilities
        +generate(GenerationRequest) GenerationResult
        +stream(GenerationRequest) AsyncIterator~str~
        +list_models() list~ModelInfo~
        +test_connection(model) str
    }
    class OpenAICompatibleProvider {
        OpenAI and any OpenAI-compatible endpoint
    }
    class AnthropicProvider
    class GeminiProvider
    class MockProvider
    LLMProvider <|-- AnthropicProvider
    LLMProvider <|-- GeminiProvider
    LLMProvider <|-- OpenAICompatibleProvider
    LLMProvider <|-- MockProvider

    class LLMClient {
        +role
        +primary: ModelTarget
        +fallbacks: ModelTarget[]
        +structured(system, user, schema, purpose) T
        +text(...)
    }
    class ProviderFactory {
        +llm(kind, api_key, base_url, params) LLMProvider
        +search(kind, api_key) SearchBackend
    }
    class SearchBackend {
        <<abstract>>
        +search(query, max_results) SearchHit[]
    }
    SearchBackend <|-- TavilySearch
    SearchBackend <|-- BraveSearch
    SearchBackend <|-- FixtureSearch
    LLMClient --> LLMProvider : calls with retries, fallback,\nstructured-output repair, budget gate
    ProviderFactory ..> LLMProvider : creates
    ProviderFactory ..> SearchBackend : creates
```

Provider errors are normalised to one `ErrorKind` set (transient, rate limited, authentication,
invalid config, unsupported, malformed output, timeout, context length, content filtered, budget
exhausted, permanent; only transient, rate-limited and timeout errors are retried) so retry and fallback policy is provider-independent. Structured
output uses native JSON-schema/tool support where the provider offers it, otherwise JSON-in-text with
validation and a bounded repair round. Model routing is per role (planner, researcher, analyst,
verifier, synthesizer, judge) with a default and up to two fallbacks.

## 7. Credential handling

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant A as API
    participant C as CredentialService
    participant DB as PostgreSQL
    participant R as Redis
    participant K as Worker
    participant P as Provider

    B->>A: PUT /providers/{id}/credential {api_key, mode} (CSRF)
    A->>C: set_credential
    alt mode = saved
        C->>DB: AES-256-GCM(key, AAD = saved:user:config), key version
    else mode = session
        C->>R: AES-256-GCM(key, AAD = session:user:config), TTL ≤ login session
    end
    A-->>B: masked hint only (last 4 characters)
    Note over A,B: the key is never returned, logged, put in events,<br/>workflow state, exports or error messages
    K->>C: resolve(config) at call time
    C-->>K: plaintext key in memory only
    K->>P: request with key in header
    B->>A: POST /auth/logout
    A->>R: delete the user's session keys
```

Without `NEXUS_ENCRYPTION_KEYS` no provider key can be stored at all (saved or session-only with a
separate worker); demo mode still works.

## 8. Deployment architecture

```mermaid
flowchart LR
    internet([Internet]) -- HTTPS --> lb[Load balancer / platform edge<br/>TLS, appends X-Forwarded-For]
    lb --> web1[web 1..n<br/>nexus-web image]
    web1 -- /api/* --> api1[api 1..n<br/>nexus-api image]
    subgraph private[Private network]
        api1
        worker1[worker 1..n<br/>nexus-api image<br/>python -m app.workers]
        pg[(Managed PostgreSQL<br/>backups + PITR)]
        rd[(Managed Redis<br/>no persistence)]
        mig[migrate job<br/>alembic upgrade head]
    end
    api1 --> pg
    api1 --> rd
    worker1 --> pg
    worker1 --> rd
    mig --> pg
    worker1 -- egress HTTPS only --> ext[LLM / search providers,<br/>public web]
    secrets[[Secret manager<br/>encryption keys, DB URL]] -.-> api1
    secrets -.-> worker1
```

Locally the same topology runs under Docker Compose (`docker-compose.yml`). See
[deployment.md](deployment.md).
