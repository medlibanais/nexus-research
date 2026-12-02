# ADR-0003: Provider abstraction and bring-your-own-key

**Status:** accepted

## Context
Users bring their own keys for different providers: OpenAI, Anthropic, Gemini, or any
OpenAI-compatible endpoint including local servers. They must be able to route each role to a
different model. Providers differ in request formats, structured-output support, error semantics and
limits.

## Decision
- Agents depend only on `LLMClient` (`app/providers/client.py`). It wraps the `LLMProvider`
  interface (`app/providers/base.py`) with:
  - retries;
  - user-configured fallbacks;
  - structured-output validation and repair;
  - budget checks;
  - usage recording.
- Adapters translate requests and normalise errors to one `ErrorKind` set.
- A catalog (`app/providers/catalog.py`) describes each provider kind: whether a key is required,
  base URL rules and allowed parameters.
- Search backends follow the same pattern.
- A deterministic mock provider and a fixture corpus make the whole product usable and testable
  without keys.

## Alternatives
- **One vendor SDK, or a third-party multi-provider SDK:** fewer adapters to write, but less control
  over error normalisation, egress policy and structured-output fallbacks, and a large dependency
  surface.

## Trade-offs
Adapters must be maintained as provider APIs change. In this repository they are tested against
mocked HTTP only. Live verification needs user keys: `pytest -m live` is opt-in and never run in CI.

## Consequences
- No provider or key is hardcoded.
- Routing is per role, with up to two fallbacks.
- Demo mode is a first-class, labelled run mode rather than a special case in agent code.
