"""Citation validation: every inline citation must resolve to a retrieved source record."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CITATION_RE = re.compile(r"\[(\s*S\d+(?:\s*[,;]\s*S\d+)*\s*)\]")
LOOSE_HANDLE_RE = re.compile(r"\[(?:source|src|ref)?\s*#?\s*(\d+)\]", re.IGNORECASE)
LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\((https?://[^)\s]+|fixture://[^)\s]+)\)")


@dataclass
class CitationCheck:
    text: str
    cited: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)
    removed_links: list[str] = field(default_factory=list)


def validate_citations(markdown: str, known_handles: set[str], known_urls: set[str]) -> CitationCheck:
    """Strip citations to unknown handles and links to URLs that were never retrieved."""
    result = CitationCheck(text=markdown)

    def fix_group(match: re.Match[str]) -> str:
        handles = [h.strip() for h in re.split(r"[,;]", match.group(1))]
        good = [h for h in handles if h in known_handles]
        result.invalid.extend(h for h in handles if h not in known_handles)
        for h in good:
            if h not in result.cited:
                result.cited.append(h)
        return f"[{', '.join(good)}]" if good else ""

    text = CITATION_RE.sub(fix_group, markdown)

    def fix_link(match: re.Match[str]) -> str:
        label, url = match.group(1), match.group(2)
        if url.rstrip("/") in known_urls:
            return match.group(0)
        result.removed_links.append(url)
        return label

    text = LINK_RE.sub(fix_link, text)
    # Numeric-only references like [3] are ambiguous; flag them as invalid citations.
    for m in LOOSE_HANDLE_RE.finditer(text):
        result.invalid.append(m.group(0))
    text = LOOSE_HANDLE_RE.sub("", text)
    result.text = re.sub(r"[ \t]+([.,;:])", r"\1", text)
    return result
