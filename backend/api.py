import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from backend.catalog import Catalog
from backend.conversations import DocumentScope
from backend.rag.provider import ProviderSettings
from backend.rag.service import AnswerService, NotConfiguredError, ProviderError
from backend.settings import router as settings_router

ROOT = Path(__file__).resolve().parents[1]
MAX_FILE_BYTES = 25 * 1024 * 1024
log = logging.getLogger(__name__)

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
ResourceId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
WorkspaceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class WorkspaceInput(BaseModel):
    name: WorkspaceName


class ChatInput(BaseModel):
    workspace_id: ResourceId | None = None


class DocumentQuery(BaseModel):
    question: Question
    document_ids: list[ResourceId] | None = Field(default=None, max_length=100)
    chat_id: ResourceId | None = None
    config_version: ResourceId | None = None


class TechnicalExtraction(BaseModel):
    document_ids: list[ResourceId] = Field(min_length=1, max_length=1)
    chat_id: ResourceId | None = None
    config_version: ResourceId | None = None


def _require_workspace(catalog: Catalog, workspace_id: str) -> None:
    if not catalog.conversations.workspace_exists(workspace_id):
        raise HTTPException(404, "The workspace could not be found.")


def _require_chat(catalog: Catalog, chat_id: str, *, include_messages: bool = False) -> dict:
    chat = catalog.conversations.get_chat(chat_id, include_messages=include_messages)
    if chat is None:
        raise HTTPException(404, "The chat could not be found.")
    return chat


def _document_scope(
    catalog: Catalog, chat_id: str | None, workspace_id: str | None,
) -> DocumentScope | None:
    if chat_id and workspace_id:
        raise HTTPException(400, "Choose one chat or workspace for the document.")
    if chat_id:
        _require_chat(catalog, chat_id)
        return DocumentScope("chat", chat_id)
    if workspace_id:
        _require_workspace(catalog, workspace_id)
        return DocumentScope("workspace", workspace_id)
    return None


def _retrieval_scope(
    catalog: Catalog, chat_id: str | None, requested: list[str] | None,
) -> tuple[list[str] | None, dict[str, str]]:
    if not chat_id:
        return requested, {}
    _require_chat(catalog, chat_id)
    scope = DocumentScope("chat", chat_id)
    names = _scope_document_names(catalog, scope)
    if requested is not None and set(requested) - names.keys():
        raise HTTPException(404, "The requested document is not attached to this chat or workspace.")
    return list(names) if requested is None else requested, names


def _scope_document_names(catalog: Catalog, scope: DocumentScope) -> dict[str, str]:
    names = {}
    for document in catalog.conversations.documents(scope):
        names.setdefault(document["id"], document["relative_path"] or document["name"])
    return names


def _global_document_names(catalog: Catalog) -> dict[str, str]:
    conversations = getattr(catalog, "conversations", None)
    return conversations.display_paths() if conversations else {}


def _name_sources(sources: list[dict], names: dict[str, str], *, require_match: bool = True) -> list[dict]:
    if not names:
        return sources
    return [
        {**source, "document_name": names.get(source["document_id"], source.get("document_name", "Unknown document"))}
        for source in sources
        if not require_match or source["document_id"] in names
    ]


def _record_result(catalog: Catalog, chat_id: str | None, action: str, question: str, result: dict) -> dict:
    if chat_id:
        catalog.conversations.record(chat_id, action, question, result)
    return result


def _model_for_request(app: FastAPI, config_version: str | None) -> AnswerService:
    active_version, answers = app.state.answer_binding
    if config_version is not None and config_version != active_version:
        raise HTTPException(409, "The model selection changed. Review Model settings, then try again.")
    return answers


def _require_ready_document(catalog: Catalog, document_id: str) -> None:
    status = catalog.document_status(document_id)
    if status is None:
        raise HTTPException(404, "The document could not be found.")
    if status != "ready":
        raise HTTPException(409, "The document must finish indexing first.")


def _answer_request(generate, *args):
    try:
        return generate(*args)
    except NotConfiguredError as error:
        raise HTTPException(503, "Configure an answer model in Settings first.") from error
    except ProviderError as error:
        raise HTTPException(502, "The answer provider is unavailable. Check its configuration and try again.") from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except Exception as error:
        log.warning("Document answer unavailable (%s)", type(error).__name__)
        raise HTTPException(503, "Document answers are temporarily unavailable.") from error


async def _resume_uploads(catalog, pending: list[str]) -> None:
    for document_id in pending:
        try:
            await run_in_threadpool(catalog.process, document_id)
        except Exception as error:
            log.warning("Could not resume document %s (%s)", document_id, type(error).__name__)


def create_app(catalog=None, answers=None) -> FastAPI:
    load_dotenv(ROOT / ".env")

    @asynccontextmanager
    async def lifespan(app):
        app.state.catalog = catalog if catalog is not None else Catalog(
            Path(os.environ.get("SM_DATA_DIR") or ROOT / "data")
        )
        app.state.runtime_settings = None
        app.state.connected_providers = {}
        app.state.active_provider = None
        app.state.environment_settings = ProviderSettings.from_environment()
        app.state.initial_answers = answers if answers is not None else AnswerService(
            app.state.catalog.search, app.state.environment_settings.provider()
        )
        app.state.answers = app.state.initial_answers
        app.state.answer_binding = (uuid4().hex, app.state.initial_answers)
        pending = await run_in_threadpool(app.state.catalog.requeue_interrupted)
        recovery = asyncio.create_task(_resume_uploads(app.state.catalog, pending))
        try:
            yield
        finally:
            await recovery

    app = FastAPI(title="SM Digital Knowledge Assistant", lifespan=lifespan)

    app.include_router(settings_router)

    @app.get("/api/organization")
    def list_organization():
        return app.state.catalog.conversations.organization()

    @app.post("/api/workspaces", status_code=201)
    def create_workspace(data: WorkspaceInput):
        return app.state.catalog.conversations.create_workspace(data.name)

    @app.post("/api/chats", status_code=201)
    def create_chat(data: ChatInput):
        catalog = app.state.catalog
        if data.workspace_id:
            _require_workspace(catalog, data.workspace_id)
        return catalog.conversations.create_chat(data.workspace_id)

    @app.get("/api/chats/{chat_id}")
    def get_chat(chat_id: ResourceId):
        return _require_chat(app.state.catalog, chat_id, include_messages=True)

    @app.get("/api/documents")
    def list_documents(chat_id: ResourceId | None = None, workspace_id: ResourceId | None = None):
        catalog = app.state.catalog
        scope = _document_scope(catalog, chat_id, workspace_id)
        if scope:
            return catalog.conversations.documents(scope)
        paths = _global_document_names(catalog)
        return [
            {**document, "relative_path": paths.get(document["id"], document["name"])}
            for document in catalog.list_documents()
        ]

    @app.post("/api/documents", status_code=202)
    def upload_document(
        background_tasks: BackgroundTasks,
        file: Annotated[UploadFile, File()],
        chat_id: ResourceId | None = None,
        workspace_id: ResourceId | None = None,
        relative_path: Annotated[str | None, Form(max_length=1024)] = None,
    ):
        catalog = app.state.catalog
        scope = _document_scope(catalog, chat_id, workspace_id)
        payload = file.file.read(MAX_FILE_BYTES + 1)
        if not payload:
            raise HTTPException(400, "The uploaded file is empty.")
        if len(payload) > MAX_FILE_BYTES:
            raise HTTPException(413, "Choose a file that is 25 MB or smaller.")
        try:
            attachment = {"scope": scope, "relative_path": relative_path} if scope else {}
            document = catalog.submit(file.filename or "", payload, **attachment)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        if document["status"] == "queued":
            background_tasks.add_task(catalog.process, document["id"])
        return document

    @app.get("/api/documents/{document_id}/passages")
    def preview_document(
        document_id: ResourceId,
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
        chat_id: ResourceId | None = None,
        workspace_id: ResourceId | None = None,
    ):
        catalog = app.state.catalog
        scope = _document_scope(catalog, chat_id, workspace_id)
        names = _scope_document_names(catalog, scope) if scope else {}
        if scope and document_id not in names:
            raise HTTPException(404, "The requested document is not attached to this chat or workspace.")
        _require_ready_document(catalog, document_id)
        passages = catalog.passages(document_id, offset, limit + 1)
        return {
            "sources": _name_sources(passages[:limit], names),
            "next_offset": offset + limit if len(passages) > limit else None,
        }

    @app.get("/api/documents/{document_id}/file")
    def read_document_file(
        document_id: ResourceId,
        chat_id: ResourceId | None = None,
        workspace_id: ResourceId | None = None,
    ):
        catalog = app.state.catalog
        scope = _document_scope(catalog, chat_id, workspace_id)
        if scope is None:
            raise HTTPException(400, "Choose a chat or workspace to open its document.")
        if document_id not in _scope_document_names(catalog, scope):
            raise HTTPException(404, "The requested document is not attached to this chat or workspace.")
        document = catalog.document_file(document_id)
        if document is None:
            raise HTTPException(404, "The document could not be found.")
        if document["extension"] != ".pdf":
            raise HTTPException(415, "Only PDF files can be opened in the document reader.")
        if document["status"] != "ready":
            raise HTTPException(409, "The PDF must finish indexing first.")
        return Response(
            content=document["payload"],
            media_type="application/pdf",
            headers={"Content-Disposition": "inline; filename=\"document.pdf\""},
        )

    @app.post("/api/search")
    def search(query: DocumentQuery):
        catalog = app.state.catalog
        ids, names = _retrieval_scope(catalog, query.chat_id, query.document_ids)
        if not query.chat_id:
            names = _global_document_names(catalog)
        try:
            result = {"sources": _name_sources(catalog.search(query.question, ids), names, require_match=bool(query.chat_id))}
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except Exception as error:
            log.warning("Document search unavailable (%s)", type(error).__name__)
            raise HTTPException(503, "Document search is temporarily unavailable.") from error
        return _record_result(catalog, query.chat_id, "search", query.question, result)

    @app.post("/api/chat")
    def chat(query: DocumentQuery):
        catalog = app.state.catalog
        ids, names = _retrieval_scope(catalog, query.chat_id, query.document_ids)
        answers = _model_for_request(app, query.config_version)
        if query.chat_id:
            answers = answers.with_source_names(names)
            history = catalog.conversations.recent_answer_history(query.chat_id, ids)
        else:
            history = None
        if history:
            result = _answer_request(answers.answer, query.question, ids, history)
        else:
            result = _answer_request(answers.answer, query.question, ids)
        return _record_result(catalog, query.chat_id, "chat", query.question, result)

    @app.post("/api/extract")
    def extract(query: TechnicalExtraction):
        catalog = app.state.catalog
        document_id = query.document_ids[0]
        _, names = _retrieval_scope(catalog, query.chat_id, query.document_ids)
        _require_ready_document(catalog, document_id)
        answers = _model_for_request(app, query.config_version)
        if query.chat_id:
            answers = answers.with_source_names(names)
        result = _answer_request(answers.extract, document_id)
        label = f"Extract technical details from {names[document_id]}" if query.chat_id else ""
        return _record_result(catalog, query.chat_id, "extract", label, result)

    web_root = ROOT / "frontend" / "dist"
    entry_page = web_root / "index.html"
    if entry_page.is_file():
        @app.get("/home", include_in_schema=False)
        @app.get("/home/", include_in_schema=False)
        @app.get("/chat", include_in_schema=False)
        @app.get("/chat/", include_in_schema=False)
        def workspace():
            return FileResponse(entry_page)

        app.mount("/", StaticFiles(directory=web_root, html=True), name="frontend")
    return app


app = create_app()
