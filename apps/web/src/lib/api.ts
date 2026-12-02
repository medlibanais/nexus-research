/**
 * Thin client for the Nexus API. Same-origin requests (Next proxies /api/* to FastAPI), so the
 * HttpOnly session cookie is sent automatically and no credential is ever handled in JavaScript.
 * Mutating requests carry the CSRF token obtained from /auth/me, /auth/login or /auth/register.
 */

export const API_BASE = "/api/v1";

export interface ErrorEnvelope {
  error: { code: string; message: string; request_id: string | null; details: Record<string, unknown> | null };
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> | null = null,
    readonly requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** Field-level messages from a 422 validation error, if any. */
  fieldErrors(): Record<string, string> {
    const errors = (this.details?.errors as { field: string; message: string }[] | undefined) ?? [];
    return Object.fromEntries(errors.map((e) => [e.field, e.message]));
  }
}

let csrfToken = "";

export function setCsrfToken(token: string): void {
  csrfToken = token;
}

export function parseError(status: number, body: unknown, requestId: string | null): ApiError {
  const env = body as Partial<ErrorEnvelope> | null;
  if (env && typeof env === "object" && env.error && typeof env.error.message === "string") {
    return new ApiError(status, env.error.code, env.error.message, env.error.details ?? null, env.error.request_id ?? requestId);
  }
  const fallback =
    status === 0 ? "Cannot reach the server. Check your connection." : `Request failed (HTTP ${status}).`;
  return new ApiError(status, status === 0 ? "network_error" : "http_error", fallback, null, requestId);
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export async function api<T>(
  path: string,
  options: { method?: Method; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrfToken;
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      credentials: "same-origin",
      cache: "no-store",
      signal: options.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw parseError(0, null, null);
  }
  const requestId = response.headers.get("x-request-id");
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw parseError(response.status, body, requestId);
  return body as T;
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return "Something went wrong.";
}
