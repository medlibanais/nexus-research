"""Dependency container and request-scoped dependencies (authentication, CSRF, rate limits)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.auth.service import AuthService, tokens_equal
from app.core.config import Settings
from app.core.errors import Forbidden, RateLimited, Unauthorized
from app.core.ratelimit import SlidingWindowLimiter
from app.models import AuthSession, User
from app.services.credentials import CredentialService
from app.services.provider_factory import ProviderFactory
from app.services.providers import ProviderService
from app.services.research import ResearchService

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class Container:
    settings: Settings
    engine: AsyncEngine
    factory: async_sessionmaker[AsyncSession]
    auth: AuthService
    credentials: CredentialService
    research: ResearchService
    providers: ProviderService
    provider_factory: Callable[[], ProviderFactory]
    login_limiter: SlidingWindowLimiter
    api_limiter: SlidingWindowLimiter


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


@dataclass
class Principal:
    user: User
    session: AuthSession


async def get_principal(request: Request, container: ContainerDep) -> Principal:
    token = request.cookies.get(container.settings.session_cookie_name, "")
    resolved = await container.auth.resolve(token)
    if resolved is None:
        raise Unauthorized("Please sign in.")
    user, session = resolved
    if request.method not in SAFE_METHODS:
        header = request.headers.get("x-csrf-token", "")
        if not header or not tokens_equal(header, session.csrf_token):
            raise Forbidden("Missing or invalid CSRF token.")
    if not container.api_limiter.hit(f"user:{user.id}"):
        raise RateLimited()
    request.state.user_id = user.id
    return Principal(user, session)


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def client_ip(request: Request) -> str:
    # Behind a reverse proxy, uvicorn's --proxy-headers populates request.client from X-Forwarded-For.
    return request.client.host if request.client else "unknown"
