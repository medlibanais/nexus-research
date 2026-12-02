import { fileURLToPath } from "node:url";

import type { NextConfig } from "next";

// The browser only ever talks to this origin; /api/* is proxied to FastAPI so the session cookie
// stays first-party (SameSite=Lax, HttpOnly) and no CORS is needed in the default deployment.
const apiOrigin = process.env.NEXUS_API_ORIGIN ?? "http://127.0.0.1:8000";

// Production CSP. Next.js injects inline bootstrap scripts, so script-src needs 'unsafe-inline'
// (no nonce plumbing); everything else is same-origin only. The dev server additionally needs eval
// for hot reload, so the policy is applied to production builds only.
const contentSecurityPolicy = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self'",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  ...(process.env.NODE_ENV === "production" ? [{ key: "Content-Security-Policy", value: contentSecurityPolicy }] : []),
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
