"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";

import { AppShell, PageHeader } from "@/components/shell";
import { Alert, Button, Card, Field, Input, Select, Textarea } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { formatDuration } from "@/lib/format";
import type {
  Depth,
  LimitOverrides,
  ProviderConfig,
  ResearchConfig,
  ResearchRequest,
  RoleRouting,
  RunDetail,
  UserSettings,
} from "@/lib/types";

const DEPTHS: { value: Depth; label: string; blurb: string }[] = [
  { value: "quick", label: "Quick", blurb: "A few focused tasks; fastest and cheapest." },
  { value: "standard", label: "Standard", blurb: "Balanced breadth, verification and revision." },
  { value: "deep", label: "Deep", blurb: "More tasks, sources and revision rounds." },
];

const LIMIT_FIELDS: { key: keyof LimitOverrides; label: string; step?: string }[] = [
  { key: "max_model_calls", label: "Max model calls" },
  { key: "max_search_requests", label: "Max search requests" },
  { key: "max_concurrent_workers", label: "Parallel workers" },
  { key: "max_revision_rounds", label: "Max revision rounds" },
  { key: "max_duration_seconds", label: "Max duration (seconds)" },
  { key: "max_total_tokens", label: "Max total tokens" },
  { key: "max_estimated_cost_usd", label: "Max estimated cost (USD)", step: "0.01" },
];

function NewResearch() {
  const router = useRouter();
  const params = useSearchParams();
  const fromId = params.get("from");

  const [providers, setProviders] = useState<ProviderConfig[]>([]);
  const [config, setConfig] = useState<ResearchConfig | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [objective, setObjective] = useState("");
  const [instructions, setInstructions] = useState("");
  const [depth, setDepth] = useState<Depth>("standard");
  const [routing, setRouting] = useState<Record<string, RoleRouting>>({});
  const [searchId, setSearchId] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sourcePrefs, setSourcePrefs] = useState("");
  const [limits, setLimits] = useState<Record<string, string>>({});
  const [showAdvanced, setShowAdvanced] = useState(false);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [prov, cfg, settings, dup] = await Promise.all([
          api<ProviderConfig[]>("/providers"),
          api<ResearchConfig>("/config/research"),
          api<UserSettings>("/settings"),
          fromId ? api<Partial<ResearchRequest>>(`/runs/${fromId}/duplicate`) : Promise.resolve(null),
        ]);
        if (cancelled) return;
        setProviders(prov);
        setConfig(cfg);
        const defaults = settings.research_defaults as { search_provider_config_id?: string; default_depth?: Depth };
        setRouting((dup?.routing ?? settings.routing) as Record<string, RoleRouting>);
        setSearchId(dup?.search_provider_config_id ?? defaults.search_provider_config_id ?? "");
        setDepth(dup?.depth ?? defaults.default_depth ?? "standard");
        if (dup) {
          setObjective(dup.objective ?? "");
          setInstructions(dup.instructions ?? "");
          setDateFrom(dup.date_from ?? "");
          setDateTo(dup.date_to ?? "");
          setSourcePrefs((dup.source_preferences ?? []).join(", "));
        }
      } catch (err) {
        if (!cancelled) setLoadError(errorMessage(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [fromId]);

  const llmProviders = providers.filter((p) => p.category === "llm");
  const searchProviders = providers.filter((p) => p.category === "search");
  const defaultRoute = routing.default;
  const selectedLlm = llmProviders.find((p) => p.id === defaultRoute?.provider_config_id);
  const selectedSearch = searchProviders.find((p) => p.id === searchId);
  const isDemo = selectedLlm?.demo_only || selectedSearch?.demo_only;
  const overriddenRoles = Object.keys(routing).filter((r) => r !== "default");
  const preset = config?.depth_presets[depth];

  const missingCredential = [selectedLlm, selectedSearch].filter(
    (p): p is ProviderConfig => !!p && p.requires_api_key && !p.credential_available,
  );

  function setDefaultProvider(id: string) {
    const p = llmProviders.find((x) => x.id === id);
    setRouting((r) => ({ ...r, default: { provider_config_id: id, model: p?.default_model ?? "", fallbacks: [] } }));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setFieldErrors({});
    const limitOverrides: LimitOverrides = {};
    for (const f of LIMIT_FIELDS) {
      const raw = limits[f.key]?.trim();
      if (raw) (limitOverrides as Record<string, number>)[f.key] = Number(raw);
    }
    const body: ResearchRequest = {
      objective: objective.trim(),
      instructions: instructions.trim(),
      depth,
      routing: defaultRoute ? routing : null,
      search_provider_config_id: searchId || null,
      date_from: dateFrom || null,
      date_to: dateTo || null,
      source_preferences: sourcePrefs
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      limits: Object.keys(limitOverrides).length ? limitOverrides : null,
      idempotency_key: crypto.randomUUID(),
    };
    try {
      const run = await api<RunDetail>("/runs", { method: "POST", body });
      router.push(`/research/${run.id}`);
    } catch (err) {
      setError(errorMessage(err));
      if (err instanceof ApiError) setFieldErrors(err.fieldErrors());
      setBusy(false);
    }
  }

  if (loadError) return <Alert title="Could not load your configuration">{loadError}</Alert>;

  return (
    <>
      <PageHeader
        title={fromId ? "Duplicate research" : "New research"}
        description="Describe what you want to find out. A planner breaks it into tasks that researcher agents work on in parallel; every claim is checked against retrieved evidence."
      />
      <form onSubmit={submit} className="grid gap-6 lg:grid-cols-3" noValidate>
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <div className="space-y-4">
              <Field label="Research objective" htmlFor="objective" error={fieldErrors.objective} hint="Be specific about the question, scope and what a useful answer looks like.">
                <Textarea
                  id="objective"
                  required
                  rows={4}
                  minLength={10}
                  maxLength={2000}
                  value={objective}
                  onChange={(e) => setObjective(e.target.value)}
                  placeholder="e.g. Compare open-source vector databases for production retrieval-augmented generation: indexing, filtering, scaling and operational cost."
                />
              </Field>
              <Field label="Additional instructions (optional)" htmlFor="instructions" error={fieldErrors.instructions}>
                <Textarea id="instructions" rows={3} maxLength={4000} value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="Audience, format, things to emphasise or avoid…" />
              </Field>
            </div>
          </Card>

          <Card title="Depth">
            <fieldset>
              <legend className="sr-only">Research depth</legend>
              <div className="grid gap-3 sm:grid-cols-3">
                {DEPTHS.map((d) => (
                  <label
                    key={d.value}
                    className={`cursor-pointer rounded-md border p-3 text-sm ${depth === d.value ? "border-indigo-500 ring-2 ring-indigo-500/20" : "border-slate-200 dark:border-slate-700"}`}
                  >
                    <input type="radio" name="depth" value={d.value} checked={depth === d.value} onChange={() => setDepth(d.value)} className="sr-only" />
                    <span className="font-medium">{d.label}</span>
                    <span className="mt-1 block text-xs text-slate-500">{d.blurb}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            {preset && (
              <p className="mt-3 text-xs text-slate-500" data-testid="depth-limits">
                Up to {preset.max_tasks} tasks, {preset.max_concurrent_workers} in parallel · {preset.max_model_calls} model calls ·{" "}
                {preset.max_search_requests} searches · {preset.max_sources} sources · {preset.max_revision_rounds} revision rounds · time
                limit {formatDuration(preset.max_duration_seconds)}
              </p>
            )}
          </Card>

          <Card title={<button type="button" onClick={() => setShowAdvanced((s) => !s)} aria-expanded={showAdvanced}>{showAdvanced ? "▾" : "▸"} Advanced options</button>}>
            {showAdvanced ? (
              <div className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Sources published from" htmlFor="date_from" error={fieldErrors.date_from}>
                    <Input id="date_from" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
                  </Field>
                  <Field label="Sources published until" htmlFor="date_to" error={fieldErrors.date_to}>
                    <Input id="date_to" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
                  </Field>
                </div>
                <Field label="Source preferences" htmlFor="source_prefs" hint="Comma-separated, e.g. peer-reviewed, official documentation, benchmarks.">
                  <Input id="source_prefs" value={sourcePrefs} onChange={(e) => setSourcePrefs(e.target.value)} />
                </Field>
                <div>
                  <p className="mb-2 text-sm font-medium">Resource limits</p>
                  <p className="mb-3 text-xs text-slate-500">Leave blank to use the depth preset. Limits are enforced before every model call and search.</p>
                  <div className="grid gap-3 sm:grid-cols-2">
                    {LIMIT_FIELDS.map((f) => (
                      <Field key={f.key} label={f.label} htmlFor={`limit_${f.key}`} error={fieldErrors[`limits.${f.key}`]}>
                        <Input
                          id={`limit_${f.key}`}
                          type="number"
                          min={0}
                          step={f.step ?? "1"}
                          inputMode="decimal"
                          value={limits[f.key] ?? ""}
                          onChange={(e) => setLimits((l) => ({ ...l, [f.key]: e.target.value }))}
                          placeholder={preset && f.key in preset ? String((preset as unknown as Record<string, unknown>)[f.key] ?? "none") : ""}
                        />
                      </Field>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">Date range, source preferences and resource limits.</p>
            )}
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Models & integrations">
            <div className="space-y-4">
              <Field label="Model provider" htmlFor="provider">
                <Select id="provider" value={defaultRoute?.provider_config_id ?? ""} onChange={(e) => setDefaultProvider(e.target.value)}>
                  <option value="" disabled>
                    Choose a provider…
                  </option>
                  {llmProviders.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.label}
                      {p.demo_only ? " (demo)" : ""}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Model" htmlFor="model" hint="Used for every agent unless a role override is configured in Settings.">
                <Input
                  id="model"
                  value={defaultRoute?.model ?? ""}
                  onChange={(e) =>
                    defaultRoute && setRouting((r) => ({ ...r, default: { ...defaultRoute, model: e.target.value } }))
                  }
                  disabled={!defaultRoute}
                />
              </Field>
              {overriddenRoles.length > 0 && (
                <p className="text-xs text-slate-500">Role overrides from Settings apply to: {overriddenRoles.join(", ")}.</p>
              )}
              <Field label="Research integration (search)" htmlFor="search" error={fieldErrors.search_provider_config_id}>
                <Select id="search" value={searchId} onChange={(e) => setSearchId(e.target.value)}>
                  <option value="" disabled>
                    Choose an integration…
                  </option>
                  {searchProviders.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.label}
                      {p.demo_only ? " (demo)" : ""}
                    </option>
                  ))}
                </Select>
              </Field>
              <p className="text-xs">
                <Link href="/settings" className="text-indigo-600 hover:underline dark:text-indigo-400">
                  Manage providers and keys →
                </Link>
              </p>
            </div>
          </Card>
          {isDemo && (
            <Alert tone="warning" title="Demo mode">
              This configuration uses the deterministic mock model and/or the synthetic fixture corpus. Results are labelled as demo output
              and are not real research.
            </Alert>
          )}
          {missingCredential.map((p) => (
            <Alert key={p.id} tone="warning" title="API key needed">
              {p.label} has no usable API key. <Link href="/settings" className="underline">Add one in Settings</Link>.
            </Alert>
          ))}
          {error && <Alert>{error}</Alert>}
          <Button type="submit" busy={busy} className="w-full" disabled={objective.trim().length < 10}>
            Start research
          </Button>
        </div>
      </form>
    </>
  );
}

export default function NewResearchPage() {
  return (
    <AppShell>
      <Suspense>
        <NewResearch />
      </Suspense>
    </AppShell>
  );
}
