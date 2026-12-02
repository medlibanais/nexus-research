"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";

import { api, API_BASE, errorMessage } from "./api";
import { applyEvent, initialLiveState, TERMINAL_EVENT_TYPES, type LiveState } from "./live";
import type {
  ClaimOut,
  EvaluationOut,
  EvidenceOut,
  ReportOut,
  RunDetail,
  RunEvent,
  RunGraph,
  SourceOut,
  TaskOut,
} from "./types";
import { TERMINAL_STATUSES } from "./types";

export interface RunArtifacts {
  tasks: TaskOut[];
  graph: RunGraph | null;
  reports: ReportOut[];
  sources: SourceOut[];
  evidence: EvidenceOut[];
  claims: ClaimOut[];
  evaluations: EvaluationOut[];
}

const EMPTY: RunArtifacts = { tasks: [], graph: null, reports: [], sources: [], evidence: [], claims: [], evaluations: [] };

// Events after which persisted structure (tasks, reports, sources…) is worth re-reading.
const STRUCTURAL = new Set([
  "plan.generated",
  "task.scheduled",
  "task.completed",
  "task.failed",
  "task.skipped",
  "verification.completed",
  "report.drafted",
  "evaluation.completed",
  "revision.requested",
]);

export type Connection = "connecting" | "live" | "reconnecting" | "closed";

export function useRun(runId: string) {
  const [run, setRun] = useState<RunDetail | null>(null);
  const [artifacts, setArtifacts] = useState<RunArtifacts>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [connection, setConnection] = useState<Connection>("connecting");
  const [live, dispatch] = useReducer((s: LiveState, e: RunEvent) => applyEvent(s, e), undefined, initialLiveState);
  const refreshTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [detail, tasks, graph, reports, sources, evidence, claims, evaluations] = await Promise.all([
        api<RunDetail>(`/runs/${runId}`),
        api<TaskOut[]>(`/runs/${runId}/tasks`),
        api<RunGraph>(`/runs/${runId}/graph`),
        api<ReportOut[]>(`/runs/${runId}/reports`),
        api<SourceOut[]>(`/runs/${runId}/sources`),
        api<EvidenceOut[]>(`/runs/${runId}/evidence`),
        api<ClaimOut[]>(`/runs/${runId}/claims`),
        api<EvaluationOut[]>(`/runs/${runId}/evaluations`),
      ]);
      setRun(detail);
      setArtifacts({ tasks, graph, reports, sources, evidence, claims, evaluations });
      setError(null);
      return detail;
    } catch (err) {
      setError(errorMessage(err));
      return null;
    }
  }, [runId]);

  const scheduleRefresh = useCallback(() => {
    if (refreshTimer.current) return;
    refreshTimer.current = setTimeout(() => {
      refreshTimer.current = null;
      void loadAll();
    }, 600);
  }, [loadAll]);

  useEffect(() => {
    let source: EventSource | null = null;
    let disposed = false;

    // eslint-disable-next-line react-hooks/set-state-in-effect -- async load, then subscribe to the external event stream
    void loadAll().then((detail) => {
      if (disposed || !detail) return;
      // The stream replays the full persisted event log from the start, then follows live events.
      source = new EventSource(`${API_BASE}/runs/${runId}/events/stream`, { withCredentials: true });
      source.onopen = () => setConnection("live");
      source.onerror = () => {
        // EventSource reconnects by itself, sending Last-Event-ID so nothing is missed or duplicated.
        setConnection(source?.readyState === EventSource.CLOSED ? "closed" : "reconnecting");
      };
      source.onmessage = () => undefined;
      const handler = (msg: MessageEvent<string>) => {
        const event = JSON.parse(msg.data) as RunEvent;
        dispatch(event);
        if (TERMINAL_EVENT_TYPES.has(event.type)) {
          source?.close();
          setConnection("closed");
          void loadAll();
        } else if (STRUCTURAL.has(event.type) || event.type === "run.phase_changed") {
          scheduleRefresh();
        }
      };
      // Named SSE events: subscribe to every type the backend emits.
      for (const type of EVENT_TYPES) source.addEventListener(type, handler as EventListener);
      if (TERMINAL_STATUSES.has(detail.status)) setConnection("live");
    });

    return () => {
      disposed = true;
      source?.close();
      if (refreshTimer.current) clearTimeout(refreshTimer.current);
      refreshTimer.current = null;
    };
  }, [runId, loadAll, scheduleRefresh]);

  return { run, artifacts, live, error, connection, reload: loadAll };
}

export const EVENT_TYPES = [
  "run.created",
  "run.started",
  "run.resumed",
  "run.phase_changed",
  "plan.generated",
  "plan.rejected",
  "task.scheduled",
  "task.started",
  "task.completed",
  "task.failed",
  "task.skipped",
  "task.retry",
  "tool.invoked",
  "source.retrieved",
  "evidence.extracted",
  "analysis.completed",
  "verification.completed",
  "report.drafted",
  "evaluation.completed",
  "revision.requested",
  "budget.exhausted",
  "usage.updated",
  "model.fallback",
  "run.completed",
  "run.failed",
  "run.cancelled",
];
