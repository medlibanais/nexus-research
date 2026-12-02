"use client";

import { useEffect, useState } from "react";

import { AppShell, PageHeader } from "@/components/shell";
import { Alert, Badge, Card, EmptyState } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";

/** Shape of evaluations/results/latest.json written by the benchmark runner. */
interface BenchmarkResults {
  available: boolean;
  message?: string;
  generated_at?: string;
  mode?: string;
  dataset?: { name: string; cases: number };
  metric_labels?: Record<string, string>;
  systems?: Record<string, { label: string; metrics: Record<string, number | null> }>;
  cases?: { id: string; category: string; results: Record<string, Record<string, unknown>> }[];
  robustness?: { id: string; expectation: string; observed: Record<string, unknown> }[];
  notes?: string[];
  git_sha?: string | null;
}

const pct = (v: unknown) => (typeof v === "number" ? `${Math.round(v * 100)}%` : "—");

function fmt(v: number | string | null | undefined): string {
  if (v == null) return "—";
  if (typeof v === "string") return v;
  return Number.isInteger(v) ? String(v) : v.toFixed(2);
}

function Benchmarks() {
  const [data, setData] = useState<BenchmarkResults | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<BenchmarkResults>("/benchmarks").then(setData, (e: unknown) => setError(errorMessage(e)));
  }, []);

  if (error) return <Alert>{error}</Alert>;
  if (!data) return <p className="text-sm text-slate-500" role="status">Loading…</p>;
  if (!data.available || !data.systems) return <EmptyState title="No benchmark results yet.">{data.message}</EmptyState>;

  const systems = Object.entries(data.systems);
  const metrics = Object.keys(systems[0]?.[1].metrics ?? {});
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-500">
        {data.mode === "demo" && <Badge tone="warning">Deterministic demo benchmark</Badge>}
        <span>
          {data.dataset?.name} · {data.dataset?.cases} cases · generated {formatDate(data.generated_at)}
          {data.git_sha ? ` · code ${data.git_sha}` : ""}
        </span>
      </div>
      {data.mode === "demo" && (
        <Alert tone="warning">
          These results were produced with the mock model and the synthetic fixture corpus. They demonstrate the evaluation pipeline and
          the effect of the architecture (planning, verification, revision) under identical conditions; they are not a measure of real
          model quality.
        </Alert>
      )}
      <Card title="Multi-agent vs. single-agent baseline">
        <div className="-m-4 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500 dark:bg-slate-800/60">
              <tr>
                <th className="px-4 py-2 font-medium">Metric</th>
                {systems.map(([k, s]) => (
                  <th key={k} className="px-4 py-2 text-right font-medium">{s.label}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {metrics.map((m) => (
                <tr key={m}>
                  <td className="px-4 py-2">{data.metric_labels?.[m] ?? m}</td>
                  {systems.map(([k, s]) => (
                    <td key={k} className="px-4 py-2 text-right tabular-nums">{fmt(s.metrics[m])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {data.cases && data.cases.length > 0 && (
        <Card title="Per case">
          <div className="-m-4 overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500 dark:bg-slate-800/60">
                <tr>
                  <th className="px-4 py-2 font-medium">Case</th>
                  <th className="px-4 py-2 text-right font-medium">Fact coverage (multi / baseline)</th>
                  <th className="px-4 py-2 text-right font-medium">Grounded (multi / baseline)</th>
                  <th className="px-4 py-2 text-right font-medium">Model calls (multi / baseline)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.cases.map((c) => {
                  const m = c.results.multi_agent ?? {};
                  const b = c.results.baseline ?? {};
                  return (
                    <tr key={c.id}>
                      <td className="px-4 py-2">
                        {c.id} <span className="text-xs text-slate-500">({c.category})</span>
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums">{pct(m.fact_coverage)} / {pct(b.fact_coverage)}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{pct(m.grounded_sentence_ratio)} / {pct(b.grounded_sentence_ratio)}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{String(m.model_calls ?? "—")} / {String(b.model_calls ?? "—")}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      {data.robustness && data.robustness.length > 0 && (
        <Card title="Robustness (multi-agent only: injected model misbehaviour)">
          <ul className="space-y-3 text-sm">
            {data.robustness.map((r) => (
              <li key={r.id}>
                <p className="font-medium">{r.id}</p>
                <p className="text-slate-500">Expected: {r.expectation}</p>
                <p className="mt-1 font-mono text-xs">
                  status {String(r.observed.status)} · report {String(r.observed.report_kind)} · revisions {String(r.observed.revision_rounds)} ·
                  invalid citations generated {String(r.observed.invalid_citations_generated)} / in final {String(r.observed.final_invalid_citations)} ·
                  plan rejected {String(r.observed.plan_rejected)}
                </p>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {data.notes && data.notes.length > 0 && (
        <Card title="Methodology notes">
          <ul className="list-disc space-y-1 pl-5 text-sm">{data.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </Card>
      )}
    </div>
  );
}

export default function BenchmarksPage() {
  return (
    <AppShell>
      <PageHeader title="Benchmarks" description="Committed results from the evaluation runner in evaluations/. Nothing on this page is computed on request." />
      <Benchmarks />
    </AppShell>
  );
}
