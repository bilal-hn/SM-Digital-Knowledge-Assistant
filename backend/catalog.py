"""Persist uploads and indexing status, and search ready documents."""

import logging
import sqlite3
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from backend.conversations import Conversations, DocumentScope, document_with_path, normalize_relative_path
from backend.embeddings.vector_store import VectorStore
from backend.ingestion.pipeline import PARSERS, extract_document
from backend.ingestion.text_chunker import chunk_documents

_LOGGER = logging.getLogger(__name__)
_PUBLIC_FIELDS = "id, name, status, error"


class Catalog:
    def __init__(self, data_dir: Path, embedding_function=None):
        data_dir.mkdir(parents=True, exist_ok=True)
        self._database = data_dir / "catalog.sqlite3"
        self._vectors = VectorStore(data_dir / "chroma", embedding_function)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    extension TEXT NOT NULL,
                    digest TEXT NOT NULL UNIQUE,
                    payload BLOB NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('queued', 'processing', 'ready', 'failed')),
                    error TEXT
                )
                """
            )
        self.conversations = Conversations(self._connect)

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self._database, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def submit(
        self,
        filename: str,
        payload: bytes,
        *,
        scope: DocumentScope | None = None,
        relative_path: str | None = None,
    ) -> dict:
        name = Path(filename.replace("\\", "/")).name.strip()
        extension = Path(name).suffix.lower()
        if extension not in PARSERS:
            raise ValueError("Upload a PDF, DOCX, or TXT file.")
        if not payload:
            raise ValueError("The file is empty.")

        attachment = None
        if scope is not None:
            attachment = normalize_relative_path(name if relative_path is None else relative_path)
            if Path(attachment).name.strip() != name:
                raise ValueError("The folder path must end with the uploaded file name.")

        digest = sha256(payload).hexdigest()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO documents (id, name, extension, digest, payload, status)
                VALUES (?, ?, ?, ?, ?, 'queued')
                ON CONFLICT(digest) DO UPDATE SET
                    name = excluded.name,
                    extension = excluded.extension,
                    status = 'queued',
                    error = NULL
                WHERE documents.status = 'failed'
                """,
                (uuid4().hex, name, extension, digest, payload),
            )
            document = connection.execute(
                f"SELECT {_PUBLIC_FIELDS} FROM documents WHERE digest = ?",
                (digest,),
            ).fetchone()
            result = dict(document)
            if attachment is not None:
                self.conversations.attach(connection, scope, result["id"], attachment)
                return document_with_path(result, attachment)
        return result

    def process(self, document_id: str) -> None:
        with self._connect() as connection:
            document = connection.execute(
                """
                UPDATE documents SET status = 'processing'
                WHERE id = ? AND status = 'queued'
                RETURNING name, extension, payload
                """,
                (document_id,),
            ).fetchone()
        if document is None:
            return

        try:
            blocks = extract_document(document["extension"], document["payload"])
            chunks = chunk_documents(blocks, document_id, document["name"])
        except ValueError as exc:
            self._finish(document_id, "failed", str(exc))
            return
        except Exception:
            _LOGGER.exception("Document extraction failed for %s", document_id)
            self._finish(document_id, "failed", "Document extraction failed.")
            return

        try:
            self._vectors.store_chunks(chunks)
        except Exception:
            _LOGGER.exception("Indexing failed for document %s", document_id)
            self._finish(document_id, "failed", "Document indexing failed.")
            return
        self._finish(document_id, "ready")

    def _finish(self, document_id: str, status: str, error: str | None = None) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE documents SET status = ?, error = ? WHERE id = ?",
                (status, error, document_id),
            )

    def list_documents(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT {_PUBLIC_FIELDS} FROM documents ORDER BY rowid DESC"
            )
            return [dict(row) for row in rows]

    def document_status(self, document_id: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT status FROM documents WHERE id = ?", (document_id,),
            ).fetchone()
        return row["status"] if row else None

    def document_file(self, document_id: str) -> dict | None:
        """Return an uploaded original for an in-app document preview."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT name, extension, payload, status FROM documents WHERE id = ?",
                (document_id,),
            ).fetchone()
        return dict(row) if row else None

    def passages(self, document_id: str, offset: int, limit: int) -> list[dict]:
        return self._vectors.passages(document_id, offset, limit)

    def search(self, query: str, document_ids: list[str] | None = None) -> list[dict]:
        query = query.strip()
        if not query:
            return []
        with self._connect() as connection:
            ready_ids = {
                row["id"] for row in connection.execute("SELECT id FROM documents WHERE status = 'ready'")
            }
        if document_ids is not None:
            ready_ids.intersection_update(document_ids)
        if not ready_ids:
            return []
        return self._vectors.search(query, sorted(ready_ids))

    def requeue_interrupted(self) -> list[str]:
        """Reset interrupted jobs and return pending IDs before accepting requests."""
        with self._connect() as connection:
            connection.execute("UPDATE documents SET status = 'queued' WHERE status = 'processing'")
            rows = connection.execute("SELECT id FROM documents WHERE status = 'queued'")
            return [row["id"] for row in rows]
