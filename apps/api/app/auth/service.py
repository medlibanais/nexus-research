"""Authentication: argon2id password hashing and server-side sessions.

* Session cookies carry a 256-bit random token; only its SHA-256 hash is stored, so a database
  leak does not yield usable sessions.
* A new session (new token) is issued on every login and nothing issued before authentication is
  honoured afterwards, which prevents session fixation.
* Each session has its own CSRF token, returned by ``/auth/me`` and required in the
  ``X-CSRF-Token`` header for state-changing requests.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import Conflict, Unauthorized, ValidationFailed
from app.models import AuthSession, ProviderConfig, User, UserSettings

_hasher = PasswordHasher()
# Used to equalise timing when the email does not exist.
_DUMMY_HASH = _hasher.hash("nexus-dummy-password-for-timing")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def validate_password(password: str) -> None:
    if len(password) < 10:
        raise ValidationFailed("Password must be at least 10 characters.")
    if len(password) > 256:
        raise ValidationFailed("Password is too long.")
    if password.lower() == password or password.upper() == password or not any(c.isdigit() for c in password):
        raise ValidationFailed("Password must contain upper- and lower-case letters and a digit.")


class AuthService:
    def __init__(self, factory: async_sessionmaker[AsyncSession], session_ttl: timedelta) -> None:
        self._factory = factory
        self._ttl = session_ttl

    async def register(self, email: str, password: str, display_name: str) -> User:
        validate_password(password)
        email = email.strip().lower()
        try:
            async with self._factory() as s, s.begin():
                user = User(
                    email=email,
                    password_hash=_hasher.hash(password),
                    display_name=display_name.strip()[:120],
                    preferences={"theme": "system"},
                )
                s.add(user)
                await s.flush()
                await provision_demo_providers(s, user.id)
        except IntegrityError as exc:
            raise Conflict("An account with this email already exists.") from exc
        return user

    async def authenticate(self, email: str, password: str) -> User:
        async with self._factory() as s:
            user = (
                await s.execute(select(User).where(User.email == email.strip().lower()))
            ).scalar_one_or_none()
        try:
            _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            user = None
        if user is None:
            raise Unauthorized("Invalid email or password.")
        if _hasher.check_needs_rehash(user.password_hash):
            async with self._factory() as s, s.begin():
                await s.execute(
                    update(User).where(User.id == user.id).values(password_hash=_hasher.hash(password))
                )
        return user

    async def create_session(self, user_id: str, user_agent: str) -> tuple[str, AuthSession]:
        token = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        session = AuthSession(
            user_id=user_id,
            token_hash=hash_token(token),
            csrf_token=secrets.token_urlsafe(32),
            expires_at=now + self._ttl,
            last_seen_at=now,
            user_agent=user_agent[:200],
        )
        async with self._factory() as s, s.begin():
            s.add(session)
        return token, session

    async def resolve(self, token: str) -> tuple[User, AuthSession] | None:
        if not token or len(token) > 128:
            return None
        async with self._factory() as s:
            row = (
                await s.execute(
                    select(AuthSession, User)
                    .join(User, User.id == AuthSession.user_id)
                    .where(AuthSession.token_hash == hash_token(token))
                )
            ).first()
        if row is None:
            return None
        session, user = row
        expires = session.expires_at if session.expires_at.tzinfo else session.expires_at.replace(tzinfo=UTC)
        if session.revoked or expires <= datetime.now(UTC):
            return None
        return user, session

    async def revoke(self, session_id: str) -> None:
        async with self._factory() as s, s.begin():
            await s.execute(update(AuthSession).where(AuthSession.id == session_id).values(revoked=True))


async def provision_demo_providers(s: AsyncSession, user_id: str) -> None:
    """Give every new account a working, clearly-labelled demo setup (no API key required)."""
    mock = ProviderConfig(
        user_id=user_id,
        category="llm",
        kind="mock",
        label="Demo (mock, no key)",
        default_model="mock-deterministic-1",
        params={},
        credential_mode="none",
    )
    fixture = ProviderConfig(
        user_id=user_id,
        category="search",
        kind="fixture",
        label="Fixture corpus (demo)",
        params={},
        credential_mode="none",
    )
    s.add_all([mock, fixture])
    await s.flush()
    s.add(
        UserSettings(
            user_id=user_id,
            routing={
                "default": {"provider_config_id": mock.id, "model": "mock-deterministic-1", "fallbacks": []}
            },
            research_defaults={"search_provider_config_id": fixture.id},
        )
    )
