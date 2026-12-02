"""Composition root for providers and research tools (the only place that knows concrete adapters)."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx

from app.agents.mock_behaviours import MOCK_HANDLERS
from app.core.config import Settings
from app.core.errors import ValidationFailed
from app.net.egress import (
    EgressDenied,
    EgressPolicy,
    Resolver,
    build_client,
    system_resolver,
    validate_url_syntax,
)
from app.providers.anthropic import AnthropicProvider
from app.providers.base import ErrorKind, LLMProvider, ProviderError
from app.providers.catalog import CATALOG
from app.providers.gemini import GeminiProvider
from app.providers.mock import FaultSpec, MockProvider
from app.providers.openai_compat import OpenAICompatibleProvider
from app.tools.fixtures import FixtureCorpus, load_corpus
from app.tools.search import BraveSearch, FixtureSearch, SearchBackend, TavilySearch

STRUCTURED_MODES = {"json_schema", "json_object", "prompt", "tool"}


def egress_policy(settings: Settings) -> EgressPolicy:
    if settings.is_production:
        return EgressPolicy()
    return EgressPolicy(
        allow_private=settings.allow_private_provider_endpoints,
        trusted_origins=frozenset(o.rstrip("/") for o in settings.trusted_local_endpoints),
    )


def validate_base_url(kind: str, base_url: str | None, settings: Settings) -> str | None:
    info = CATALOG[kind]
    if not base_url:
        if info.base_url_required:
            raise ValidationFailed("A base URL is required for this provider.")
        return None
    if not info.base_url_configurable:
        raise ValidationFailed("This provider does not accept a custom base URL.")
    base_url = base_url.strip().rstrip("/")
    policy = egress_policy(settings)
    if policy.origin_trusted(base_url):
        return base_url
    try:
        scheme, _host, _port = validate_url_syntax(base_url)
    except EgressDenied as exc:
        raise ValidationFailed(f"Base URL rejected: {exc}") from exc
    if settings.is_production and scheme != "https":
        raise ValidationFailed("Custom endpoints must use HTTPS.")
    if urlsplit(base_url).query or urlsplit(base_url).fragment:
        raise ValidationFailed("Base URL must not contain a query string or fragment.")
    return base_url


def validate_params(kind: str, params: dict[str, Any]) -> dict[str, Any]:
    allowed = {"temperature", "structured_output", "context_window", "pricing"}
    unknown = set(params) - allowed
    if unknown:
        raise ValidationFailed(f"Unknown provider parameters: {', '.join(sorted(unknown))}")
    out: dict[str, Any] = {}
    if "temperature" in params and params["temperature"] is not None:
        t = float(params["temperature"])
        if not 0 <= t <= 2:
            raise ValidationFailed("temperature must be between 0 and 2")
        out["temperature"] = t
    if params.get("structured_output"):
        if kind != "openai_compatible" or params["structured_output"] not in {
            "json_schema",
            "json_object",
            "prompt",
        }:
            raise ValidationFailed(
                "structured_output can only be set for OpenAI-compatible endpoints (json_schema | json_object | prompt)"
            )
        out["structured_output"] = params["structured_output"]
    if params.get("context_window"):
        out["context_window"] = int(params["context_window"])
    if params.get("pricing"):
        p = params["pricing"]
        try:
            out["pricing"] = {
                "input_per_mtok": float(p["input_per_mtok"]),
                "output_per_mtok": float(p["output_per_mtok"]),
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationFailed(
                "pricing needs numeric input_per_mtok and output_per_mtok (USD per million tokens)"
            ) from exc
        if min(out["pricing"].values()) < 0:
            raise ValidationFailed("pricing must not be negative")
    return out


class ProviderFactory:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        mock_faults: list[FaultSpec] | None = None,
        mock_latency: float | None = None,
        resolver: Resolver = system_resolver,
    ) -> None:
        self.settings = settings
        self._transport = transport  # test hook: inject httpx.MockTransport
        self._resolver = resolver  # test hook: keep tests independent of real DNS
        self._mock_faults = mock_faults
        self._mock_latency = settings.mock_latency_seconds if mock_latency is None else mock_latency
        self._clients: list[httpx.AsyncClient] = []

    def http_client(self, timeout: float = 120.0) -> httpx.AsyncClient:
        client = build_client(
            egress_policy(self.settings),
            timeout=timeout,
            resolver=self._resolver,
            inner=self._transport,
            headers={"User-Agent": "NexusResearch/0.1 (+research agent)"},
        )
        self._clients.append(client)
        return client

    def corpus(self) -> FixtureCorpus:
        return load_corpus(str(self.settings.fixture_corpus_path))

    def llm(
        self, kind: str, *, api_key: str | None, base_url: str | None, params: dict[str, Any]
    ) -> LLMProvider:
        info = CATALOG.get(kind)
        if info is None or info.category != "llm":
            raise ProviderError(ErrorKind.INVALID_CONFIG, f"unknown LLM provider kind {kind!r}")
        if info.requires_api_key and not api_key:
            raise ProviderError(
                ErrorKind.AUTHENTICATION,
                "no credential is available for this provider "
                "(session credentials expire; re-enter the key in Settings)",
                provider=kind,
            )
        if kind == "mock":
            return MockProvider(MOCK_HANDLERS, faults=self._mock_faults, latency_seconds=self._mock_latency)
        client = self.http_client()
        if kind in {"openai", "openai_compatible"}:
            return OpenAICompatibleProvider(
                kind=kind,
                client=client,
                api_key=api_key,
                base_url=base_url,
                structured_mode=params.get("structured_output"),
                context_window=params.get("context_window"),
            )
        if kind == "anthropic":
            return AnthropicProvider(client=client, api_key=api_key, base_url=base_url)
        if kind == "gemini":
            return GeminiProvider(client=client, api_key=api_key, base_url=base_url)
        raise ProviderError(ErrorKind.INVALID_CONFIG, f"no adapter for {kind!r}")  # pragma: no cover

    def search(self, kind: str, *, api_key: str | None) -> SearchBackend:
        if kind == "fixture":
            return FixtureSearch(self.corpus())
        if not api_key:
            raise ProviderError(
                ErrorKind.AUTHENTICATION, f"no credential is available for search integration {kind!r}"
            )
        if kind == "tavily":
            return TavilySearch(self.http_client(30), api_key)
        if kind == "brave":
            return BraveSearch(self.http_client(30), api_key)
        raise ProviderError(ErrorKind.INVALID_CONFIG, f"unknown search integration {kind!r}")

    async def aclose(self) -> None:
        for client in self._clients:
            await client.aclose()
        self._clients.clear()
