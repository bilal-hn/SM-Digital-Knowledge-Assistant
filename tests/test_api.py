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
        assert client.get("/api/config").json() == {"configured": False}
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
