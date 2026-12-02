"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { PageHeader, AppShell } from "@/components/shell";
import { Alert, Button, buttonClass, Card, DemoBadge, EmptyState, Input, Select, StatusBadge } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { formatDate, STATUS_LABELS } from "@/lib/format";
import type { RunPage } from "@/lib/types";

const PAGE_SIZE = 20;

function History() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<RunPage | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
    if (query) params.set("q", query);
    if (status) params.set("status", status);
    try {
      setPage(await api<RunPage>(`/runs?${params}`));
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    }
  }, [offset, query, status]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- data fetch on filter change
    void load();
  }, [load]);

  // Refresh while any listed run is still in progress.
  const anyActive = page?.items.some((r) => !["completed", "completed_with_limitations", "failed", "cancelled"].includes(r.status));
  useEffect(() => {
    if (!anyActive) return;
    const t = setInterval(() => void load(), 4000);
    return () => clearInterval(t);
  }, [anyActive, load]);

  async function remove(id: string) {
    if (!window.confirm("Delete this research run and all of its results? This cannot be undone.")) return;
    try {
      await api<void>(`/runs/${id}`, { method: "DELETE" });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <>
      <PageHeader
        title="Research history"
        description="All of your research runs. Runs continue in the background when you close the page."
        actions={
          <Link href="/research/new" className={buttonClass()}>
            New research
          </Link>
        }
      />
      <form
        className="mb-4 flex flex-wrap gap-2"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          setOffset(0);
          setQuery(q.trim());
        }}
      >
        <label htmlFor="search" className="sr-only">
          Search objectives
        </label>
        <Input id="search" placeholder="Search objectives…" value={q} onChange={(e) => setQ(e.target.value)} className="max-w-sm" />
        <label htmlFor="status" className="sr-only">
          Filter by status
        </label>
        <Select
          id="status"
          value={status}
          onChange={(e) => {
            setOffset(0);
            setStatus(e.target.value);
          }}
          className="w-auto"
        >
          <option value="">All statuses</option>
          {Object.entries(STATUS_LABELS).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </Select>
        <Button type="submit" variant="secondary">
          Search
        </Button>
      </form>
      {error && <Alert>{error}</Alert>}
      {page && page.items.length === 0 ? (
        <EmptyState title={query || status ? "No runs match these filters." : "No research yet."}>
          {!query && !status && (
            <Link href="/research/new" className="text-indigo-600 hover:underline">
              Start your first research run
            </Link>
          )}
        </EmptyState>
      ) : (
        <Card className="overflow-hidden">
          <div className="-m-4 overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500 dark:bg-slate-800/60">
                <tr>
                  <th className="px-4 py-2 font-medium">Objective</th>
                  <th className="px-4 py-2 font-medium">Status</th>
                  <th className="px-4 py-2 font-medium">Score</th>
                  <th className="px-4 py-2 font-medium">Depth</th>
                  <th className="px-4 py-2 font-medium">Created</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {page?.items.map((run) => (
                  <tr key={run.id} data-testid="run-row" className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                    <td className="max-w-md px-4 py-3">
                      <Link href={`/research/${run.id}`} className="line-clamp-2 font-medium hover:text-indigo-600">
                        {run.objective}
                      </Link>
                      {run.mode === "demo" && (
                        <span className="mt-1 inline-block">
                          <DemoBadge />
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={run.status} />
                    </td>
                    <td className="px-4 py-3 tabular-nums">{run.final_score != null ? run.final_score.toFixed(1) : "—"}</td>
                    <td className="px-4 py-3 capitalize">{run.depth}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-500">{formatDate(run.created_at)}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      <Link href={`/research/new?from=${run.id}`} className="mr-3 text-xs text-slate-600 hover:underline dark:text-slate-300">
                        Duplicate
                      </Link>
                      <button type="button" onClick={() => void remove(run.id)} className="text-xs text-rose-600 hover:underline">
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      {page && page.total > PAGE_SIZE && (
        <nav className="mt-4 flex items-center justify-between text-sm" aria-label="Pagination">
          <span className="text-slate-500">
            {offset + 1}–{Math.min(offset + PAGE_SIZE, page.total)} of {page.total}
          </span>
          <div className="flex gap-2">
            <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}>
              Previous
            </Button>
            <Button variant="secondary" disabled={offset + PAGE_SIZE >= page.total} onClick={() => setOffset((o) => o + PAGE_SIZE)}>
              Next
            </Button>
          </div>
        </nav>
      )}
    </>
  );
}

export default function HistoryPage() {
  return (
    <AppShell>
      <History />
    </AppShell>
  );
}
