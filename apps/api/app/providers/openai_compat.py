"""Adapter for the OpenAI Chat Completions API and OpenAI-compatible servers
(OpenRouter, Groq, Together, Mistral, vLLM, LM Studio, Ollama, ...)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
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
    StructuredMode,
    TokenUsage,
)
from app.providers.http import classify_response, get_json, post_json

OPENAI_BASE_URL = "https://api.openai.com/v1"


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        *,
        kind: str,
        client: httpx.AsyncClient,
        api_key: str | None,
        base_url: str | None,
        structured_mode: StructuredMode | None = None,
        context_window: int | None = None,
    ) -> None:
        self.kind = kind
        self._client = client
        self._api_key = api_key
        self._base = (base_url or OPENAI_BASE_URL).rstrip("/")
        native = kind == "openai"
        self._structured: StructuredMode = structured_mode or ("json_schema" if native else "prompt")
        self._native = native
        self._context_window = context_window

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def capabilities(self, model: str | None = None) -> ProviderCapabilities:
        notes = (
            []
            if self._native
            else [
                "Compatible endpoints vary; structured-output mode is configurable per provider.",
            ]
        )
        return ProviderCapabilities(
            structured_output=self._structured,
            tool_calling=True,
            streaming=True,
            usage_reporting=True,
            model_discovery=True,
            context_window=self._context_window,
            notes=notes,
        )

    def _payload(self, req: GenerationRequest) -> dict[str, Any]:
        messages: list[dict[str, str]] = []
        if req.system:
            messages.append({"role": "system", "content": req.system})
        messages.extend({"role": m.role, "content": m.content} for m in req.messages)
        payload: dict[str, Any] = {"model": req.model, "messages": messages}
        # Newer OpenAI models reject max_tokens; compatible servers generally only accept it.
        payload["max_completion_tokens" if self._native else "max_tokens"] = req.max_output_tokens
        if req.temperature is not None:
            payload["temperature"] = req.temperature
        if req.response_schema is not None:
            if self._structured == "json_schema":
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": req.schema_name, "schema": req.response_schema, "strict": False},
                }
            elif self._structured == "json_object":
                payload["response_format"] = {"type": "json_object"}
        payload.update(req.extra_params)
        return payload

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        body, latency = await post_json(
            self._client,
            self.kind,
            f"{self._base}/chat/completions",
            self._payload(request),
            headers=self._headers(),
            timeout=request.timeout_seconds,
        )
        try:
            choice = body["choices"][0]
            text = choice["message"].get("content") or ""
            finish = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(
                ErrorKind.MALFORMED_OUTPUT, "response has no choices", provider=self.kind
            ) from exc
        if finish == "content_filter":
            raise ProviderError(ErrorKind.CONTENT_FILTERED, "response was filtered", provider=self.kind)
        usage = body.get("usage") or {}
        return GenerationResult(
            text=text,
            model=str(body.get("model") or request.model),
            usage=TokenUsage(usage.get("prompt_tokens"), usage.get("completion_tokens")),
            latency_ms=latency,
            finish_reason=finish,
        )

    async def stream(self, request: GenerationRequest) -> AsyncIterator[str]:
        payload = {**self._payload(request), "stream": True}
        try:
            async with self._client.stream(
                "POST",
                f"{self._base}/chat/completions",
                json=payload,
                headers=self._headers(),
                timeout=request.timeout_seconds,
            ) as resp:
                if resp.status_code >= 400:
                    await resp.aread()
                    raise classify_response(self.kind, resp)
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        delta = json.loads(data)["choices"][0]["delta"].get("content")
                    except (ValueError, KeyError, IndexError):
                        continue
                    if delta:
                        yield delta
        except httpx.TimeoutException as exc:
            raise ProviderError(
                ErrorKind.TIMEOUT, f"{self.kind} stream timed out", provider=self.kind
            ) from exc

    async def list_models(self) -> list[ModelInfo]:
        body = await get_json(self._client, self.kind, f"{self._base}/models", headers=self._headers())
        data = body.get("data") or []
        return sorted(
            (ModelInfo(id=str(m["id"])) for m in data if isinstance(m, dict) and "id" in m),
            key=lambda m: m.id,
        )
