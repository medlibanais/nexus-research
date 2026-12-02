"""Provider configuration management (user-scoped), connection testing and model routing settings."""

from __future__ import annotations

import builtins
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.models import ProviderConfig, ResearchRun, User, UserSettings
from app.orchestration.lifecycle import TERMINAL_RUN_STATUSES
from app.providers.base import ProviderError
from app.providers.catalog import CATALOG
from app.schemas.providers import (
    ConnectionTestOut,
    ModelOut,
    ProviderConfigIn,
    ProviderConfigOut,
    ProviderConfigPatch,
    SettingsIn,
    SettingsOut,
)
from app.services.credentials import CredentialService
from app.services.provider_factory import ProviderFactory, validate_base_url, validate_params


class ProviderService:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        credentials: CredentialService,
        provider_factory: Callable[[], ProviderFactory],
        session_credential_ttl_minutes: int,
    ) -> None:
        self._factory = factory
        self._credentials = credentials
        self._pf = provider_factory
        self._ttl_minutes = session_credential_ttl_minutes

    async def _get(self, user_id: str, config_id: str) -> ProviderConfig:
        async with self._factory() as s:
            config = await s.get(ProviderConfig, config_id)
        if config is None or config.user_id != user_id:
            raise NotFound("Provider configuration not found.")
        return config

    async def to_out(self, config: ProviderConfig) -> ProviderConfigOut:
        info = CATALOG[config.kind]
        available = (not info.requires_api_key) or (await self._credentials.resolve(config) is not None)
        caps: dict[str, Any] | None = None
        if config.category == "llm":
            caps = {
                "structured_output": config.params.get("structured_output") or info.structured_output,
                "model_discovery": info.model_discovery,
                "context_window": config.params.get("context_window"),
                "pricing_configured": bool(config.params.get("pricing")),
            }
        return ProviderConfigOut(
            id=config.id,
            category=config.category,
            kind=config.kind,
            label=config.label,
            base_url=config.base_url,
            default_model=config.default_model,
            params=config.params,
            credential_mode=config.credential_mode,
            credential_hint=config.credential_hint,
            credential_available=available,
            requires_api_key=info.requires_api_key,
            demo_only=info.demo_only,
            capabilities=caps,
            last_test_at=config.last_test_at,
            last_test_ok=config.last_test_ok,
            last_test_message=config.last_test_message,
            created_at=config.created_at,
        )

    async def list(self, user_id: str) -> list[ProviderConfigOut]:
        async with self._factory() as s:
            rows = list(
                (
                    await s.execute(
                        select(ProviderConfig)
                        .where(ProviderConfig.user_id == user_id)
                        .order_by(ProviderConfig.created_at)
                    )
                ).scalars()
            )
        return [await self.to_out(r) for r in rows]

    async def get(self, user_id: str, config_id: str) -> ProviderConfigOut:
        return await self.to_out(await self._get(user_id, config_id))

    async def create(self, user_id: str, body: ProviderConfigIn, settings_obj: Any) -> ProviderConfigOut:
        info = CATALOG.get(body.kind)
        if info is None or info.category != body.category:
            raise ValidationFailed(f"Unknown {body.category} provider kind '{body.kind}'.")
        base_url = validate_base_url(body.kind, body.base_url, settings_obj)
        params = validate_params(body.kind, body.params)
        async with self._factory() as s, s.begin():
            dup = (
                await s.execute(
                    select(ProviderConfig).where(
                        ProviderConfig.user_id == user_id, ProviderConfig.label == body.label
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise Conflict("A provider with this label already exists.")
            config = ProviderConfig(
                user_id=user_id,
                category=body.category,
                kind=body.kind,
                label=body.label,
                base_url=base_url,
                default_model=body.default_model,
                params=params,
                credential_mode="none",
            )
            s.add(config)
        return await self.to_out(config)

    async def update(
        self, user_id: str, config_id: str, body: ProviderConfigPatch, settings_obj: Any
    ) -> ProviderConfigOut:
        config = await self._get(user_id, config_id)
        async with self._factory() as s, s.begin():
            config = await s.merge(config)
            if body.label is not None:
                config.label = body.label
            if body.base_url is not None:
                config.base_url = validate_base_url(config.kind, body.base_url or None, settings_obj)
            if body.default_model is not None:
                config.default_model = body.default_model or None
            if body.params is not None:
                config.params = validate_params(config.kind, body.params)
        return await self.to_out(config)

    async def delete(self, user_id: str, config_id: str) -> None:
        config = await self._get(user_id, config_id)
        async with self._factory() as s:
            runs = list(
                (
                    await s.execute(
                        select(ResearchRun.config, ResearchRun.status).where(ResearchRun.user_id == user_id)
                    )
                ).all()
            )
            settings = await s.get(UserSettings, user_id)
        if any(st not in TERMINAL_RUN_STATUSES and config_id in str(cfg) for cfg, st in runs):
            raise Conflict("This provider is used by an active research run. Cancel it first.")
        if settings and (config_id in str(settings.routing) or config_id in str(settings.research_defaults)):
            raise Conflict(
                "This provider is selected in your model routing settings. Choose another provider first."
            )
        await self._credentials.delete_credential(config)
        async with self._factory() as s, s.begin():
            row = await s.get(ProviderConfig, config_id)
            if row is not None:
                await s.delete(row)

    async def set_credential(
        self, user_id: str, config_id: str, api_key: str, mode: str, session_expires_at: datetime
    ) -> ProviderConfigOut:
        config = await self._get(user_id, config_id)
        if not CATALOG[config.kind].requires_api_key and not CATALOG[config.kind].api_key_optional:
            raise ValidationFailed("This provider does not use an API key.")
        await self._credentials.set_credential(config, api_key, mode, session_expires_at=session_expires_at)
        async with self._factory() as s, s.begin():
            row = await s.merge(config)
            row.last_test_ok = None
            row.last_test_message = None
        return await self.to_out(config)

    async def delete_credential(self, user_id: str, config_id: str) -> ProviderConfigOut:
        config = await self._get(user_id, config_id)
        await self._credentials.delete_credential(config)
        async with self._factory() as s, s.begin():
            await s.merge(config)
        return await self.to_out(config)

    async def test_connection(self, user_id: str, config_id: str, model: str | None) -> ConnectionTestOut:
        """Perform a genuine provider call. Success is only reported when the provider answered."""
        config = await self._get(user_id, config_id)
        pf = self._pf()
        now = datetime.now(UTC)
        try:
            key = await self._credentials.resolve(config)
            if config.category == "llm":
                provider = pf.llm(config.kind, api_key=key, base_url=config.base_url, params=config.params)
                message = await provider.test_connection(model or config.default_model)
            else:
                message = await pf.search(config.kind, api_key=key).test_connection()
            result = ConnectionTestOut(ok=True, message=message, tested_at=now)
        except ProviderError as exc:
            result = ConnectionTestOut(
                ok=False,
                message=f"{exc.user_message()} {exc.message}"[:400],
                error_kind=exc.kind.value,
                tested_at=now,
            )
        finally:
            await pf.aclose()
        async with self._factory() as s, s.begin():
            row = await s.get(ProviderConfig, config_id)
            if row is not None:
                row.last_test_at, row.last_test_ok, row.last_test_message = now, result.ok, result.message
        return result

    async def list_models(self, user_id: str, config_id: str) -> builtins.list[ModelOut]:
        config = await self._get(user_id, config_id)
        if config.category != "llm":
            raise ValidationFailed("Model discovery applies to LLM providers only.")
        pf = self._pf()
        try:
            key = await self._credentials.resolve(config)
            provider = pf.llm(config.kind, api_key=key, base_url=config.base_url, params=config.params)
            models = await provider.list_models()
        except ProviderError as exc:
            raise ValidationFailed(
                f"{exc.user_message()} {exc.message}"[:400], details={"error_kind": exc.kind.value}
            ) from exc
        finally:
            await pf.aclose()
        return [
            ModelOut(id=m.id, display_name=m.display_name, context_window=m.context_window) for m in models
        ]

    # ------------------------------------------------------------------ settings
    async def get_settings(self, user: User) -> SettingsOut:
        async with self._factory() as s:
            row = await s.get(UserSettings, user.id)
        return SettingsOut(
            routing=row.routing if row else {},
            research_defaults=row.research_defaults if row else {},
            preferences=user.preferences or {},
            saved_credentials_available=self._credentials.saved_available,
            session_credential_ttl_minutes=self._ttl_minutes,
        )

    async def update_settings(self, user: User, body: SettingsIn) -> SettingsOut:
        async with self._factory() as s, s.begin():
            row = await s.get(UserSettings, user.id)
            if row is None:
                row = UserSettings(user_id=user.id, routing={}, research_defaults={})
                s.add(row)
            if body.routing is not None:
                if "default" not in body.routing:
                    raise ValidationFailed("A default model is required.")
                for role, target in body.routing.items():
                    for ref in [target, *target.fallbacks]:
                        cfg = await s.get(ProviderConfig, ref.provider_config_id)
                        if cfg is None or cfg.user_id != user.id or cfg.category != "llm":
                            raise ValidationFailed(f"Invalid provider for role '{role}'.")
                row.routing = {k: v.model_dump() for k, v in body.routing.items()}
            defaults = dict(row.research_defaults or {})
            if body.search_provider_config_id is not None:
                cfg = await s.get(ProviderConfig, body.search_provider_config_id)
                if cfg is None or cfg.user_id != user.id or cfg.category != "search":
                    raise ValidationFailed("Invalid research integration.")
                defaults["search_provider_config_id"] = cfg.id
            if body.default_depth is not None:
                defaults["default_depth"] = body.default_depth
            row.research_defaults = defaults
            if body.theme is not None:
                db_user = await s.get(User, user.id)
                assert db_user is not None
                db_user.preferences = {**(db_user.preferences or {}), "theme": body.theme}
                user.preferences = db_user.preferences
        return await self.get_settings(user)
