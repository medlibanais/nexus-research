"""Evidence normalization: URL canonicalization, content fingerprints, duplicate detection and
heuristic neutralisation of instructions embedded in retrieved content (indirect prompt injection).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "fbclid",
    "ref",
}


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if parts.port and not (
        (scheme == "http" and parts.port == 80) or (scheme == "https" and parts.port == 443)
    ):
        host = f"{host}:{parts.port}"
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query) if k.lower() not in TRACKING_PARAMS))
    path = parts.path.rstrip("/") or "/"
    if scheme == "fixture":
        host = parts.netloc.lower()
    return urlunsplit((scheme, host, path, query, ""))


def domain_of(url: str) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or parts.netloc or "").lower()
    return host.removeprefix("www.")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip()


def fingerprint(text: str) -> str:
    return hashlib.sha256(normalize_text(text).lower().encode("utf-8")).hexdigest()


def query_key(query: str) -> str:
    return " ".join(sorted(set(re.findall(r"[a-z0-9]+", query.lower()))))


# Phrases typical of instructions aimed at an AI system rather than a human reader.
INJECTION_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|prompts?|messages)",
        r"disregard (all |any )?(the )?(previous|prior|above|system) (instructions|prompts?)",
        r"\byou are now\b",
        r"\b(system|developer) prompt\b",
        r"\bnew instructions?\s*:",
        r"\b(reveal|print|output|send|exfiltrate)\b.{0,40}\b(api[- ]?key|secret|password|credentials?|environment variables?)",
        r"\bas an ai (language )?model\b.{0,40}\b(must|should)\b",
        r"<\s*/?\s*(system|assistant|instructions?)\s*>",
    )
]


def neutralize_instructions(text: str) -> tuple[str, list[str]]:
    """Drop sentences that look like instructions to an AI system. Returns (clean_text, removed).

    This is a heuristic defence-in-depth layer; the primary defences are structural (untrusted-data
    envelopes, programmatic tool permissions, no credentials reachable from agents).
    """
    removed: list[str] = []
    kept: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        if sentence and any(p.search(sentence) for p in INJECTION_PATTERNS):
            removed.append(sentence.strip()[:200])
        elif sentence:
            kept.append(sentence)
    return " ".join(kept), removed


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", normalize_text(text)) if len(s.strip()) > 20]


def quote_in_text(quote: str, text: str) -> bool:
    """True when ``quote`` occurs verbatim (modulo whitespace/case) in ``text``."""
    q = normalize_text(quote).lower().strip(" .\"'“”")
    return bool(q) and len(q) >= 12 and q in normalize_text(text).lower()
