# SunoDesk — Multilingual Voice-First AI Business Operating System

> **SunoDesk** is an offline-first, bilingual (**English** + **हिंदी / Hindi** + **Hinglish**), voice-powered AI business operating system built for Indian small businesses, kirana stores, local retailers, and wholesalers.

---

## 1. Project Overview & Purpose

Small business owners across India often manage sales, credit (*udhaar*), customer balances, inventory, supplier orders, and daily expenses in paper notebooks because traditional ERP and accounting software is manual, complex, and English-only.

**SunoDesk** replaces manual data entry with a **single unified voice assistant**: a shopkeeper speaks naturally in Hindi, English, or Hinglish, and SunoDesk classifies the request across 10 business domains, coordinates specialized AI agents, updates business ledgers and inventory, and speaks back the confirmation or financial answer in the user's language.

---

## 2. Main Features

- **Unified Bilingual Voice OS (`Auto Detect`, `English`, `हिंदी`)**:
  - Automatic Hindi/English language detection (`Auto Detect` default) or manual toggle override.
  - Speak in Hindi (`Devanagari`) and receive both written and spoken Hindi responses; speak in English and receive English responses.
  - Supports 10 operational categories from voice: Sales & Credit Sales, Inventory Queries & Stock Updates, Customer Creation, Customer Payments & Ledgers, Categorized Expenses, Low-Stock Procurement & Supplier Orders, Invoice Generation & Retrieval, Financial Intelligence (daily/monthly/total P&L), Consolidated Shop Health Overviews, and Document RAG Q&A.
- **Full Business Suite**:
  - **Sales & Credit Ledger**: Cash, UPI, and *udhaar* sales with due dates and payment tracking.
  - **Inventory Management**: Automatic stock deduction on sales, restocking on purchases/updates, and low-stock alerts.
  - **Customer Directory & Ledgers**: Customer balances, overdue highlights, payment settlement (`Cash`, `UPI`, `Card`, `Bank Transfer`), and disambiguation prompts.
  - **Procurement & Suppliers**: Supplier tracking and automated low-stock replenishment orders.
  - **Expenses & Financial Analytics**: Categorized shop expenses (`Electricity & Utilities`, `Rent`, `Staff`, etc.), Recharts visualizations, and anomaly flags.
  - **Invoices & Billing**: Itemized invoice generation (`SD-YYYY-NNNN`), printable previews, and duplicate prevention.
  - **AI Agents & Audit Logs**: Live LangGraph agent telemetry, workflow confirmation history, and ACID audit trail.

---

## 3. Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend (Cloud & Local)** | React 19, TypeScript, Vite 7, Tailwind CSS v4, Lucide Icons, Recharts (`src/`) |
| **Vercel Serverless Fallback API** | Node.js ESM handlers (`api/health.mjs`, `api/parse-voice.mjs`, `api/assistant.mjs`) + deterministic JS engine (`shared/`) |
| **Local Multi-Agent Backend** | Python 3.11+, FastAPI, Uvicorn, LangGraph (`StateGraph` + `MemorySaver`), `BusinessTools` (`backend/`) |
| **Local AI & Voice Models** | Ollama (`llama3.2:1b`, `nomic-embed-text:latest`), `faster-whisper` (`small`/`base`), Piper ONNX TTS (`hi_IN-rohan-medium`, `en_US-lessac-medium`) |
| **Databases & Retrieval** | Authoritative local SQLite WAL DB (`backend/data/sunodesk.db`), local FAISS vector index (`faiss-cpu`), plus browser Demo Storage / optional Supabase PostgreSQL + Auth + RLS (`supabase/`) |

---

## 4. Architecture Overview

- **Local Full-Stack Mode (`npm run dev`)**:
  - Vite dev server (`http://localhost:5174`) proxies `/api/*` to FastAPI (`http://127.0.0.1:8010`).
  - `SupervisorAgent` detects language and routes commands through specialized LangGraph nodes (`CustomerAgent`, `InventoryAgent`, `SalesAgent`, `PaymentAgent`, `ExpenseAgent`, `ProcurementAgent`, `InvoiceAgent`, `FinancialAgent`, `OverviewAgent`, `KnowledgeRAGAgent`) backed by atomic SQLite transactions in `backend/db.py` & `backend/tools.py`.
- **Cloud Frontend Mode (Vercel)**:
  - Serves the Vite React SPA (`dist/`) and `/api/health`, `/api/parse-voice`, `/api/assistant` serverless routes (`vercel.json`).
  - Automatically operates using interactive browser storage (`localStorage` seeded with retail store data) or Supabase Cloud PostgreSQL when `VITE_SUPABASE_URL` & `VITE_SUPABASE_ANON_KEY` are configured, plus browser Web Speech API and deterministic client/serverless parsing.

---

## 5. Local Setup & Running Instructions

### Prerequisites
- **Node.js 20+** and **npm**
- **Python 3.11+**, **FFmpeg**, and **Ollama** (for the full offline AI + FastAPI backend)

### Installation

```bash
# 1. Clone repository & install frontend dependencies
npm install

# 2. Install Python backend dependencies
pip install -r requirements.txt

# 3. Configure environment variables
cp .env.example .env
```

### Download Local Offline Models (One-Time Setup)

```bash
# Ollama local LLM + embeddings
ollama pull llama3.2:1b
ollama pull nomic-embed-text:latest

# Multilingual faster-whisper model
python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8')"
```

Piper Hindi/English ONNX voice models can be downloaded from the in-app **Settings -> Offline Model Manager** or `POST /api/models/download`.

### Run Locally

```bash
# Terminal 1: Start Ollama runtime
ollama serve

# Terminal 2: Start Vite frontend (http://localhost:5174) + FastAPI backend (http://127.0.0.1:8010)
npm run dev
```

Or run individually:
```bash
npm run dev:web      # Vite frontend only
npm run dev:backend  # Python FastAPI backend only
```

### Tests & Verification

```bash
npm run lint     # TypeScript type-checking (tsc --noEmit)
npm test         # Frontend parser & analytics unit tests (Vitest)
npm run build    # Production Vite build (dist/)
python -m pytest -v  # Python FastAPI, LangGraph, SQLite ACID, Whisper & Piper tests
```

---

## 6. Environment Variables

See `.env.example` for all supported variables:

| Variable | Scope | Purpose |
|---|---|---|
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_EMBED_MODEL` | Local Backend | Ollama endpoint, chat model, and embedding model |
| `WHISPER_MODEL` | Local Backend | Multilingual `faster-whisper` checkpoint (`small`, `base`, etc.) |
| `SUNODESK_OFFLINE` | Local Backend | Set to `1` to force strict offline simulation mode |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | Frontend & Backend | Optional Supabase project credentials for cloud persistence & auth |
| `SUPABASE_SERVICE_ROLE_KEY` | Backend Only | Server-side Supabase sync key (never commit or expose in frontend) |
| `GEMINI_API_KEY`, `OPENAI_API_KEY` | Vercel Serverless / Node API | Optional cloud LLM keys for `/api/parse-voice` and `/api/assistant` |

---

## 7. Current Cloud Deployment Limitations

Deploying the repository to **Vercel** hosts the **React/Vite frontend** and lightweight **Node.js `/api/health`, `/api/parse-voice`, `/api/assistant` functions**, where users can explore the full business UI, interactive demo/Supabase persistence, deterministic bilingual parsing, and Web Speech input.

The following services **run locally only** and are **not hosted inside Vercel serverless functions** unless deployed separately to dedicated compute (e.g., GPU/container VM or Cloud Run + managed DB):
- **FastAPI + LangGraph Backend (`backend/main.py`)**: Exceeds serverless stateless runtime limits when bundled with ML dependencies (`faster-whisper`, `faiss-cpu`, `piper-tts`).
- **Ollama Local LLM (`llama3.2:1b`, `nomic-embed-text`)**: Requires local/self-hosted Ollama runtime (`127.0.0.1:11434`).
- **Offline Whisper STT & Piper TTS**: Local CTranslate2/ONNX binaries and multi-hundred-MB model weights reside on local disk (`backend/models/`).
- **Local SQLite & FAISS Storage (`backend/data/`)**: Ephemeral serverless filesystems do not persist local `.db` / `.faiss` files across invocations (use Supabase PostgreSQL for cloud persistence).
