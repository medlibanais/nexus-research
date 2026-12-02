"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";

import { ClaimsView, EvaluationView, ProgressView, ReportView, SourcesView } from "@/components/run-views";
import { AppShell, PageHeader } from "@/components/shell";
import { Alert, Button, buttonClass, DemoBanner, StatusBadge, cx } from "@/components/ui";
import { api, API_BASE, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { TERMINAL_STATUSES } from "@/lib/types";
import { useRun } from "@/lib/use-run";

const TABS = ["progress", "report", "sources", "claims", "evaluation"] as const;
type Tab = (typeof TABS)[number];
const TAB_LABEL: Record<Tab, string> = { progress: "Progress", report: "Report", sources: "Sources", claims: "Claims & evidence", evaluation: "Evaluation" };

function Workspace() {
  const { id } = useParams<{ id: string }>();
  const { run, artifacts, live, error, connection, reload } = useRun(id);
  const [tab, setTab] = useState<Tab>("progress");
  const [highlight, setHighlight] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);

  const evidenceBySource = useMemo(
    () => artifacts.evidence.reduce<Record<string, number>>((acc, e) => ({ ...acc, [e.source_handle]: (acc[e.source_handle] ?? 0) + 1 }), {}),
    [artifacts.evidence],
  );

  if (error && !run) return <Alert title="Could not load this research run">{error}</Alert>;
  if (!run) return <p className="text-sm text-slate-500" role="status">Loading…</p>;

  const terminal = TERMINAL_STATUSES.has(run.status);
  const status = live.terminal ? run.status : (live.phase ?? run.status);
  const counts: Partial<Record<Tab, number>> = {
    report: artifacts.reports.length,
    sources: artifacts.sources.length,
    claims: artifacts.claims.length,
    evaluation: artifacts.evaluations.length,
  };

  function cite(handle: string) {
    setTab("sources");
    setHighlight(handle);
    requestAnimationFrame(() => document.getElementById(`source-${handle}`)?.scrollIntoView({ behavior: "smooth", block: "center" }));
  }

  async function cancel() {
    if (!window.confirm("Cancel this research run? Partial results are kept.")) return;
    setCancelling(true);
    try {
      await api(`/runs/${id}/cancel`, { method: "POST" });
      await reload();
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setCancelling(false);
    }
  }

  return (
    <>
      <PageHeader
        title={<span className="line-clamp-2">{run.objective}</span>}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={status} />
            <span className="capitalize">{run.depth} depth</span>·<span>created {formatDate(run.created_at)}</span>
            {run.final_score != null && <>·<span>score {run.final_score.toFixed(1)}</span></>}
            {!terminal && (
              <span className="text-xs text-slate-400" data-testid="connection">
                {connection === "live" ? "● live" : connection === "reconnecting" ? "reconnecting…" : connection}
              </span>
            )}
          </span>
        }
        actions={
          <>
            {!terminal && (
              <Button variant="danger" onClick={() => void cancel()} busy={cancelling} disabled={run.cancel_requested}>
                {run.cancel_requested ? "Cancelling…" : "Cancel"}
              </Button>
            )}
            {artifacts.reports.length > 0 && (
              <>
                <a href={`${API_BASE}/runs/${id}/export?format=markdown`} download className={buttonClass("secondary")}>
                  Export Markdown
                </a>
                <a href={`${API_BASE}/runs/${id}/export?format=json`} download className={buttonClass("secondary")}>
                  Export JSON
                </a>
              </>
            )}
            <Link href={`/research/new?from=${id}`} className={buttonClass("ghost")}>
              Duplicate
            </Link>
          </>
        }
      />

      <div className="mb-6 space-y-3">
        {run.mode === "demo" && <DemoBanner />}
        {run.status === "failed" && (
          <Alert title="This run failed">
            {run.error_message ?? "An unexpected error stopped the run."} {artifacts.reports.length > 0 && "Partial results are available below."}
          </Alert>
        )}
        {run.status === "cancelled" && <Alert tone="warning">This run was cancelled. Results gathered before cancellation are kept.</Alert>}
        {run.status === "completed_with_limitations" && (
          <Alert tone="warning" title="Completed with limitations">
            The report did not fully meet the quality bar or some tasks could not be completed. See the limitations and evaluation.
          </Alert>
        )}
        {actionError && <Alert>{actionError}</Alert>}
        {error && run && <Alert tone="warning">Showing the last loaded data: {error}</Alert>}
      </div>

      <div role="tablist" aria-label="Run views" className="mb-6 flex gap-1 overflow-x-auto border-b border-slate-200 dark:border-slate-800">
        {TABS.map((t) => (
          <button
            key={t}
            role="tab"
            id={`tab-${t}`}
            aria-selected={tab === t}
            aria-controls={`panel-${t}`}
            onClick={() => setTab(t)}
            className={cx(
              "-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm",
              tab === t ? "border-indigo-600 font-medium text-indigo-700 dark:text-indigo-300" : "border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-200",
            )}
          >
            {TAB_LABEL[t]}
            {counts[t] ? <span className="ml-1.5 rounded-full bg-slate-100 px-1.5 text-xs dark:bg-slate-800">{counts[t]}</span> : null}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "progress" && <ProgressView run={run} artifacts={artifacts} live={live} />}
        {tab === "report" && <ReportView reports={artifacts.reports} finalReportId={run.final_report_id} onCite={cite} />}
        {tab === "sources" && <SourcesView sources={artifacts.sources} highlight={highlight} evidenceBySource={evidenceBySource} />}
        {tab === "claims" && <ClaimsView claims={artifacts.claims} artifacts={artifacts} onCite={cite} />}
        {tab === "evaluation" && <EvaluationView evaluations={artifacts.evaluations} />}
      </div>
    </>
  );
}

export default function WorkspacePage() {
  return (
    <AppShell>
      <Workspace />
    </AppShell>
  );
}
