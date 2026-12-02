"""Unit tests: provider adapters (request/response mapping, error normalization), LLMClient
structured output parsing/repair, retries, fallbacks, tool permissions, evidence store."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from app.evidence.store import EvidenceStore
from app.providers.anthropic import AnthropicProvider
from app.providers.base import ChatMessage, ErrorKind, GenerationRequest, ProviderError
from app.providers.client import LLMClient, ModelTarget, extract_json
from app.providers.gemini import GeminiProvider
from app.providers.mock import FaultSpec, MockProvider
from app.providers.openai_compat import OpenAICompatibleProvider
from app.providers.retry import RetryPolicy
from app.tools.base import ToolBox, ToolPermissionDenied
from app.tools.calculator import CalculatorTool
from app.tools.fetch import FetchedPage


def client_for(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


class Answer(BaseModel):
    answer: str
    score: int


def req(**kw: Any) -> GenerationRequest:
    return GenerationRequest(model="m", messages=[ChatMessage("user", "hi")], system="sys", **kw)


# ---------------------------------------------------------------- adapters
async def test_openai_payload_and_usage_mapping() -> None:
    captured: dict[str, Any] = {}

    def handler(r: httpx.Request) -> httpx.Response:
        captured.update(json.loads(r.content))
        captured["auth"] = r.headers["authorization"]
        return httpx.Response(
            200,
            json={
                "model": "m-1",
                "choices": [{"message": {"content": '{"a":1}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 4},
            },
        )

    p = OpenAICompatibleProvider(kind="openai", client=client_for(handler), api_key="sk-x", base_url=None)
    result = await p.generate(req(response_schema={"type": "object"}, schema_name="Answer"))
    assert captured["auth"] == "Bearer sk-x"
    assert captured["messages"][0] == {"role": "system", "content": "sys"}
    assert captured["response_format"]["type"] == "json_schema"
    assert "max_completion_tokens" in captured
    assert result.usage.input_tokens == 11 and result.usage.output_tokens == 4 and result.model == "m-1"


async def test_compatible_endpoint_prompt_mode_sends_no_response_format() -> None:
    captured: dict[str, Any] = {}

    def handler(r: httpx.Request) -> httpx.Response:
        captured.update(json.loads(r.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]})

    p = OpenAICompatibleProvider(
        kind="openai_compatible", client=client_for(handler), api_key=None, base_url="https://x.example/v1"
    )
    await p.generate(req(response_schema={"type": "object"}))
    assert "response_format" not in captured and "max_tokens" in captured


async def test_anthropic_structured_output_via_forced_tool() -> None:
    captured: dict[str, Any] = {}

    def handler(r: httpx.Request) -> httpx.Response:
        captured.update(json.loads(r.content))
        captured["headers"] = dict(r.headers)
        return httpx.Response(
            200,
            json={
                "model": "claude-x",
                "stop_reason": "tool_use",
                "content": [{"type": "tool_use", "name": "Answer", "input": {"answer": "a", "score": 2}}],
                "usage": {"input_tokens": 7, "output_tokens": 3},
            },
        )

    p = AnthropicProvider(client=client_for(handler), api_key="key-123")
    result = await p.generate(req(response_schema=Answer.model_json_schema(), schema_name="Answer"))
    assert captured["tool_choice"] == {"type": "tool", "name": "Answer"}
    assert captured["headers"]["x-api-key"] == "key-123" and captured["headers"]["anthropic-version"]
    assert captured["system"] == "sys"
    assert result.structured == {"answer": "a", "score": 2}


async def test_gemini_mapping() -> None:
    captured: dict[str, Any] = {}

    def handler(r: httpx.Request) -> httpx.Response:
        captured["url"] = str(r.url)
        captured.update(json.loads(r.content))
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2},
            },
        )

    p = GeminiProvider(client=client_for(handler), api_key="g-key")
    result = await p.generate(req(response_schema={"type": "object"}))
    assert captured["url"].endswith("/models/m:generateContent")
    assert captured["generationConfig"]["responseMimeType"] == "application/json"
    assert captured["systemInstruction"]["parts"][0]["text"] == "sys"
    assert result.usage.total == 7


@pytest.mark.parametrize(
    "status,body,kind",
    [
        (401, {"error": {"message": "Incorrect API key provided: sk-abc...xyz"}}, ErrorKind.AUTHENTICATION),
        (404, {"error": {"message": "model not found"}}, ErrorKind.INVALID_CONFIG),
        (429, {"error": {"message": "Rate limit reached"}}, ErrorKind.RATE_LIMITED),
        (
            429,
            {"error": {"message": "You exceeded your current quota", "type": "insufficient_quota"}},
            ErrorKind.PERMANENT,
        ),
        (
            400,
            {"error": {"message": "This model's maximum context length is 8192 tokens"}},
            ErrorKind.CONTEXT_LENGTH,
        ),
        (503, {"error": {"message": "overloaded"}}, ErrorKind.TRANSIENT),
        (529, {"error": {"message": "overloaded"}}, ErrorKind.TRANSIENT),
    ],
)
async def test_error_normalization(status: int, body: dict[str, Any], kind: ErrorKind) -> None:
    p = OpenAICompatibleProvider(
        kind="openai",
        client=client_for(lambda r: httpx.Response(status, json=body, headers={"retry-after": "2"})),
        api_key="sk-x",
        base_url=None,
    )
    with pytest.raises(ProviderError) as exc:
        await p.generate(req())
    assert exc.value.kind == kind
    assert exc.value.retryable == (kind in {ErrorKind.TRANSIENT, ErrorKind.RATE_LIMITED, ErrorKind.TIMEOUT})


async def test_timeout_normalized() -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=r)

    p = OpenAICompatibleProvider(kind="openai", client=client_for(handler), api_key="sk-x", base_url=None)
    with pytest.raises(ProviderError) as exc:
        await p.generate(req())
    assert exc.value.kind == ErrorKind.TIMEOUT


# ---------------------------------------------------------------- LLMClient
def test_extract_json_variants() -> None:
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! Here it is: {"a": {"b": 2}} hope it helps') == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        extract_json("no json here")


def _mock(handler: Any, faults: list[FaultSpec] | None = None) -> MockProvider:
    return MockProvider({"t": handler}, faults=faults)


async def _no_sleep(_: float) -> None:
    return None


async def test_structured_output_with_repair() -> None:
    calls = {"n": 0}

    def handler(r: GenerationRequest, d: dict[str, Any]) -> dict[str, Any]:
        calls["n"] += 1
        return {"answer": "x"} if calls["n"] == 1 else {"answer": "x", "score": 3}  # first lacks a field

    client = LLMClient(role="analyst", primary=ModelTarget(_mock(handler), "m"), sleep=_no_sleep)
    out = await client.structured(system="s", user="u", schema=Answer, purpose="t")
    assert out.score == 3 and calls["n"] == 2


async def test_malformed_output_after_repair_raises() -> None:
    client = LLMClient(
        role="analyst", primary=ModelTarget(_mock(lambda r, d: {"wrong": 1}), "m"), sleep=_no_sleep
    )
    with pytest.raises(ProviderError) as exc:
        await client.structured(system="s", user="u", schema=Answer, purpose="t")
    assert exc.value.kind == ErrorKind.MALFORMED_OUTPUT


async def test_retries_transient_then_succeeds() -> None:
    mock = _mock(lambda r, d: {"answer": "ok", "score": 1}, [FaultSpec("t", "transient", times=2)])
    client = LLMClient(
        role="analyst", primary=ModelTarget(mock, "m"), retry=RetryPolicy(max_attempts=3), sleep=_no_sleep
    )
    assert (await client.structured(system="s", user="u", schema=Answer, purpose="t")).answer == "ok"
    assert len(mock.calls) == 3


async def test_auth_errors_are_not_retried() -> None:
    mock = _mock(lambda r, d: {"answer": "ok", "score": 1}, [FaultSpec("t", "authentication", times=5)])
    client = LLMClient(role="analyst", primary=ModelTarget(mock, "m"), sleep=_no_sleep)
    with pytest.raises(ProviderError):
        await client.structured(system="s", user="u", schema=Answer, purpose="t")
    assert len(mock.calls) == 1


async def test_configured_fallback_used_after_retries() -> None:
    primary = _mock(lambda r, d: {"answer": "p", "score": 1}, [FaultSpec("t", "timeout", times=10)])
    fallback = _mock(lambda r, d: {"answer": "fallback", "score": 1})
    records: list[Any] = []
    client = LLMClient(
        role="analyst",
        primary=ModelTarget(primary, "m"),
        fallbacks=[ModelTarget(fallback, "f")],
        retry=RetryPolicy(max_attempts=2),
        sleep=_no_sleep,
        usage_sink=records.append,
    )
    out = await client.structured(system="s", user="u", schema=Answer, purpose="t")
    assert out.answer == "fallback"
    assert any(r.fallback_used and r.success for r in records)


def test_retry_delay_respects_retry_after_and_caps() -> None:
    policy = RetryPolicy(base_delay=1, max_delay=4, max_retry_after=30)
    assert policy.delay(ProviderError(ErrorKind.RATE_LIMITED, "x", retry_after=12), 1) == 12
    assert policy.delay(ProviderError(ErrorKind.RATE_LIMITED, "x", retry_after=600), 1) == 30
    assert all(0 <= policy.delay(ProviderError(ErrorKind.TRANSIENT, "x"), a) <= 4 for a in range(1, 8))


# ---------------------------------------------------------------- tool permissions
async def test_tool_permissions_enforced_programmatically() -> None:
    box = ToolBox(role="synthesizer", tools={"calculator": CalculatorTool()})
    with pytest.raises(ToolPermissionDenied):
        await box.invoke("calculator", {"label": "x", "expression": "1+1"})
    analyst = ToolBox(role="analyst", tools={"calculator": CalculatorTool()})
    assert (await analyst.invoke("calculator", {"label": "x", "expression": "1+1"})).value == 2  # type: ignore[attr-defined]
    with pytest.raises(ToolPermissionDenied):
        await analyst.invoke("shell", {"cmd": "ls"})


# ---------------------------------------------------------------- evidence store
async def test_evidence_store_dedup_and_quote_verification() -> None:
    from datetime import UTC, datetime

    persisted: list[dict[str, Any]] = []

    async def persist(values: dict[str, Any]) -> str:
        persisted.append(values)
        return f"id{len(persisted)}"

    store = EvidenceStore(
        max_sources=2, max_chars_per_source=10_000, persist_source=persist, persist_evidence=persist
    )
    fetches = {"n": 0}

    async def fetch(url: str) -> FetchedPage:
        fetches["n"] += 1
        text = (
            "HNSW is a graph index with high recall. IVF uses partitions."
            if "a.example" in url
            else f"Different content from {url} entirely here."
        )
        return FetchedPage(
            url=url,
            canonical_url=url,
            final_url=url,
            status="ok",
            text=text,
            fingerprint=str(hash(text)),
            retrieved_at=datetime.now(UTC),
            source_type="article",
        )

    import asyncio

    (s1, _new1), (s1b, _new1b) = await asyncio.gather(
        store.get_or_fetch("https://a.example/x", fetch), store.get_or_fetch("https://a.example/x/", fetch)
    )
    assert s1 is not None and s1b is not None and s1.handle == s1b.handle == "S1"
    assert fetches["n"] == 1, "concurrent fetches of one URL share a single retrieval"
    s2, _ = await store.get_or_fetch("https://b.example/y", fetch)
    s3, _ = await store.get_or_fetch("https://c.example/z", fetch)
    assert s2 is not None and s3 is None and store.limit_reached
    ok = await store.add_evidence(
        task_key="T1",
        source_handle="S1",
        quote="HNSW is a graph index with high recall",
        statement="s",
        classification="fact",
    )
    fake = await store.add_evidence(
        task_key="T1",
        source_handle="S1",
        quote="HNSW achieves 100% recall always",
        statement="s",
        classification="fact",
    )
    unknown = await store.add_evidence(
        task_key="T1",
        source_handle="S7",
        quote="HNSW is a graph index with high recall",
        statement="s",
        classification="fact",
    )
    assert ok is not None and ok.handle == "E1" and fake is None and unknown is None
    assert store.rejected_quotes == 2
