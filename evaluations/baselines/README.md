# Baselines

The single-agent research baseline lives in the application package so it can reuse exactly the same
tools, safety filtering and citation validation as the multi-agent system:

- `apps/api/app/evaluation/baseline.py` — `SingleAgentBaseline` (one query-planning call, shared search and
  SSRF-safe fetch up to the same `max_sources`, one report-writing call; no planner, workers,
  verification, judge or revision).
- `apps/api/app/evaluation/benchmark.py` — the deterministic evaluator and benchmark harness.

Run it with `evaluations/runners/run_benchmark.py` (see the module docstring).
