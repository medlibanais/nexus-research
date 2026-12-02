import { fileURLToPath } from "node:url";

import type { NextConfig } from "next";

// The browser only ever talks to this origin; /api/* is proxied to FastAPI so the session cookie
// stays first-party (SameSite=Lax, HttpOnly) and no CORS is needed in the default deployment.
// NEXUS_API_HOSTPORT ("host:port", as hosting platforms such as Render expose a private service)
// takes precedence over NEXUS_API_ORIGIN when set.
const apiHostPort = process.env.NEXUS_API_HOSTPORT?.trim();
const apiOrigin = apiHostPort
  ? `http://${apiHostPort}`
  : process.env.NEXUS_API_ORIGIN || "http://127.0.0.1:8000";

// The Content-Security-Policy for pages is set per request with a nonce in src/proxy.ts.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // Dev server only: E2E tests address it as 127.0.0.1.
  allowedDevOrigins: ["127.0.0.1"],
  // Pin the workspace root so lockfiles outside the repository are never picked up.
  turbopack: { root: fileURLToPath(new URL(".", import.meta.url)) },
  // Compression would buffer text/event-stream responses proxied through the rewrite.
  compress: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
