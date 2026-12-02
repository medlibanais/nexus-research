"""In-run evidence registry shared by parallel research workers.

Responsibilities:
* allocate stable citation handles (S1.., E1..) without races (single asyncio lock);
* deduplicate sources by canonical URL and content fingerprint, including concurrent in-flight
  fetches of the same URL by different workers;
* enforce the run's source limit;
* accept evidence only when its quote occurs verbatim in the retrieved source text, so a worker
  cannot introduce fabricated quotations or cite sources that were never retrieved;
* persist everything through the run repository.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.evidence.normalize import canonicalize_url, domain_of, quote_in_text
from app.tools.fetch import FetchedPage

QUALITY_BY_TYPE = {
    "institutional": 0.9,
    "academic": 0.9,
    "documentation": 0.8,
    "report": 0.75,
    "article": 0.6,
    "webpage": 0.5,
    "blog": 0.4,
    "forum": 0.3,
}


@dataclass
class SourceRecord:
    handle: str
    url: str
    canonical_url: str
    domain: str
    title: str | None
    author: str | None
    published_at: str | None
    retrieved_at: str
    source_type: str
    fingerprint: str
    retrieval_status: str
    quality: dict[str, Any]
    is_fixture: bool
    text: str = field(repr=False, default="")
    id: str = ""

    def public(self) -> dict[str, Any]:
        """State/event representation (no full text)."""
        data = asdict(self)
        data.pop("text")
        data["excerpt_chars"] = len(self.text)
        return data


@dataclass
class EvidenceRecord:
    handle: str
    source_handle: str
    task_key: str
    excerpt: str
    statement: str
    classification: str
    quote_verified: bool
    verification_status: str = "unverified"
    id: str = ""


def assess_quality(page: FetchedPage, now: datetime) -> dict[str, Any]:
    """Deterministic, explainable quality indicators (not a truth score)."""
    base = QUALITY_BY_TYPE.get(page.source_type, 0.5)
    age_years: float | None = None
    if page.published_at:
        try:
            published = datetime.fromisoformat(page.published_at[:10]).replace(tzinfo=UTC)
            age_years = round((now - published).days / 365.25, 1)
        except ValueError:
            age_years = None
    score = base
    score += 0.05 if page.author else 0.0
    score += 0.05 if page.published_at else -0.05
    if age_years is not None and age_years > 3:
        score -= 0.1
    if page.injection_flags:
        score -= 0.3
    return {
        "score": round(max(0.0, min(1.0, score)), 2),
        "source_type": page.source_type,
        "has_author": bool(page.author),
        "has_date": bool(page.published_at),
        "age_years": age_years,
        "suspicious_instructions_removed": len(page.injection_flags),
        "is_fixture": page.is_fixture,
    }


Persist = Callable[[dict[str, Any]], Awaitable[str]]


class EvidenceStore:
    def __init__(
        self,
        *,
        max_sources: int,
        max_chars_per_source: int,
        persist_source: Persist,
        persist_evidence: Persist,
    ) -> None:
        self.max_sources = max_sources
        self.max_chars = max_chars_per_source
        self._persist_source = persist_source
        self._persist_evidence = persist_evidence
        self._lock = asyncio.Lock()
        self.sources: dict[str, SourceRecord] = {}
        self.evidence: dict[str, EvidenceRecord] = {}
        self._by_url: dict[str, str] = {}
        self._by_fp: dict[str, str] = {}
        self._inflight: dict[str, asyncio.Future[SourceRecord | None]] = {}
        self.limit_reached = False
        self.rejected_quotes = 0

    # ------------------------------------------------------------------ restore
    def restore(self, sources: list[SourceRecord], evidence: list[EvidenceRecord]) -> None:
        for s in sources:
            self.sources[s.handle] = s
            self._by_url[s.canonical_url] = s.handle
            if s.fingerprint:
                self._by_fp[s.fingerprint] = s.handle
        for e in evidence:
            self.evidence[e.handle] = e

    def _next_handle(self, prefix: str, existing: dict[str, Any]) -> str:
        nums = [int(h[1:]) for h in existing if h[1:].isdigit()]
        return f"{prefix}{max(nums, default=0) + 1}"

    # ------------------------------------------------------------------ sources
    def known(self, url: str) -> SourceRecord | None:
        handle = self._by_url.get(canonicalize_url(url))
        return self.sources.get(handle) if handle else None

    async def get_or_fetch(
        self, url: str, fetch: Callable[[str], Awaitable[FetchedPage]]
    ) -> tuple[SourceRecord | None, bool]:
        """Return (source, newly_retrieved). Concurrent callers for one URL share a single fetch."""
        key = canonicalize_url(url)
        async with self._lock:
            if key in self._by_url:
                return self.sources[self._by_url[key]], False
            if key in self._inflight:
                future = self._inflight[key]
                owner = False
            else:
                if len(self.sources) >= self.max_sources:
                    self.limit_reached = True
                    return None, False
                future = asyncio.get_running_loop().create_future()
                self._inflight[key] = future
                owner = True
        if not owner:
            return await asyncio.shield(future), False
        try:
            page = await fetch(url)
            record = await self._register(page)
            future.set_result(record)
            return record, record is not None
        except BaseException as exc:
            future.set_exception(exc)
            # Mark the exception as retrieved so asyncio does not log it when nobody else waits.
            future.exception()
            raise
        finally:
            async with self._lock:
                self._inflight.pop(key, None)

    async def _register(self, page: FetchedPage) -> SourceRecord | None:
        if page.status != "ok":
            return None
        now = datetime.now(UTC)
        async with self._lock:
            if page.fingerprint in self._by_fp:  # same content under a different URL
                handle = self._by_fp[page.fingerprint]
                self._by_url[page.canonical_url] = handle
                return self.sources[handle]
            if len(self.sources) >= self.max_sources:
                self.limit_reached = True
                return None
            handle = self._next_handle("S", self.sources)
            record = SourceRecord(
                handle=handle,
                url=page.url,
                canonical_url=page.canonical_url,
                domain=domain_of(page.final_url),
                title=page.title,
                author=page.author,
                published_at=page.published_at,
                retrieved_at=page.retrieved_at.isoformat(),
                source_type=page.source_type,
                fingerprint=page.fingerprint,
                retrieval_status=page.status,
                quality=assess_quality(page, now),
                is_fixture=page.is_fixture,
                text=page.text[: self.max_chars],
            )
            self.sources[handle] = record
            self._by_url[page.canonical_url] = handle
            self._by_fp[page.fingerprint] = handle
            record.id = await self._persist_source(
                {
                    "handle": handle,
                    "url": record.url,
                    "canonical_url": record.canonical_url,
                    "domain": record.domain,
                    "title": record.title,
                    "author": record.author,
                    "published_at": record.published_at,
                    "retrieved_at": page.retrieved_at,
                    "source_type": record.source_type,
                    "fingerprint": record.fingerprint,
                    "excerpt": record.text,
                    "retrieval_status": record.retrieval_status,
                    "quality": record.quality,
                    "is_fixture": record.is_fixture,
                }
            )
            return record

    # ------------------------------------------------------------------ evidence
    async def add_evidence(
        self, *, task_key: str, source_handle: str, quote: str, statement: str, classification: str
    ) -> EvidenceRecord | None:
        source = self.sources.get(source_handle)
        if source is None or not quote_in_text(quote, source.text):
            self.rejected_quotes += 1
            return None
        async with self._lock:
            for existing in self.evidence.values():
                if (
                    existing.source_handle == source_handle
                    and existing.excerpt.strip().lower() == quote.strip().lower()
                ):
                    return existing
            handle = self._next_handle("E", self.evidence)
            record = EvidenceRecord(
                handle=handle,
                source_handle=source_handle,
                task_key=task_key,
                excerpt=quote.strip(),
                statement=statement.strip(),
                classification=classification,
                quote_verified=True,
            )
            self.evidence[handle] = record
            record.id = await self._persist_evidence(
                {
                    "handle": handle,
                    "source_id": source.id,
                    "task_key": task_key,
                    "excerpt": record.excerpt,
                    "statement": record.statement,
                    "classification": classification,
                    "quote_verified": True,
                    "verification_status": "unverified",
                    "extracted_at": datetime.now(UTC),
                }
            )
            return record
