from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.schemas.research import RoleRouting


class ProviderConfigIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    category: Literal["llm", "search"]
    kind: str = Field(min_length=2, max_length=32)
    label: str = Field(min_length=1, max_length=80)
    base_url: str | None = Field(default=None, max_length=500)
    default_model: str | None = Field(default=None, max_length=200)
    params: dict[str, Any] = Field(default_factory=dict)


class ProviderConfigPatch(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    label: str | None = Field(default=None, min_length=1, max_length=80)
    base_url: str | None = Field(default=None, max_length=500)
    default_model: str | None = Field(default=None, max_length=200)
    params: dict[str, Any] | None = None


class CredentialIn(BaseModel):
    api_key: SecretStr = Field(min_length=8, max_length=512)
    mode: Literal["session", "saved"] = "session"


class ProviderConfigOut(BaseModel):
    id: str
    category: str
    kind: str
    label: str
    base_url: str | None
    default_model: str | None
    params: dict[str, Any]
    credential_mode: str
    credential_hint: str | None
    credential_available: bool
    requires_api_key: bool
    demo_only: bool
    capabilities: dict[str, Any] | None
    last_test_at: datetime | None
    last_test_ok: bool | None
    last_test_message: str | None
    created_at: datetime


class ConnectionTestOut(BaseModel):
    ok: bool
    message: str
    error_kind: str | None = None
    tested_at: datetime


class ModelOut(BaseModel):
    id: str
    display_name: str | None = None
    context_window: int | None = None


class SettingsOut(BaseModel):
    routing: dict[str, Any]
    research_defaults: dict[str, Any]
    preferences: dict[str, Any]
    saved_credentials_available: bool
    session_credential_ttl_minutes: int


class SettingsIn(BaseModel):
    routing: (
        dict[
            Literal["default", "planner", "researcher", "analyst", "verifier", "synthesizer", "judge"],
            RoleRouting,
        ]
        | None
    ) = None
    search_provider_config_id: str | None = Field(default=None, max_length=36)
    default_depth: Literal["quick", "standard", "deep"] | None = None
    theme: Literal["light", "dark", "system"] | None = None
