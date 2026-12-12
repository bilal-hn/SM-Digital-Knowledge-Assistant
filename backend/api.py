import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from backend.catalog import Catalog
from backend.rag.provider import ProviderSettings
from backend.rag.service import AnswerService, NotConfiguredError, ProviderError
from backend.settings import router as settings_router

ROOT = Path(__file__).resolve().parents[1]
MAX_FILE_BYTES = 25 * 1024 * 1024
log = logging.getLogger(__name__)

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
DocumentId = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class DocumentQuery(BaseModel):
    question: Question
    document_ids: list[DocumentId] | None = Field(default=None, max_length=100)


class TechnicalExtraction(BaseModel):
    document_ids: list[DocumentId] = Field(min_length=1, max_length=1)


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
        app.state.environment_settings = ProviderSettings.from_environment()
        app.state.initial_answers = answers if answers is not None else AnswerService(
            app.state.catalog.search, app.state.environment_settings.provider()
        )
        app.state.answers = app.state.initial_answers
        pending = await run_in_threadpool(app.state.catalog.requeue_interrupted)
        recovery = asyncio.create_task(_resume_uploads(app.state.catalog, pending))
        try:
            yield
        finally:
            await recovery

    app = FastAPI(title="SM Digital Knowledge Assistant", lifespan=lifespan)

    app.include_router(settings_router)

    @app.get("/api/documents")
    def list_documents():
        return app.state.catalog.list_documents()

    @app.post("/api/documents", status_code=202)
    def upload_document(background_tasks: BackgroundTasks, file: Annotated[UploadFile, File()]):
        payload = file.file.read(MAX_FILE_BYTES + 1)
        if not payload:
            raise HTTPException(400, "The uploaded file is empty.")
        if len(payload) > MAX_FILE_BYTES:
            raise HTTPException(413, "Choose a file that is 25 MB or smaller.")
        try:
            document = app.state.catalog.submit(file.filename or "", payload)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        if document["status"] == "queued":
            background_tasks.add_task(app.state.catalog.process, document["id"])
        return document

    @app.get("/api/documents/{document_id}/passages")
    def preview_document(
        document_id: DocumentId,
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ):
        _require_ready_document(app.state.catalog, document_id)
        passages = app.state.catalog.passages(document_id, offset, limit + 1)
        return {
            "sources": passages[:limit],
            "next_offset": offset + limit if len(passages) > limit else None,
        }

    @app.post("/api/search")
    def search(query: DocumentQuery):
        try:
            return {"sources": app.state.catalog.search(query.question, query.document_ids)}
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except Exception as error:
            log.warning("Document search unavailable (%s)", type(error).__name__)
            raise HTTPException(503, "Document search is temporarily unavailable.") from error

    @app.post("/api/chat")
    def chat(query: DocumentQuery):
        return _answer_request(app.state.answers.answer, query.question, query.document_ids)

    @app.post("/api/extract")
    def extract(query: TechnicalExtraction):
        document_id = query.document_ids[0]
        _require_ready_document(app.state.catalog, document_id)
        return _answer_request(app.state.answers.extract, document_id)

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
