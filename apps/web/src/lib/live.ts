/**
 * Pure reducer that folds the persisted run event log into live UI state. Events carry a per-run
 * monotonically increasing id; duplicates (e.g. replayed after an SSE reconnect) are ignored, so the
 * state is identical whether events arrive live, replayed, or both.
 */
import type { RunEvent } from "./types";

export interface LiveTask {
  key: string;
  title: string;
  status: "scheduled" | "running" | "completed" | "failed" | "skipped" | "retrying";
  attempt: number;
  sources: string[];
  evidence: number;
  summary: string | null;
  error: string | null;
}

export interface LiveSource {
  handle: string;
  title: string | null;
  url: string;
  domain: string;
  isFixture: boolean;
}

export interface LiveEvaluation {
  round: number;
  overall: number;
  decision: string;
  hardFailures: string[];
}

export interface LiveState {
  lastId: number;
  phase: string | null;
  tasks: Record<string, LiveTask>;
  taskOrder: string[];
  sources: LiveSource[];
  evidenceCount: number;
  toolCalls: number;
  usage: Record<string, number | boolean | null> | null;
  evaluations: LiveEvaluation[];
  revisions: number;
  fallbacks: number;
  terminal: { type: string; message: string | null } | null;
  feed: RunEvent[];
}

export const FEED_LIMIT = 300;

export const TERMINAL_EVENT_TYPES = new Set(["run.completed", "run.failed", "run.cancelled"]);

export function initialLiveState(): LiveState {
  return {
    lastId: 0,
    phase: null,
    tasks: {},
    taskOrder: [],
    sources: [],
    evidenceCount: 0,
    toolCalls: 0,
    usage: null,
    evaluations: [],
    revisions: 0,
    fallbacks: 0,
    terminal: null,
    feed: [],
  };
}

const str = (v: unknown): string | null => (typeof v === "string" ? v : null);
const num = (v: unknown, d = 0): number => (typeof v === "number" ? v : d);

function upsertTask(state: LiveState, key: string, patch: Partial<LiveTask>): LiveState {
  const existing = state.tasks[key];
  const task: LiveTask = {
    key,
    title: existing?.title ?? key,
    status: existing?.status ?? "scheduled",
    attempt: existing?.attempt ?? 0,
    sources: existing?.sources ?? [],
    evidence: existing?.evidence ?? 0,
    summary: existing?.summary ?? null,
    error: existing?.error ?? null,
    ...patch,
  };
  return {
    ...state,
    tasks: { ...state.tasks, [key]: task },
    taskOrder: existing ? state.taskOrder : [...state.taskOrder, key],
  };
}

export function applyEvent(state: LiveState, event: RunEvent): LiveState {
  if (event.id <= state.lastId) return state; // replayed duplicate
  const p = event.payload;
  const key = event.task_key;
  let next: LiveState = {
    ...state,
    lastId: event.id,
    feed: [...state.feed, event].slice(-FEED_LIMIT),
  };
  switch (event.type) {
    case "run.phase_changed":
      next.phase = str(p.phase);
      break;
    case "task.scheduled":
      if (key) next = upsertTask(next, key, { title: str(p.title) ?? key, status: "scheduled", error: null });
      break;
    case "task.started":
      if (key) next = upsertTask(next, key, { title: str(p.title) ?? key, status: "running", attempt: num(p.attempt, 1) });
      break;
    case "task.retry":
      if (key) next = upsertTask(next, key, { status: "retrying", error: str(p.reason) });
      break;
    case "task.completed":
      if (key)
        next = upsertTask(next, key, {
          status: "completed",
          sources: Array.isArray(p.sources) ? (p.sources as string[]) : [],
          evidence: num(p.evidence),
          summary: str(p.decision_summary),
          error: null,
        });
      break;
    case "task.failed":
      if (key) next = upsertTask(next, key, { status: "failed", error: str(p.message) ?? str(p.code) ?? "Task failed" });
      break;
    case "task.skipped":
      if (key) next = upsertTask(next, key, { status: "skipped", error: str(p.reason) });
      break;
    case "source.retrieved": {
      const handle = str(p.handle);
      if (handle && !next.sources.some((s) => s.handle === handle)) {
        next.sources = [
          ...next.sources,
          { handle, title: str(p.title), url: str(p.url) ?? "", domain: str(p.domain) ?? "", isFixture: p.is_fixture === true },
        ];
      }
      break;
    }
    case "evidence.extracted":
      next.evidenceCount += num(p.count);
      break;
    case "tool.invoked":
      next.toolCalls += 1;
      break;
    case "usage.updated":
      next.usage = p as Record<string, number | boolean | null>;
      break;
    case "evaluation.completed":
      next.evaluations = [
        ...next.evaluations,
        {
          round: num(p.round),
          overall: num(p.overall),
          decision: str(p.decision) ?? "",
          hardFailures: Array.isArray(p.hard_failures) ? (p.hard_failures as string[]) : [],
        },
      ];
      break;
    case "revision.requested":
      next.revisions += 1;
      break;
    case "model.fallback":
      next.fallbacks += 1;
      break;
    case "run.completed":
    case "run.failed":
    case "run.cancelled":
      next.terminal = { type: event.type, message: str(p.message) };
      break;
    default:
      break;
  }
  return next;
}

export function applyEvents(state: LiveState, events: RunEvent[]): LiveState {
  return events.reduce(applyEvent, state);
}

/** Short, human-readable description of an event for the activity feed. */
export function describeEvent(e: RunEvent): string {
  const p = e.payload;
  const t = e.task_key ? `${e.task_key} ` : "";
  switch (e.type) {
    case "run.created":
      return "Run created";
    case "run.started":
      return "Worker started the run";
    case "run.resumed":
      return "Run resumed from saved progress after an interruption";
    case "run.phase_changed":
      return `Phase: ${String(p.phase ?? "")}`;
    case "plan.generated":
      return `Plan generated with ${Array.isArray(p.tasks) ? p.tasks.length : num(p.task_count)} tasks`;
    case "plan.rejected":
      return p.recovered ? "Plan had problems and was repaired" : "Plan was rejected; re-planning";
    case "task.scheduled":
      return `${t}scheduled: ${String(p.title ?? "")}`;
    case "task.started":
      return `${t}started (attempt ${num(p.attempt, 1)})`;
    case "task.retry":
      return `${t}retrying: ${String(p.reason ?? "")}`;
    case "task.completed":
      return `${t}completed: ${num(p.findings)} findings, ${num(p.evidence)} evidence items`;
    case "task.failed":
      return `${t}failed: ${String(p.message ?? p.code ?? "")}`;
    case "task.skipped":
      return `${t}skipped: ${String(p.reason ?? "")}`;
    case "tool.invoked":
      return `${t}${String(p.role ?? "")} used ${String(p.tool ?? "")}${p.ok === false ? " (failed)" : ""}`;
    case "source.retrieved":
      return `${t}retrieved [${String(p.handle ?? "")}] ${String(p.title ?? p.domain ?? "")}`;
    case "evidence.extracted":
      return `${t}extracted evidence`;
    case "analysis.completed":
      return "Analysis completed";
    case "verification.completed":
      return "Claim verification completed";
    case "report.drafted":
      return `Report draft v${num(p.version)} written`;
    case "evaluation.completed":
      return `Evaluation round ${num(p.round)}: score ${num(p.overall).toFixed(1)} → ${String(p.decision ?? "")}`;
    case "revision.requested":
      return "Judge requested a revision";
    case "budget.exhausted":
      return `Resource limit reached: ${String(p.limit ?? "")}`;
    case "usage.updated":
      return "Usage updated";
    case "model.fallback":
      return `Switched to fallback model for ${String(p.role ?? "a step")}`;
    case "run.completed":
      return "Run completed";
    case "run.failed":
      return `Run failed: ${String(p.message ?? "")}`;
    case "run.cancelled":
      return "Run cancelled";
    default:
      return e.type;
  }
}
