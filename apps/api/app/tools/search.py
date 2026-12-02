"""Web search tool with pluggable backends (Tavily, Brave, fixture corpus)."""

from __future__ import annotations

import abc
from typing import Any

import httpx
from pydantic import BaseModel, Field

from app.providers.base import ProviderError
from app.providers.http import get_json, post_json
from app.tools.base import ToolError, ToolPermission, ToolSpec
from app.tools.fixtures import FixtureCorpus


class SearchHit(BaseModel):
    url: str
    title: str
    snippet: str = ""
    published_at: str | None = None
    score: float | None = None


class SearchInput(BaseModel):
    query: str = Field(min_length=2, max_length=300)
    max_results: int = Field(default=5, ge=1, le=10)


class SearchOutput(BaseModel):
    query: str
    backend: str
    hits: list[SearchHit]


class SearchBackend(abc.ABC):
    name: str
    is_fixture: bool = False

    @abc.abstractmethod
    async def search(self, query: str, max_results: int) -> list[SearchHit]: ...

    async def test_connection(self) -> str:
        hits = await self.search("open source software", 1)
        return f"Search returned {len(hits)} result(s)."


class TavilySearch(SearchBackend):
    name = "tavily"

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self._client = client
        self._key = api_key

    async def search(self, query: str, max_results: int) -> list[SearchHit]:
        body, _ = await post_json(
            self._client,
            self.name,
            "https://api.tavily.com/search",
            {"query": query, "max_results": max_results, "search_depth": "basic"},
            headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"},
            timeout=20,
        )
        return [
            SearchHit(
                url=str(r["url"]),
                title=str(r.get("title") or r["url"]),
                snippet=str(r.get("content") or "")[:500],
                published_at=r.get("published_date"),
                score=r.get("score"),
            )
            for r in body.get("results") or []
            if isinstance(r, dict) and r.get("url")
        ]


class BraveSearch(SearchBackend):
    name = "brave"

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        self._client = client
        self._key = api_key

    async def search(self, query: str, max_results: int) -> list[SearchHit]:
        url = str(
            httpx.URL(
                "https://api.search.brave.com/res/v1/web/search", params={"q": query, "count": max_results}
            )
        )
        body = await get_json(
            self._client,
            self.name,
            url,
            headers={"X-Subscription-Token": self._key, "Accept": "application/json"},
        )
        results: list[Any] = (body.get("web") or {}).get("results") or []
        return [
            SearchHit(
                url=str(r["url"]),
                title=str(r.get("title") or r["url"]),
                snippet=str(r.get("description") or "")[:500],
                published_at=r.get("page_age"),
            )
            for r in results
            if isinstance(r, dict) and r.get("url")
        ]


class FixtureSearch(SearchBackend):
    name = "fixture"
    is_fixture = True

    def __init__(self, corpus: FixtureCorpus) -> None:
        self._corpus = corpus

    async def search(self, query: str, max_results: int) -> list[SearchHit]:
        ranked = self._corpus.search(query, max_results)
        if not ranked:
            return []
        cutoff = ranked[0][1] * 0.35  # drop weak lexical matches (e.g. a single shared generic word)
        return [
            SearchHit(
                url=doc.url,
                title=doc.title,
                snippet=doc.text[:240],
                published_at=doc.published_at,
                score=round(score, 3),
            )
            for doc, score in ranked
            if score >= cutoff
        ]

    async def test_connection(self) -> str:
        return f"Fixture corpus loaded with {len(self._corpus.documents)} documents."


class WebSearchTool:
    def __init__(self, backend: SearchBackend) -> None:
        self.backend = backend
        self.spec = ToolSpec(
            name="web_search",
            description=f"Search the web via the configured integration ({backend.name}).",
            input_model=SearchInput,
            output_model=SearchOutput,
            permissions=frozenset({ToolPermission.NETWORK_SEARCH}),
            timeout_seconds=25.0,
            error_behavior="Provider errors become ToolError; transient errors are marked retryable.",
            resource_limits="<= 10 results per query; counted against the run's search budget.",
        )

    async def run(self, args: BaseModel) -> BaseModel:
        assert isinstance(args, SearchInput)
        try:
            hits = await self.backend.search(args.query, args.max_results)
        except ProviderError as exc:
            raise ToolError("web_search", exc.message, retryable=exc.retryable) from exc
        return SearchOutput(query=args.query, backend=self.backend.name, hits=hits)
