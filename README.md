# SM Digital Knowledge Assistant

Search internal documents and ask questions with citations to the original pages,
headings, tables, or lines. The prototype stores uploads, status, and embeddings
locally. Chat answers become available when you configure a model API.

## Run locally

Use Python 3.12 or 3.13 and Node.js 22.12+ or 24. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. The API reference is at
`http://127.0.0.1:8000/docs`. In PowerShell, activate with
`.venv\Scripts\Activate.ps1` and copy the example with
`Copy-Item .env.example .env`. For frontend development, leave the API
running and use `npm --prefix frontend run dev` to start Vite.

The first indexing run may download the public
`sentence-transformers/all-MiniLM-L6-v2` model. The application runs
embedding inference on the machine and keeps the downloaded model in the
Hugging Face cache. The data directory defaults to `data/`. Back up that
directory while the server is stopped to preserve both uploads and vectors.

## Try it with sample documents

1. Upload the sample PDF, DOCX, or TXT files from `samples/` and wait for **Ready**.
2. Search for **rollback trigger** to find the matching excerpt in the release SOP.
3. Use the document selector to narrow search and chat to a specific upload.
4. After enabling chat, ask **When should the release team start a rollback?**
   Open the answer’s citation to see the document name, location, and excerpt.

Uploads are limited to 25 MB per file. PDF ingestion reads selectable text.
For an image-only scan, run OCR before uploading. TXT files should use UTF-8.

## Enable chat answers

Set all three values in `.env` and restart FastAPI.

| Variable | Value |
| --- | --- |
| `SM_LLM_BASE_URL` | Approved OpenAI-compatible HTTPS base URL, typically ending in `/v1`. HTTP works for loopback endpoints. |
| `SM_LLM_MODEL` | Model identifier accepted by that endpoint |
| `SM_LLM_API_KEY` | API key issued for the endpoint |

The server sends the question and selected excerpts to the configured endpoint.
Use the supplied synthetic documents for initial trials. Obtain authorization
before using a hosted endpoint with company documents. Keep keys in `.env` or
your local environment. Run this single-user prototype on loopback with a
single server process.

## Checks and documentation

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
npm --prefix frontend run lint
npm --prefix frontend run build
```

With the built app running on port 8000, install Chromium and run the browser workflow tests.

```bash
cd frontend
npx playwright install chromium
APP_URL=http://127.0.0.1:8000 npm test
```

See the [architecture notes](docs/architecture.md) and the
[prototype demonstration](docs/demo.mp4). The video uses synthetic documents and
a local test endpoint that returns a sample answer when the retrieved excerpt contains its evidence.
