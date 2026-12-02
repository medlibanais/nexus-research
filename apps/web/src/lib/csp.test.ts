import { describe, expect, it } from "vitest";

import { buildCsp, generateNonce } from "./csp";

function directive(csp: string, name: string): string {
  return csp.split("; ").find((d) => d.startsWith(`${name} `)) ?? "";
}

describe("content security policy", () => {
  it("production script-src relies on a nonce, never on unsafe-inline or eval", () => {
    const nonce = generateNonce();
    const scripts = directive(buildCsp(nonce), "script-src");
    expect(scripts).toContain(`'nonce-${nonce}'`);
    expect(scripts).toContain("'strict-dynamic'");
    expect(scripts).not.toContain("unsafe-inline");
    expect(scripts).not.toContain("unsafe-eval");
  });

  it("only the dev policy allows eval", () => {
    expect(directive(buildCsp(generateNonce(), { dev: true }), "script-src")).toContain("'unsafe-eval'");
  });

  it("keeps framing, plugins and foreign connections blocked", () => {
    const csp = buildCsp(generateNonce());
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("object-src 'none'");
    expect(csp).toContain("connect-src 'self'");
  });

  it("nonces are fresh and cannot inject directives", () => {
    expect(generateNonce()).not.toEqual(generateNonce());
    expect(() => buildCsp("abc'; script-src *")).toThrow();
  });
});
