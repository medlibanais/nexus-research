"""Provider-independent LLM interface.

The orchestration and agents depend only on the types in this module (and on
:class:`app.providers.client.LLMClient`). Provider adapters translate to and from vendor HTTP APIs.
"""

from __future__ import annotations

import abc
import enum
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

StructuredMode = Literal["json_schema", "tool", "json_object", "prompt"]


class ProviderCapabilities(BaseModel):
    """What an adapter (and, where known, a model) supports. Used for graceful degradation."""

    structured_output: StructuredMode = "prompt"
    tool_calling: bool = False
    streaming: bool = False
    usage_reporting: bool = False
    model_discovery: bool = False
    context_window: int | None = None
    max_output_tokens: int | None = None
    notes: list[str] = Field(default_factory=list)


class ErrorKind(enum.StrEnum):
    TRANSIENT = "transient"
    RATE_LIMITED = "rate_limited"
    AUTHENTICATION = "authentication"
    INVALID_CONFIG = "invalid_config"
    UNSUPPORTED = "unsupported"
    MALFORMED_OUTPUT = "malformed_output"
    TIMEOUT = "timeout"
    CONTEXT_LENGTH = "context_length"
    CONTENT_FILTERED = "content_filtered"
    BUDGET_EXHAUSTED = "budget_exhausted"
    PERMANENT = "permanent"


RETRYABLE = {ErrorKind.TRANSIENT, ErrorKind.RATE_LIMITED, ErrorKind.TIMEOUT}

USER_MESSAGES: dict[ErrorKind, str] = {
    ErrorKind.TRANSIENT: "The provider had a temporary problem. The request was retried.",
    ErrorKind.RATE_LIMITED: "The provider rate-limited the request. Try lower concurrency or wait.",
    ErrorKind.AUTHENTICATION: "The provider rejected the credentials. Check or replace the API key.",
    ErrorKind.INVALID_CONFIG: "The provider configuration is invalid (endpoint, model or parameters).",
    ErrorKind.UNSUPPORTED: "The selected model does not support a capability this step requires.",
    ErrorKind.MALFORMED_OUTPUT: "The model returned output that did not match the required structure.",
    ErrorKind.TIMEOUT: "The provider did not respond in time.",
    ErrorKind.CONTEXT_LENGTH: "The request exceeded the model's context window.",
    ErrorKind.CONTENT_FILTERED: "The provider refused or filtered the response.",
    ErrorKind.BUDGET_EXHAUSTED: "A configured resource limit for this run was reached.",
    ErrorKind.PERMANENT: "The provider returned an unrecoverable error.",
}


class ProviderError(Exception):
    """Normalized provider failure. ``message`` must never contain credentials."""

    def __init__(
        self,
        kind: ErrorKind,
        message: str,
        *,
        provider: str = "",
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.provider = provider
        self.status_code = status_code
        self.retry_after = retry_after

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE

    def user_message(self) -> str:
        return USER_MESSAGES[self.kind]


@dataclass
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass
class GenerationRequest:
    model: str
    messages: list[ChatMessage]
    system: str = ""
    temperature: float | None = None
    max_output_tokens: int = 2048
    timeout_seconds: float = 120.0
    # JSON Schema for structured output, with a short identifier for providers that need a name.
    response_schema: dict[str, Any] | None = None
    schema_name: str = "result"
    # Free-form tag identifying the calling agent step (used by the mock provider and for metrics).
    purpose: str = ""
    extra_params: dict[str, Any] = field(default_factory=dict)


@dataclass
class TokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None

    @property
    def total(self) -> int | None:
        if self.input_tokens is None or self.output_tokens is None:
            return None
        return self.input_tokens + self.output_tokens


@dataclass
class GenerationResult:
    text: str
    model: str
    usage: TokenUsage
    latency_ms: int
    finish_reason: str | None = None
    # Present when the provider returned structured data natively (tool call / JSON schema).
    structured: dict[str, Any] | None = None


@dataclass
class ModelInfo:
    id: str
    display_name: str | None = None
    context_window: int | None = None


class LLMProvider(abc.ABC):
    """A configured connection to one provider endpoint (credential already resolved)."""

    kind: str

    @abc.abstractmethod
    def capabilities(self, model: str | None = None) -> ProviderCapabilities: ...

    @abc.abstractmethod
    async def generate(self, request: GenerationRequest) -> GenerationResult: ...

    async def stream(self, request: GenerationRequest) -> AsyncIterator[str]:
        """Default: no streaming support — yield the full response once."""
        result = await self.generate(request)
        yield result.text

    async def list_models(self) -> list[ModelInfo]:
        raise ProviderError(ErrorKind.UNSUPPORTED, "model discovery is not supported", provider=self.kind)

    async def test_connection(self, model: str | None) -> str:
        """Perform a genuine, minimal provider call. Returns a short human-readable confirmation."""
        if self.capabilities().model_discovery:
            models = await self.list_models()
            return f"Authenticated; {len(models)} models available."
        if not model:
            raise ProviderError(ErrorKind.INVALID_CONFIG, "a model is required to test this provider")
        result = await self.generate(
            GenerationRequest(
                model=model,
                messages=[ChatMessage("user", "Reply with the single word: ok")],
                max_output_tokens=5,
                timeout_seconds=30,
                purpose="connection_test",
            )
        )
        return f"Model {result.model} responded in {result.latency_ms} ms."

    async def aclose(self) -> None:  # noqa: B027 - optional hook
        return None
