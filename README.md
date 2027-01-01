# OCR Deed Processing — Vite + FastAPI

A two-tier **React (Vite) + Python (FastAPI / Uvicorn)** application for Indian property-deed OCR processing with strict separation of responsibilities:

```text
Case Upload (.txt files)
    ↓
No-AI Noise Removal  (unwanted_keywords.json → cleaned plain text)
    ↓
No-AI Block Summarization  (extractive token reduction)
    ↓
AI Structured Extraction  (one call per document → normalized JSON)
    ↓
Case Storage (SQLite) → Document cards, type labels, JSON downloads
```

The legacy Stage 1 / Stage 2 endpoints and the PDF/image/doc-library tooling remain available.

## Features

### Case Document Pipeline (primary workflow)
- Upload one or more raw `.txt` OCR files as a single case (optional case name and reference).
- Every document is cleaned, summarized without AI to cut token usage, then analyzed in a single AI call.
- Long documents are split into blocks, summarized per block, reassembled, and extracted once.
- Extracted JSON is normalized against a fixed schema and canonical document type list (Patta, Sale Deed, etc.).
- Cases and per-document JSON are persisted in SQLite (`CASE_DB_PATH`, default `backend/data/cases.db`).
- One document failing never aborts the case: remaining documents still complete and the case is marked `partial` with a friendly message.
- Web UI shows saved cases, search, document cards with key facts, expandable details, and JSON downloads — without exposing technical details.

### Stage 1 — Noise Removal Only
- **Input:** Plain OCR text (paste, upload `.txt`, or PDF/image extraction).
- **Removes:** Irrelevant Hindi/Devanagari boilerplate, repeated headers/footers, page numbers, unwanted symbols, watermarks, duplicate lines/paragraphs, stray formatting — all driven by the editable dataset `backend/data/unwanted_keywords.json` (hot-reloaded on file change).
- **Preserves verbatim:** Names, dates, addresses, registration/certificate numbers, property details, amounts, and legal clauses.
- **Output:** Editable cleaned plain text with before/after counts, removed-sample audit, copy, and `.txt` download.

### Stage 2 — Real AI Model Processing
- **Google Gemini API** (`AI_PROVIDER=gemini`) with retry/backoff and fallback models.
- **OpenAI-Compatible API** (`AI_PROVIDER=openai_compatible` — OpenAI, Groq, OpenRouter, Ollama, vLLM, etc.).
- **Custom HTTP AI API** (`AI_PROVIDER=custom_api`).
- Strict JSON parsing/validation (`services/json_validator.py`); invalid responses return `422` with a raw preview.
- No hardcoded JSON and no mock responses: missing credentials return `400` (`error_type: "not_configured"`) with required env vars.
- Document classification (Sale Deed / Gift Deed) and rejection of unsupported document types without forced extraction.

### Multi-Document PDF, Image Upload & Doc Library
- Digital PDF text extraction via PyMuPDF; scanned/mixed PDFs use OCR (local Tesseract or vision-capable AI).
- Automatic multi-document boundary detection with manual re-analysis (`/api/pdf/reanalyze-boundaries`).
- Single image upload OCR + analysis (`.jpg`, `.jpeg`, `.png`).
- AI document understanding with Required / Recommended / Optional supporting-document suggestions.
- Persistent local Doc Library (`backend/data/doc_library/`): one processed PDF per detected document, original uploads preserved, search/view/download/delete, deduplicated saves.
- Export already-displayed results into one readable PDF (`/api/export/results-pdf`).

## Project Structure

```text
backend/
  app.py                 FastAPI app factory + all routes
  config.py              env-driven Config dataclass
  ai_service/            gemini, openai_compatible, custom_api providers
  services/              cleaning, summarizer, extractor, case pipeline/store, PDF/OCR, analysis, doc library
  data/                  unwanted_keywords.json (+ cases.db, doc_library/ at runtime)
  tests/                 pytest suite
frontend/
  src/                   React case UI (upload form, results, history) + API client
  vite.config.js         dev server on :5173 with /api proxy → :5000
```

## Setup & Run

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
# Edit backend/.env and configure your AI provider + credentials
```

Run the server:

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 5000 --reload
```

Or simply:

```powershell
.\.venv\Scripts\python.exe app.py
```

Interactive API docs: `http://127.0.0.1:5000/docs`.

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` (the Vite dev server proxies `/api` to `127.0.0.1:5000`).

## AI Provider Configuration (`backend/.env`)

```env
# Server
API_HOST=127.0.0.1
API_PORT=5000
API_RELOAD=true
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

# Option A: Google Gemini
AI_PROVIDER=gemini
GEMINI_API_KEY=your-real-gemini-api-key
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODELS=gemini-3.1-flash-lite
# Base URL, {model} template, or full ".../models/<model>:generateContent" endpoint
# GEMINI_API_URL=
# GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
# GEMINI_AUTH_HEADER=x-goog-api-key
# GEMINI_AUTH_PREFIX=

# Case pipeline
# SUMMARY_TARGET_RATIO=0.55
# SUMMARY_MAX_CHARS=18000
# MAX_CASE_FILES=50
# MAX_CASE_TOTAL_CHARS=5000000
# CASE_DB_PATH=backend/data/cases.db

# Option B: OpenAI-Compatible (OpenAI, Groq, OpenRouter, Ollama, vLLM)
# AI_PROVIDER=openai_compatible
# OPENAI_BASE_URL=https://api.openai.com/v1
# OPENAI_API_KEY=your-real-api-key
# OPENAI_MODEL=gpt-4o-mini

# Option C: Existing Custom HTTP AI API
# AI_PROVIDER=custom_api
# AI_API_URL=https://your-service/api/extract
# AI_API_KEY=your-api-key
# AI_API_RESPONSE_PATH=data.result
```

Legacy `FLASK_HOST`, `FLASK_PORT`, and `FLASK_DEBUG` variables are still accepted as fallbacks.

## API Endpoints

| Group | Method | Endpoint | Purpose |
|-------|--------|----------|---------|
| Health | `GET` | `/api/health` | Status and AI provider configuration check |
| Cases | `POST` | `/api/cases/process` | Upload `.txt` files (`files`/`file`/`documents`) → cleaned, summarized, AI-extracted case |
| Cases | `GET` | `/api/cases` | List/search saved cases (`search`, `limit`, `offset`) |
| Cases | `GET` | `/api/cases/{case_id}` | Case detail with all documents |
| Cases | `DELETE` | `/api/cases/{case_id}` | Delete a case and its documents |
| Cases | `GET` | `/api/cases/{case_id}/json` | Download full case JSON bundle |
| Cases | `GET` | `/api/cases/{case_id}/documents/{document_id}/json` | Download one document's extracted JSON (`?inline=1` inline) |
| Dataset | `GET` | `/api/dataset` | Keyword dataset summary + raw JSON |
| Stage 1 | `POST` | `/api/clean` | OCR text → cleaned plain text (`?format=text` or `Accept: text/plain` returns raw text) |
| Stage 2 | `GET` | `/api/ai/providers` | Lists real AI providers and credential status |
| Stage 2 | `POST` | `/api/ai/extract-json` | Cleaned text → AI extraction → readable plain text |
| Stage 2 | `POST` | `/api/ai/analyze` | Document understanding + supporting-doc recommendations |
| Stage 2 | `POST` | `/api/ai/classify` | Document type detection (Sale/Gift Deed or unsupported) |
| Upload | `GET` | `/api/upload/capabilities` | Supported files, upload limits, OCR providers |
| Upload | `POST` | `/api/pdf/extract-text` | PDF page-wise text extraction (digital + OCR) |
| Upload | `POST` | `/api/pdf/inspect` | Inspect PDF pages and document boundaries |
| Upload | `POST` | `/api/pdf/analyze` | Multi-document PDF analysis + per-document PDFs |
| Upload | `POST` | `/api/pdf/reanalyze-boundaries` | Re-analyze with manual page boundaries |
| Upload | `POST` | `/api/image/analyze` | Single JPG/PNG/JPEG OCR + analysis |
| Library | `GET` | `/api/library/documents` | List / search Doc Library entries |
| Library | `GET` | `/api/library/documents/<doc_id>` | Document metadata |
| Library | `GET` | `/api/library/documents/<doc_id>/file` | View/download processed PDF |
| Library | `GET` | `/api/library/originals/<sha256>/file` | View/download original upload |
| Library | `DELETE` | `/api/library/documents/<doc_id>` | Delete processed document |
| Export | `POST` | `/api/export/results-pdf` | Export displayed results into one PDF (optionally save to library) |

## Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

OCR notes: local Tesseract is optional; when unavailable, vision-capable AI providers handle scanned pages/images.
