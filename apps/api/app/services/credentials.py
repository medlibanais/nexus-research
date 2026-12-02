"""BYOK credential management.

Two modes (see docs/security/credentials.md):

* **session** — kept only in an ephemeral store with a TTL (in-process memory when the worker is
  embedded in the API process; Redis with persistence disabled when the worker runs separately).
  Values in Redis are AES-GCM encrypted when a server key is configured. Cleared on logout.
* **saved** — AES-256-GCM encrypted at rest in PostgreSQL, bound to (user, provider config) via AAD.

Plaintext credentials are only materialised inside the backend at the moment a provider adapter is
constructed for a run; they never enter workflow state, events, logs, exports or API responses.
"""

from __future__ import annotations

import abc
import base64
import time
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.crypto import DecryptionError, EncryptedValue, SecretBox, mask_secret
from app.core.errors import FeatureUnavailable, ValidationFailed
from app.models import ProviderConfig, StoredCredential


class EphemeralCredentialStore(abc.ABC):
    @abc.abstractmethod
    async def put(self, user_id: str, config_id: str, secret: str, ttl_seconds: int) -> None: ...

    @abc.abstractmethod
    async def get(self, user_id: str, config_id: str) -> str | None: ...

    @abc.abstractmethod
    async def delete(self, user_id: str, config_id: str) -> None: ...

    @abc.abstractmethod
    async def delete_user(self, user_id: str) -> None: ...


class MemoryCredentialStore(EphemeralCredentialStore):
    """Process-local store. Only valid when the research worker runs inside the API process."""

    def __init__(self) -> None:
        self._data: dict[tuple[str, str], tuple[str, float]] = {}

    async def put(self, user_id: str, config_id: str, secret: str, ttl_seconds: int) -> None:
        self._data[(user_id, config_id)] = (secret, time.monotonic() + ttl_seconds)

    async def get(self, user_id: str, config_id: str) -> str | None:
        item = self._data.get((user_id, config_id))
        if item is None:
            return None
        secret, expires = item
        if time.monotonic() > expires:
            self._data.pop((user_id, config_id), None)
            return None
        return secret

    async def delete(self, user_id: str, config_id: str) -> None:
        self._data.pop((user_id, config_id), None)

    async def delete_user(self, user_id: str) -> None:
        for key in [k for k in self._data if k[0] == user_id]:
            self._data.pop(key, None)


class RedisCredentialStore(EphemeralCredentialStore):
    """Shared store for API + separate worker processes. Redis must run without persistence."""

    PREFIX = "nexus:cred"

    def __init__(self, redis: object, box: SecretBox) -> None:
        self._r = redis
        self._box = box

    def _key(self, user_id: str, config_id: str) -> str:
        return f"{self.PREFIX}:{user_id}:{config_id}"

    async def put(self, user_id: str, config_id: str, secret: str, ttl_seconds: int) -> None:
        if not self._box.available:
            # Never write a plaintext API key to a shared store.
            raise FeatureUnavailable(
                "Session-only keys with a separate worker are stored encrypted in Redis and need a "
                "server encryption key (NEXUS_ENCRYPTION_KEYS). Configure one, or use demo mode."
            )
        enc = self._box.encrypt(secret, aad=f"session:{user_id}:{config_id}")
        value = "enc:" + ":".join(
            [
                enc.key_version,
                base64.b64encode(enc.nonce).decode(),
                base64.b64encode(enc.ciphertext).decode(),
            ]
        )
        await self._r.set(self._key(user_id, config_id), value, ex=ttl_seconds)  # type: ignore[attr-defined]

    async def get(self, user_id: str, config_id: str) -> str | None:
        raw = await self._r.get(self._key(user_id, config_id))  # type: ignore[attr-defined]
        if raw is None:
            return None
        value = raw.decode() if isinstance(raw, bytes) else str(raw)
        if not value.startswith("enc:"):
            return None
        _, version, nonce, ct = value.split(":", 3)
        try:
            return self._box.decrypt(
                EncryptedValue(version, base64.b64decode(nonce), base64.b64decode(ct)),
                aad=f"session:{user_id}:{config_id}",
            )
        except DecryptionError:
            return None

    async def delete(self, user_id: str, config_id: str) -> None:
        await self._r.delete(self._key(user_id, config_id))  # type: ignore[attr-defined]

    async def delete_user(self, user_id: str) -> None:
        async for key in self._r.scan_iter(match=f"{self.PREFIX}:{user_id}:*"):  # type: ignore[attr-defined]
            await self._r.delete(key)  # type: ignore[attr-defined]


def _aad(user_id: str, config_id: str) -> str:
    return f"saved:{user_id}:{config_id}"


class CredentialService:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        box: SecretBox,
        ephemeral: EphemeralCredentialStore,
        session_ttl_seconds: int,
    ) -> None:
        self._factory = factory
        self._box = box
        self._ephemeral = ephemeral
        self._ttl = session_ttl_seconds

    @property
    def saved_available(self) -> bool:
        return self._box.available

    async def set_credential(
        self, config: ProviderConfig, secret: str, mode: str, *, session_expires_at: datetime | None = None
    ) -> None:
        secret = secret.strip()
        if len(secret) < 8 or len(secret) > 512 or any(c.isspace() for c in secret):
            raise ValidationFailed("The API key format is invalid.")
        await self.delete_credential(config)
        if mode == "saved":
            enc = self._box.encrypt(secret, aad=_aad(config.user_id, config.id))
            async with self._factory() as s, s.begin():
                s.add(
                    StoredCredential(
                        provider_config_id=config.id,
                        user_id=config.user_id,
                        key_version=enc.key_version,
                        nonce=enc.nonce,
                        ciphertext=enc.ciphertext,
                    )
                )
        elif mode == "session":
            ttl = self._ttl
            if session_expires_at is not None:
                ttl = max(60, min(ttl, int((session_expires_at - datetime.now(UTC)).total_seconds())))
            await self._ephemeral.put(config.user_id, config.id, secret, ttl)
        else:
            raise ValidationFailed("credential_mode must be 'session' or 'saved'.")
        config.credential_mode = mode
        config.credential_hint = mask_secret(secret)

    async def resolve(self, config: ProviderConfig) -> str | None:
        if config.credential_mode == "session":
            return await self._ephemeral.get(config.user_id, config.id)
        if config.credential_mode == "saved":
            async with self._factory() as s:
                row = (
                    await s.execute(
                        select(StoredCredential).where(
                            StoredCredential.provider_config_id == config.id,
                            StoredCredential.user_id == config.user_id,
                        )
                    )
                ).scalar_one_or_none()
            if row is None:
                return None
            try:
                return self._box.decrypt(
                    EncryptedValue(row.key_version, row.nonce, row.ciphertext),
                    aad=_aad(config.user_id, config.id),
                )
            except DecryptionError:
                return None
        return None

    async def delete_credential(self, config: ProviderConfig) -> None:
        await self._ephemeral.delete(config.user_id, config.id)
        async with self._factory() as s, s.begin():
            await s.execute(delete(StoredCredential).where(StoredCredential.provider_config_id == config.id))
        config.credential_mode = "none"
        config.credential_hint = None

    async def clear_session_credentials(self, user_id: str) -> None:
        await self._ephemeral.delete_user(user_id)
