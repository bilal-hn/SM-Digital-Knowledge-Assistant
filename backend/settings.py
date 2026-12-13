"""Configure the local chat server without persisting user-supplied credentials."""

from dataclasses import dataclass, field
from typing import Annotated
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.concurrency import run_in_threadpool

from backend.rag.provider import (
    ProviderDirectory, ProviderError, ProviderSettings, discover_models, is_loopback_host,
    provider_for_key, validate_base_url,
)
from backend.rag.service import AnswerService

router = APIRouter()
Endpoint = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]
ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
ApiKey = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4096, pattern=r"^[!-~]*$")]


class ConfigurationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: Endpoint
    model: ModelName
    api_key: ApiKey = ""


class KeyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: ApiKey


class ModelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: ModelName
    model: ModelName


@dataclass(frozen=True)
class ConnectedProvider:
    directory: ProviderDirectory
    models: list[tuple[str, str]]
    key: str = field(repr=False)


def _connections(state) -> dict[str, ConnectedProvider]:
    return getattr(state, "connected_providers", {})


def _set_runtime(state, settings: ProviderSettings | None, provider_id: str | None = None) -> None:
    state.runtime_settings = settings
    state.active_provider = provider_id
    state.answers = AnswerService(state.catalog.search, settings.provider()) if settings else state.initial_answers
    state.answer_binding = (uuid4().hex, state.answers)


def _activate(state, connection: ConnectedProvider, model: str) -> None:
    settings = ProviderSettings(connection.directory.base_url, model, connection.key)
    _set_runtime(state, settings, connection.directory.id)


def _allow_local_write(request: Request) -> None:
    try:
        origin_value = request.headers.get("origin")
        if origin_value is not None:
            origin = urlsplit(origin_value)
            if origin.scheme != request.url.scheme or origin.netloc.lower() != request.url.netloc.lower():
                raise ValueError
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise ValueError
        if (
            request.client is None
            or not is_loopback_host(request.client.host)
            or not is_loopback_host(request.url.hostname or "")
        ):
            raise ValueError
    except ValueError:
        raise HTTPException(403, "Open this app on the local machine to change model settings.") from None


def _public_endpoint(settings: ProviderSettings) -> str:
    try:
        return str(validate_base_url(settings.base_url)).rstrip("/")
    except ProviderError:
        return ""


@router.get("/api/config")
async def read_config(request: Request) -> dict:
    return _config_state(request.app.state)


def _config_state(state) -> dict:
    settings = state.runtime_settings or state.environment_settings
    result = {
        "configured": state.answers.configured,
        "base_url": _public_endpoint(settings),
        "model": settings.model,
        "has_key": bool(settings.api_key),
        "source": "runtime" if state.runtime_settings else (
            "environment" if any((settings.base_url, settings.model, settings.api_key)) else "none"
        ),
    }
    if state.answers.configured:
        result["config_version"] = state.answer_binding[0]
    connected = _connections(state)
    if connected:
        result["providers"] = [
            {
                "id": item.directory.id,
                "name": item.directory.name,
                "models": [{"id": model, "label": label} for model, label in item.models],
            }
            for item in connected.values()
        ]
        result["active_provider"] = getattr(state, "active_provider", None)
    return result


@router.post("/api/keys")
async def add_provider_key(request: Request) -> dict:
    _allow_local_write(request)
    try:
        key = KeyInput.model_validate(await request.json()).api_key
    except ValueError:
        raise HTTPException(422, "Provide a valid API key.") from None

    directory = provider_for_key(key)
    if directory is None:
        raise HTTPException(400, "Use an OpenAI, Groq, Gemini, or OpenRouter API key.")

    try:
        models = await run_in_threadpool(discover_models, directory, key)
    except ProviderError:
        raise HTTPException(502, f"Could not verify the {directory.name} key. Check the key and try again.") from None
    if not models:
        raise HTTPException(400, f"{directory.name} did not list any compatible chat models.")

    state = request.app.state
    connection = ConnectedProvider(directory, models, key)
    state.connected_providers = {**_connections(state), directory.id: connection}
    if not state.answers.configured or getattr(state, "active_provider", None) == directory.id:
        current_model = state.runtime_settings.model if state.runtime_settings else None
        active_model = current_model if any(model == current_model for model, _ in models) else models[0][0]
        _activate(state, connection, active_model)
    return _config_state(request.app.state)


@router.delete("/api/keys/{provider_id}")
async def remove_provider_key(provider_id: str, request: Request) -> dict:
    _allow_local_write(request)
    state = request.app.state
    connections = _connections(state).copy()
    removed = connections.pop(provider_id, None)
    if removed is None:
        raise HTTPException(404, "That provider key is not connected.")
    state.connected_providers = connections
    settings = state.runtime_settings
    if getattr(state, "active_provider", None) == provider_id or (settings and settings.api_key == removed.key):
        _set_runtime(state, None)
    return _config_state(request.app.state)


@router.put("/api/model")
async def select_model(request: Request) -> dict:
    _allow_local_write(request)
    try:
        submitted = ModelInput.model_validate(await request.json())
    except ValueError:
        raise HTTPException(422, "Choose a connected provider and model.") from None

    state = request.app.state
    connection = _connections(state).get(submitted.provider)
    if not connection or not any(model == submitted.model for model, _ in connection.models):
        raise HTTPException(400, "Choose a model from a connected provider.")
    _activate(state, connection, submitted.model)
    return _config_state(request.app.state)


@router.put("/api/config")
async def save_config(request: Request) -> dict:
    _allow_local_write(request)
    try:
        submitted = ConfigurationInput.model_validate(await request.json())
    except ValueError:
        raise HTTPException(422, "Provide a valid endpoint URL, model identifier, and API key.") from None

    try:
        url = str(validate_base_url(submitted.base_url)).rstrip("/")
    except ProviderError as error:
        raise HTTPException(400, str(error)) from None

    state = request.app.state
    current = state.runtime_settings or state.environment_settings
    key = submitted.api_key or (current.api_key if url == _public_endpoint(current) else "")
    if not key:
        raise HTTPException(400, "Enter an API key when setting or changing the endpoint URL.")

    settings = ProviderSettings(url, submitted.model, key)
    _set_runtime(state, settings)
    return _config_state(request.app.state)


@router.delete("/api/config")
async def reset_config(request: Request) -> dict:
    _allow_local_write(request)
    state = request.app.state
    _set_runtime(state, None)
    return _config_state(request.app.state)
