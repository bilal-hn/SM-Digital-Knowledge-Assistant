import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.rag import provider
from backend.rag.provider import ProviderError, discover_models
from test_api import SampleCatalog


@pytest.fixture
def client(monkeypatch):
    for name in ("SM_LLM_BASE_URL", "SM_LLM_MODEL", "SM_LLM_API_KEY"):
        monkeypatch.setenv(name, "")
    with TestClient(
        create_app(SampleCatalog()),
        base_url="http://localhost:8000",
        client=("127.0.0.1", 50000),
    ) as client:
        yield client


def test_key_lifecycle_and_model_selection(client, monkeypatch):
    openai_key = "sk-proj-test-key"
    groq_key = "gsk_test-key"
    calls = []

    def models(spec, key):
        calls.append((spec.name, key))
        return [(f"{spec.id}-small", "Small"), (f"{spec.id}-large", "Large")]

    monkeypatch.setattr("backend.settings.discover_models", models)
    assert client.get("/api/config").json()["configured"] is False
    assert client.post("/api/keys", json={"api_key": "unknown"}).status_code == 400
    assert client.post("/api/keys", json={"api_key": openai_key}).json()["active_provider"] == "openai"
    result = client.post("/api/keys", json={"api_key": groq_key}).json()
    assert calls == [("OpenAI", openai_key), ("Groq", groq_key)]
    assert all(key not in json.dumps(result) for key in (openai_key, groq_key))
    assert [item["name"] for item in result["providers"]] == ["OpenAI", "Groq"]
    assert result["model"] == "openai-small"
    assert client.put("/api/model", json={"provider": "groq", "model": "imaginary"}).status_code == 400
    result = client.put("/api/model", json={"provider": "groq", "model": "groq-large"}).json()
    assert result["active_provider"] == "groq" and result["model"] == "groq-large"
    result = client.delete("/api/keys/groq").json()
    assert result["configured"] is False
    assert result["providers"] == [{"id": "openai", "name": "OpenAI", "models": [
        {"id": "openai-small", "label": "Small"},
        {"id": "openai-large", "label": "Large"},
    ]}]
    assert client.delete("/api/keys/openai").status_code == 200


def test_model_settings_guardrails(client, monkeypatch):
    def blocked(*args):
        raise AssertionError("External provider should not be contacted")

    monkeypatch.setattr("backend.settings.discover_models", blocked)
    key = "gsk_test-key"
    result = client.post("/api/keys", json={"api_key": key}, headers={"Origin": "https://outside.example"})
    assert result.status_code == 403
    assert client.put("/api/model", json={}, headers={"Host": "outside.example"}).status_code == 403
    result = client.post("/api/keys", json={"api_key": {"key": key}})
    assert result.status_code == 422
    assert key not in result.text

    def invalid(*args):
        raise ProviderError("provider echoed " + key)

    monkeypatch.setattr("backend.settings.discover_models", invalid)
    result = client.post("/api/keys", json={"api_key": key})
    assert result.status_code == 502
    assert key not in result.text
    assert client.get("/api/config").json()["configured"] is False


def test_list_models_authenticates_provider_and_keeps_only_text_models():
    key = "sk-or-test-key"
    spec = provider.provider_for_key(key)
    assert spec is not None and spec.id == "openrouter"
    visited = []

    def response(request):
        assert request.method == "GET" and not request.content
        assert request.headers["authorization"] == "Bearer " + key
        assert request.url.host == "openrouter.ai"
        visited.append(request.url.path)
        if request.url.path.endswith("/key"):
            return httpx.Response(200, json={"data": {}})
        return httpx.Response(200, json={"data": [
            {"id": "example/chat-instruct", "name": "Example chat", "architecture": {"output_modalities": ["text"]}},
            {"id": "example/image", "name": "Example image", "architecture": {"output_modalities": ["image"]}},
            {"id": "example/responses", "name": "Responses only", "endpoints": ["/api/v1/responses"]},
        ]})

    assert discover_models(spec, key, transport=httpx.MockTransport(response)) == [("example/chat-instruct", "Example chat")]
    assert visited == ["/api/v1/key", "/api/v1/models/user"]


def test_openai_model_discovery_excludes_responses_only_models():
    key = "sk-proj-test-key"
    spec = provider.provider_for_key(key)
    assert spec is not None and spec.id == "openai"

    def response(request):
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": [
            {"id": "gpt-4.1", "name": "GPT 4.1"},
            {"id": "gpt-5-pro", "name": "GPT 5 Pro"},
            {"id": "gpt-5-pro-2025-10-06", "name": "GPT 5 Pro Snapshot"},
            {"id": "gpt-5.4-pro", "name": "GPT 5.4 Pro"},
        ]})

    assert discover_models(spec, key, transport=httpx.MockTransport(response)) == [("gpt-4.1", "GPT 4.1")]


def test_gemini_model_discovery_reads_all_pages():
    key = "AIzaSy-test-key"
    spec = provider.provider_for_key(key)
    assert spec is not None and spec.id == "gemini"
    visited = []

    def response(request):
        visited.append(request.url.params.get("pageToken"))
        if not request.url.params.get("pageToken"):
            return httpx.Response(200, json={
                "models": [{"name": "models/gemini-first", "displayName": "First", "supportedGenerationMethods": ["generateContent"]}],
                "nextPageToken": "next-page",
            })
        return httpx.Response(200, json={
            "models": [{"name": "models/gemini-second", "displayName": "Second", "supportedGenerationMethods": ["generateContent"]}],
        })

    models = discover_models(spec, key, transport=httpx.MockTransport(response))
    assert models == [("gemini-first", "First"), ("gemini-second", "Second")]
    assert visited == [None, "next-page"]


def test_model_discovery_does_not_truncate_a_large_provider_catalog():
    key = "sk-proj-test-key"
    spec = provider.provider_for_key(key)
    assert spec is not None
    candidates = [{"id": f"gpt-{index}", "name": f"Model {index}"} for index in range(275)]
    models = discover_models(spec, key, transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"data": candidates})
    ))
    assert len(models) == 275


@pytest.mark.parametrize(("prefix", "expected"), [
    ("gsk_", "groq"), ("AIzaSy", "gemini"), ("AQ.", "gemini"), ("sk-proj-", "openai"),
    ("sk-or-v1-", "openrouter"), ("sk-ant-", None), ("sk-admin-", None),
])
def test_key_prefix_routing(prefix, expected):
    result = provider.provider_for_key(prefix + "test-key")
    assert (result.id if result else None) == expected


def test_removing_key_clears_advanced_settings_using_the_same_credential(client, monkeypatch):
    monkeypatch.setattr("backend.settings.discover_models", lambda *_: [("sample-model", "Sample")])
    connected = client.post("/api/keys", json={"api_key": "gsk_test-key"}).json()
    advanced = client.put(
        "/api/config", json={"base_url": connected["base_url"], "model": connected["model"]}
    ).json()
    assert advanced["active_provider"] is None
    assert advanced["configured"] is True
    assert advanced["config_version"] != connected["config_version"]
    removed = client.delete("/api/keys/groq").json()
    assert removed["configured"] is False
    assert "config_version" not in removed
