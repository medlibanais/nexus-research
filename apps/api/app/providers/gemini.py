"""Adapter for the Google Gemini API (generateContent).

Structured output uses JSON response mode (``responseMimeType: application/json``) with the schema
described in the prompt; the result is validated by :class:`app.providers.client.LLMClient`.
"""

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

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(LLMProvider):
    kind = "gemini"

    def __init__(
        self, *, client: httpx.AsyncClient, api_key: str | None, base_url: str | None = None
    ) -> None:
        if not api_key:
            raise ProviderError(ErrorKind.INVALID_CONFIG, "an API key is required", provider=self.kind)
        self._client = client
        self._api_key = api_key
        self._base = (base_url or GEMINI_BASE_URL).rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self._api_key, "content-type": "application/json"}

    def capabilities(self, model: str | None = None) -> ProviderCapabilities:
        return ProviderCapabilities(
            structured_output="json_object",
            tool_calling=True,
            streaming=False,
            usage_reporting=True,
            model_discovery=True,
        )

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in request.messages
        ]
        generation_config: dict[str, Any] = {"maxOutputTokens": request.max_output_tokens}
        if request.temperature is not None:
            generation_config["temperature"] = request.temperature
        if request.response_schema is not None:
            generation_config["responseMimeType"] = "application/json"
        payload: dict[str, Any] = {"contents": contents, "generationConfig": generation_config}
        if request.system:
            payload["systemInstruction"] = {"parts": [{"text": request.system}]}
        payload.update(request.extra_params)
        model = request.model.removeprefix("models/")
        body, latency = await post_json(
            self._client,
            self.kind,
            f"{self._base}/models/{model}:generateContent",
            payload,
            headers=self._headers(),
            timeout=request.timeout_seconds,
        )
        candidates = body.get("candidates") or []
        if not candidates:
            reason = (body.get("promptFeedback") or {}).get("blockReason")
            if reason:
                raise ProviderError(
                    ErrorKind.CONTENT_FILTERED, f"prompt blocked: {reason}", provider=self.kind
                )
            raise ProviderError(ErrorKind.MALFORMED_OUTPUT, "response has no candidates", provider=self.kind)
        first = candidates[0]
        parts = (first.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        usage = body.get("usageMetadata") or {}
        return GenerationResult(
            text=text,
            model=model,
            usage=TokenUsage(usage.get("promptTokenCount"), usage.get("candidatesTokenCount")),
            latency_ms=latency,
            finish_reason=first.get("finishReason"),
        )

    async def list_models(self) -> list[ModelInfo]:
        body = await get_json(
            self._client, self.kind, f"{self._base}/models?pageSize=200", headers=self._headers()
        )
        out: list[ModelInfo] = []
        for m in body.get("models") or []:
            if not isinstance(m, dict) or "generateContent" not in (
                m.get("supportedGenerationMethods") or []
            ):
                continue
            out.append(
                ModelInfo(
                    id=str(m.get("name", "")).removeprefix("models/"),
                    display_name=m.get("displayName"),
                    context_window=m.get("inputTokenLimit"),
                )
            )
        return out
