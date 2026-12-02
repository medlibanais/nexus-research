"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AppShell, PageHeader } from "@/components/shell";
import { Alert, Badge, Button, Card, EmptyState, Field, Input, Select } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import {
  AGENT_ROLES,
  type ConnectionTest,
  type Depth,
  type ModelInfo,
  type ProviderConfig,
  type ProviderKind,
  type RoleRouting,
  type UserSettings,
} from "@/lib/types";

/* ----------------------------------------------------------------------------- add provider */

function AddProvider({ catalog, onAdded }: { catalog: ProviderKind[]; onAdded: () => Promise<void> }) {
  const [kind, setKind] = useState("");
  const [label, setLabel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const info = catalog.find((c) => c.kind === kind);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!info) return;
    setBusy(true);
    setError(null);
    setFieldErrors({});
    try {
      await api("/providers", {
        method: "POST",
        body: { category: info.category, kind, label: label.trim() || info.label, base_url: baseUrl.trim() || null, default_model: model.trim() || null },
      });
      setKind("");
      setLabel("");
      setBaseUrl("");
      setModel("");
      await onAdded();
    } catch (err) {
      setError(errorMessage(err));
      if (err instanceof ApiError) setFieldErrors(err.fieldErrors());
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Add a provider or integration">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <Field label="Type" htmlFor="kind">
          <Select
            id="kind"
            value={kind}
            onChange={(e) => {
              // Type-specific fields never carry over to a different provider type.
              setKind(e.target.value);
              setBaseUrl("");
              setModel("");
              setError(null);
              setFieldErrors({});
            }}
          >
            <option value="">Choose…</option>
            <optgroup label="Language models">
              {catalog.filter((c) => c.category === "llm" && !c.demo_only).map((c) => (
                <option key={c.kind} value={c.kind}>{c.label}</option>
              ))}
            </optgroup>
            <optgroup label="Research (search) integrations">
              {catalog.filter((c) => c.category === "search" && !c.demo_only).map((c) => (
                <option key={c.kind} value={c.kind}>{c.label}</option>
              ))}
            </optgroup>
          </Select>
        </Field>
        {info && (
          <>
            <p className="text-xs text-slate-500">
              {info.description}
              {info.signup_note ? ` ${info.signup_note}` : ""}
            </p>
            <Field label="Name" htmlFor="label" error={fieldErrors.label}>
              <Input id="label" value={label} onChange={(e) => setLabel(e.target.value)} placeholder={info.label} maxLength={80} />
            </Field>
            {info.base_url_configurable && (
              <Field
                label={info.base_url_required ? "Base URL" : "Base URL (optional)"}
                htmlFor="base_url"
                error={fieldErrors.base_url}
                hint="Must be a public HTTPS endpoint. Private and local network addresses are blocked unless your administrator allow-listed them."
              >
                <Input id="base_url" type="url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder={info.default_base_url ?? "https://…/v1"} />
              </Field>
            )}
            {info.category === "llm" && (
              <Field label="Default model" htmlFor="default_model" error={fieldErrors.default_model} hint={info.model_discovery ? "You can pick from the provider's model list after adding a key." : "Enter the exact model identifier."}>
                <Input id="default_model" value={model} onChange={(e) => setModel(e.target.value)} />
              </Field>
            )}
          </>
        )}
        {error && <Alert>{error}</Alert>}
        <Button type="submit" disabled={!info} busy={busy}>
          Add
        </Button>
      </form>
    </Card>
  );
}

/* ----------------------------------------------------------------------------- provider card */

function ProviderCard({ provider, ttlMinutes, savedAvailable, onChange }: { provider: ProviderConfig; ttlMinutes: number; savedAvailable: boolean; onChange: () => Promise<void> }) {
  const [apiKey, setApiKey] = useState("");
  const [mode, setMode] = useState<"session" | "saved">("session");
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);
  const [models, setModels] = useState<ModelInfo[] | null>(null);
  const [model, setModel] = useState(provider.default_model ?? "");

  async function run(action: string, fn: () => Promise<void>) {
    setBusy(action);
    setMessage(null);
    try {
      await fn();
    } catch (err) {
      setMessage({ tone: "danger", text: errorMessage(err) });
    } finally {
      setBusy(null);
    }
  }

  const saveKey = (e: FormEvent) => {
    e.preventDefault();
    void run("key", async () => {
      await api(`/providers/${provider.id}/credential`, { method: "PUT", body: { api_key: apiKey, mode } });
      setApiKey(""); // never keep the key in memory longer than needed
      setMessage({ tone: "success", text: mode === "saved" ? "Key encrypted and saved." : `Key stored for this session (expires after ${ttlMinutes} minutes of inactivity or at logout).` });
      await onChange();
    });
  };

  return (
    <li className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900" data-testid="provider-card">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{provider.label}</p>
          <p className="text-xs text-slate-500">
            {provider.kind}
            {provider.base_url ? ` · ${provider.base_url}` : ""}
            {provider.default_model ? ` · model ${provider.default_model}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {provider.demo_only && <Badge tone="warning">Demo</Badge>}
          {provider.requires_api_key &&
            (provider.credential_available ? (
              <Badge tone="success">
                Key {provider.credential_hint} · {provider.credential_mode}
              </Badge>
            ) : (
              <Badge tone="warning">No key</Badge>
            ))}
          {provider.last_test_ok != null && (
            <Badge tone={provider.last_test_ok ? "success" : "danger"} >
              {provider.last_test_ok ? "Connection OK" : "Connection failed"}
            </Badge>
          )}
        </div>
      </div>
      {provider.last_test_message && (
        <p className="mt-2 text-xs text-slate-500">
          Last test {formatDate(provider.last_test_at)}: {provider.last_test_message}
        </p>
      )}

      {provider.requires_api_key && (
        <form onSubmit={saveKey} className="mt-4 grid gap-3 sm:grid-cols-[1fr_auto_auto]" autoComplete="off">
          <label htmlFor={`key-${provider.id}`} className="sr-only">API key for {provider.label}</label>
          <Input
            id={`key-${provider.id}`}
            type="password"
            autoComplete="off"
            spellCheck={false}
            placeholder={provider.credential_available ? "Replace API key…" : "Paste API key…"}
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
          />
          <Select aria-label="Key storage" value={mode} onChange={(e) => setMode(e.target.value as "session" | "saved")} className="w-auto">
            <option value="session">This session only</option>
            <option value="saved" disabled={!savedAvailable}>Save encrypted</option>
          </Select>
          <Button type="submit" disabled={apiKey.trim().length < 8} busy={busy === "key"}>
            Save key
          </Button>
        </form>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          variant="secondary"
          busy={busy === "test"}
          onClick={() =>
            void run("test", async () => {
              const r = await api<ConnectionTest>(`/providers/${provider.id}/test`, { method: "POST" });
              setMessage({ tone: r.ok ? "success" : "danger", text: r.message });
              await onChange();
            })
          }
        >
          Test connection
        </Button>
        {provider.category === "llm" && !provider.demo_only && (
          <Button
            variant="secondary"
            busy={busy === "models"}
            onClick={() => void run("models", async () => setModels(await api<ModelInfo[]>(`/providers/${provider.id}/models`)))}
          >
            List models
          </Button>
        )}
        {provider.requires_api_key && provider.credential_available && (
          <Button
            variant="ghost"
            busy={busy === "forget"}
            onClick={() =>
              void run("forget", async () => {
                await api(`/providers/${provider.id}/credential`, { method: "DELETE" });
                setMessage({ tone: "info", text: "Key removed." });
                await onChange();
              })
            }
          >
            Remove key
          </Button>
        )}
        <Button
          variant="ghost"
          className="ml-auto text-rose-600"
          busy={busy === "delete"}
          onClick={() => {
            if (!window.confirm(`Delete ${provider.label}? Runs that use it will need another provider.`)) return;
            void run("delete", async () => {
              await api(`/providers/${provider.id}`, { method: "DELETE" });
              await onChange();
            });
          }}
        >
          Delete
        </Button>
      </div>

      {models && (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <Field label="Default model" htmlFor={`model-${provider.id}`}>
            <Select id={`model-${provider.id}`} value={model} onChange={(e) => setModel(e.target.value)}>
              <option value="">Choose…</option>
              {models.map((m) => (
                <option key={m.id} value={m.id}>{m.display_name ?? m.id}</option>
              ))}
            </Select>
          </Field>
          <Button
            variant="secondary"
            disabled={!model}
            busy={busy === "model"}
            onClick={() =>
              void run("model", async () => {
                await api(`/providers/${provider.id}`, { method: "PATCH", body: { default_model: model } });
                setMessage({ tone: "success", text: `Default model set to ${model}.` });
                await onChange();
              })
            }
          >
            Use this model
          </Button>
        </div>
      )}
      {message && (
        <div className="mt-3">
          <Alert tone={message.tone}>{message.text}</Alert>
        </div>
      )}
    </li>
  );
}

/* ----------------------------------------------------------------------------- routing */

function RoutingEditor({ providers, settings, onSaved }: { providers: ProviderConfig[]; settings: UserSettings; onSaved: () => Promise<void> }) {
  const llms = providers.filter((p) => p.category === "llm");
  const searches = providers.filter((p) => p.category === "search");
  const defaults = settings.research_defaults as { search_provider_config_id?: string; default_depth?: Depth };
  const [routing, setRouting] = useState<Record<string, RoleRouting>>(settings.routing as Record<string, RoleRouting>);
  const [searchId, setSearchId] = useState(defaults.search_provider_config_id ?? "");
  const [depth, setDepth] = useState<Depth>(defaults.default_depth ?? "standard");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "success" | "danger"; text: string } | null>(null);

  function setRole(role: string, providerId: string, model?: string) {
    setRouting((r) => {
      const next = { ...r };
      if (!providerId) delete next[role];
      else {
        const p = llms.find((x) => x.id === providerId);
        next[role] = { provider_config_id: providerId, model: model ?? (r[role]?.provider_config_id === providerId ? r[role]!.model : (p?.default_model ?? "")), fallbacks: r[role]?.fallbacks ?? [] };
      }
      return next;
    });
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      await api("/settings", { method: "PUT", body: { routing, search_provider_config_id: searchId || null, default_depth: depth } });
      setMessage({ tone: "success", text: "Defaults saved." });
      await onSaved();
    } catch (err) {
      setMessage({ tone: "danger", text: errorMessage(err) });
    } finally {
      setBusy(false);
    }
  }

  const roles = ["default", ...AGENT_ROLES];
  return (
    <Card title="Model routing & defaults">
      <form onSubmit={save} className="space-y-4">
        <p className="text-xs text-slate-500">
          The default model is used by every agent. Optionally route individual roles (for example a cheaper model for researchers and a stronger one for the judge).
        </p>
        <div className="space-y-2">
          {roles.map((role) => (
            <div key={role} className="grid items-center gap-2 sm:grid-cols-[7rem_1fr_1fr]">
              <span className="text-sm font-medium capitalize">{role}</span>
              <Select aria-label={`${role} provider`} value={routing[role]?.provider_config_id ?? ""} onChange={(e) => setRole(role, e.target.value)}>
                <option value="">{role === "default" ? "Choose…" : "Use default"}</option>
                {llms.map((p) => (
                  <option key={p.id} value={p.id}>{p.label}</option>
                ))}
              </Select>
              <Input
                aria-label={`${role} model`}
                placeholder="model id"
                value={routing[role]?.model ?? ""}
                disabled={!routing[role]}
                onChange={(e) => setRole(role, routing[role]!.provider_config_id, e.target.value)}
              />
            </div>
          ))}
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Default research integration" htmlFor="default_search">
            <Select id="default_search" value={searchId} onChange={(e) => setSearchId(e.target.value)}>
              <option value="">Choose…</option>
              {searches.map((p) => (
                <option key={p.id} value={p.id}>{p.label}</option>
              ))}
            </Select>
          </Field>
          <Field label="Default depth" htmlFor="default_depth">
            <Select id="default_depth" value={depth} onChange={(e) => setDepth(e.target.value as Depth)}>
              <option value="quick">Quick</option>
              <option value="standard">Standard</option>
              <option value="deep">Deep</option>
            </Select>
          </Field>
        </div>
        {message && <Alert tone={message.tone}>{message.text}</Alert>}
        <Button type="submit" busy={busy} disabled={!routing.default}>
          Save defaults
        </Button>
      </form>
    </Card>
  );
}

/* ----------------------------------------------------------------------------- page */

function Settings() {
  const [providers, setProviders] = useState<ProviderConfig[] | null>(null);
  const [catalog, setCatalog] = useState<ProviderKind[]>([]);
  const [settings, setSettings] = useState<UserSettings | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [p, c, s] = await Promise.all([api<ProviderConfig[]>("/providers"), api<ProviderKind[]>("/providers/catalog"), api<UserSettings>("/settings")]);
      setProviders(p);
      setCatalog(c);
      setSettings(s);
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial data load
    void load();
  }, [load]);

  if (error) return <Alert>{error}</Alert>;
  if (!providers || !settings) return <p className="text-sm text-slate-500" role="status">Loading…</p>;

  return (
    <>
      <PageHeader
        title="Settings"
        description="Bring your own keys. Keys are never shown again after saving, never sent to the browser, and never written to logs or exports."
      />
      {!settings.saved_credentials_available && (
        <div className="mb-4">
          <Alert tone="info">Saving keys is disabled on this server (no encryption key configured). Keys can be used for the current session only.</Alert>
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card title="Providers & integrations">
            {providers.length === 0 ? (
              <EmptyState title="No providers configured." />
            ) : (
              <ul className="space-y-3">
                {providers.map((p) => (
                  <ProviderCard key={p.id} provider={p} ttlMinutes={settings.session_credential_ttl_minutes} savedAvailable={settings.saved_credentials_available} onChange={load} />
                ))}
              </ul>
            )}
          </Card>
          <RoutingEditor key={JSON.stringify(settings.routing) + JSON.stringify(settings.research_defaults)} providers={providers} settings={settings} onSaved={load} />
        </div>
        <div>
          <AddProvider catalog={catalog} onAdded={load} />
        </div>
      </div>
    </>
  );
}

export default function SettingsPage() {
  return (
    <AppShell>
      <Settings />
    </AppShell>
  );
}
