# ADR-0010: Container-based, provider-neutral deployment

**Status:** accepted

## Context
The system has three long-running processes (web, API, worker) plus PostgreSQL and Redis. It must
start locally with one command and deploy to any common cloud without code changes.

## Decision
- **Two images,** both multi-stage, non-root and health-checked:
  - the API image, which also runs the worker and the one-shot migration job;
  - the Next.js standalone web image.
- **Same-origin proxy.** The browser talks only to the web origin, which proxies `/api/*` to the API.
  The session cookie stays first-party (SameSite=Lax, HttpOnly) and no CORS is needed.
- **Environments.** Docker Compose wires the local stack. Production uses the same images behind a
  TLS-terminating load balancer, with managed PostgreSQL and Redis.

## Alternatives
- **Serverless functions for the API and worker:** request-scoped lifetimes conflict with
  minutes-long runs and leases.
- **Kubernetes manifests as the primary path:** more moving parts than this scale needs. The images
  run on Kubernetes unchanged.

## Trade-offs
- The web image fixes the API origin at build time, because Next.js compiles rewrites.
- Rate limits are shared through Redis. They fall back to per-replica counting while Redis is
  unreachable.
- A nonce-based CSP makes every page render per request, so HTML cannot be cached at the edge.
- Client IPs come from `X-Forwarded-For`, so an edge proxy must append the real address.

## Consequences
`docker compose up --build` was verified end to end locally. No public deployment exists. The
remaining manual steps are listed in `docs/deployment.md`.
