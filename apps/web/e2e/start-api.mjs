// Starts an isolated API for end-to-end tests: fresh SQLite database, migrations applied,
// embedded worker, deterministic mock provider with a small latency so progress is observable.
// Never uses real providers or paid APIs.
import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const apiDir = resolve(here, "..", "..", "api");
const dataDir = join(here, ".data");
const port = process.env.E2E_API_PORT ?? "8100";

function python() {
  if (process.env.NEXUS_PYTHON) return process.env.NEXUS_PYTHON;
  const win = join(apiDir, ".venv", "Scripts", "python.exe");
  const nix = join(apiDir, ".venv", "bin", "python");
  if (existsSync(win)) return win;
  if (existsSync(nix)) return nix;
  return "python";
}

rmSync(dataDir, { recursive: true, force: true });
mkdirSync(dataDir, { recursive: true });

const env = {
  ...process.env,
  NEXUS_ENVIRONMENT: "development",
  NEXUS_DATABASE_URL: `sqlite+aiosqlite:///${join(dataDir, "e2e.db").replaceAll("\\", "/")}`,
  NEXUS_ENCRYPTION_KEYS: `v1:${randomBytes(32).toString("base64")}`,
  NEXUS_EMBEDDED_WORKER: "true",
  NEXUS_MOCK_LATENCY_SECONDS: process.env.NEXUS_MOCK_LATENCY_SECONDS ?? "0.5",
  NEXUS_LOG_JSON: "false",
  NEXUS_LOG_LEVEL: "WARNING",
};

const migrate = spawnSync(python(), ["-m", "alembic", "upgrade", "head"], { cwd: apiDir, env, stdio: "inherit" });
if (migrate.status !== 0) process.exit(migrate.status ?? 1);

const api = spawn(python(), ["-m", "uvicorn", "app.main:app_factory", "--factory", "--host", "127.0.0.1", "--port", port], {
  cwd: apiDir,
  env,
  stdio: "inherit",
});
const stop = () => api.kill();
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
process.on("exit", stop);
api.on("exit", (code) => process.exit(code ?? 0));
