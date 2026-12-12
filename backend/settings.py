"""Configure the local chat server without persisting user-supplied credentials."""

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.rag.provider import ProviderError, ProviderSettings, is_loopback_host, validate_base_url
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
def read_config(request: Request) -> dict:
    state = request.app.state
    settings = state.runtime_settings or state.environment_settings
    return {
        "configured": state.answers.configured,
        "base_url": _public_endpoint(settings),
        "model": settings.model,
        "has_key": bool(settings.api_key),
        "source": "runtime" if state.runtime_settings else (
            "environment" if any((settings.base_url, settings.model, settings.api_key)) else "none"
        ),
    }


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
    state.runtime_settings = settings
    state.answers = AnswerService(state.catalog.search, settings.provider())
    return read_config(request)


@router.delete("/api/config")
async def reset_config(request: Request) -> dict:
    _allow_local_write(request)
    state = request.app.state
    state.runtime_settings = None
    state.answers = state.initial_answers
    return read_config(request)
