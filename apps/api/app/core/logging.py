"""Structured logging with secret redaction.

Every log record passes through :func:`redact_processor`, which masks values under sensitive keys
and scrubs strings that look like credentials. Correlation identifiers (request/run/task) are bound
through ``structlog.contextvars`` so they appear on every line without being passed around.
"""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import Mapping, MutableMapping
from typing import Any

import structlog

SENSITIVE_KEY_PATTERN = re.compile(
    r"(api[_-]?key|authorization|password|passwd|secret|token|cookie|credential|x-api-key|private[_-]?key)",
    re.IGNORECASE,
)
# Usage counters whose names contain "token" but hold numbers, not secrets.
NON_SECRET_KEY_PATTERN = re.compile(
    r"^((input|output|total|prompt|completion|max_total|max_output)_tokens|tokens_(complete|unknown_calls))$",
    re.IGNORECASE,
)


def is_sensitive_key(key: str) -> bool:
    return bool(SENSITIVE_KEY_PATTERN.search(key)) and not NON_SECRET_KEY_PATTERN.match(key)


# Common credential shapes: provider-prefixed keys, bearer tokens, long opaque tokens.
SECRET_VALUE_PATTERNS = [
    re.compile(r"\b(sk|pk|rk|gsk|xai|tvly|AIza)[-_A-Za-z0-9]{12,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"\b[A-Za-z0-9_\-]{40,}\b"),
]
REDACTED = "[REDACTED]"


def scrub_text(value: str) -> str:
    for pattern in SECRET_VALUE_PATTERNS:
        value = pattern.sub(REDACTED, value)
    return value


def redact(value: Any, *, depth: int = 0) -> Any:
    if depth > 6:
        return value
    if isinstance(value, Mapping):
        return {
            k: (REDACTED if isinstance(k, str) and is_sensitive_key(k) else redact(v, depth=depth + 1))
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return type(value)(redact(v, depth=depth + 1) for v in value)
    if isinstance(value, str):
        return scrub_text(value)
    return value


def redact_processor(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    for key in list(event_dict.keys()):
        if key in {"timestamp", "level", "logger"}:
            continue
        if is_sensitive_key(key):
            event_dict[key] = REDACTED
        else:
            event_dict[key] = redact(event_dict[key])
    return event_dict


def configure_logging(level: str = "INFO", json_logs: bool = True) -> None:
    shared: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.format_exc_info,
        redact_processor,
    ]
    renderer: Any = structlog.processors.JSONRenderer() if json_logs else structlog.dev.ConsoleRenderer()
    structlog.configure(
        processors=[*shared, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level.upper())),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )
    # Route stdlib logging (uvicorn, sqlalchemy) through the same level; silence noisy libraries.
    logging.basicConfig(level=level.upper(), stream=sys.stdout, format="%(message)s")
    for noisy in ("httpx", "httpcore", "trafilatura", "htmldate"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(component: str) -> Any:
    return structlog.get_logger(component=component)
