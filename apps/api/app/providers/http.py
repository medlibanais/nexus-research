"""Shared HTTP plumbing for provider adapters: error normalization and JSON requests."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.core.logging import scrub_text
from app.net.egress import EgressDenied, ResolutionFailed
from app.providers.base import ErrorKind, ProviderError

CONTEXT_HINTS = (
    "context length",
    "context_length",
    "maximum context",
    "too many tokens",
    "prompt is too long",
)


def _provider_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return scrub_text(resp.text[:300])
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        msg = str(err.get("message") or err.get("type") or "")
    elif isinstance(err, str):
        msg = err
    else:
        msg = str(body)[:300]
    return scrub_text(msg[:300])


def _retry_after(resp: httpx.Response) -> float | None:
    value = resp.headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def classify_response(provider: str, resp: httpx.Response) -> ProviderError:
    status = resp.status_code
    msg = _provider_message(resp)
    lowered = msg.lower()
    if status in (401, 403):
        kind = ErrorKind.AUTHENTICATION
    elif status == 404:
        kind = ErrorKind.INVALID_CONFIG
        msg = msg or "endpoint or model not found"
    elif status == 408:
        kind = ErrorKind.TIMEOUT
    elif status == 429:
        kind = (
            ErrorKind.PERMANENT
            if "insufficient_quota" in lowered or "quota" in lowered
            else ErrorKind.RATE_LIMITED
        )
    elif status in (400, 413, 422):
        kind = (
            ErrorKind.CONTEXT_LENGTH if any(h in lowered for h in CONTEXT_HINTS) else ErrorKind.INVALID_CONFIG
        )
    elif status in (409, 425) or status >= 500:
        kind = ErrorKind.TRANSIENT
    else:
        kind = ErrorKind.PERMANENT
    return ProviderError(
        kind,
        f"{provider} returned HTTP {status}: {msg}" if msg else f"{provider} returned HTTP {status}",
        provider=provider,
        status_code=status,
        retry_after=_retry_after(resp),
    )


def _resolution_error(provider: str, exc: ResolutionFailed) -> ProviderError:
    # A DNS failure is usually a temporary network problem (retryable); a persistent one points at a
    # mistyped base URL. Either way it is not a policy rejection, so do not report it as one.
    return ProviderError(
        ErrorKind.TRANSIENT,
        f"{provider} endpoint unreachable: {exc} (check the base URL and the server's DNS/network)",
        provider=provider,
    )


async def post_json(
    client: httpx.AsyncClient,
    provider: str,
    url: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str],
    timeout: float,
) -> tuple[dict[str, Any], int]:
    """POST JSON and return (body, latency_ms); raise a normalized :class:`ProviderError`."""
    started = time.perf_counter()
    try:
        resp = await client.post(url, json=payload, headers=headers, timeout=timeout)
    except ResolutionFailed as exc:
        raise _resolution_error(provider, exc) from exc
    except EgressDenied as exc:
        raise ProviderError(
            ErrorKind.INVALID_CONFIG, f"endpoint blocked by network policy: {exc}", provider=provider
        ) from exc
    except httpx.TimeoutException as exc:
        raise ProviderError(ErrorKind.TIMEOUT, f"{provider} timed out", provider=provider) from exc
    except httpx.TransportError as exc:
        raise ProviderError(
            ErrorKind.TRANSIENT, f"{provider} connection error: {type(exc).__name__}", provider=provider
        ) from exc
    latency = int((time.perf_counter() - started) * 1000)
    if resp.status_code >= 400:
        raise classify_response(provider, resp)
    try:
        body = resp.json()
    except ValueError as exc:
        raise ProviderError(
            ErrorKind.MALFORMED_OUTPUT, f"{provider} returned non-JSON body", provider=provider
        ) from exc
    if not isinstance(body, dict):
        raise ProviderError(
            ErrorKind.MALFORMED_OUTPUT, f"{provider} returned unexpected body", provider=provider
        )
    return body, latency


async def get_json(
    client: httpx.AsyncClient, provider: str, url: str, *, headers: dict[str, str], timeout: float = 20.0
) -> dict[str, Any]:
    try:
        resp = await client.get(url, headers=headers, timeout=timeout)
    except ResolutionFailed as exc:
        raise _resolution_error(provider, exc) from exc
    except EgressDenied as exc:
        raise ProviderError(
            ErrorKind.INVALID_CONFIG, f"endpoint blocked by network policy: {exc}", provider=provider
        ) from exc
    except httpx.TimeoutException as exc:
        raise ProviderError(ErrorKind.TIMEOUT, f"{provider} timed out", provider=provider) from exc
    except httpx.TransportError as exc:
        raise ProviderError(
            ErrorKind.TRANSIENT, f"{provider} connection error: {type(exc).__name__}", provider=provider
        ) from exc
    if resp.status_code >= 400:
        raise classify_response(provider, resp)
    try:
        body = resp.json()
    except ValueError as exc:
        raise ProviderError(
            ErrorKind.MALFORMED_OUTPUT, f"{provider} returned non-JSON body", provider=provider
        ) from exc
    return body if isinstance(body, dict) else {"data": body}
