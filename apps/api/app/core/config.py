"""Application configuration.

All configuration is environment-driven (prefix ``NEXUS_``). Development-only conveniences are
rejected when ``NEXUS_ENVIRONMENT=production`` so that insecure settings cannot leak into a
public deployment by accident.
"""

from __future__ import annotations

import base64
import binascii
import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]

Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NEXUS_",
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Environment = "development"
    log_level: str = "INFO"
    log_json: bool = True

    # --- persistence -------------------------------------------------------------------------
    database_url: str = "sqlite+aiosqlite:///./nexus-dev.db"
    database_pool_size: int = Field(default=10, ge=1, le=100)
    redis_url: str | None = None

    # --- secrets -----------------------------------------------------------------------------
    # Comma separated "version:base64(32 bytes)" entries. The first entry encrypts new data; the
    # others remain available for decryption so keys can be rotated without data loss.
    encryption_keys: SecretStr | None = None

    # --- auth / sessions ---------------------------------------------------------------------
    session_ttl_hours: int = Field(default=24, ge=1, le=24 * 30)
    session_cookie_name: str = "nexus_session"
    cookie_secure: bool = False
    registration_enabled: bool = True
    # Session-only provider credentials expire after this many minutes, or when the user's login
    # session ends, whichever comes first.
    session_credential_ttl_minutes: int = Field(default=240, ge=5, le=24 * 60)

    # --- HTTP --------------------------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000"])
    max_request_bytes: int = Field(default=256 * 1024, ge=1024)
    rate_limit_per_minute: int = Field(default=120, ge=1)
    login_attempts_per_15min: int = Field(default=10, ge=1)

    # --- outbound network policy -------------------------------------------------------------
    # Development-only: allow provider base URLs that resolve to loopback/private addresses
    # (e.g. a local Ollama). Must be False in production.
    allow_private_provider_endpoints: bool = False
    # Exact origins (scheme://host:port) that are trusted even when private, development only.
    trusted_local_endpoints: Annotated[list[str], NoDecode] = Field(default_factory=list)
    fetch_max_bytes: int = Field(default=2_000_000, ge=10_000)
    fetch_timeout_seconds: float = Field(default=15.0, gt=0)

    # --- worker ------------------------------------------------------------------------------
    embedded_worker: bool = True
    # Artificial delay for the deterministic mock provider (demo/E2E only; makes progress observable).
    mock_latency_seconds: float = Field(default=0.0, ge=0.0, le=5.0)
    worker_max_concurrent_runs: int = Field(default=2, ge=1, le=64)
    worker_poll_interval_seconds: float = Field(default=1.0, gt=0)
    job_lease_seconds: int = Field(default=60, ge=5)
    job_heartbeat_seconds: int = Field(default=15, ge=1)
    # How quickly a running job notices a user's cancellation request.
    cancel_poll_seconds: float = Field(default=1.0, gt=0, le=30)
    job_max_attempts: int = Field(default=3, ge=1, le=10)
    global_max_concurrent_llm_calls: int = Field(default=16, ge=1)

    # --- research data -----------------------------------------------------------------------
    fixture_corpus_path: Path = REPO_ROOT / "evaluations" / "fixtures" / "corpus"
    benchmark_results_path: Path = REPO_ROOT / "evaluations" / "results"

    @field_validator("encryption_keys", "redis_url", mode="before")
    @classmethod
    def _blank_is_unset(cls, v: object) -> object:
        # Compose and .env files pass unset optional values as empty strings.
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("database_url", mode="before")
    @classmethod
    def _async_postgres_driver(cls, v: object) -> object:
        # Managed platforms (Render, Heroku-style) hand out postgres:// or postgresql:// URLs; the
        # application always talks to PostgreSQL through asyncpg.
        if isinstance(v, str):
            for prefix in ("postgres://", "postgresql://"):
                if v.startswith(prefix):
                    return "postgresql+asyncpg://" + v[len(prefix) :]
        return v

    @field_validator("cors_origins", "trusted_local_endpoints", mode="before")
    @classmethod
    def _split_csv(cls, v: object) -> object:
        if isinstance(v, str):
            if v.strip().startswith("["):
                return json.loads(v)
            return [item.strip() for item in v.split(",") if item.strip()]
        return v

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.environment != "production":
            return self
        problems: list[str] = []
        if self.encryption_keys is None:
            problems.append("NEXUS_ENCRYPTION_KEYS must be set")
        if not self.cookie_secure:
            problems.append("NEXUS_COOKIE_SECURE must be true")
        if self.database_url.startswith("sqlite"):
            problems.append("SQLite is not supported in production; use PostgreSQL")
        if self.allow_private_provider_endpoints or self.trusted_local_endpoints:
            problems.append("private/local provider endpoints are development-only")
        if self.embedded_worker:
            problems.append("run the research worker as a separate process (NEXUS_EMBEDDED_WORKER=false)")
        if self.redis_url is None and not self.embedded_worker:
            problems.append("NEXUS_REDIS_URL is required for session-only credentials with a separate worker")
        if problems:
            raise ValueError("Invalid production configuration: " + "; ".join(problems))
        return self

    def parsed_encryption_keys(self) -> dict[str, bytes]:
        """Return ``{version: key}`` preserving order (first = active)."""
        if self.encryption_keys is None:
            return {}
        keys: dict[str, bytes] = {}
        for raw_entry in self.encryption_keys.get_secret_value().split(","):
            entry = raw_entry.strip()
            if not entry:
                continue
            version, sep, encoded = entry.partition(":")
            if not sep:
                # A bare key (e.g. one generated by the hosting platform) is version v1.
                version, encoded = "v1", entry
            if not version:
                raise ValueError("encryption key entries must look like 'v1:<base64>'")
            if version in keys:
                raise ValueError(f"encryption key version {version!r} appears twice")
            try:
                raw = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ValueError(f"encryption key {version!r} is not valid base64") from exc
            if len(raw) != 32:
                raise ValueError(f"encryption key {version!r} must decode to 32 bytes")
            keys[version] = raw
        return keys

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
