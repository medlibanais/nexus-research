import { type NextRequest, NextResponse } from "next/server";

import { buildCsp, generateNonce } from "@/lib/csp";

// Sets a per-request nonce-based CSP on HTML pages. Next.js reads the nonce from the request's
// Content-Security-Policy header while rendering and stamps it on its own scripts; the root layout
// reads x-nonce for its theme script. Production only, as before: the dev server's hot reload
// does not run under a strict policy.
export function proxy(request: NextRequest) {
  if (process.env.NODE_ENV !== "production") return NextResponse.next();
  const nonce = generateNonce();
  const csp = buildCsp(nonce);
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  matcher: [
    {
      // /api is proxied to FastAPI, which sets its own strict CSP; static assets need none.
      source: "/((?!api|_next/static|_next/image|favicon.ico).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
