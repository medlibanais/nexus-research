# Security and threat model

Scope: the web app, API, research worker and their data stores, as implemented in this repository.
Every mitigation listed here is implemented. Where a test proves it, the test is named. Checks run
on 2026-12-02 are recorded in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## Assets

| Asset | Why it matters |
|-------|----------------|
| Users' provider API keys | Direct financial exposure; access to the user's provider account. |
| Research data (objectives, reports, sources, claims) | May be confidential to the user. |
| Sessions and accounts | Allow everything above. |
| Server encryption key (`NEXUS_ENCRYPTION_KEYS`) | Decrypts every saved provider key. |
| Infrastructure (database, internal network, cloud metadata) | Pivot targets for SSRF. |
| Budget and availability | Spending is real money on the user's account; workers are shared. |

## Trust boundaries

```mermaid
flowchart LR
    subgraph untrusted[Untrusted]
        browser[Browser / user input]
        webc[Retrieved web content,<br/>search results]
        llmout[Model outputs]
        custom[User-supplied provider<br/>base URLs]
    end
    subgraph trusted[Trusted]
        api[API]
        worker[Worker + agents]
        db[(PostgreSQL)]
        redis[(Redis)]
    end
    browser -- "cookie session + CSRF,<br/>validated JSON, size + rate limits" --> api
    webc -- "egress policy, size/type limits,<br/>injection filter, untrusted envelope" --> worker
    llmout -- "schema validation, citation validation,<br/>tool permissions" --> worker
    custom -- "URL validation, private-address denial" --> worker
    api --> db
    worker --> db
    api --> redis
    worker --> redis
```

Model outputs are treated as untrusted. They can be wrong, and retrieved content can steer them.

## Threats and mitigations

| Threat | Mitigations | Evidence |
|--------|-------------|----------|
| **API key exposure** | Saved keys use AES-256-GCM with AAD binding to user and config, plus versioned keys. Session-only keys are encrypted in Redis, with a TTL, and cleared on logout. Without a server key, no provider key is stored at all (no plaintext fallback). Responses carry only a masked hint (at most 4 characters). Keys are resolved at call time and never placed in workflow state, events or exports. | `test_credentials_are_masked_encrypted_and_deletable`, `test_encrypt_roundtrip_and_aad_binding`, `test_tampering_and_key_rotation`, `test_mask_secret_reveals_at_most_four_chars`, `test_redis_session_store_never_writes_plaintext_keys`, `test_exports_exclude_secrets_and_internal_config`, E2E `settings: keys are masked, never echoed…` |
| **Unauthorized research access** | Every run, provider and settings route requires an authenticated session. Run and provider lookups are always scoped by `user_id`. Errors do not reveal whether another user's resource exists. | `test_user_isolation` (every run and provider route), E2E `unauthenticated users are sent to sign in` |
| **Cross-user data leakage** | Owner-scoped queries in services; workers load runs by id with the owner's credentials only; exports and SSE go through the same ownership checks. | `test_user_isolation`, `test_sse_stream_and_replay` |
| **Session attacks** | HttpOnly, SameSite=Lax cookies (Secure in production). The session id is rotated on login, preventing fixation. A CSRF header token is required on every mutation. Passwords are hashed with Argon2, with a strength check. Login is rate-limited per IP and per account. | `test_session_cookie_flags_and_fixation`, `test_csrf_required_for_mutations`, `test_csrf_token_recoverable_after_page_reload`, `test_weak_password_and_duplicate_email`, `test_login_brute_force_is_rate_limited` |
| **Prompt injection (direct, via the objective)** | Trusted instructions appear only in system prompts. User input is serialised as JSON inside a `<research_data>` block whose `<` and `>` are escaped, so it cannot close the block. Outputs are schema-validated. | `app/agents/prompts.py`, `test_malformed_output_is_repaired` |
| **Indirect prompt injection (retrieved content)** | As above, plus: instruction-like sentences are removed from fetched content (a heuristic defence-in-depth layer), and tools are permitted per role in code, not by prompt. No agent can reach credentials, environment variables, a shell, configuration, other users' data, publishing or payments. Final reports are scanned for leaked instructions in the benchmark. | `test_prompt_injection_content_is_neutralised`, `test_injected_instructions_removed_but_content_kept`, the benchmark injection-leak metric (0 for both systems), `ROLE_TOOLS` in `app/tools/base.py` |
| **Malicious retrieved content** | Fetches are limited in size and content type and have a timeout. HTML is converted to text. Quotes are checked verbatim against the stored text, and claims are verified only against stored evidence. | `test_oversized_and_wrong_type_responses_rejected`, `test_quote_verification` |
| **SSRF** | Every outbound request (page fetches, custom provider endpoints) passes `app/net`. That module: <ul><li>accepts only http(s) URLs;</li><li>resolves DNS and denies private, loopback, link-local, CGNAT, multicast, reserved and metadata addresses (one bad record fails the whole request);</li><li>pins the validated IP for the connection while preserving Host and SNI, which prevents DNS rebinding;</li><li>re-validates every redirect.</li></ul> Local endpoints are allowed only through an explicit development allow-list, which production configuration rejects. | `test_non_public_addresses_rejected`, `test_dns_resolving_to_private_ip_is_denied`, `test_mixed_resolution_is_denied`, `test_pinned_transport_connects_to_validated_ip_with_original_host`, `test_dns_rebinding_cannot_switch_to_private_address`, `test_redirect_to_private_address_is_blocked`, `test_trusted_local_origin_allowed_only_when_configured`, `test_private_custom_endpoint_is_rejected`, E2E private-endpoint refusal |
| **Unsafe custom endpoints** | Same egress policy. Base URLs are validated per provider kind. A key is sent only to a validated endpoint. | as above |
| **XSS / unsafe Markdown rendering** | Reports are rendered with `react-markdown` and `skipHtml` (raw HTML is dropped). Links are rendered only for http(s) URLs. Citations are rendered by code. React escapes all text. The production CSP gives each page request a fresh nonce: only scripts carrying it run (`'strict-dynamic'`, no `'unsafe-inline'`, no `eval`), and `object-src 'none'`. The API sends a `default-src 'none'` CSP. | `apps/web/src/components/run-views.tsx`, `apps/web/src/proxy.ts`, `csp.test.ts`, E2E `production pages run under a nonce-based CSP without violations`, `test_docs_page_has_relaxed_csp_but_api_stays_strict` |
| **Malicious links** | Report links are validated against retrieved sources; unknown or unsafe links are removed. External links open with `rel="noopener noreferrer nofollow"`. Login `next=` redirects are restricted to same-site paths. | `test_fabricated_citation_is_stripped_and_triggers_revision`, E2E `open redirects are ignored after login` |
| **SQL injection** | Only SQLAlchemy expressions with bound parameters; no string-built SQL. | code review: `app/services`, `app/repositories` |
| **Resource exhaustion / excessive spending** | Every run has bounded limits on tasks, calls, searches, sources, characters, duration, revisions and optional tokens and cost. These are enforced before every model and tool call, and the run stops gracefully. A global concurrency bound applies to model calls. Cancellation is noticed within about 1 s. | `test_budget_exhaustion_stops_gracefully`, `test_revision_loop_is_bounded`, `test_cancellation_is_noticed_quickly_even_with_a_long_heartbeat` |
| **Denial of service** | Request body limit (256 KiB, returns 413), per-user API rate limit, login and registration limits (shared across replicas through Redis, with a local fallback rather than failing open), and bounded worker concurrency. Workers are separate from the API, so long jobs do not consume HTTP capacity. | `test_request_validation` (413), `test_login_brute_force_is_rate_limited`, `tests/unit/test_ratelimit.py` |
| **Spoofed client IPs** | uvicorn trusts `X-Forwarded-For` only from private-network proxies and takes the right-most untrusted address. A production edge proxy must append the client address (see deployment.md). | Verified manually against the compose stack (2026-12-02). |
| **Insecure logging** | structlog emits JSON, and a redaction processor masks sensitive keys and secret-shaped values (provider key prefixes, bearer tokens, long opaque strings). Event payloads go through the same redaction. Usage counters are exempt so they stay accurate. | `test_redaction_of_keys_and_values`, `test_scrub_bearer_and_google_keys`, `test_token_counters_are_not_redacted_but_token_secrets_are` |
| **Production-unsafe configuration** | When `NEXUS_ENVIRONMENT=production`, start-up guards refuse to boot unless: an encryption key is set, cookies are Secure, the database is PostgreSQL, no private endpoints are allowed, the worker is separate and Redis is configured. A blank value counts as unset. | `test_production_rejects_insecure_settings`, `test_production_accepts_secure_settings`, `test_blank_encryption_key_counts_as_unset` |
| **Error information leaks** | A uniform error envelope carries a request id. Unhandled exceptions return a generic 500 with no stack trace or internals. | `test_error_envelope_and_request_id` |
| **Dependency vulnerabilities** | Locked Python dependencies (`requirements.lock`) and `package-lock.json`. A CI job runs `pip-audit` and `npm audit` (non-blocking, so new advisories are reported without blocking unrelated work). | Run on 2026-12-02: `pip-audit -r requirements.lock` reported no known vulnerabilities; `npm audit` reported 0. |

## Prompt-injection residual risk

Prompt injection cannot be eliminated. A model can still be persuaded by retrieved text to state
something false, overweight a source, or phrase a conclusion in a way the source intended. The
design limits the **impact** of injection rather than trying to detect every attempt:

- agents have no capability worth hijacking: no credentials, shell, configuration access,
  publishing or cross-user data;
- citations and links are validated by code;
- claims are verified against stored evidence;
- the judge's hard failures force revision or a best-effort report with limitations.

The sentence filter is heuristic and will miss paraphrased instructions.

## Known limitations

- Rate limits are shared through Redis. While Redis is unreachable, each API replica falls back to
  its own count, so the effective limit is multiplied by the number of replicas. An edge proxy is
  needed for accurate client IPs.
- The production web CSP allows `'unsafe-inline'` styles, because React style attributes cannot
  carry a nonce. Inline styles cannot run code.
- The server can decrypt saved keys (it must, to run jobs unattended). For production, keep the
  encryption key in a secret manager and back it up separately. An external KMS is a possible
  improvement.
- Provider adapters are verified against mocked HTTP only. Live verification happens after launch
  with users' own keys (BYOK), starting with the connection test. `pytest -m live` remains opt-in.
- No third-party penetration test has been performed.

## Reporting

Report suspected vulnerabilities privately to the repository owner, not in public issues.
