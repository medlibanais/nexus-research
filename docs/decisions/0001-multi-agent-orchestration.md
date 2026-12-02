# ADR-0001: Multi-agent orchestration

**Status:** accepted

## Context
Deep research questions span several sub-topics, need many sources and must not present unsupported
statements as facts. A single prompt-and-answer agent tends to stop early, cover one angle and cite
loosely, and nothing checks its output before the user sees it.

## Decision
Split the work into specialised roles with explicit hand-offs:

- a **planner** produces a task DAG;
- **research workers** execute independent tasks in parallel with role-restricted tools;
- an **analyst** combines findings, contradictions and gaps;
- a **verifier** checks each claim against stored evidence;
- a **synthesizer** writes the cited report;
- a **judge** scores it against a rubric.

A bounded revision loop sends failures back to targeted research or rewriting.

## Alternatives
- **Single agent with tools**, implemented as the benchmark baseline (`app/evaluation/baseline.py`).
- **Free-form agent conversation** (agents messaging each other): harder to bound, test and resume.

## Trade-offs
More model calls, tokens and latency, more code and more failure modes. In the committed demo
benchmark the multi-agent system made 15 model calls per run against 2 for the baseline and took
about 9x the wall time. In exchange: parallel coverage of sub-topics, verification and judging as
explicit, testable steps, and per-role model routing.

## Consequences
Every role is a separate, typed step with schema-validated structured output. A failure in one task
degrades the report (recorded in its limitations) instead of failing the run. The benchmark reports
the dimensions where the baseline is better as well as those where it is worse.
