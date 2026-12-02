import { describe, expect, it } from "vitest";

import { parseError } from "./api";
import { formatCost, formatDuration, formatTokens, isSafeExternalUrl, statusTone } from "./format";
import { applyEvent, applyEvents, describeEvent, FEED_LIMIT, initialLiveState } from "./live";
import type { RunEvent } from "./types";

let seq = 0;
function ev(type: string, payload: Record<string, unknown> = {}, task_key: string | null = null, id?: number): RunEvent {
  seq = id ?? seq + 1;
  return { id: seq, type, payload, task_key, created_at: "2026-12-02T10:00:00Z" };
}

describe("live run reducer", () => {
  it("tracks tasks through their lifecycle", () => {
    seq = 0;
    const s = applyEvents(initialLiveState(), [
      ev("task.scheduled", { title: "Background" }, "T1"),
      ev("task.scheduled", { title: "Trade-offs" }, "T2"),
      ev("task.started", { title: "Background", attempt: 1 }, "T1"),
      ev("task.retry", { attempt: 1, reason: "timeout" }, "T1"),
      ev("task.started", { title: "Background", attempt: 2 }, "T1"),
      ev("task.completed", { findings: 3, sources: ["S1", "S2"], evidence: 4, decision_summary: "ok" }, "T1"),
      ev("task.failed", { code: "timeout", message: "The provider did not respond in time." }, "T2"),
    ]);
    expect(s.taskOrder).toEqual(["T1", "T2"]);
    expect(s.tasks.T1).toMatchObject({ status: "completed", attempt: 2, sources: ["S1", "S2"], evidence: 4, error: null });
    expect(s.tasks.T2).toMatchObject({ status: "failed", error: "The provider did not respond in time." });
  });

  it("ignores replayed duplicates so reconnects never double count", () => {
    seq = 0;
    const events = [
      ev("source.retrieved", { handle: "S1", title: "A", url: "fixture://corpus/a", domain: "corpus", is_fixture: true }),
      ev("evidence.extracted", { count: 2 }, "T1"),
      ev("tool.invoked", { tool: "web_search", role: "researcher", ok: true }, "T1"),
    ];
    const once = applyEvents(initialLiveState(), events);
    const replayed = applyEvents(once, events);
    expect(replayed).toBe(once);
    expect(once.sources).toHaveLength(1);
    expect(once.evidenceCount).toBe(2);
    expect(once.toolCalls).toBe(1);
  });

  it("records evaluations, revisions, usage and terminal state", () => {
    seq = 0;
    const s = applyEvents(initialLiveState(), [
      ev("run.phase_changed", { phase: "evaluating" }),
      ev("evaluation.completed", { round: 0, overall: 62.5, decision: "revise", hard_failures: ["fabricated citation"] }),
      ev("revision.requested", { round: 1 }),
      ev("evaluation.completed", { round: 1, overall: 88, decision: "pass", hard_failures: [] }),
      ev("usage.updated", { model_calls: 12, cost_usd: null, tokens_complete: false }),
      ev("run.completed", { status: "completed" }),
    ]);
    expect(s.phase).toBe("evaluating");
    expect(s.evaluations.map((e) => e.decision)).toEqual(["revise", "pass"]);
    expect(s.evaluations[0]?.hardFailures).toEqual(["fabricated citation"]);
    expect(s.revisions).toBe(1);
    expect(s.usage?.model_calls).toBe(12);
    expect(s.terminal?.type).toBe("run.completed");
  });

  it("bounds the activity feed", () => {
    seq = 0;
    let s = initialLiveState();
    for (let i = 0; i < FEED_LIMIT + 50; i += 1) s = applyEvent(s, ev("tool.invoked", { tool: "calculator" }));
    expect(s.feed).toHaveLength(FEED_LIMIT);
    expect(s.feed.at(-1)?.id).toBe(FEED_LIMIT + 50);
    expect(s.toolCalls).toBe(FEED_LIMIT + 50);
  });

  it("describes events for the feed", () => {
    expect(describeEvent(ev("evaluation.completed", { round: 1, overall: 83.25, decision: "pass" }))).toBe(
      "Evaluation round 1: score 83.3 → pass",
    );
    expect(describeEvent(ev("task.completed", { findings: 2, evidence: 5 }, "T3"))).toBe(
      "T3 completed: 2 findings, 5 evidence items",
    );
  });
});

describe("api error parsing", () => {
  it("uses the server error envelope", () => {
    const err = parseError(
      422,
      { error: { code: "validation_failed", message: "The request is invalid.", request_id: "r1", details: { errors: [{ field: "objective", message: "too short" }] } } },
      "r1",
    );
    expect(err.code).toBe("validation_failed");
    expect(err.fieldErrors()).toEqual({ objective: "too short" });
    expect(err.requestId).toBe("r1");
  });

  it("falls back for network failures and non-JSON bodies", () => {
    expect(parseError(0, null, null).code).toBe("network_error");
    expect(parseError(502, "<html>", null).message).toBe("Request failed (HTTP 502).");
  });
});

describe("formatting", () => {
  it("never shows unknown cost as zero", () => {
    expect(formatCost({ cost_usd: null, cost_partial_usd: 0 })).toMatch(/Unknown/);
    expect(formatCost({ cost_usd: null, cost_partial_usd: 0.0123 })).toMatch(/≥ \$0.0123/);
    expect(formatCost({ cost_usd: 0.5 })).toBe("$0.5000");
  });

  it("formats durations and tones", () => {
    expect(formatDuration(42)).toBe("42s");
    expect(formatDuration(125)).toBe("2m 5s");
    expect(formatDuration(3725)).toBe("1h 2m");
    expect(statusTone("completed_with_limitations")).toBe("warning");
  });

  it("only treats http(s) URLs as linkable", () => {
    expect(isSafeExternalUrl("https://example.com/a")).toBe(true);
    expect(isSafeExternalUrl("javascript:alert(1)")).toBe(false);
    expect(isSafeExternalUrl("fixture://corpus/x")).toBe(false);
  });
});

describe("formatTokens", () => {
  it("sums input and output tokens and flags partial totals", () => {
    expect(formatTokens({ input_tokens: 1000, output_tokens: 234, tokens_complete: true })).toBe((1234).toLocaleString());
    expect(formatTokens({ input_tokens: 5, output_tokens: 5, tokens_complete: false })).toContain("partial");
  });
  it("never renders NaN for non-numeric values", () => {
    expect(formatTokens({ input_tokens: "[REDACTED]", output_tokens: 3 })).toBe("—");
  });
});
