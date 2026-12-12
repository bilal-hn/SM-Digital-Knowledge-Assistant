"""Server-configured OpenAI-compatible chat completions transport."""

import os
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
