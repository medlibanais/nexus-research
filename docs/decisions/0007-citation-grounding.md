# ADR-0007: Citation grounding

**Status:** accepted

## Context
Language models produce plausible citations that do not exist or do not support the sentence they
are attached to. Reports must cite only sources that were actually retrieved, and claims must be
checked against evidence.

## Decision
- **Source handles.** Every retrieved source gets a stable handle (`S1`, `S2`, …) in the run's
  evidence store. Sources are deduplicated by canonical URL and by content.
- **Quotes.** Evidence items carry verbatim quotes, checked against the stored source text
  (`quote_in_text`). Quotes that cannot be found are rejected.
- **Claims.** The verifier assigns each claim a status using only the evidence linked to it:
  supported, partially supported, contradicted or insufficient evidence.
- **Citation validation.** `validate_citations` removes from the generated report any citation to an
  unknown handle and any link to an unknown or unsafe URL. Removals are recorded. A fabricated
  citation is a hard failure for the judge and triggers revision.
- **References.** The reference list is rendered by code from stored sources, never by the model.

## Alternatives
- Trusting model-written references, or looking up model citations on the web afterwards.

## Trade-offs
Strict validation sometimes removes legitimate prose when the model miscites. Revision handles this,
and so does a best-effort report that states its limitations instead of hiding them.

## Consequences
Fabricated citations cannot reach the final report. This is covered by workflow tests and by the
fabricated-citation robustness case. The benchmark measures citation validity at 1.0 for both
systems.
