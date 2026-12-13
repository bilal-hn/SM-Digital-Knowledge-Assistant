from fastapi.testclient import TestClient

from backend.api import create_app
from backend.rag.service import NotConfiguredError, ProviderError


class SampleCatalog:
    def requeue_interrupted(self):
        return []

    def list_documents(self):
        return []

    def submit(self, filename, payload):
        return {"id": "d1", "name": filename, "status": "queued", "error": None}

    def process(self, document_id):
        self.processed = document_id

    def search(self, question, document_ids):
        self.search_args = question, document_ids
        return []


class SampleAnswers:
    configured = False

    def answer(self, question, document_ids):
        raise NotConfiguredError("Configure an answer model before using chat.")


def test_upload_schedules_processing_and_rejects_empty_upload():
    catalog = SampleCatalog()
    with TestClient(create_app(catalog, SampleAnswers())) as client:
        upload = client.post("/api/documents", files={"file": ("sop.txt", b"Example")})
        assert upload.status_code == 202
        assert upload.json()["status"] == "queued"
        assert catalog.processed == "d1"
        empty = client.post("/api/documents", files={"file": ("sop.txt", b"")})
        assert empty.status_code == 400


def test_search_works_with_no_model_configured():
    catalog = SampleCatalog()
    with TestClient(create_app(catalog, SampleAnswers())) as client:
        assert client.get("/api/config").json()["configured"] is False
        assert client.post("/api/chat", json={"question": "Find the SOP"}).status_code == 503
        search = client.post("/api/search", json={"question": "SOP", "document_ids": ["d1"]})
        assert search.json() == {"sources": []}
        assert catalog.search_args == ("SOP", ["d1"])
        assert client.post("/api/search", json={"question": " "}).status_code == 422


def test_answer_provider_error_is_sanitized():
    class UnavailableAnswers(SampleAnswers):
        configured = True

        def answer(self, question, document_ids):
            raise ProviderError("internal error with configured secrets")

    with TestClient(create_app(SampleCatalog(), UnavailableAnswers())) as client:
        response = client.post("/api/chat", json={"question": "Find the SOP"})
        assert response.status_code == 502
        assert "secrets" not in response.text


def test_recovery_does_not_block_access_to_document_status():
    from threading import Event

    started = Event()
    release = Event()

    class InterruptedCatalog(SampleCatalog):
        def requeue_interrupted(self):
            return ["interrupted"]

        def process(self, document_id):
            assert document_id == "interrupted"
            started.set()
            assert release.wait(5)

    with TestClient(create_app(InterruptedCatalog(), SampleAnswers())) as client:
        try:
            assert started.wait(2)
            assert client.get("/api/documents").status_code == 200
        finally:
            release.set()


def test_runtime_model_configuration_never_returns_the_key_and_resets_to_environment(monkeypatch):
    monkeypatch.setenv("SM_LLM_BASE_URL", "HTTPS://DEFAULT.EXAMPLE/v1/")
    monkeypatch.setenv("SM_LLM_MODEL", "baseline")
    monkeypatch.setenv("SM_LLM_API_KEY", "environment-secret")
    with TestClient(
        create_app(SampleCatalog()),
        base_url="http://127.0.0.1:5173",
        client=("127.0.0.1", 50000),
    ) as client:
        default = client.get("/api/config").json()
        assert default.pop("config_version")
        assert default == {
            "configured": True,
            "base_url": "https://default.example/v1",
            "model": "baseline",
            "has_key": True,
            "source": "environment",
        }
        environment_selection = client.put(
            "/api/config", json={"base_url": default["base_url"], "model": "new-baseline"}
        )
        assert environment_selection.status_code == 200
        assert environment_selection.json()["model"] == "new-baseline"
        settings = {
            "base_url": "http://127.0.0.1:9000/v1",
            "model": "project-chat",
            "api_key": "runtime-secret",
        }
        headers = {"Origin": "http://127.0.0.1:5173"}
        saved = client.put("/api/config", json=settings, headers=headers)
        assert saved.status_code == 200
        saved_config = saved.json()
        saved_version = saved_config.pop("config_version")
        assert saved_version
        assert saved_config == {
            "configured": True,
            "base_url": settings["base_url"],
            "model": "project-chat",
            "has_key": True,
            "source": "runtime",
        }
        assert "secret" not in saved.text
        assert client.get("/api/config").json() == saved.json()

        changed_model = client.put(
            "/api/config", json={"base_url": settings["base_url"], "model": "project-pro"}
        )
        assert changed_model.status_code == 200
        assert changed_model.json()["model"] == "project-pro"
        assert changed_model.json()["config_version"] != saved_version
        changed_url = client.put(
            "/api/config",
            json={"base_url": "https://elsewhere.example/v1", "model": "project-pro"},
        )
        assert changed_url.status_code == 400
        assert client.get("/api/config").json() == changed_model.json()
        reset = client.delete("/api/config").json()
        assert reset.pop("config_version") != changed_model.json()["config_version"]
        assert reset == default


def test_configuration_writes_require_loopback_same_origin_and_safe_input(monkeypatch):
    for name in ("SM_LLM_BASE_URL", "SM_LLM_MODEL", "SM_LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    settings = {"base_url": "https://valid.example/v1", "model": "model", "api_key": "secret"}
    with TestClient(
        create_app(SampleCatalog()),
        base_url="http://localhost:8000",
        client=("127.0.0.1", 50000),
    ) as client:
        response = client.put("/api/config", json=settings, headers={"Origin": "https://other.example"})
        assert response.status_code == 403
        response = client.delete("/api/config", headers={"Host": "other.example"})
        assert response.status_code == 403
        response = client.put("/api/config", json={**settings, "base_url": "http://somewhere.example"})
        assert response.status_code == 400
        response = client.put("/api/config", json={**settings, "api_key": {"value": "secret"}})
        assert response.status_code == 422
        assert "secret" not in response.text
        assert client.get("/api/config").json()["configured"] is False

    with TestClient(
        create_app(SampleCatalog()),
        base_url="http://localhost:8000",
        client=("192.0.2.10", 50000),
    ) as client:
        assert client.put("/api/config", json=settings).status_code == 403


def test_previous_upload_passages_and_technical_extract_use_same_index(tmp_path):
    from backend.catalog import Catalog
    from backend.rag.service import AnswerService

    catalog = Catalog(tmp_path, embedding_function=lambda texts: [[1.0, 0.0] for _ in texts])

    def answer_from_context(messages):
        context = messages[-1]["content"]
        assert "technical requirements" in context
        assert "Use the interface v2." in context
        assert "Unrelated private appendix." not in context
        return "**Requirements:**\n- Use the interface v2 [1]."

    with TestClient(create_app(catalog, AnswerService(catalog.search, answer_from_context))) as client:
        upload = client.post("/api/documents", files={"file": (
            "proposal.txt", b"# Interface\nUse the interface v2.\n\n# Acceptance\nMeasure p95 latency."
        )})
        selected = upload.json()["id"]
        catalog.process(selected)
        other = catalog.submit("appendix.txt", b"Unrelated private appendix.")["id"]
        catalog.process(other)
        queued = catalog.submit("waiting.txt", b"Still waiting.")["id"]

        preview = client.get(f"/api/documents/{selected}/passages?limit=1").json()
        assert preview["next_offset"] == 1
        assert preview["sources"][0]["location"] == "Interface, Line 2"
        last_page = client.get(f"/api/documents/{selected}/passages?offset=1&limit=1").json()
        assert last_page["next_offset"] is None
        assert last_page["sources"][0]["excerpt"] == "Measure p95 latency."
        assert client.get("/api/documents/missing/passages").status_code == 404
        assert client.get(f"/api/documents/{queued}/passages").status_code == 409
        assert client.post("/api/extract", json={"document_ids": [selected, other]}).status_code == 422

        result = client.post("/api/extract", json={"document_ids": [selected]})
        assert result.status_code == 200
        assert result.json()["sources"][0]["document_id"] == selected


def test_built_home_and_chat_urls_can_be_loaded_directly(tmp_path, monkeypatch):
    from backend import api

    dist = tmp_path / "frontend" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>Workspace shell</html>")
    monkeypatch.setattr(api, "ROOT", tmp_path)

    with TestClient(api.create_app(SampleCatalog(), SampleAnswers())) as client:
        for path in ("/", "/home", "/home/", "/chat", "/chat/"):
            result = client.get(path)
            assert result.status_code == 200
            assert "Workspace shell" in result.text
        assert client.get("/missing").status_code == 404
