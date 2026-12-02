"""Catalogue of supported provider kinds (LLM and research/search integrations)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

Category = Literal["llm", "search"]


class ProviderKindInfo(BaseModel):
    kind: str
    category: Category
    label: str
    description: str
    requires_api_key: bool
    api_key_optional: bool = False
    default_base_url: str | None = None
    base_url_configurable: bool = False
    base_url_required: bool = False
    structured_output: str | None = None
    model_discovery: bool = False
    demo_only: bool = False
    signup_note: str | None = None


CATALOG: dict[str, ProviderKindInfo] = {
    "openai": ProviderKindInfo(
        kind="openai",
        category="llm",
        label="OpenAI",
        description="OpenAI Chat Completions API with native JSON-schema structured output.",
        requires_api_key=True,
        default_base_url="https://api.openai.com/v1",
        structured_output="json_schema",
        model_discovery=True,
    ),
    "anthropic": ProviderKindInfo(
        kind="anthropic",
        category="llm",
        label="Anthropic",
        description="Anthropic Messages API; structured output via forced tool use.",
        requires_api_key=True,
        default_base_url="https://api.anthropic.com",
        structured_output="tool",
        model_discovery=True,
    ),
    "gemini": ProviderKindInfo(
        kind="gemini",
        category="llm",
        label="Google Gemini",
        description="Gemini generateContent API; JSON response mode validated server-side.",
        requires_api_key=True,
        default_base_url="https://generativelanguage.googleapis.com/v1beta",
        structured_output="json_object",
        model_discovery=True,
    ),
    "openai_compatible": ProviderKindInfo(
        kind="openai_compatible",
        category="llm",
        label="OpenAI-compatible endpoint",
        description=(
            "Any server implementing /chat/completions (OpenRouter, Groq, Together, Mistral, vLLM, "
            "LM Studio, Ollama). Local endpoints require the development-only trusted-endpoint setting."
        ),
        requires_api_key=False,
        api_key_optional=True,
        base_url_configurable=True,
        base_url_required=True,
        structured_output="configurable (prompt | json_object | json_schema)",
        model_discovery=True,
    ),
    "mock": ProviderKindInfo(
        kind="mock",
        category="llm",
        label="Mock (deterministic demo)",
        description="No model is called. Produces reproducible, clearly-labelled demonstration output.",
        requires_api_key=False,
        structured_output="json_schema",
        model_discovery=True,
        demo_only=True,
    ),
    "tavily": ProviderKindInfo(
        kind="tavily",
        category="search",
        label="Tavily Search",
        description="Web search API designed for LLM research workflows.",
        requires_api_key=True,
        signup_note="Requires a separate Tavily API key; an LLM key does not grant search access.",
    ),
    "brave": ProviderKindInfo(
        kind="brave",
        category="search",
        label="Brave Search",
        description="Brave Search web results API.",
        requires_api_key=True,
        signup_note="Requires a separate Brave Search API subscription token.",
    ),
    "fixture": ProviderKindInfo(
        kind="fixture",
        category="search",
        label="Fixture corpus (demo)",
        description="Searches the bundled synthetic demonstration corpus. Never touches the network.",
        requires_api_key=False,
        demo_only=True,
    ),
}
