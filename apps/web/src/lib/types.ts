import type { components } from "./api-schema";

type S = components["schemas"];

export type Me = S["MeOut"];
export type RunSummary = S["RunSummary"];
export type RunDetail = S["RunDetail"];
export type RunPage = S["Page_RunSummary_"];
export type ResearchRequest = S["ResearchRequest"];
export type LimitOverrides = S["LimitOverrides"];
export type RoleRouting = S["RoleRouting"];
export type TaskOut = S["TaskOut"];
export type SourceOut = S["SourceOut"];
export type EvidenceOut = S["EvidenceOut"];
export type ClaimOut = S["ClaimOut"];
export type ReportOut = S["ReportOut"];
export type EvaluationOut = S["EvaluationOut"];
export type RunEvent = S["EventOut"];
export type ProviderConfig = S["ProviderConfigOut"];
export type ProviderConfigIn = S["ProviderConfigIn"];
export type ProviderKind = S["ProviderKindInfo"];
export type ConnectionTest = S["ConnectionTestOut"];
export type ModelInfo = S["ModelOut"];
export type UserSettings = S["SettingsOut"];
export type SettingsIn = S["SettingsIn"];

export type Depth = ResearchRequest["depth"];

export interface GraphNode {
  id: string;
  title: string;
  status: string;
  origin: string;
  revision_round: number;
  attempts: number;
}

export interface RunGraph {
  nodes: GraphNode[];
  edges: { from: string; to: string }[];
  levels: string[][];
}

export interface DepthPreset {
  max_tasks: number;
  max_concurrent_workers: number;
  max_model_calls: number;
  max_search_requests: number;
  max_sources: number;
  max_duration_seconds: number;
  max_revision_rounds: number;
  max_total_tokens: number | null;
  max_estimated_cost_usd: number | null;
}

export interface ResearchConfig {
  depth_presets: Record<Depth, DepthPreset>;
  rubric: { weights: Record<string, number>; pass_threshold: number };
}

export const AGENT_ROLES = ["planner", "researcher", "analyst", "verifier", "synthesizer", "judge"] as const;
export type AgentRole = (typeof AGENT_ROLES)[number];

export const TERMINAL_STATUSES = new Set(["completed", "completed_with_limitations", "failed", "cancelled"]);
