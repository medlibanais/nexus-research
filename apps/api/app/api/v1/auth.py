from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, Field

from app.api.deps import ContainerDep, PrincipalDep, client_ip
from app.core.errors import FeatureUnavailable, RateLimited

router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_PATTERN = r"^[^@\s]{1,64}@[^@\s]{1,253}\.[A-Za-z]{2,}$"


class RegisterIn(BaseModel):
    email: str = Field(max_length=320, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=10, max_length=256)
    display_name: str = Field(default="", max_length=120)


class LoginIn(BaseModel):
    email: str = Field(max_length=320, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=1, max_length=256)


class MeOut(BaseModel):
    id: str
    email: str
    display_name: str
    preferences: dict[str, Any]
    csrf_token: str
    session_expires_at: datetime


def _set_cookie(response: Response, container: ContainerDep, token: str) -> None:
    response.set_cookie(
        container.settings.session_cookie_name,
        token,
        httponly=True,
        secure=container.settings.cookie_secure,
        samesite="lax",
        max_age=container.settings.session_ttl_hours * 3600,
        path="/",
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=MeOut)
async def register(body: RegisterIn, request: Request, response: Response, container: ContainerDep) -> MeOut:
    if not container.settings.registration_enabled:
        raise FeatureUnavailable("Registration is disabled on this deployment.")
    if not await container.login_limiter.hit(f"register:{client_ip(request)}"):
        raise RateLimited("Too many registration attempts. Try again later.")
    user = await container.auth.register(str(body.email), body.password, body.display_name)
    token, session = await container.auth.create_session(user.id, request.headers.get("user-agent", ""))
    _set_cookie(response, container, token)
    return MeOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        preferences=user.preferences,
        csrf_token=session.csrf_token,
        session_expires_at=session.expires_at,
    )


@router.post("/login", response_model=MeOut)
async def login(body: LoginIn, request: Request, response: Response, container: ContainerDep) -> MeOut:
    keys = [f"login-ip:{client_ip(request)}", f"login-email:{str(body.email).lower()}"]
    allowed = True
    for k in keys:
        if not await container.login_limiter.hit(k):
            allowed = False
            break
    if not allowed:
        raise RateLimited("Too many sign-in attempts. Wait 15 minutes and try again.")
    user = await container.auth.authenticate(str(body.email), body.password)
    # Always issue a fresh session on login (session fixation protection).
    old = request.cookies.get(container.settings.session_cookie_name)
    if old:
        resolved = await container.auth.resolve(old)
        if resolved:
            await container.auth.revoke(resolved[1].id)
    token, session = await container.auth.create_session(user.id, request.headers.get("user-agent", ""))
    _set_cookie(response, container, token)
    await container.login_limiter.reset(f"login-email:{str(body.email).lower()}")
    return MeOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        preferences=user.preferences,
        csrf_token=session.csrf_token,
        session_expires_at=session.expires_at,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(principal: PrincipalDep, response: Response, container: ContainerDep) -> None:
    await container.auth.revoke(principal.session.id)
    # Session-only provider keys end with the login session (documented policy).
    await container.credentials.clear_session_credentials(principal.user.id)
    response.delete_cookie(container.settings.session_cookie_name, path="/")


@router.get("/me", response_model=MeOut)
async def me(principal: PrincipalDep) -> MeOut:
    u, s = principal.user, principal.session
    return MeOut(
        id=u.id,
        email=u.email,
        display_name=u.display_name,
        preferences=u.preferences,
        csrf_token=s.csrf_token,
        session_expires_at=s.expires_at,
    )
