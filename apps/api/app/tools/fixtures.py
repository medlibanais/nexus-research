"""Synthetic fixture corpus used by demo mode, tests and the deterministic benchmark.

Documents are JSON files with ``fixture://`` URLs so they can never be confused with real web
sources. Search is a small BM25 ranking over title + text.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_TOKEN = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "of",
        "and",
        "or",
        "to",
        "in",
        "on",
        "for",
        "with",
        "by",
        "from",
        "at",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "it",
        "its",
        "this",
        "that",
        "these",
        "those",
        "what",
        "which",
        "who",
        "how",
        "why",
        "when",
        "where",
        "vs",
        "versus",
        "compare",
        "comparison",
        "between",
        "into",
        "about",
        "over",
        "than",
    ]
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


@dataclass(frozen=True)
class FixtureDocument:
    id: str
    url: str
    title: str
    author: str | None
    published_at: str | None
    source_type: str
    tags: tuple[str, ...]
    text: str
    # Simulated retrieval behaviour for failure-injection tests: "ok" | "error" | "timeout".
    behavior: str = "ok"


class FixtureCorpus:
    def __init__(self, documents: list[FixtureDocument]) -> None:
        self.documents = documents
        self._by_url = {d.url: d for d in documents}
        self._tf = [
            Counter(tokenize(d.title + " " + d.title + " " + " ".join(d.tags) + " " + d.text))
            for d in documents
        ]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg = (sum(self._len) / len(self._len)) if self._len else 1.0
        df: Counter[str] = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = len(documents)
        self._idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    @classmethod
    def load(cls, path: Path) -> FixtureCorpus:
        docs: list[FixtureDocument] = []
        if path.exists():
            for file in sorted(path.glob("*.json")):
                raw = json.loads(file.read_text(encoding="utf-8"))
                docs.append(
                    FixtureDocument(
                        id=raw["id"],
                        url=raw.get("url") or f"fixture://corpus/{raw['id']}",
                        title=raw["title"],
                        author=raw.get("author"),
                        published_at=raw.get("published_at"),
                        source_type=raw.get("source_type", "article"),
                        tags=tuple(raw.get("tags", [])),
                        text=raw["text"],
                        behavior=raw.get("behavior", "ok"),
                    )
                )
        return cls(docs)

    def get(self, url: str) -> FixtureDocument | None:
        return self._by_url.get(url.rstrip("/"))

    def search(self, query: str, limit: int = 5) -> list[tuple[FixtureDocument, float]]:
        terms = tokenize(query)
        scored: list[tuple[FixtureDocument, float]] = []
        k1, b = 1.5, 0.75
        for doc, tf, length in zip(self.documents, self._tf, self._len, strict=True):
            score = 0.0
            for term in terms:
                f = tf.get(term, 0)
                if f:
                    score += (
                        self._idf.get(term, 0.0) * f * (k1 + 1) / (f + k1 * (1 - b + b * length / self._avg))
                    )
            if score > 0:
                scored.append((doc, score))
        scored.sort(key=lambda x: (-x[1], x[0].id))
        return scored[:limit]


@lru_cache(maxsize=4)
def load_corpus(path: str) -> FixtureCorpus:
    return FixtureCorpus.load(Path(path))
