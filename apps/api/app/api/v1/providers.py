from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.api.deps import ContainerDep, PrincipalDep
from app.providers.catalog import CATALOG, ProviderKindInfo
from app.schemas.providers import (
    ConnectionTestOut,
    CredentialIn,
    ModelOut,
    ProviderConfigIn,
    ProviderConfigOut,
    ProviderConfigPatch,
    SettingsIn,
    SettingsOut,
)

router = APIRouter(tags=["providers"])


@router.get("/providers/catalog", response_model=list[ProviderKindInfo])
async def catalog() -> list[ProviderKindInfo]:
    return list(CATALOG.values())


@router.get("/providers", response_model=list[ProviderConfigOut])
async def list_providers(principal: PrincipalDep, container: ContainerDep) -> list[ProviderConfigOut]:
    return await container.providers.list(principal.user.id)


@router.post("/providers", response_model=ProviderConfigOut, status_code=status.HTTP_201_CREATED)
async def create_provider(
    body: ProviderConfigIn, principal: PrincipalDep, container: ContainerDep
) -> ProviderConfigOut:
    return await container.providers.create(principal.user.id, body, container.settings)


@router.get("/providers/{config_id}", response_model=ProviderConfigOut)
async def get_provider(config_id: str, principal: PrincipalDep, container: ContainerDep) -> ProviderConfigOut:
    return await container.providers.get(principal.user.id, config_id)


@router.patch("/providers/{config_id}", response_model=ProviderConfigOut)
async def update_provider(
    config_id: str, body: ProviderConfigPatch, principal: PrincipalDep, container: ContainerDep
) -> ProviderConfigOut:
    return await container.providers.update(principal.user.id, config_id, body, container.settings)


@router.delete("/providers/{config_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(config_id: str, principal: PrincipalDep, container: ContainerDep) -> None:
    await container.providers.delete(principal.user.id, config_id)


@router.put("/providers/{config_id}/credential", response_model=ProviderConfigOut)
async def set_credential(
    config_id: str, body: CredentialIn, principal: PrincipalDep, container: ContainerDep
) -> ProviderConfigOut:
    return await container.providers.set_credential(
        principal.user.id, config_id, body.api_key.get_secret_value(), body.mode, principal.session.expires_at
    )


@router.delete("/providers/{config_id}/credential", response_model=ProviderConfigOut)
async def delete_credential(
    config_id: str, principal: PrincipalDep, container: ContainerDep
) -> ProviderConfigOut:
    return await container.providers.delete_credential(principal.user.id, config_id)


@router.post("/providers/{config_id}/test", response_model=ConnectionTestOut)
async def test_provider(
    config_id: str,
    principal: PrincipalDep,
    container: ContainerDep,
    model: str | None = Query(default=None, max_length=200),
) -> ConnectionTestOut:
    return await container.providers.test_connection(principal.user.id, config_id, model)


@router.get("/providers/{config_id}/models", response_model=list[ModelOut])
async def list_models(config_id: str, principal: PrincipalDep, container: ContainerDep) -> list[ModelOut]:
    return await container.providers.list_models(principal.user.id, config_id)


@router.get("/settings", response_model=SettingsOut)
async def get_settings(principal: PrincipalDep, container: ContainerDep) -> SettingsOut:
    return await container.providers.get_settings(principal.user)


@router.put("/settings", response_model=SettingsOut)
async def put_settings(body: SettingsIn, principal: PrincipalDep, container: ContainerDep) -> SettingsOut:
    return await container.providers.update_settings(principal.user, body)
