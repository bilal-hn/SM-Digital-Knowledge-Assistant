# Architecture

```mermaid
flowchart LR
    UI[React home and chat] --> API[FastAPI]
    API --> Ingest[PDF / DOCX / TXT extraction]
    Ingest --> Split[LangChain section-level chunks]
    Split --> Chroma[Chroma and local embeddings]
    API --> SQLite[SQLite uploads and status]
    API --> Settings[In-memory model settings]
    API --> Search[Scoped retrieval and technical extraction]
    Search --> Chroma
    Search --> Rails[Input, retrieval and citation checks]
    Rails --> LLM[User-configured answer endpoint]
    Rails --> API
```

FastAPI accepts multipart uploads and schedules ingestion. SQLite keeps the
document catalog and processing state. PyMuPDF extracts PDF pages, python-docx
reads DOCX headings, paragraphs and tables, and the TXT reader preserves line
ranges. LangChain chunks each source section with its location attached.
Chroma stores and queries cosine embeddings computed locally via MiniLM.

Search queries the ready document index and returns excerpts with locations.
Chat applies the input and retrieval checks before building a bounded prompt
from the selected excerpts. The configured model returns an answer with source
markers. The output guardrail checks those markers against retrieved evidence
and the API returns resolved citations. The source excerpt shown in the UI
comes from disk-backed retrieval. A citation confirms which excerpt the model
referenced. It provides material for a reader to check the claim.

The introductory `/home` page uses synthetic examples. The `/chat` workspace
supports uploads, history, chat and model configuration. Document preview reads
stored Chroma chunks in source order with pagination. Technical extraction scopes
retrieval to one document and directs the answer model to report the technical
requirements and constraints supported by the evidence. It goes through the
same citation validation as chat.

Model settings entered in the UI live in the server process. The API never
returns a key to the browser. On restart, only environment configuration is loaded.

The backend's upload/catalog, retrieval, and provider interfaces can be used
independently by future clients. The prototype has one local document collection.
An internal deployment should add organizational authentication and authorization,
document access controls, a durable worker, and an approved model endpoint.

## ScholarsMate code reused

- `backend/ingestion/` and `backend/embeddings/` adapt the original layout
  extraction, LangChain chunking and Chroma storage paths.
- `backend/rag/` and `backend/guardrails/` adapt context assembly and input,
  retrieval, and output checks for internal documents.
- `frontend/` carries over the introductory showcase and chat presentation in the
  supplied SM Digital branding.
