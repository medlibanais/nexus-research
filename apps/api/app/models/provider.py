from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin, utcnow


class ProviderConfig(IdMixin, TimestampMixin, Base):
    """A user's configuration of an LLM provider or a research (search) integration.

    The credential itself is never stored here: saved credentials live encrypted in
    ``stored_credentials``; session-only credentials live in the ephemeral credential store.
    """

    __tablename__ = "provider_configs"
    __table_args__ = (UniqueConstraint("user_id", "label", name="uq_provider_configs_user_label"),)

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(16))  # "llm" | "search"
    kind: Mapped[str] = mapped_column(String(32))  # adapter identifier, e.g. "openai_compatible"
    label: Mapped[str] = mapped_column(String(80))
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    default_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    credential_mode: Mapped[str] = mapped_column(String(16), default="none")  # none | session | saved
    credential_hint: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_test_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class StoredCredential(IdMixin, TimestampMixin, Base):
    """AES-256-GCM encrypted credential; AAD binds it to (user_id, provider_config_id)."""

    __tablename__ = "stored_credentials"

    provider_config_id: Mapped[str] = mapped_column(
        ForeignKey("provider_configs.id", ondelete="CASCADE"), unique=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key_version: Mapped[str] = mapped_column(String(16))
    nonce: Mapped[bytes] = mapped_column(LargeBinary(16))
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
