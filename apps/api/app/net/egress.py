"""Outbound network policy: SSRF protection for provider endpoints and webpage retrieval.

Defences implemented here:

* scheme allow-list (http/https only), no userinfo in URLs, bounded ports;
* every resolved address must be globally routable — loopback, private, link-local (including
  cloud metadata 169.254.169.254 / fd00:ec2::254), CGNAT, multicast and reserved ranges are refused;
* DNS pinning: :class:`PinnedTransport` resolves the host once, validates the addresses, then
  connects to the validated IP while keeping the original Host header and TLS SNI/certificate
  hostname. A second DNS answer (DNS rebinding) therefore cannot redirect the connection;
* redirects are never followed automatically; callers use :func:`safe_get` which re-validates
  every hop.

Private endpoints (e.g. a local Ollama) are only permitted through an explicit development-only
:class:`EgressPolicy` and are rejected by configuration validation in production.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

ALLOWED_SCHEMES = {"http", "https"}
BLOCKED_PORTS = {0, 22, 23, 25, 110, 143, 445, 3306, 5432, 6379, 9200, 11211, 27017}
CGNAT = ipaddress.ip_network("100.64.0.0/10")
METADATA_HOSTS = {"metadata.google.internal", "metadata", "instance-data"}

Resolver = Callable[[str, int], Awaitable[list[str]]]


class EgressDenied(Exception):
    """The destination is not permitted by the outbound network policy."""


class ResolutionFailed(EgressDenied):
    """The host name could not be resolved (a DNS or network problem, not a policy decision)."""


@dataclass(frozen=True)
class EgressPolicy:
    allow_private: bool = False
    trusted_origins: frozenset[str] = field(default_factory=frozenset)

    def origin_trusted(self, url: str) -> bool:
        return _origin(url) in self.trusted_origins


def _origin(url: str) -> str:
    parts = urlsplit(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return f"{parts.scheme}://{(parts.hostname or '').lower()}:{port}"


def is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if addr in CGNAT:
        return False
    return bool(addr.is_global) and not (
        addr.is_loopback or addr.is_private or addr.is_link_local or addr.is_multicast or addr.is_reserved
    )


def validate_url_syntax(url: str) -> tuple[str, str, int]:
    """Return (scheme, host, port) or raise :class:`EgressDenied`."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise EgressDenied("malformed URL") from exc
    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise EgressDenied(f"URL scheme {scheme or '(none)'!r} is not allowed")
    if parts.username or parts.password:
        raise EgressDenied("credentials embedded in URLs are not allowed")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise EgressDenied("URL has no host")
    if host in METADATA_HOSTS or host.endswith(".internal") or host == "localhost":
        raise EgressDenied("internal hostnames are not allowed")
    port = port or (443 if scheme == "https" else 80)
    if port in BLOCKED_PORTS:
        raise EgressDenied(f"port {port} is not allowed")
    return scheme, host, port


async def system_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return sorted({str(info[4][0]) for info in infos})


async def resolve_checked(url: str, policy: EgressPolicy, resolver: Resolver = system_resolver) -> str:
    """Validate ``url`` against ``policy`` and return the IP to connect to."""
    if policy.origin_trusted(url):
        # Explicitly trusted development origin (e.g. http://localhost:11434). Validate only scheme.
        parts = urlsplit(url)
        if parts.scheme not in ALLOWED_SCHEMES or not parts.hostname:
            raise EgressDenied("malformed trusted URL")
        try:
            ips = await resolver(parts.hostname, parts.port or 80)
        except OSError as exc:
            raise ResolutionFailed(f"could not resolve host {parts.hostname!r}") from exc
        if not ips:
            raise ResolutionFailed(f"host {parts.hostname!r} did not resolve")
        return ips[0]
    _, host, port = validate_url_syntax(url)
    try:
        literal = ipaddress.ip_address(host.strip("[]"))
        ips = [str(literal)]
    except ValueError:
        try:
            ips = await resolver(host, port)
        except OSError as exc:
            raise ResolutionFailed(f"could not resolve host {host!r}") from exc
    if not ips:
        raise ResolutionFailed(f"host {host!r} did not resolve")
    if not policy.allow_private:
        bad = [ip for ip in ips if not is_public_ip(ip)]
        if bad:
            raise EgressDenied("destination resolves to a non-public address")
    return ips[0]


class PinnedTransport(httpx.AsyncBaseTransport):
    """httpx transport that validates and pins DNS resolution for every request."""

    def __init__(
        self,
        policy: EgressPolicy,
        *,
        resolver: Resolver = system_resolver,
        inner: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._policy = policy
        self._resolver = resolver
        self._inner = inner or httpx.AsyncHTTPTransport(retries=0)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        ip = await resolve_checked(url, self._policy, self._resolver)
        host = request.url.host
        if host != ip.strip("[]"):
            pinned_host = f"[{ip}]" if ":" in ip else ip
            request.url = request.url.copy_with(host=pinned_host.strip("[]"))
            request.headers["Host"] = host if request.url.port is None else f"{host}:{request.url.port}"
            request.extensions = {**request.extensions, "sni_hostname": host}
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def build_client(
    policy: EgressPolicy,
    *,
    timeout: float,
    resolver: Resolver = system_resolver,
    inner: httpx.AsyncBaseTransport | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=PinnedTransport(policy, resolver=resolver, inner=inner),
        timeout=httpx.Timeout(timeout, connect=min(timeout, 10.0)),
        follow_redirects=False,
        headers=headers,
    )


@dataclass
class FetchResult:
    final_url: str
    status_code: int
    content_type: str
    body: bytes
    redirects: list[str]


class FetchTooLarge(Exception):
    pass


class UnsupportedContentType(Exception):
    pass


async def safe_get(
    client: httpx.AsyncClient,
    url: str,
    *,
    max_bytes: int,
    allowed_content_types: Iterable[str],
    max_redirects: int = 5,
    deadline_seconds: float = 20.0,
) -> FetchResult:
    """GET ``url`` following redirects manually; every hop passes through the pinned transport."""
    allowed = tuple(allowed_content_types)
    redirects: list[str] = []
    current = url

    async def _run() -> FetchResult:
        nonlocal current
        for _ in range(max_redirects + 1):
            validate_url_syntax(current)
            async with client.stream("GET", current) as resp:
                if resp.status_code in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("location")
                    if not location:
                        raise EgressDenied("redirect without location")
                    # Join against the hostname-based URL (the pinned transport rewrites the
                    # request host to an IP); the next hop is re-validated at the top of the loop.
                    current = str(httpx.URL(current).join(location))
                    redirects.append(current)
                    continue
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if allowed and not any(ctype.startswith(a) for a in allowed):
                    raise UnsupportedContentType(ctype or "unknown")
                declared = resp.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    raise FetchTooLarge(f"declared size {declared} exceeds limit")
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise FetchTooLarge(f"response exceeds {max_bytes} bytes")
                    chunks.append(chunk)
                return FetchResult(current, resp.status_code, ctype, b"".join(chunks), redirects)
        raise EgressDenied("too many redirects")

    return await asyncio.wait_for(_run(), timeout=deadline_seconds)
