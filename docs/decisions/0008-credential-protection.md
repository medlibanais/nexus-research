# ADR-0008: Protection of user credentials

**Status:** accepted

## Context
Users entrust provider API keys that can incur cost. Background workers must be able to use the
keys, yet the keys must never appear in logs, events, workflow state, exports, error messages or API
responses.

## Decision
- **Two storage modes:**
  - *Saved* keys are stored in `stored_credentials`, encrypted with AES-256-GCM. The AAD binds each
    ciphertext to its user and provider config, and versioned keys allow rotation.
  - *Session-only* keys expire with the login session or a TTL and are cleared on logout. With the
    embedded worker they are held in process memory; with separate workers they are encrypted with
    AES-GCM in Redis, which runs without persistence.
- **No plaintext fallback.** Without a server encryption key, no provider key can be stored. Demo
  mode still works.
- **Display.** Responses carry only a masked hint. Key inputs are password fields, cleared after
  submit.
- **Use.** Keys are resolved at call time inside the provider call and never placed in graph state.
- **Logs.** A logging processor redacts known secret fields and secret-looking values.
- **Egress.** Custom base URLs must pass the egress policy, so a key cannot be sent to an internal
  service. Private, loopback and metadata addresses are refused unless explicitly allow-listed, which
  is development-only.

## Alternatives
- **Keys held by the browser and sent with each request:** background runs could not continue with
  the tab closed.
- **External KMS or Vault:** stronger key custody and recommended for production, but not required
  to run the system.

## Trade-offs
The server can decrypt saved keys, which it needs to run jobs unattended, so the encryption key is
the critical secret. Losing it makes saved keys unrecoverable by design.

## Consequences
Tests cover:
- ciphertext-only storage in the database;
- rejection on AAD mismatch;
- key rotation;
- masking in every response;
- absence of keys from logs, events and exports;
- refusal to write a plaintext key to Redis;
- in the E2E suite, absence of the key from the DOM and from browser storage after submit.
