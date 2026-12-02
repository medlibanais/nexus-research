"""Optional live integration tests against real providers, using YOUR credentials.

Never run in CI and excluded from the default test run (pyproject addopts: -m "not live").
They make a handful of small, paid API calls. Each provider is skipped unless its variables are set:

    NEXUS_LIVE_OPENAI_API_KEY      + NEXUS_LIVE_OPENAI_MODEL
    NEXUS_LIVE_ANTHROPIC_API_KEY   + NEXUS_LIVE_ANTHROPIC_MODEL
    NEXUS_LIVE_GEMINI_API_KEY      + NEXUS_LIVE_GEMINI_MODEL
    NEXUS_LIVE_COMPAT_BASE_URL     + NEXUS_LIVE_COMPAT_MODEL [+ NEXUS_LIVE_COMPAT_API_KEY]
    NEXUS_LIVE_TAVILY_API_KEY
    NEXUS_LIVE_BRAVE_API_KEY

Run from apps/api:  .venv/Scripts/python -m pytest -m live tests/live -rs
A local OpenAI-compatible server (e.g. Ollama) additionally needs
NEXUS_ALLOW_PRIVATE_PROVIDER_ENDPOINTS=true and NEXUS_TRUSTED_LOCAL_ENDPOINTS=<origin>.
"""

from __future__ import annotations

import os

import pytest
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.orchestration.budget import DEPTH_PRESETS, RunBudget
from app.providers.base import ChatMessage, GenerationRequest
from app.providers.client import LLMClient, ModelTarget
from app.services.provider_factory import ProviderFactory

pytestmark = pytest.mark.live

LLM_CASES = [
    ("openai", "NEXUS_LIVE_OPENAI_API_KEY", "NEXUS_LIVE_OPENAI_MODEL", None),
    ("anthropic", "NEXUS_LIVE_ANTHROPIC_API_KEY", "NEXUS_LIVE_ANTHROPIC_MODEL", None),
    ("gemini", "NEXUS_LIVE_GEMINI_API_KEY", "NEXUS_LIVE_GEMINI_MODEL", None),
    (
        "openai_compatible",
        "NEXUS_LIVE_COMPAT_API_KEY",
        "NEXUS_LIVE_COMPAT_MODEL",
        "NEXUS_LIVE_COMPAT_BASE_URL",
    ),
]


class Capital(BaseModel):
    country: str = Field(description="The country asked about")
    capital: str = Field(description="Its capital city")


def _llm_env(
    kind: str, key_var: str, model_var: str, url_var: str | None
) -> tuple[str | None, str, str | None]:
    key, model = os.environ.get(key_var), os.environ.get(model_var)
    base_url = os.environ.get(url_var) if url_var else None
    if not model or (url_var and not base_url) or (not url_var and not key):
        pytest.skip(f"{kind}: set {url_var or key_var} and {model_var} to run")
    return key, model, base_url


@pytest.mark.parametrize(
    ("kind", "key_var", "model_var", "url_var"), LLM_CASES, ids=[c[0] for c in LLM_CASES]
)
async def test_live_llm_text_and_structured_output(
    kind: str, key_var: str, model_var: str, url_var: str | None
) -> None:
    key, model, base_url = _llm_env(kind, key_var, model_var, url_var)
    pf = ProviderFactory(Settings())
    try:
        provider = pf.llm(kind, api_key=key, base_url=base_url, params={})
        assert await provider.test_connection(model)

        result = await provider.generate(
            GenerationRequest(
                model=model,
                messages=[ChatMessage("user", "Reply with the single word: pong")],
                max_output_tokens=20,
                purpose="live-test",
            )
        )
        assert "pong" in result.text.lower()
        assert result.usage.input_tokens > 0

        client = LLMClient(
            role="live-test", primary=ModelTarget(provider, model), budget=RunBudget(DEPTH_PRESETS["quick"])
        )
        answer = await client.structured(
            system="Answer factually.",
            user="What is the capital of France?",
            schema=Capital,
            purpose="live-test",
            max_output_tokens=200,
        )
        assert "paris" in answer.capital.lower()
    finally:
        await pf.aclose()


@pytest.mark.parametrize(
    ("kind", "key_var"),
    [("tavily", "NEXUS_LIVE_TAVILY_API_KEY"), ("brave", "NEXUS_LIVE_BRAVE_API_KEY")],
    ids=["tavily", "brave"],
)
async def test_live_search(kind: str, key_var: str) -> None:
    key = os.environ.get(key_var)
    if not key:
        pytest.skip(f"{kind}: set {key_var} to run")
    pf = ProviderFactory(Settings())
    try:
        hits = await pf.search(kind, api_key=key).search("retrieval-augmented generation", 3)
        assert hits and all(h.url.startswith("https://") or h.url.startswith("http://") for h in hits)
    finally:
        await pf.aclose()
