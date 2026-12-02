# ADR-0009: Enforcement of resource limits

**Status:** accepted

## Context
Autonomous loops can run away in calls, tokens, cost and time, and users pay their own provider bills.

## Decision
- **Limits per run.** Each run carries validated `RunLimits`: a depth preset plus bounded user
  overrides. They cover:
  - tasks and concurrent workers;
  - model calls and search requests;
  - sources, in total and per task;
  - queries per task and characters per source;
  - duration, and optionally total tokens and estimated cost;
  - revision rounds and task attempts.
- **Budget gate.** A `RunBudget` is checked before every model call and every tool call. It reserves
  a share of model calls for the post-research phases.
- **Graceful stop.** When a limit is reached, `BudgetExceeded` ends the run with a partial report and
  an explicit limitation.
- **Concurrency.** A semaphore bounds concurrent model calls per worker process.

## Alternatives
- **Provider-side spending caps only:** coarse, delayed and not offered by every provider.

## Trade-offs
A limit can stop a run before the question is fully answered. The report and the run status
(`completed_with_limitations`) say so, instead of the output degrading silently.

## Consequences
The workflow tests cover budget exhaustion. Every limit has a validated upper bound, so no run can be
configured without limits.
