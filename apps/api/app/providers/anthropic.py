"""Adapter for the Anthropic Messages API. Structured output uses a forced tool call."""

from __future__ import annotations

from typing import Any

import httpx

from app.providers.base import (
    ErrorKind,
    GenerationRequest,
    GenerationResult,
    LLMProvider,
    ModelInfo,
    ProviderCapabilities,
    ProviderError,
    TokenUsage,
)
from app.providers.http import get_json, post_json

ANTHROPIC_BASE_URL = "https://api.anthropic.com"
ANTHROPIC_VERSION = "2023-06-01"


class AnthropicProvider(LLMProvider):
    kind = "anthropic"

    def __init__(
        self, *, client: httpx.AsyncClient, api_key: str | None, base_url: str | None = None
    ) -> None:
        if not api_key:
            raise ProviderError(ErrorKind.INVALID_CONFIG, "an API key is required", provider=self.kind)
        self._client = client
        self._api_key = api_key
        self._base = (base_url or ANTHROPIC_BASE_URL).rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

    def capabilities(self, model: str | None = None) -> ProviderCapabilities:
        return ProviderCapabilities(
            structured_output="tool",
            tool_calling=True,
            streaming=False,  # streaming is not wired in this adapter; callers degrade to full responses
            usage_reporting=True,
            model_discovery=True,
        )

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        payload: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_output_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
        }
        if request.system:
            payload["system"] = request.system
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.response_schema is not None:
            payload["tools"] = [
                {
                    "name": request.schema_name,
                    "description": "Return the result in exactly this structure.",
                    "input_schema": request.response_schema,
                }
            ]
            payload["tool_choice"] = {"type": "tool", "name": request.schema_name}
        payload.update(request.extra_params)
        body, latency = await post_json(
            self._client,
            self.kind,
            f"{self._base}/v1/messages",
            payload,
            headers=self._headers(),
            timeout=request.timeout_seconds,
        )
        blocks = body.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        structured = next(
            (b.get("input") for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"),
            None,
        )
        if request.response_schema is not None and not isinstance(structured, dict):
            raise ProviderError(
                ErrorKind.MALFORMED_OUTPUT,
                "model did not return the structured tool call",
                provider=self.kind,
            )
        usage = body.get("usage") or {}
        return GenerationResult(
            text=text,
            model=str(body.get("model") or request.model),
            usage=TokenUsage(usage.get("input_tokens"), usage.get("output_tokens")),
            latency_ms=latency,
            finish_reason=body.get("stop_reason"),
            structured=structured if isinstance(structured, dict) else None,
        )

    async def list_models(self) -> list[ModelInfo]:
        body = await get_json(
            self._client, self.kind, f"{self._base}/v1/models?limit=100", headers=self._headers()
        )
        return [
            ModelInfo(id=str(m["id"]), display_name=m.get("display_name"))
            for m in body.get("data") or []
            if isinstance(m, dict) and "id" in m
        ]
