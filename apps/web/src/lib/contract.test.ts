import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { EVENT_TYPES } from "./use-run";

const eventsPy = fileURLToPath(new URL("../../../api/app/orchestration/events.py", import.meta.url));

describe("frontend/backend contract", () => {
  it("subscribes to every event type the backend emits", () => {
    const backend = [...readFileSync(eventsPy, "utf8").matchAll(/^\s+[A-Z_]+ = "([a-z_.]+)"$/gm)].map((m) => m[1]);
    expect(backend.length).toBeGreaterThan(20);
    expect([...EVENT_TYPES].sort()).toEqual([...backend].sort());
  });
});
