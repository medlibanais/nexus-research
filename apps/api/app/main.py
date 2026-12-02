"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.deps import Container
from app.api.v1 import auth, providers, research, system
from app.auth.service import AuthService
from app.core.config import Settings, get_settings
from app.core.crypto import SecretBox
from app.core.errors import AppError, error_body
from app.core.logging import configure_logging, get_logger
from app.core.ratelimit import RateLimiter, RedisSlidingWindowLimiter, SlidingWindowLimiter
from app.db import create_engine, create_session_factory
from app.services.credentials import (
    CredentialService,
    EphemeralCredentialStore,
    MemoryCredentialStore,
    RedisCredentialStore,
)
from app.services.provider_factory import ProviderFactory
from app.services.providers import ProviderService
from app.services.research import ResearchService
from app.workers.executor import RunExecutor
from app.workers.runner import JobRunner

log = get_logger("api")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}

DOCS_CSP = (
    "default-src 'none'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
    "connect-src 'self'; frame-ancestors 'none'"
)


def build_redis(settings: Settings) -> Any:
    if not settings.redis_url:
        return None
    from redis.asyncio import Redis

    return Redis.from_url(settings.redis_url)


def build_ephemeral_store(redis: Any, box: SecretBox) -> EphemeralCredentialStore:
    if redis is not None:
        return RedisCredentialStore(redis, box)
    return MemoryCredentialStore()


def build_limiter(redis: Any, name: str, limit: int, window_seconds: float) -> RateLimiter:
    """Shared across API replicas when Redis is configured; per process otherwise."""
    if redis is not None:
        return RedisSlidingWindowLimiter(redis, name, limit, window_seconds)
    return SlidingWindowLimiter(limit, window_seconds)


def build_container(
    settings: Settings, *, provider_factory: Callable[[], ProviderFactory] | None = None
) -> Container:
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    box = SecretBox(settings.parsed_encryption_keys())
    redis = build_redis(settings)
    credentials = CredentialService(
        factory, box, build_ephemeral_store(redis, box), settings.session_credential_ttl_minutes * 60
    )
    pf = provider_factory or (lambda: ProviderFactory(settings))
    return Container(
        settings=settings,
        engine=engine,
        factory=factory,
        auth=AuthService(factory, timedelta(hours=settings.session_ttl_hours)),
        credentials=credentials,
        research=ResearchService(factory, credentials),
        providers=ProviderService(factory, credentials, pf, settings.session_credential_ttl_minutes),
        provider_factory=pf,
        login_limiter=build_limiter(redis, "login", settings.login_attempts_per_15min, 15 * 60),
        api_limiter=build_limiter(redis, "api", settings.rate_limit_per_minute, 60),
    )


def build_runner(container: Container) -> JobRunner:
    executor = RunExecutor(
        container.factory,
        container.settings,
        container.credentials,
        container.provider_factory,
        asyncio.Semaphore(container.settings.global_max_concurrent_llm_calls),
    )
    return JobRunner(container.factory, container.settings, executor)


def create_app(
    settings: Settings | None = None, *, container: Container | None = None, start_worker: bool | None = None
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    container = container or build_container(settings)
    run_worker = settings.embedded_worker if start_worker is None else start_worker

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runner: JobRunner | None = None
        task: asyncio.Task[None] | None = None
        if run_worker:
            runner = build_runner(container)
            task = asyncio.create_task(runner.run_forever())
            log.info("embedded_worker_started", worker=runner.worker_id)
        try:
            yield
        finally:
            if runner is not None and task is not None:
                await runner.shutdown(grace_seconds=5)
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            await container.engine.dispose()

    app = FastAPI(
        title="Nexus Research API",
        version="0.1.0",
        description="Autonomous multi-agent research platform. All endpoints are under /api/v1.",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.container = container

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id", "")
        if not request_id or len(request_id) > 64 or not request_id.replace("-", "").isalnum():
            request_id = uuid.uuid4().hex
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)
        try:
            length = request.headers.get("content-length")
            if length and length.isdigit() and int(length) > settings.max_request_bytes:
                return JSONResponse(
                    error_body("payload_too_large", "Request body is too large.", request_id), status_code=413
                )
            response = await call_next(request)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
        response.headers["X-Request-ID"] = request_id
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path == "/api/docs":
            # Swagger UI loads its assets from a CDN; everything else keeps the strict API policy.
            response.headers["Content-Security-Policy"] = DOCS_CSP
        if settings.cookie_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID", "Last-Event-ID"],
        expose_headers=["X-Request-ID"],
    )

    def rid(request: Request) -> str | None:
        return getattr(request.state, "request_id", None)

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            error_body(exc.code, exc.message, rid(request), exc.details), status_code=exc.status_code
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()[:20]
        ]
        return JSONResponse(
            error_body("validation_failed", "The request is invalid.", rid(request), {"errors": errors}),
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return JSONResponse(error_body(code, str(exc.detail), rid(request)), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", path=request.url.path, error_type=type(exc).__name__)
        return JSONResponse(
            error_body("internal_error", "An unexpected error occurred.", rid(request)), status_code=500
        )

    for module in (auth, providers, research, system):
        app.include_router(module.router, prefix="/api/v1")
    return app


def app_factory() -> FastAPI:
    """Entry point for ``uvicorn --factory app.main:app_factory``."""
    return create_app()
