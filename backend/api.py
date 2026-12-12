import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from starlette.concurrency import run_in_threadpool

from backend.catalog import Catalog
from backend.rag.service import AnswerService, NotConfiguredError, ProviderError, provider_from_env

ROOT = Path(__file__).resolve().parents[1]
MAX_FILE_BYTES = 25 * 1024 * 1024
log = logging.getLogger(__name__)

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
DocumentId = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class Query(BaseModel):
    question: Question
    document_ids: list[DocumentId] | None = Field(default=None, max_length=100)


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
        app.state.answers = answers if answers is not None else AnswerService(
            app.state.catalog.search, provider_from_env()
        )
        pending = await run_in_threadpool(app.state.catalog.requeue_interrupted)
        recovery = asyncio.create_task(_resume_uploads(app.state.catalog, pending))
        try:
            yield
        finally:
            await recovery

    app = FastAPI(title="SM Digital Knowledge Assistant", lifespan=lifespan)

    @app.get("/api/config")
    def config():
        return {"configured": app.state.answers.configured}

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

    @app.post("/api/search")
    def search(query: Query):
        try:
            return {"sources": app.state.catalog.search(query.question, query.document_ids)}
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except Exception as error:
            log.warning("Document search unavailable (%s)", type(error).__name__)
            raise HTTPException(503, "Document search is temporarily unavailable.") from error

    @app.post("/api/chat")
    def chat(query: Query):
        try:
            return app.state.answers.answer(query.question, query.document_ids)
        except NotConfiguredError as error:
            raise HTTPException(503, "Configure an answer model on the server to use chat.") from error
        except ProviderError as error:
            raise HTTPException(502, "The answer provider is unavailable. Check its configuration and try again.") from error
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        except Exception as error:
            log.warning("Document chat unavailable (%s)", type(error).__name__)
            raise HTTPException(503, "Document chat is temporarily unavailable.") from error

    web_root = ROOT / "frontend" / "dist"
    if web_root.is_dir():
        app.mount("/", StaticFiles(directory=web_root, html=True), name="frontend")
    return app


app = create_app()
