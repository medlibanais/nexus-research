from __future__ import annotations

import asyncio
import base64
import os
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.crypto import SecretBox
from app.db import create_engine, create_session_factory
from app.models import Base, ProviderConfig, User, UserSettings
from app.providers.mock import FaultSpec
from app.providers.retry import RetryPolicy
from app.services.credentials import CredentialService, MemoryCredentialStore
from app.services.provider_factory import ProviderFactory
from app.services.research import ResearchService
from app.workers.executor import RunExecutor
from app.workers.runner import JobRunner

# Tests never read a developer's local .env file.
Settings.model_config["env_file"] = None

TEST_KEY = "v1:" + base64.b64encode(b"k" * 32).decode()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        environment="test",
        # Set NEXUS_TEST_DATABASE_URL to run the suite against PostgreSQL (as CI does).
        database_url=os.environ.get("NEXUS_TEST_DATABASE_URL")
        or f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}",
        encryption_keys=TEST_KEY,  # type: ignore[arg-type]
        log_json=False,
        job_lease_seconds=30,
        job_heartbeat_seconds=1,
        worker_poll_interval_seconds=0.05,
        rate_limit_per_minute=10_000,
    )


@pytest.fixture
async def factory(settings: Settings) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_engine(settings)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield create_session_factory(engine)
    await engine.dispose()


@pytest.fixture
def credentials(factory: async_sessionmaker[AsyncSession], settings: Settings) -> CredentialService:
    return CredentialService(
        factory, SecretBox(settings.parsed_encryption_keys()), MemoryCredentialStore(), 3600
    )


@dataclass
class DemoUser:
    id: str
    mock_id: str
    fixture_id: str


async def make_demo_user(
    factory: async_sessionmaker[AsyncSession], email: str = "alice@example.com"
) -> DemoUser:
    async with factory() as s, s.begin():
        user = User(email=email, password_hash="x", display_name="Alice", preferences={})
        s.add(user)
        await s.flush()
        mock = ProviderConfig(
            user_id=user.id,
            category="llm",
            kind="mock",
            label="Demo",
            default_model="mock-deterministic-1",
            params={},
            credential_mode="none",
        )
        fixture = ProviderConfig(
            user_id=user.id,
            category="search",
            kind="fixture",
            label="Fixtures",
            params={},
            credential_mode="none",
        )
        s.add_all([mock, fixture])
        await s.flush()
        s.add(
            UserSettings(
                user_id=user.id,
                routing={
                    "default": {
                        "provider_config_id": mock.id,
                        "model": "mock-deterministic-1",
                        "fallbacks": [],
                    }
                },
                research_defaults={"search_provider_config_id": fixture.id},
            )
        )
        return DemoUser(user.id, mock.id, fixture.id)


@pytest.fixture
async def demo_user(factory: async_sessionmaker[AsyncSession]) -> DemoUser:
    return await make_demo_user(factory)


@pytest.fixture
def research(factory: async_sessionmaker[AsyncSession], credentials: CredentialService) -> ResearchService:
    return ResearchService(factory, credentials)


RunnerFactory = Callable[..., JobRunner]


@pytest.fixture
def make_runner(
    factory: async_sessionmaker[AsyncSession], settings: Settings, credentials: CredentialService
) -> RunnerFactory:
    def build(
        faults: list[FaultSpec] | None = None, latency: float = 0.0, worker_id: str | None = None
    ) -> JobRunner:
        executor = RunExecutor(
            factory,
            settings,
            credentials,
            lambda: ProviderFactory(settings, mock_faults=faults, mock_latency=latency),
            asyncio.Semaphore(settings.global_max_concurrent_llm_calls),
            retry_policy=RetryPolicy(max_attempts=3, base_delay=0.0, max_delay=0.0),
        )
        return JobRunner(factory, settings, executor, worker_id=worker_id)

    return build


os.environ.setdefault("NEXUS_ENVIRONMENT", "test")
