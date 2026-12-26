# OCR Text Noise Removal & AI JSON Generation

A two-stage **React (Vite) + Python (Flask)** application with strict separation of responsibilities:

```text
OCR Raw Text
    ↓
Stage 1: Noise Removal Component (OcrTextCleaner.jsx / POST /api/clean)
    ↓
Cleaned Plain Text  (no summarization, no JSON conversion)
    ↓
Stage 2: Separate Real AI Model (AiJsonOutputSection.jsx / POST /api/ai/extract-json)
    ↓
Validated AI-Generated JSON Output  (no hardcoded or mock JSON)
```

## Stage 1 — Noise Removal Only

- **Input:** Plain OCR text (paste, upload `.txt`, or pass `initialRawText` from an existing OCR module).
- **Removes:** Irrelevant Hindi/Devanagari boilerplate, unnecessary & repeated headers/footers, page numbers, unwanted symbols/OCR noise, scan watermarks, duplicate lines/paragraphs, and stray formatting.
- **Preserves verbatim:** Names, dates, addresses, registration/certificate numbers, property details, amounts, and legal clauses.
- **Output:** Editable **cleaned plain text only** (with before/after character counts, removed-sample audit drawer, copy text, and `.txt` download).

## Stage 2 — Real AI Model JSON Generation

- Sends the cleaned plain text (including any manual edits) to a **real configured AI model** via Flask:
  - **Google Gemini API** (`AI_PROVIDER=gemini`)
  - **OpenAI-Compatible API** (`AI_PROVIDER=openai_compatible` — OpenAI, Groq, OpenRouter, Ollama, vLLM, etc.)
  - **Existing Custom HTTP AI API** (`AI_PROVIDER=custom_api`)
- **No hardcoded JSON and no mock responses.** If credentials are missing, both the backend (`400`, `error_type: "not_configured"`) and UI clearly display which variables must be configured in `backend/.env`.
- Strictly validates the actual AI response (`services/json_validator.py`) and handles API errors, timeouts, and invalid JSON (`422` with raw response preview).
- Prompt strictly forbids summarizing or inventing missing fields (`null` / `[]` for absent values).

## Setup & Configuration

### 1. Configure a Real AI Provider in `backend/.env`

```env
# Option A: Google Gemini
AI_PROVIDER=gemini
GEMINI_API_KEY=your-real-gemini-api-key
GEMINI_MODEL=gemini-2.5-flash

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

### 2. Start Backend & Frontend

**Terminal 1 — Flask Backend:**
```powershell
cd D:\ocr\backend
.\.venv\Scripts\python.exe app.py
```

**Terminal 2 — React + Vite Frontend:**
```powershell
cd D:\ocr\frontend
npm run dev
```

Open `http://localhost:5173`.

## API Endpoints

| Stage | Method | Endpoint | Purpose |
|-------|--------|----------|---------|
| Health | `GET` | `/api/health` | Status and whether any real AI provider is configured |
| Stage 1 | `POST` | `/api/clean` | Plain OCR text → cleaned plain text (`?format=text` or `Accept: text/plain` returns raw text) |
| Stage 2 | `GET` | `/api/ai/providers` | Lists real AI providers and credential configuration status |
| Stage 2 | `POST` | `/api/ai/extract-json` | Cleaned plain text → actual AI model → validated JSON |

## Tests

```powershell
cd D:\ocr\backend
.\.venv\Scripts\pytest.exe -v
```
