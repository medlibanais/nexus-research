export const STATUS_LABELS: Record<string, string> = {
  queued: "Queued",
  planning: "Planning",
  researching: "Researching",
  analyzing: "Analyzing",
  verifying: "Verifying",
  synthesizing: "Writing report",
  evaluating: "Evaluating",
  revising: "Revising",
  completed: "Completed",
  completed_with_limitations: "Completed with limitations",
  failed: "Failed",
  cancelled: "Cancelled",
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status.replace(/_/g, " ");
}

export type Tone = "neutral" | "info" | "success" | "warning" | "danger";

export function statusTone(status: string): Tone {
  if (status === "completed" || status === "supported") return "success";
  if (status === "completed_with_limitations" || status === "partially_supported" || status === "skipped") return "warning";
  if (status === "failed" || status === "cancelled" || status === "contradicted" || status === "unsupported") return "danger";
  if (status === "queued" || status === "scheduled" || status === "pending") return "neutral";
  return "info";
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

export function runDurationSeconds(startedAt: string | null, completedAt: string | null, now = Date.now()): number | null {
  if (!startedAt) return null;
  const end = completedAt ? new Date(completedAt).getTime() : now;
  return (end - new Date(startedAt).getTime()) / 1000;
}

/** Cost is shown only when every call reported usage; otherwise we say it is unknown, never $0. */
export function formatCost(usage: Record<string, unknown> | null | undefined): string {
  if (!usage) return "—";
  const cost = usage.cost_usd;
  if (typeof cost === "number") return cost === 0 ? "$0 (mock provider)" : `$${cost.toFixed(4)}`;
  const partial = usage.cost_partial_usd;
  if (typeof partial === "number" && partial > 0) return `≥ $${partial.toFixed(4)} (some calls unreported)`;
  if (usage.tokens_complete === true) return "Unknown (no price data for this model)";
  return "Unknown (provider did not report usage)";
}

export function formatTokens(usage: Record<string, unknown> | null | undefined): string {
  if (!usage) return "—";
  const i = Number(usage.input_tokens ?? 0);
  const o = Number(usage.output_tokens ?? 0);
  if (!Number.isFinite(i) || !Number.isFinite(o)) return "—";
  const suffix = usage.tokens_complete === false ? " (partial: some calls unreported)" : "";
  return `${(i + o).toLocaleString()}${suffix}`;
}

/** Only http(s) links from retrieved sources are rendered as clickable; fixture URLs are shown as text. */
export function isSafeExternalUrl(url: string): boolean {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:";
  } catch {
    return false;
  }
}
