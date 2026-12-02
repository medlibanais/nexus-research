"""Authenticated encryption for stored secrets (AES-256-GCM).

Ciphertexts are bound to their owner and purpose through associated data (AAD), so a ciphertext
copied into another user's row fails authentication instead of decrypting. Keys are versioned to
allow rotation: new data is always encrypted with the active (first) key.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.errors import FeatureUnavailable

NONCE_BYTES = 12


class DecryptionError(Exception):
    """Raised when a ciphertext cannot be authenticated (wrong key, tampering, wrong AAD)."""


@dataclass(frozen=True)
class EncryptedValue:
    key_version: str
    nonce: bytes
    ciphertext: bytes


class SecretBox:
    def __init__(self, keys: dict[str, bytes]) -> None:
        self._keys = dict(keys)
        self._active = next(iter(self._keys), None)

    @property
    def available(self) -> bool:
        return self._active is not None

    def _require_active(self) -> str:
        if self._active is None:
            raise FeatureUnavailable(
                "Saved credentials are disabled because no server encryption key is configured "
                "(NEXUS_ENCRYPTION_KEYS). Use session-only credentials instead.",
            )
        return self._active

    def encrypt(self, plaintext: str, *, aad: str) -> EncryptedValue:
        version = self._require_active()
        nonce = os.urandom(NONCE_BYTES)
        ct = AESGCM(self._keys[version]).encrypt(nonce, plaintext.encode("utf-8"), aad.encode("utf-8"))
        return EncryptedValue(version, nonce, ct)

    def decrypt(self, value: EncryptedValue, *, aad: str) -> str:
        key = self._keys.get(value.key_version)
        if key is None:
            raise DecryptionError(f"unknown key version {value.key_version!r}")
        try:
            return AESGCM(key).decrypt(value.nonce, value.ciphertext, aad.encode("utf-8")).decode("utf-8")
        except InvalidTag as exc:
            raise DecryptionError("ciphertext failed authentication") from exc


def mask_secret(secret: str) -> str:
    """Return a display-safe identifier such as ``••••a1b2``. Never reveals more than 4 chars."""
    tail = secret[-4:] if len(secret) >= 12 else ""
    return f"••••{tail}"
