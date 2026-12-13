"""Persist the local workspace, chat, and document membership structure."""

import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import PurePosixPath
from sqlite3 import Connection
from uuid import uuid4

from backend.guardrails.output_rails import redact_secrets


_EMPTY_TITLE = "New chat"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    workspace_id TEXT REFERENCES workspaces(id)
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats(id),
    action TEXT NOT NULL CHECK (action IN ('chat', 'search', 'extract')),
    question TEXT NOT NULL,
    result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_messages_chat_id ON chat_messages(chat_id);

CREATE TABLE IF NOT EXISTS document_memberships (
    scope_type TEXT NOT NULL CHECK (scope_type IN ('chat', 'workspace')),
    scope_id TEXT NOT NULL,
    document_id TEXT NOT NULL REFERENCES documents(id),
    relative_path TEXT NOT NULL,
    PRIMARY KEY (scope_type, scope_id, document_id, relative_path)
);
"""


@dataclass(frozen=True)
class DocumentScope:
    kind: str
    id: str


def normalize_relative_path(raw: str) -> str:
    path = raw.strip().replace("\\", "/")
    parts = path.split("/")
    if (
        not path
        or len(path) > 1024
        or any(ord(character) < 32 or ord(character) == 127 for character in path)
        or any(part in ("", ".", "..") or ":" in part for part in parts)
    ):
        raise ValueError("Upload a relative folder path containing valid file and folder names.")
    return path


def document_with_path(document: dict, relative_path: str) -> dict:
    return {
        **document,
        "name": PurePosixPath(relative_path).name,
        "relative_path": relative_path,
    }


class Conversations:
    def __init__(self, connect: Callable[[], AbstractContextManager[Connection]]):
        self._connect = connect
        with self._connect() as connection:
            connection.executescript(_SCHEMA)

    def organization(self) -> dict:
        with self._connect() as connection:
            workspaces = connection.execute("SELECT id, name FROM workspaces ORDER BY rowid DESC")
            chats = connection.execute(
                """
                SELECT chats.id, chats.title, chats.workspace_id
                FROM chats
                ORDER BY (
                    SELECT COALESCE(MAX(chat_messages.id), 0)
                    FROM chat_messages
                    WHERE chat_messages.chat_id = chats.id
                ) DESC, chats.rowid DESC
                """
            )
            return {"workspaces": [dict(row) for row in workspaces], "chats": [dict(row) for row in chats]}

    def create_workspace(self, name: str) -> dict:
        workspace = {"id": uuid4().hex, "name": name}
        with self._connect() as connection:
            connection.execute("INSERT INTO workspaces (id, name) VALUES (:id, :name)", workspace)
        return workspace

    def create_chat(self, workspace_id: str | None) -> dict:
        chat = {"id": uuid4().hex, "title": _EMPTY_TITLE, "workspace_id": workspace_id}
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO chats (id, title, workspace_id) VALUES (:id, :title, :workspace_id)",
                chat,
            )
        return chat

    def get_chat(self, chat_id: str, *, include_messages: bool = False) -> dict | None:
        with self._connect() as connection:
            chat = connection.execute(
                "SELECT id, title, workspace_id FROM chats WHERE id = ?", (chat_id,)
            ).fetchone()
            if chat is None:
                return None
            result = dict(chat)
            if include_messages:
                rows = connection.execute(
                    "SELECT action, question, result FROM chat_messages WHERE chat_id = ? ORDER BY id",
                    (chat_id,),
                )
                result["messages"] = [
                    {"action": row["action"], "question": row["question"], **json.loads(row["result"])}
                    for row in rows
                ]
            return result

    def recent_answer_history(self, chat_id: str, document_ids: list[str] | None, limit: int = 8) -> list[dict]:
        """Load bounded, cited turns relevant to the current document scope."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT action, question, result FROM chat_messages "
                "WHERE chat_id = ? AND action = 'chat' ORDER BY id DESC LIMIT ?",
                (chat_id, limit * 4),
            )
            history = []
            for row in rows:
                result = json.loads(row["result"])
                sources = result.get("sources", [])
                if not result.get("answer") or not sources:
                    continue
                cited_ids = {source.get("document_id") for source in sources}
                if not cited_ids or None in cited_ids:
                    continue
                if document_ids is not None and not cited_ids.issubset(document_ids):
                    continue
                history.append({
                    "action": row["action"],
                    "question": redact_secrets(row["question"])[:300],
                    "answer": redact_secrets(result["answer"])[:1200],
                })
                if len(history) == limit:
                    break
        return list(reversed(history))

    def workspace_exists(self, workspace_id: str) -> bool:
        with self._connect() as connection:
            return connection.execute("SELECT 1 FROM workspaces WHERE id = ?", (workspace_id,)).fetchone() is not None

    @staticmethod
    def attach(connection: Connection, scope: DocumentScope, document_id: str, relative_path: str) -> None:
        connection.execute(
            """
            INSERT INTO document_memberships (scope_type, scope_id, document_id, relative_path)
            VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING
            """,
            (scope.kind, scope.id, document_id, relative_path),
        )

    def documents(self, scope: DocumentScope) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT documents.id, documents.name, documents.status, documents.error, membership.relative_path
                FROM document_memberships AS membership
                JOIN documents ON documents.id = membership.document_id
                WHERE (membership.scope_type = ? AND membership.scope_id = ?)
                   OR (
                       ? = 'chat' AND membership.scope_type = 'workspace'
                       AND membership.scope_id = (SELECT workspace_id FROM chats WHERE id = ?)
                   )
                ORDER BY membership.scope_type ASC, membership.rowid DESC
                """,
                (scope.kind, scope.id, scope.kind, scope.id),
            )
            documents = {}
            for row in rows:
                item = document_with_path(dict(row), row["relative_path"])
                documents.setdefault((item["id"], item["relative_path"]), item)
            return list(documents.values())

    def display_paths(self) -> dict[str, str]:
        """Return the first uploaded folder path for global document listings."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT document_id, relative_path FROM document_memberships
                ORDER BY rowid ASC
                """
            )
            paths = {}
            for row in rows:
                paths.setdefault(row["document_id"], row["relative_path"])
            return paths

    def record(self, chat_id: str, action: str, question: str, result: dict) -> None:
        question = redact_secrets(question)
        label = " ".join(question.split())
        title = label if len(label) <= 80 else f"{label[:77].rstrip()}…"
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE chats SET title = ?
                WHERE id = ? AND NOT EXISTS (SELECT 1 FROM chat_messages WHERE chat_id = ?)
                """,
                (title, chat_id, chat_id),
            )
            connection.execute(
                "INSERT INTO chat_messages (chat_id, action, question, result) VALUES (?, ?, ?, ?)",
                (chat_id, action, question, json.dumps(result, ensure_ascii=False)),
            )
