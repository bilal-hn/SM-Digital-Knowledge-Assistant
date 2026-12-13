"""Server-configured OpenAI-compatible chat completions transport."""

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from ipaddress import ip_address

import httpx

Provider = Callable[[list[dict[str, str]]], str]


def is_loopback_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


class ProviderError(RuntimeError):
    """The configured provider could not return a usable answer."""


@dataclass(frozen=True)
class ProviderDirectory:
    id: str
    name: str
    base_url: str


_DIRECTORIES = {
    provider.id: provider for provider in (
        ProviderDirectory("openai", "OpenAI", "https://api.openai.com/v1"),
        ProviderDirectory("groq", "Groq", "https://api.groq.com/openai/v1"),
        ProviderDirectory("gemini", "Gemini", "https://generativelanguage.googleapis.com/v1beta/openai"),
        ProviderDirectory("openrouter", "OpenRouter", "https://openrouter.ai/api/v1"),
    )
}
_NON_CHAT_ID_PARTS = {
    "openai": ("embedding", "gpt-image", "dall-e", "realtime", "transcribe", "whisper", "tts", "moderation", "-instruct", "o1-pro", "o3-pro"),
    "groq": ("whisper", "speech", "tts", "guard", "moderation"),
    "gemini": ("-image", "-tts", "live", "embedding"),
}


def provider_for_key(key: str) -> ProviderDirectory | None:
    if key.startswith("gsk_"):
        return _DIRECTORIES["groq"]
    if key.startswith(("AIzaSy", "AQ.")):
        return _DIRECTORIES["gemini"]
    if key.startswith("sk-or-"):
        return _DIRECTORIES["openrouter"]
    if key.startswith(("sk-proj-", "sk-svcacct-")) or re.fullmatch(r"sk-[A-Za-z0-9]{48}", key):
        return _DIRECTORIES["openai"]
    return None


def _candidate_models(client: httpx.Client, directory: ProviderDirectory, key: str) -> list:
    if directory.id == "gemini":
        models = []
        token = None
        seen_tokens = set()
        while True:
            params = {"pageSize": 250}
            if token:
                params["pageToken"] = token
            response = client.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                headers={"x-goog-api-key": key},
                params=params,
            )
            response.raise_for_status()
            page = response.json()
            models.extend(page["models"])
            token = page.get("nextPageToken")
            if not token or token in seen_tokens:
                return models
            seen_tokens.add(token)

    headers = {"Authorization": f"Bearer {key}"}
    models_path = "/models"
    if directory.id == "openrouter":
        client.get(f"{directory.base_url}/key", headers=headers).raise_for_status()
        models_path = "/models/user"
    response = client.get(f"{directory.base_url}{models_path}", headers=headers)
    response.raise_for_status()
    return response.json()["data"]


def _chat_model(item: dict, provider_id: str) -> tuple[str, str] | None:
    if provider_id == "gemini":
        methods = item.get("supportedGenerationMethods")
        resource = item.get("name")
        if not isinstance(methods, list) or "generateContent" not in methods or not isinstance(resource, str):
            return None
        model_id, label = resource.removeprefix("models/"), item.get("displayName")
    else:
        model_id, label = item.get("id"), item.get("name")
    if not isinstance(model_id, str) or not 0 < len(model_id) <= 256:
        return None
    excluded = _NON_CHAT_ID_PARTS.get(provider_id, ())
    if item.get("active") is False or any(part in model_id.lower() for part in excluded):
        return None
    if provider_id == "openai" and re.match(r"^gpt-\d+(?:\.\d+)*-pro(?:-|$)", model_id.lower()):
        return None
    if provider_id == "openrouter":
        endpoints = item.get("endpoints")
        if isinstance(endpoints, list) and "/api/v1/chat/completions" not in endpoints:
            return None
    architecture = item.get("architecture")
    if isinstance(architecture, dict):
        modalities = architecture.get("output_modalities")
        if isinstance(modalities, list) and "text" not in modalities:
            return None
    return model_id, label[:256] if isinstance(label, str) and label.strip() else model_id


def discover_models(
    directory: ProviderDirectory, key: str, *, transport: httpx.BaseTransport | None = None,
) -> list[tuple[str, str]]:
    """Check the key and return discoverable chat models without sending any prompts."""
    try:
        with httpx.Client(timeout=10.0, follow_redirects=False, trust_env=False, transport=transport) as client:
            candidates = _candidate_models(client, directory, key)
        if not isinstance(candidates, list):
            raise ValueError
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise ProviderError("Could not verify the provider key.") from None

    models = {}
    for item in candidates:
        candidate = _chat_model(item, directory.id) if isinstance(item, dict) else None
        if candidate is not None:
            models.setdefault(*candidate)
    return list(models.items())


@dataclass(frozen=True)
class ProviderSettings:
    base_url: str = ""
    model: str = ""
    api_key: str = field(default="", repr=False)

    @classmethod
    def from_environment(cls) -> "ProviderSettings":
        return cls(
            base_url=os.getenv("SM_LLM_BASE_URL", "").strip(),
            model=os.getenv("SM_LLM_MODEL", "").strip(),
            api_key=os.getenv("SM_LLM_API_KEY", "").strip(),
        )

    def provider(self, transport: httpx.BaseTransport | None = None) -> Provider | None:
        if not all((self.base_url, self.model, self.api_key)):
            return None
        return OpenAICompatibleProvider(self.base_url, self.model, self.api_key, transport)


def provider_from_env(*, transport: httpx.BaseTransport | None = None) -> Provider | None:
    return ProviderSettings.from_environment().provider(transport)


def validate_base_url(base_url: str) -> httpx.URL:
    try:
        url = httpx.URL(base_url)
    except (httpx.InvalidURL, ValueError):
        raise ProviderError("The configured answer provider URL is invalid.") from None

    if (
        url.scheme not in ("https", "http")
        or not url.host
        or url.userinfo
        or url.query
        or url.fragment
    ):
        raise ProviderError("The configured answer provider URL is invalid.")

    if url.scheme == "http" and not is_loopback_host(url.host):
        raise ProviderError("Remote answer providers require HTTPS.")
    return url

class OpenAICompatibleProvider:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
        transport: httpx.BaseTransport | None = None,
    ):
        self._base_url = base_url
        self._model = model
        self._api_key = api_key
        self._transport = transport

    def __call__(self, messages: list[dict[str, str]]) -> str:
        try:
            endpoint = self._completion_endpoint()
            with httpx.Client(
                timeout=httpx.Timeout(30.0, connect=5.0),
                transport=self._transport,
                trust_env=False,
            ) as client:
                response = client.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json={"model": self._model, "messages": messages},
                )
                response.raise_for_status()
                text = response.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, IndexError, TypeError):
            raise ProviderError("The answer provider could not complete the request.") from None

        if not isinstance(text, str) or not text.strip():
            raise ProviderError("The answer provider returned an empty response.")
        return text

    def _completion_endpoint(self) -> httpx.URL:
        url = validate_base_url(self._base_url)
        path = url.path.rstrip("/")
        if not path.endswith("/chat/completions"):
            path += "/chat/completions"
        return url.copy_with(path=path)
