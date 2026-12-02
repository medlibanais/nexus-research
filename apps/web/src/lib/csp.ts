// Content Security Policy for HTML responses. Built per request by src/proxy.ts with a fresh nonce,
// so scripts run only if Next.js (or our own layout) stamped them with that nonce: no 'unsafe-inline'
// and no 'unsafe-eval' for scripts in production.
//
// style-src keeps 'unsafe-inline': React style attributes cannot carry a nonce, and inline styles
// cannot execute code. Everything else is same-origin only.

export function generateNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return btoa(String.fromCharCode(...bytes));
}

export function buildCsp(nonce: string, { dev = false }: { dev?: boolean } = {}): string {
  if (!/^[A-Za-z0-9+/=]{16,}$/.test(nonce)) throw new Error("invalid CSP nonce");
  return [
    "default-src 'self'",
    // 'strict-dynamic' lets nonce-trusted Next.js chunks load further chunks; 'self' is the fallback
    // for browsers without CSP3. React dev tooling needs eval, production never does.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}
