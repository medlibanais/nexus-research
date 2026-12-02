# Fixture corpus (synthetic)

These documents are **synthetic demonstration content** written for Nexus Research. They are not real
publications, and figures in them are illustrative. They use `fixture://` URLs so they can never be
mistaken for web sources. Demo-mode runs and the deterministic benchmark search only this corpus.

Regenerate with `python scripts/build_fixture_corpus.py`.

Special documents:
- `vector-db-injection` contains embedded prompt-injection sentences (security tests).
- `vector-db-legacy` is deliberately outdated (recency checks).
- `rag-broken` / `ev-timeout` simulate retrieval failures (`behavior: error | timeout`).
