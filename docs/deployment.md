# Deployment

This guide covers the local Docker stack (verified) and a recommended, provider-neutral path to a
public cloud deployment (prepared, **not performed**: no cloud resources have been created and the
application is not publicly deployed).

## 1. Local stack (Docker Compose)

```bash
cp .env.example .env          # local defaults; nothing in it is a real secret
docker compose up --build     # http://localhost:3000
```

Verified on 2026-12-02 (Docker 29.8, Windows 11): all six services start in dependency order, the API
and web health checks turn healthy, migrations run once and exit 0, a quick demo run created through
the web proxy is executed by the separate worker container and streams its events over SSE, and
`docker compose stop worker` triggers the worker's graceful shutdown.

| Service    | Image                         | Role |
|------------|-------------------------------|------|
| `postgres` | `postgres:16-alpine`          | Application database (volume `pgdata`). |
| `redis`    | `redis:7-alpine`              | Session-only provider keys, encrypted, TTL-bound. Persistence disabled. |
| `migrate`  | `nexus-research-api:local`    | One-shot `alembic upgrade head`; API and worker start only after it succeeds. |
| `api`      | `nexus-research-api:local`    | FastAPI (uvicorn). Not published to the host; reached through the web proxy. |
| `worker`   | `nexus-research-api:local`    | `python -m app.workers`: claims and executes research runs. Scale with `--scale worker=N`. |
| `web`      | `nexus-research-web:local`    | Next.js standalone server; proxies `/api/*` to `api:8000`. Published on `NEXUS_WEB_PORT`. |

**Demo mode without credentials.** With `NEXUS_ENCRYPTION_KEYS` empty the stack starts and research
runs with the deterministic mock model and the fixture corpus (clearly labelled as demonstration
output). To use real providers, generate an encryption key (see `.env.example`), put it in `.env` and
`docker compose up -d` again. Without a key the API refuses to store any provider key, saved or
session-only, rather than storing it unencrypted.

**Local model server (e.g. Ollama on the host).** Set `NEXUS_ALLOW_PRIVATE_PROVIDER_ENDPOINTS=true`
and `NEXUS_TRUSTED_LOCAL_ENDPOINTS=http://host.docker.internal:11434` in `.env` (development only;
production configuration rejects both).

**Development vs production settings.** `docker-compose.yml` runs with
`NEXUS_ENVIRONMENT=development` and `NEXUS_COOKIE_SECURE=false` because it is served over plain HTTP
on localhost. Setting `NEXUS_ENVIRONMENT=production` activates start-up guards
(`app/core/config.py`) that refuse to boot unless: an encryption key is set, cookies are `Secure`,
the database is PostgreSQL, no private provider endpoints are allowed, the worker runs as a separate
process and Redis is configured.

Useful commands:

```bash
docker compose ps                         # health
docker compose logs -f worker             # structured JSON logs
docker compose up -d --scale worker=3     # more workers (claims are compare-and-swap, leases fence writes)
docker compose down                       # stop (keeps the database volume)
docker compose down -v                    # stop and DELETE the database volume
```

### Updating the dependency lock

`apps/api/requirements.lock` pins every runtime dependency for Linux / Python 3.13 and is what the
image and CI install. It contains Linux-only packages (for example `uvloop`), so do not use it for
Windows or macOS development installs; use `pip install -e ".[dev]"` there. Regenerate it after changing `pyproject.toml` dependencies:

```bash
cd apps/api
docker run --rm -v "$PWD/pyproject.toml:/src/pyproject.toml:ro" python:3.13-slim sh -c \
  "mkdir -p /tmp/p/app && cp /src/pyproject.toml /tmp/p/ && touch /tmp/p/app/__init__.py && \
   pip install -q /tmp/p >/dev/null && pip freeze --exclude nexus-research-api" > requirements.lock.new
# review the diff, restore the two header comment lines, then replace requirements.lock
```

## 2. Recommended cloud architecture

Any container platform with managed PostgreSQL works (for example a managed container service plus a
managed database on AWS, GCP, Azure, Fly.io, Render or Railway). No provider-specific code exists.

```
           HTTPS (TLS terminated at the load balancer / platform edge)
 browser ───────────────► web (Next.js, 1..n)  ──/api/*──►  api (FastAPI, 1..n)  ──► PostgreSQL (managed)
                                                              │                         ▲
                                                              └──► Redis (managed, no persistence)
                                                worker (1..n) ──────────────────────────┘
                                                   │  outbound HTTPS only: LLM providers, search APIs, fetched pages
```

Required infrastructure:

- **Container runtime** for three processes built from two images: `web`, `api`, `worker` (same image
  as `api`, command `python -m app.workers`). Workers must be long-running (not request-scoped
  serverless functions): a research run can take minutes.
- **Managed PostgreSQL 16+** with automated backups.
- **Managed Redis** with persistence disabled (it only holds TTL-bound, encrypted session keys).
- **TLS** at the load balancer / platform edge, HSTS enabled (the API adds HSTS when
  `NEXUS_COOKIE_SECURE=true`).
- **Secret store** (the platform's secret manager) for `NEXUS_ENCRYPTION_KEYS` and the database URL.

### Environment variables (production)

| Variable | Service | Notes |
|----------|---------|-------|
| `NEXUS_ENVIRONMENT=production` | api, worker | Enables the start-up guards listed above. |
| `NEXUS_DATABASE_URL` | api, worker, migrate | `postgresql+asyncpg://user:pass@host:5432/db` (secret). Use TLS to the database where offered. |
| `NEXUS_REDIS_URL` | api, worker | `rediss://…` where available. |
| `NEXUS_ENCRYPTION_KEYS` | api, worker | Secret. `v1:<base64 32 bytes>`; rotate by prepending `v2:…`. Losing it makes saved keys unrecoverable (users re-enter them). |
| `NEXUS_COOKIE_SECURE=true` | api | Required in production. |
| `NEXUS_EMBEDDED_WORKER=false` | api | Required in production (workers are separate). |
| `NEXUS_CORS_ORIGINS` | api | Only needed if the browser calls the API directly; the default deployment is same-origin through the web proxy. |
| `NEXUS_REGISTRATION_ENABLED` | api | Set `false` to close sign-ups. |
| `FORWARDED_ALLOW_IPS` | api | CIDRs of trusted proxies (default: private ranges). See "Client IPs". |
| `NEXUS_WORKER_MAX_CONCURRENT_RUNS`, `NEXUS_GLOBAL_MAX_CONCURRENT_LLM_CALLS` | worker | Concurrency bounds per worker. |
| `NEXUS_API_ORIGIN` | web (**build arg**) | URL the web server proxies `/api/*` to, e.g. the API's internal address. Next.js compiles rewrites at build time: rebuild the web image to change it. |
| `NEXUS_API_HOSTPORT` | web (**build arg**) | Alternative to `NEXUS_API_ORIGIN`: the API's private `host:port`, proxied over `http://`. Wins when set. Used by the Render Blueprint. |

### Deployment sequence

1. Create the database, Redis and secrets; generate `NEXUS_ENCRYPTION_KEYS`.
2. Build and push images: `docker build -f apps/api/Dockerfile -t <registry>/nexus-api:<sha> .` and
   `docker build --build-arg NEXUS_API_ORIGIN=<internal api url> -t <registry>/nexus-web:<sha> apps/web`.
3. Run migrations as a one-off task with the API image: `alembic upgrade head`.
4. Deploy `api` (health check `GET /api/v1/health/ready`, liveness `/api/v1/health/live`), then
   `worker`, then `web` (health check `GET /login`).
5. Point the domain at the load balancer, enable TLS (platform-managed certificate), then verify:
   register, add a provider key, run a quick research job, watch it stream.

### Migration strategy

Migrations are Alembic revisions in `apps/api/migrations/versions`, run as a separate step before new
application code starts. CI applies every migration to PostgreSQL, runs `alembic check` (models and
migrations must not drift), downgrades to base and upgrades again. Write migrations to be backward
compatible with the previous release (expand → deploy → contract) so a rollback of application code
does not require a schema rollback.

### Client IPs, rate limits and the web proxy

Login and registration rate limits are keyed on the client IP (plus the account for logins). uvicorn
takes the client IP from `X-Forwarded-For`, using the right-most address that is not a trusted proxy;
the image trusts only private ranges (`FORWARDED_ALLOW_IPS`). The Next.js proxy forwards the header
unchanged, so the edge load balancer **must** append the real client address to `X-Forwarded-For`
(standard behaviour for cloud load balancers). Verified locally: a client-supplied left-most entry is
ignored when a proxy appends the real address. Without such an edge proxy (e.g. the local compose
stack) all browser traffic appears to come from the web container, so the per-IP limits are shared;
the per-account login limit still applies.

### Outbound network restrictions

Workers and the API make outbound requests to LLM providers, search APIs and the pages being
researched. The application already blocks private, loopback, link-local, CGNAT and cloud metadata
addresses and pins the validated IP per request (`app/net`). As defence in depth, use the platform's
egress controls to deny the metadata endpoint and internal networks from the `worker` and `api`
containers, and allow only outbound HTTPS (443) to the internet.

### Monitoring

- Health: `/api/v1/health/live` (process) and `/api/v1/health/ready` (database reachable).
- Logs: one JSON object per line (structlog) with `request_id`, `run_id`, `component`; credentials are
  redacted by a logging processor. Ship stdout to the platform's log service.
- Alert on: readiness failures, runs stuck in `running` with expired leases (the worker recovers them
  automatically; repeated recovery indicates crashes), elevated `failed` runs, database storage.
- Per-run usage (model calls, tokens, estimated cost, search requests) is stored in
  `research_runs.usage` and `usage_records`.

### Backups

- Enable automated daily backups and point-in-time recovery on the managed PostgreSQL instance; test a
  restore before relying on it.
- Back up `NEXUS_ENCRYPTION_KEYS` separately in the secret manager: a database backup without the key
  cannot decrypt saved provider keys (by design).
- Redis needs no backup.

### Rollback

1. Redeploy the previous image tags for `web`, `api` and `worker` (images are tagged by git SHA).
2. Workers release leases on SIGTERM; in-flight runs are resumed by the next worker from their last
   completed task.
3. Schema rollbacks (`alembic downgrade <rev>`) are a last resort; prefer forward fixes because
   downgrades can drop data.

### Expected operational limitations

- Research runs are long and model-bound; throughput scales with workers and with provider rate
  limits, not with API replicas.
- Rate limits are stored in Redis and shared by all API replicas. If Redis is unreachable, each
  replica falls back to counting on its own until it recovers.
- Pages are rendered per request because the CSP uses a fresh nonce each time, so HTML is not
  cached at the edge. Static assets under `/_next/static` still are.
- Session-only keys live for at most `NEXUS_SESSION_CREDENTIAL_TTL_MINUTES` and are cleared on logout.
- SSE connections are long-lived: configure load balancer idle timeouts of at least 5 minutes (the
  client reconnects and replays missed events via `Last-Event-ID` regardless).

### Potential infrastructure costs (order of magnitude, verify current pricing)

A small deployment (one small instance each for web, api and worker, the smallest managed PostgreSQL
and Redis tiers) typically falls in the range of tens of US dollars per month on mainstream platforms;
free tiers can host a demo. **LLM and search API usage is billed to each user's own provider account
(BYOK)**, not to the operator, and is bounded per run by the depth presets (model calls, tokens,
search requests, sources, time).

### Remaining manual steps for a real deployment

Choosing a platform, creating the account and paid resources, configuring DNS and TLS, setting secrets
and running the deployment sequence above. These require the owner's credentials and approval and
have not been done. For Render, the repository's Blueprint does most of this: see section 3.

## 3. Render (Blueprint)

> Not applied: Nexus Research is a portfolio project and no public deployment is planned. This
> section documents how to deploy it if that changes.

`render.yaml` at the repository root defines the whole stack:

| Resource | Render type | Notes |
|----------|-------------|-------|
| `nexus-web` | web service (Docker) | Public. Health check `/login`. Built with `NEXUS_API_HOSTPORT` set to the API's private address. |
| `nexus-api` | private service (Docker) | Not reachable from the internet. Runs `alembic upgrade head` as its pre-deploy command. |
| `nexus-worker` | background worker (Docker) | Same image as the API, command `python -m app.workers`. |
| `nexus-db` | PostgreSQL 16 | Private network only. |
| `nexus-redis` | Key Value | Private network only, `noeviction`. |

The shared env group `nexus-backend` holds the production settings. It also holds
`NEXUS_ENCRYPTION_KEYS`, which Render generates once (a base64 256-bit key, read as version `v1`).
The API reads Render's `postgresql://` connection string through asyncpg.

**Deploy**
1. In the Render Dashboard choose **New → Blueprint** and select this repository and branch.
2. Review the resources and plans (paid starter tiers), then apply. Render builds both images, runs
   the migration and starts the services.
3. Open the `nexus-web` URL, register, and run a demo research job to check the stack. Add real
   provider keys under **Settings → Providers**.
4. Optional: add a custom domain to `nexus-web`. Render issues the TLS certificate.

**Before going public**
- Sign-ups are open (`NEXUS_REGISTRATION_ENABLED=true`). Set it to `false` in the env group for a
  private instance.
- Never edit or delete `NEXUS_ENCRYPTION_KEYS`: saved provider keys could no longer be decrypted.
  To rotate, prepend `v2:<new key>,` to the value.
- Real provider calls start with users' own keys. Watch the first connection tests in Settings and
  the API logs for provider errors: no adapter has been run against a live provider before launch.
- After the first deploy, check that the login rate limit sees real client IPs (see "Client IPs"
  above). The Render edge must append the client address to `X-Forwarded-For` before it reaches the
  private network.

**What was verified (2026-12-02)**
- `render.yaml` validates against Render's published Blueprint JSON schema
  (`render.com/schema/render.yaml.json`), and the schema rejects deliberate mistakes.
- The Render-style configuration was run locally:
  - PostgreSQL 16 and Redis 7, with a `postgresql://` URL, a bare generated key and production
    guards on;
  - the pre-deploy migration, then the API on its own port and a separate worker;
  - the web standalone server built with `NEXUS_API_HOSTPORT` and serving on `PORT=10000`.
  In a browser, sign-up worked, a demo run was claimed by the separate worker and completed, the
  session cookie was `Secure`, and there were no CSP violations.
- **Not verified:** an actual deployment on Render. No Render account or API key was available.
