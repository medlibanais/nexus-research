"use client";

import { useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { formatCost, formatDate, formatDuration, formatTokens, isSafeExternalUrl, statusLabel, statusTone } from "@/lib/format";
import { describeEvent, type LiveState } from "@/lib/live";
import type { RunArtifacts } from "@/lib/use-run";
import type { ClaimOut, EvaluationOut, ReportOut, RunDetail, SourceOut } from "@/lib/types";

import { Badge, Card, EmptyState, Select, Stat, StatusBadge, cx } from "./ui";

/* ----------------------------------------------------------------------------- progress */

export function ProgressView({ run, artifacts, live }: { run: RunDetail; artifacts: RunArtifacts; live: LiveState }) {
  const usage = (live.usage ?? run.usage) as Record<string, unknown>;
  const plan = run.plan as { research_questions?: string[]; scope?: { included?: string[]; excluded?: string[] } } | null | undefined;
  const tasksByKey = Object.fromEntries(artifacts.tasks.map((t) => [t.task_key, t]));
  const levels = artifacts.graph?.levels ?? [];

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <div className="space-y-6 lg:col-span-2">
        <Card title="Task graph" actions={<span className="text-xs text-slate-500">Tasks in the same column run in parallel</span>}>
          {levels.length === 0 ? (
            <p className="text-sm text-slate-500">{run.status === "queued" ? "Waiting for a worker…" : "The planner is designing the research tasks…"}</p>
          ) : (
            <ol className="flex gap-4 overflow-x-auto pb-2" aria-label="Task dependency levels">
              {levels.map((level, i) => (
                <li key={i} className="min-w-56 flex-1">
                  <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">{i === 0 ? "Wave 1" : `Wave ${i + 1} · after ${levels[i - 1]?.join(", ")}`}</p>
                  <ul className="space-y-2">
                    {level.map((key) => {
                      const node = artifacts.graph?.nodes.find((n) => n.id === key);
                      const liveTask = live.tasks[key];
                      const task = tasksByKey[key];
                      const status = liveTask?.status === "running" || liveTask?.status === "retrying" ? liveTask.status : (node?.status ?? "pending");
                      return (
                        <li key={key} data-testid="task-card" data-status={status} className={cx("rounded-md border p-3 text-sm", status === "running" ? "border-sky-300 bg-sky-50/60 dark:border-sky-800 dark:bg-sky-950/30" : "border-slate-200 dark:border-slate-700")}>
                          <div className="flex items-start justify-between gap-2">
                            <span className="font-mono text-xs text-slate-500">{key}</span>
                            <StatusBadge status={status} />
                          </div>
                          <p className="mt-1 font-medium leading-snug">{node?.title ?? task?.title ?? key}</p>
                          {node && node.origin !== "plan" && <p className="mt-1 text-xs text-amber-700 dark:text-amber-300">Added by revision round {node.revision_round}</p>}
                          {liveTask && liveTask.status === "completed" && (
                            <p className="mt-1 text-xs text-slate-500">
                              {liveTask.evidence} evidence · sources {liveTask.sources.join(", ") || "—"}
                            </p>
                          )}
                          {(liveTask?.error || task?.error) && status !== "completed" && (
                            <p className="mt-1 text-xs text-rose-700 dark:text-rose-300">{liveTask?.error ?? String((task?.error as { message?: string })?.message ?? "")}</p>
                          )}
                          {(node?.attempts ?? 0) > 1 && <p className="mt-1 text-xs text-slate-500">{node?.attempts} attempts</p>}
                        </li>
                      );
                    })}
                  </ul>
                </li>
              ))}
            </ol>
          )}
        </Card>

        {plan?.research_questions && plan.research_questions.length > 0 && (
          <Card title="Research plan">
            <p className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">Questions</p>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {plan.research_questions.map((q) => (
                <li key={q}>{q}</li>
              ))}
            </ul>
            {plan.scope?.excluded && plan.scope.excluded.length > 0 && (
              <p className="mt-3 text-xs text-slate-500">Out of scope: {plan.scope.excluded.join("; ")}</p>
            )}
          </Card>
        )}

        <Card title="Activity" actions={<span className="text-xs text-slate-500">{live.feed.length} events</span>}>
          {live.feed.length === 0 ? (
            <p className="text-sm text-slate-500">No activity yet.</p>
          ) : (
            <ol className="max-h-96 space-y-1 overflow-y-auto font-mono text-xs" aria-live="polite" data-testid="activity-feed">
              {[...live.feed].reverse().map((e) => (
                <li key={e.id} className="flex gap-3">
                  <time className="shrink-0 text-slate-400" dateTime={e.created_at}>
                    {new Date(e.created_at).toLocaleTimeString()}
                  </time>
                  <span className={e.type.endsWith("failed") ? "text-rose-600" : ""}>{describeEvent(e)}</span>
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>

      <div className="space-y-6">
        <Card title="Usage">
          <dl className="grid grid-cols-2 gap-2">
            <Stat label="Model calls" value={String(usage.model_calls ?? 0)} />
            <Stat label="Searches" value={String(usage.search_requests ?? 0)} />
            <Stat label="Pages fetched" value={String(usage.fetches ?? 0)} />
            <Stat label="Tool calls" value={String(usage.tool_calls ?? live.toolCalls)} />
            <Stat label="Sources" value={String(Math.max(live.sources.length, artifacts.sources.length))} />
            <Stat label="Evidence" value={String(Math.max(live.evidenceCount, artifacts.evidence.length))} />
            <Stat label="Retries" value={String(usage.retries ?? 0)} />
            <Stat label="Elapsed" value={formatDuration(typeof usage.elapsed_seconds === "number" ? usage.elapsed_seconds : null)} />
          </dl>
          <dl className="mt-3 space-y-2 text-sm">
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Tokens</dt>
              <dd className="text-right tabular-nums">{formatTokens(usage)}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Estimated cost</dt>
              <dd className="text-right tabular-nums">{formatCost(usage)}</dd>
            </div>
          </dl>
          {live.fallbacks > 0 && <p className="mt-3 text-xs text-amber-700">Fallback models were used {live.fallbacks} time(s).</p>}
        </Card>

        {live.evaluations.length > 0 && (
          <Card title="Quality rounds">
            <ol className="space-y-2 text-sm">
              {live.evaluations.map((e) => (
                <li key={e.round} className="flex items-center justify-between">
                  <span>Round {e.round + 1}</span>
                  <span className="flex items-center gap-2">
                    <span className="tabular-nums">{e.overall.toFixed(1)}</span>
                    <Badge tone={e.decision === "pass" ? "success" : e.decision === "revise" ? "warning" : "danger"}>{e.decision}</Badge>
                  </span>
                </li>
              ))}
            </ol>
          </Card>
        )}

        {run.limitations.length > 0 && (
          <Card title="Limitations">
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {run.limitations.map((l, i) => (
                <li key={i}>{typeof l === "string" ? l : JSON.stringify(l)}</li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </div>
  );
}

/* ----------------------------------------------------------------------------- report */

const KIND_INFO: Record<string, { label: string; tone: "success" | "warning" | "info" | "neutral"; text: string }> = {
  final: { label: "Final", tone: "success", text: "Passed the quality evaluation." },
  best_effort: { label: "Best effort", tone: "warning", text: "Did not reach the quality bar within the revision budget. Read the limitations." },
  partial: { label: "Partial", tone: "warning", text: "The run stopped early; this report is a digest of the evidence gathered so far." },
  draft: { label: "Draft", tone: "info", text: "Intermediate draft; it may be revised." },
};

/** Turn bare [S3] citations into in-page links to the source list (rendered as buttons). */
function linkCitations(markdown: string): string {
  return markdown.replace(/\[(S\d+(?:\s*,\s*S\d+)*)\](?!\()/g, (_m, inner: string) =>
    inner
      .split(/\s*,\s*/)
      .map((h) => `[${h}](#source-${h})`)
      .join(" "),
  );
}

export function ReportView({ reports, onCite, finalReportId }: { reports: ReportOut[]; onCite: (handle: string) => void; finalReportId: string | null }) {
  const sorted = useMemo(() => [...reports].sort((a, b) => b.version - a.version), [reports]);
  const preferred = sorted.find((r) => r.id === finalReportId) ?? sorted[0];
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const report = sorted.find((r) => r.id === selectedId) ?? preferred;

  if (!report) return <EmptyState title="No report yet.">The report appears here once the synthesizer has written a draft.</EmptyState>;
  const kind = KIND_INFO[report.kind] ?? { label: report.kind, tone: "neutral" as const, text: "" };
  const invalid = (report.structure.invalid_citations as string[] | undefined) ?? [];
  const removed = (report.structure.removed_links as string[] | undefined) ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Badge tone={kind.tone}>{kind.label}</Badge>
        <span className="text-sm text-slate-500">{kind.text}</span>
        {sorted.length > 1 && (
          <label className="ml-auto flex items-center gap-2 text-sm">
            <span className="text-slate-500">Version</span>
            <Select value={report.id} onChange={(e) => setSelectedId(e.target.value)} className="w-auto">
              {sorted.map((r) => (
                <option key={r.id} value={r.id}>
                  v{r.version} · {KIND_INFO[r.kind]?.label ?? r.kind}
                </option>
              ))}
            </Select>
          </label>
        )}
      </div>
      {(invalid.length > 0 || removed.length > 0) && (
        <p className="text-xs text-slate-500">
          Citation validation removed {invalid.length} unknown citation(s){removed.length ? ` and ${removed.length} link(s) to pages that were never retrieved` : ""} from this version.
        </p>
      )}
      <Card>
        <article className="prose-report" data-testid="report-body">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            skipHtml
            components={{
              a({ href, children }) {
                if (href?.startsWith("#source-")) {
                  const handle = href.slice("#source-".length);
                  return (
                    <button type="button" onClick={() => onCite(handle)} className="rounded bg-indigo-50 px-1 font-mono text-[12px] text-indigo-700 hover:bg-indigo-100 dark:bg-indigo-950 dark:text-indigo-300" title={`Show source ${handle}`}>
                      {children}
                    </button>
                  );
                }
                if (href && isSafeExternalUrl(href)) {
                  return (
                    <a href={href} target="_blank" rel="noopener noreferrer nofollow">
                      {children}
                    </a>
                  );
                }
                return <span>{children}</span>;
              },
              img() {
                return null; // reports never load remote images
              },
            }}
          >
            {linkCitations(report.markdown)}
          </ReactMarkdown>
        </article>
      </Card>
    </div>
  );
}

/* ----------------------------------------------------------------------------- sources */

export function SourcesView({ sources, highlight, evidenceBySource }: { sources: SourceOut[]; highlight: string | null; evidenceBySource: Record<string, number> }) {
  if (sources.length === 0) return <EmptyState title="No sources retrieved yet." />;
  return (
    <ol className="space-y-3">
      {sources.map((s) => {
        const quality = s.quality as { score?: number; source_type?: string; has_author?: boolean; has_date?: boolean; suspicious_instructions_removed?: number };
        return (
          <li key={s.handle} id={`source-${s.handle}`} className={cx("scroll-mt-24 rounded-lg border bg-white p-4 dark:bg-slate-900", highlight === s.handle ? "border-indigo-400 ring-2 ring-indigo-400/30" : "border-slate-200 dark:border-slate-800")}>
            <div className="flex flex-wrap items-start gap-3">
              <span className="font-mono text-sm font-semibold text-indigo-700 dark:text-indigo-300">[{s.handle}]</span>
              <div className="min-w-0 flex-1">
                <p className="font-medium">{s.title ?? s.url}</p>
                {isSafeExternalUrl(s.url) ? (
                  <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="break-all text-xs text-indigo-600 hover:underline dark:text-indigo-400">
                    {s.url}
                  </a>
                ) : (
                  <span className="break-all font-mono text-xs text-slate-500">{s.url}</span>
                )}
                <p className="mt-1 text-xs text-slate-500">
                  {s.domain} · {s.source_type}
                  {s.author ? ` · ${s.author}` : ""}
                  {s.published_at ? ` · published ${s.published_at.slice(0, 10)}` : ""} · retrieved {formatDate(s.retrieved_at)}
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {s.is_fixture && <Badge tone="warning">Synthetic fixture</Badge>}
                {typeof quality.score === "number" && (
                  <Badge tone={quality.score >= 0.7 ? "success" : quality.score >= 0.5 ? "neutral" : "warning"}>Quality {Math.round(quality.score * 100)}</Badge>
                )}
                <Badge>{evidenceBySource[s.handle] ?? 0} evidence</Badge>
                {s.retrieval_status !== "ok" && <Badge tone="danger">{s.retrieval_status}</Badge>}
              </div>
            </div>
            {(quality.suspicious_instructions_removed ?? 0) > 0 && (
              <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">
                {quality.suspicious_instructions_removed} instruction-like passage(s) in this page were neutralised and not shown to the agents.
              </p>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/* ----------------------------------------------------------------------------- claims */

export function ClaimsView({ claims, artifacts, onCite }: { claims: ClaimOut[]; artifacts: RunArtifacts; onCite: (h: string) => void }) {
  const evidence = Object.fromEntries(artifacts.evidence.map((e) => [e.handle, e]));
  const [open, setOpen] = useState<string | null>(null);
  if (claims.length === 0) return <EmptyState title="No verified claims yet." />;
  const counts = claims.reduce<Record<string, number>>((acc, c) => ({ ...acc, [c.status]: (acc[c.status] ?? 0) + 1 }), {});
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 text-sm">
        {Object.entries(counts).map(([status, n]) => (
          <Badge key={status} tone={statusTone(status)}>
            {statusLabel(status)}: {n}
          </Badge>
        ))}
      </div>
      <ul className="space-y-3">
        {claims.map((c) => (
          <li key={c.handle} className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900" data-testid="claim">
            <div className="flex flex-wrap items-start gap-3">
              <span className="font-mono text-xs text-slate-500">{c.handle}</span>
              <p className="min-w-0 flex-1 text-sm">{c.text}</p>
              <div className="flex gap-1.5">
                <Badge tone={statusTone(c.status)}>{statusLabel(c.status)}</Badge>
                {c.importance === "critical" && <Badge tone="info">critical</Badge>}
                <Badge>{c.claim_type}</Badge>
              </div>
            </div>
            {c.uncertainty && <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">Uncertainty: {c.uncertainty}</p>}
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
              <span className="text-slate-500">Sources:</span>
              {c.supporting_sources.length === 0 ? <span className="text-slate-500">none</span> : c.supporting_sources.map((s) => (
                <button key={s} type="button" onClick={() => onCite(s)} className="font-mono text-indigo-600 hover:underline dark:text-indigo-400">
                  [{s}]
                </button>
              ))}
              <button type="button" className="ml-auto text-slate-500 hover:underline" aria-expanded={open === c.handle} onClick={() => setOpen(open === c.handle ? null : c.handle)}>
                {open === c.handle ? "Hide" : "Show"} evidence ({c.supporting_evidence.length + c.contradicting_evidence.length})
              </button>
            </div>
            {open === c.handle && (
              <div className="mt-3 space-y-2 border-t border-slate-100 pt-3 dark:border-slate-800">
                {c.rationale && <p className="text-xs text-slate-500">Verifier: {c.rationale}</p>}
                {[...c.supporting_evidence.map((h) => ["supports", h] as const), ...c.contradicting_evidence.map((h) => ["contradicts", h] as const)].map(([rel, h]) => {
                  const e = evidence[h];
                  return (
                    <blockquote key={`${rel}-${h}`} className={cx("border-l-4 px-3 py-1 text-xs", rel === "supports" ? "border-emerald-300" : "border-rose-300")}>
                      <p className="mb-1 font-mono text-slate-500">
                        {h} {rel} · from [{e?.source_handle ?? "?"}] {e?.quote_verified ? "· quote verified in source" : ""}
                      </p>
                      <p>“{e?.excerpt ?? "Evidence not available"}”</p>
                    </blockquote>
                  );
                })}
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ----------------------------------------------------------------------------- evaluation */

const DIMENSIONS: Record<string, string> = {
  factual_grounding: "Factual grounding",
  research_completeness: "Completeness",
  citation_quality: "Citation quality",
  analytical_depth: "Analytical depth",
  source_quality: "Source quality",
  clarity: "Clarity",
  uncertainty_handling: "Uncertainty handling",
};

export function EvaluationView({ evaluations }: { evaluations: EvaluationOut[] }) {
  if (evaluations.length === 0) return <EmptyState title="Not evaluated yet." />;
  return (
    <div className="space-y-4">
      {[...evaluations].sort((a, b) => b.round - a.round).map((ev) => {
        const r = ev.result as {
          dimension_scores?: Record<string, number>;
          rationales?: Record<string, string>;
          hard_failures?: string[];
          deficiencies?: string[];
          revision_requests?: { instruction?: string; target?: string }[];
        };
        return (
          <Card
            key={ev.id}
            title={`Evaluation round ${ev.round + 1}`}
            actions={
              <span className="flex items-center gap-2">
                <span className="text-lg font-semibold tabular-nums">{ev.overall_score.toFixed(1)}</span>
                <Badge tone={ev.decision === "pass" ? "success" : ev.decision === "revise" ? "warning" : "danger"}>{ev.decision}</Badge>
              </span>
            }
          >
            <dl className="space-y-2">
              {Object.entries(r.dimension_scores ?? {}).map(([dim, score]) => (
                <div key={dim} className="grid grid-cols-[10rem_1fr_3rem] items-center gap-3 text-sm" title={r.rationales?.[dim]}>
                  <dt className="text-slate-600 dark:text-slate-300">{DIMENSIONS[dim] ?? dim}</dt>
                  <dd className="h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800" aria-hidden>
                    <div className={cx("h-full rounded-full", score >= 80 ? "bg-emerald-500" : score >= 60 ? "bg-amber-500" : "bg-rose-500")} style={{ width: `${Math.max(0, Math.min(100, score))}%` }} />
                  </dd>
                  <dd className="text-right tabular-nums">{score.toFixed(0)}</dd>
                </div>
              ))}
            </dl>
            {(r.hard_failures?.length ?? 0) > 0 && (
              <div className="mt-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-rose-600">Hard failures (override the score)</p>
                <ul className="mt-1 list-disc pl-5 text-sm">{r.hard_failures?.map((f) => <li key={f}>{f}</li>)}</ul>
              </div>
            )}
            {(r.deficiencies?.length ?? 0) > 0 && (
              <div className="mt-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Deficiencies</p>
                <ul className="mt-1 list-disc pl-5 text-sm">{r.deficiencies?.map((f) => <li key={f}>{f}</li>)}</ul>
              </div>
            )}
            {(r.revision_requests?.length ?? 0) > 0 && (
              <div className="mt-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Revision requests</p>
                <ul className="mt-1 list-disc pl-5 text-sm">{r.revision_requests?.map((q, i) => <li key={i}>{q.target ? `(${q.target}) ` : ""}{q.instruction ?? ""}</li>)}</ul>
              </div>
            )}
          </Card>
        );
      })}
    </div>
  );
}
