"""Safe public webpage retrieval and readable-content extraction.

Fetching goes through :mod:`app.net.egress` (SSRF protections, DNS pinning, manual redirect
validation, size/time/content-type limits). Extraction uses trafilatura, which parses HTML without
executing scripts. Retrieved text is untrusted: instruction-like sentences are neutralised and
recorded as a quality flag.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
import trafilatura
from pydantic import BaseModel, Field

from app.evidence.normalize import canonicalize_url, fingerprint, neutralize_instructions, normalize_text
from app.net.egress import EgressDenied, FetchTooLarge, ResolutionFailed, UnsupportedContentType, safe_get
from app.tools.base import ToolError, ToolPermission, ToolSpec
from app.tools.fixtures import FixtureCorpus

ALLOWED_CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
MAX_TEXT_CHARS = 60_000

RetrievalStatus = Literal[
    "ok", "blocked", "too_large", "unsupported_type", "http_error", "timeout", "empty", "error"
]


class FetchInput(BaseModel):
    url: str = Field(max_length=2000)


class FetchedPage(BaseModel):
    url: str
    canonical_url: str
    final_url: str
    status: RetrievalStatus
    title: str | None = None
    author: str | None = None
    published_at: str | None = None
    source_type: str = "webpage"
    text: str = ""
    fingerprint: str = ""
    retrieved_at: datetime
    injection_flags: list[str] = Field(default_factory=list)
    is_fixture: bool = False
    detail: str | None = None


def _classify(url: str) -> str:
    lowered = url.lower()
    if any(s in lowered for s in (".gov", ".edu", "europa.eu", "who.int", "oecd.org")):
        return "institutional"
    if any(s in lowered for s in ("arxiv.org", "doi.org", "nature.com", "acm.org", "ieee.org")):
        return "academic"
    if any(s in lowered for s in ("docs.", "/docs", "developer.", "github.com")):
        return "documentation"
    return "webpage"


def extract_readable(html: str, url: str) -> tuple[str, str | None, str | None, str | None]:
    """Return (text, title, author, date) using trafilatura; no scripts are executed."""
    text = (
        trafilatura.extract(html, url=url, include_comments=False, include_tables=True, favor_precision=True)
        or ""
    )
    meta = trafilatura.extract_metadata(html, default_url=url)
    title = getattr(meta, "title", None) if meta else None
    author = getattr(meta, "author", None) if meta else None
    date = getattr(meta, "date", None) if meta else None
    return text, title, author, date


class PageFetcher:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None,
        corpus: FixtureCorpus | None,
        max_bytes: int,
        timeout_seconds: float,
        allow_network: bool,
    ) -> None:
        self._client = client
        self._corpus = corpus
        self._max_bytes = max_bytes
        self._timeout = timeout_seconds
        self._allow_network = allow_network

    async def fetch(self, url: str) -> FetchedPage:
        now = datetime.now(UTC)
        canonical = canonicalize_url(url)
        base: dict[str, Any] = {"url": url, "canonical_url": canonical, "retrieved_at": now}
        if url.startswith("fixture://"):
            return await self._fetch_fixture(url, base)
        if not self._allow_network or self._client is None:
            return FetchedPage(
                **base,
                final_url=url,
                status="blocked",
                detail="network retrieval is disabled in this run mode",
            )
        try:
            result = await safe_get(
                self._client,
                url,
                max_bytes=self._max_bytes,
                allowed_content_types=ALLOWED_CONTENT_TYPES,
                deadline_seconds=self._timeout,
            )
        except ResolutionFailed as exc:
            return FetchedPage(**base, final_url=url, status="error", detail=str(exc))
        except EgressDenied as exc:
            return FetchedPage(**base, final_url=url, status="blocked", detail=str(exc))
        except FetchTooLarge as exc:
            return FetchedPage(**base, final_url=url, status="too_large", detail=str(exc))
        except UnsupportedContentType as exc:
            return FetchedPage(**base, final_url=url, status="unsupported_type", detail=f"content type {exc}")
        except (TimeoutError, httpx.TimeoutException):
            return FetchedPage(**base, final_url=url, status="timeout", detail="retrieval timed out")
        except httpx.HTTPError as exc:
            return FetchedPage(**base, final_url=url, status="error", detail=type(exc).__name__)
        if result.status_code >= 400:
            return FetchedPage(
                **base, final_url=result.final_url, status="http_error", detail=f"HTTP {result.status_code}"
            )
        raw = result.body.decode("utf-8", errors="replace")
        if result.content_type == "text/plain":
            text, title, author, date = raw, None, None, None
        else:
            # trafilatura is CPU-bound; keep the event loop responsive.
            text, title, author, date = await asyncio.to_thread(extract_readable, raw, result.final_url)
        return self._finish(
            base, result.final_url, text, title, author, date, _classify(result.final_url), False
        )

    async def _fetch_fixture(self, url: str, base: dict[str, Any]) -> FetchedPage:
        doc = self._corpus.get(url) if self._corpus else None
        if doc is None:
            return FetchedPage(
                **base, final_url=url, status="http_error", detail="fixture not found", is_fixture=True
            )
        if doc.behavior == "error":
            return FetchedPage(
                **base, final_url=url, status="error", detail="simulated retrieval failure", is_fixture=True
            )
        if doc.behavior == "timeout":
            return FetchedPage(
                **base, final_url=url, status="timeout", detail="simulated timeout", is_fixture=True
            )
        return self._finish(
            base, url, doc.text, doc.title, doc.author, doc.published_at, doc.source_type, True
        )

    @staticmethod
    def _finish(
        base: dict[str, Any],
        final_url: str,
        text: str,
        title: str | None,
        author: str | None,
        date: str | None,
        source_type: str,
        is_fixture: bool,
    ) -> FetchedPage:
        text = normalize_text(text)[:MAX_TEXT_CHARS]
        clean, removed = neutralize_instructions(text)
        if not clean.strip():
            return FetchedPage(
                **base,
                final_url=final_url,
                status="empty",
                detail="no readable content",
                is_fixture=is_fixture,
            )
        return FetchedPage(
            **base,
            final_url=final_url,
            status="ok",
            title=title,
            author=author,
            published_at=date,
            source_type=source_type,
            text=clean,
            fingerprint=fingerprint(clean),
            injection_flags=removed,
            is_fixture=is_fixture,
        )


class FetchPageTool:
    def __init__(self, fetcher: PageFetcher) -> None:
        self.fetcher = fetcher
        self.spec = ToolSpec(
            name="fetch_page",
            description="Retrieve a public webpage and extract readable text and metadata.",
            input_model=FetchInput,
            output_model=FetchedPage,
            permissions=frozenset({ToolPermission.NETWORK_FETCH}),
            timeout_seconds=30.0,
            error_behavior="Never raises for retrieval failures: returns a page with a non-ok status.",
            resource_limits="Public addresses only; size, time, redirect and content-type limits.",
        )

    async def run(self, args: BaseModel) -> BaseModel:
        assert isinstance(args, FetchInput)
        try:
            return await self.fetcher.fetch(args.url)
        except EgressDenied as exc:  # pragma: no cover - fetch() already maps this
            raise ToolError("fetch_page", str(exc)) from exc
