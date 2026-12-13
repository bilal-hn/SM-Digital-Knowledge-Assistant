import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.catalog import Catalog
from backend.rag.service import AnswerService


def make_client(path, provider=None):
    catalog = Catalog(path, embedding_function=lambda texts: [[1.0, 0.0] for _ in texts])
    return TestClient(create_app(catalog, AnswerService(catalog.search, provider)))


def upload(client, filename, text, *, relative_path=None, **scope):
    return client.post(
        "/api/documents",
        params=scope,
        files={"file": (filename, text.encode())},
        data={} if relative_path is None else {"relative_path": relative_path},
    )


def test_workspace_membership_and_chat_history_persist(tmp_path):
    with make_client(tmp_path) as client:
        assert client.get("/api/organization").json() == {"workspaces": [], "chats": []}
        workspace = client.post("/api/workspaces", json={"name": "Platform migration"}).json()
        chat = client.post("/api/chats", json={"workspace_id": workspace["id"]}).json()
        standalone = client.post("/api/chats", json={}).json()

        shared = upload(
            client, "handoff.txt", "Validate the staging snapshot.",
            workspace_id=workspace["id"], relative_path="handoff/infra/handoff.txt",
        )
        private = upload(client, "notes.txt", "Review the interface contract.", chat_id=chat["id"])
        other = upload(client, "elsewhere.txt", "Different account notes.", chat_id=standalone["id"])
        unfiled = upload(client, "old.txt", "Previously indexed document.").json()
        assert [item.status_code for item in (shared, private, other)] == [202] * 3

        shared, private, other = [item.json() for item in (shared, private, other)]
        scoped = client.get("/api/documents", params={"chat_id": chat["id"]}).json()
        assert {(item["id"], item["relative_path"]) for item in scoped} == {
            (shared["id"], "handoff/infra/handoff.txt"), (private["id"], "notes.txt"),
        }
        workspace_files = client.get("/api/documents", params={"workspace_id": workspace["id"]}).json()
        assert [item["id"] for item in workspace_files] == [shared["id"]]
        assert {item["id"] for item in client.get("/api/documents").json()} == {
            shared["id"], private["id"], other["id"], unfiled["id"],
        }

        query = {"question": "What do we validate?", "chat_id": chat["id"]}
        result = client.post("/api/search", json=query).json()
        assert {item["document_id"] for item in result["sources"]} == {shared["id"], private["id"]}
        assert client.post("/api/search", json={**query, "document_ids": [other["id"]]}).status_code == 404

    with make_client(tmp_path) as restarted:
        organization = restarted.get("/api/organization").json()
        assert organization["workspaces"] == [workspace]
        assert {item["id"] for item in organization["chats"]} == {standalone["id"], chat["id"]}
        details = restarted.get(f"/api/chats/{chat['id']}").json()
        assert details["title"] == "What do we validate?"
        assert details["messages"] == [{"action": "search", "question": query["question"], **result}]


def test_scoped_chat_and_extraction_store_their_answers(tmp_path):
    def answer(messages):
        prompt = messages[-1]["content"]
        assert "Measure staging latency" in prompt
        assert "Private rollout details" not in prompt
        return "Measure staging latency [1]."

    with make_client(tmp_path, answer) as client:
        chat_id = client.post("/api/chats", json={}).json()["id"]
        isolated = upload(client, "private.txt", "Private rollout details.").json()
        attached = upload(client, "sop.txt", "Measure staging latency.", chat_id=chat_id).json()
        question = {"question": "What is measured?", "chat_id": chat_id}
        assert client.post("/api/chat", json=question).json()["answer"] == "Measure staging latency [1]."
        assert client.post("/api/extract", json={
            "chat_id": chat_id, "document_ids": [isolated["id"]],
        }).status_code == 404
        extraction = client.post("/api/extract", json={"chat_id": chat_id, "document_ids": [attached["id"]]})
        assert extraction.json()["sources"][0]["document_id"] == attached["id"]
        details = client.get(f"/api/chats/{chat_id}").json()
        assert [item["action"] for item in details["messages"]] == ["chat", "extract"]
        assert details["messages"][1]["question"] == "Extract technical details from sop.txt"


@pytest.mark.parametrize("relative_path", ["../bad.txt", "/tmp/bad.txt", "C:\\tmp\\bad.txt", "a/../bad.txt"])
def test_rejects_unsafe_folder_paths_without_saving_upload(tmp_path, relative_path):
    with make_client(tmp_path) as client:
        chat_id = client.post("/api/chats", json={}).json()["id"]
        result = upload(client, "bad.txt", "Never stored", chat_id=chat_id, relative_path=relative_path)
        assert result.status_code == 400
        assert client.get("/api/documents").json() == []


def test_same_document_reuses_index_without_leaking_other_locations(tmp_path):
    with make_client(tmp_path) as client:
        first = client.post("/api/chats", json={}).json()["id"]
        second = client.post("/api/chats", json={}).json()["id"]
        first_file = upload(client, "same.txt", "Same content", chat_id=first, relative_path="A/same.txt").json()
        second_file = upload(client, "renamed.txt", "Same content", chat_id=second, relative_path="B/renamed.txt").json()
        assert first_file["id"] == second_file["id"]
        assert second_file["name"] == "renamed.txt"
        assert upload(client, "renamed.txt", "Same content", chat_id=second, relative_path="B/renamed.txt").status_code == 202
        files = client.get("/api/documents", params={"chat_id": second}).json()
        assert [item["relative_path"] for item in files] == ["B/renamed.txt"]
        assert client.get("/api/documents", params={"chat_id": second, "workspace_id": first}).status_code == 400
        assert upload(client, "unfiled.txt", "Wrong scope", workspace_id="missing").status_code == 404


def test_global_search_keeps_unfiled_sources_and_shows_folder_upload_paths(tmp_path):
    with make_client(tmp_path) as client:
        chat_id = client.post("/api/chats", json={}).json()["id"]
        folder_doc = upload(
            client, "runbook.txt", "The incident procedure starts with alert triage.",
            chat_id=chat_id, relative_path="Operations/On-call/runbook.txt",
        ).json()
        legacy_doc = upload(client, "archive.txt", "The legacy procedure starts with a review.").json()

        listed = {item["id"]: item for item in client.get("/api/documents").json()}
        assert listed[folder_doc["id"]]["relative_path"] == "Operations/On-call/runbook.txt"
        results = client.post("/api/search", json={"question": "procedure"}).json()["sources"]
        sources = {item["document_id"]: item["document_name"] for item in results}
        assert sources[folder_doc["id"]] == "Operations/On-call/runbook.txt"
        assert sources[legacy_doc["id"]] == "archive.txt"


def test_existing_catalog_is_migrated_and_legacy_documents_stay_searchable(tmp_path):
    from contextlib import closing
    import sqlite3

    with make_client(tmp_path) as original:
        existing = upload(original, "old-notes.txt", "An existing local procedure.").json()
    with closing(sqlite3.connect(tmp_path / "catalog.sqlite3")) as connection, connection:
        for table in ("document_memberships", "chat_messages", "chats", "workspaces"):
            connection.execute(f"DROP TABLE {table}")

    with make_client(tmp_path) as upgraded:
        assert upgraded.get("/api/organization").json() == {"workspaces": [], "chats": []}
        result = upgraded.post("/api/search", json={"question": "Existing procedure"}).json()
        assert result["sources"][0]["document_id"] == existing["id"]

        new_chat = upgraded.post("/api/chats", json={}).json()["id"]
        assert upgraded.post("/api/search", json={"question": "Existing procedure", "chat_id": new_chat}).json() == {
            "sources": [],
        }


def test_duplicate_content_uses_current_attachment_name_before_model_retrieval(tmp_path):
    prompts = []

    def answer(messages):
        prompts.append(messages[-1]["content"])
        return "Validate the staging snapshot [1]."

    with make_client(tmp_path, answer) as client:
        first_chat = client.post("/api/chats", json={}).json()["id"]
        second_chat = client.post("/api/chats", json={}).json()["id"]
        unrelated = client.post("/api/chats", json={}).json()["id"]
        original = upload(
            client, "confidential-project.txt", "Validate the staging snapshot.", chat_id=first_chat,
        ).json()
        duplicate = upload(
            client, "handoff.txt", "Validate the staging snapshot.", chat_id=second_chat, relative_path="handoff/handoff.txt",
        ).json()
        assert original["id"] == duplicate["id"]

        for endpoint, payload in (
            ("/api/chat", {"question": "What should we validate?"}),
            ("/api/extract", {"document_ids": [duplicate["id"]]}),
        ):
            response = client.post(endpoint, json={"chat_id": second_chat, **payload})
            assert response.json()["sources"][0]["document_name"] == "handoff/handoff.txt"

        assert len(prompts) == 2
        assert all("handoff.txt" in prompt and "confidential-project.txt" not in prompt for prompt in prompts)
        preview = f"/api/documents/{duplicate['id']}/passages"
        assert client.get(preview, params={"chat_id": second_chat}).json()["sources"][0]["document_name"] == "handoff/handoff.txt"
        assert client.get(preview, params={"chat_id": unrelated}).status_code == 404
