# SunoDesk — Offline-First Bilingual Vertical AI Operating System

> **SunoDesk** is an offline-first, bilingual (English + हिंदी), voice-powered vertical AI operating system for small businesses, kirana stores, local retailers, and wholesalers in India — combining LangGraph multi-agent orchestration, local LLM inference, FAISS RAG, inventory automation, sales & credit ledger management, and financial intelligence.

---

## 1. Project Introduction

SunoDesk transforms natural spoken or typed business instructions into atomic, validated financial and operational workflows. Rather than functioning as an isolated chat widget, SunoDesk coordinates specialized AI agents over an authoritative local SQLite ledger, local FAISS semantic retrieval, offline Whisper speech recognition, and offline Piper neural text-to-speech.

## 2. Problem Being Solved

Millions of Indian SMBs, kirana stores, and rural merchants struggle with complex English-only accounting software, unreliable internet connectivity, and fragmented tracking across notebooks for udhaar (credit), inventory, suppliers, and daily expenses. SunoDesk lets owners speak naturally in **English** or **हिंदी (Hindi)** — even completely offline — to run sales, credit, stock replenishment, and financial reporting from one unified workspace.

## 3. Product Features

- **Unified Bilingual Voice OS (`English`, `हिंदी`, `Auto Detect`)**: Speak or type commands with live waveform metering, editable transcript preview, automatic language detection, and local spoken responses with Play/Pause/Mute controls.
- **Interconnected Business Operations**:
  - **Sales & Credit Ledger**: Cash, UPI, and credit sales (`udhaar`) with due dates, automatic payment records, and customer balance updates.
  - **Inventory Management**: Automatic stock deductions on confirmed sales, stock increases on purchases, low-stock threshold alerts, and margin tracking.
  - **Customer Profiles & Ledgers**: Full debit/credit ledger histories, credit limit warnings, payment settlement (`UPI`, `Cash`, `Bank Transfer`, `Card`), and disambiguation when multiple customers share a name.
  - **Procurement & Suppliers**: Supplier directory, payable balances, purchase order history, and AI-driven low-stock replenishment recommendations.
  - **Invoices & Billing**: Multi-item invoice builder linked to inventory with printable/PDF previews.
  - **Financial Intelligence**: Grounded daily/weekly/monthly revenue, expenses, receivables, estimated profit, and unusual expense alerts calculated strictly from SQLite.
  - **AI Agents & Audit Telemetry**: Live LangGraph workflow traces, step execution logs, ACID audit records, and an Offline Model Manager.

## 4. Technical Architecture

- **Frontend**: React 19, TypeScript, Vite 7, Tailwind CSS v4, Lucide icons, Recharts (`src/`).
- **Primary Backend**: Python 3.11 + FastAPI + Uvicorn on `127.0.0.1:8010`, proxied via Vite `/api/*` (`backend/`).
- **Authoritative Local Database**: SQLite in WAL mode with foreign keys (`backend/data/sunodesk.db`).
- **Optional Cloud Layer**: Supabase PostgreSQL + Auth + RLS (`supabase/migrations/001_initial_schema.sql`) and non-blocking `sync_queue` (`backend/sync.py`).

## 5. LangGraph Multi-Agent Architecture

Implemented in `backend/graph.py` using `langgraph.graph.StateGraph(AgentState)` with `MemorySaver` checkpointing, conditional routing, and confirmation gates:

1. **SupervisorAgent (`supervisor_node`)**: Detects input language, preserves user language preference across `AgentState`, classifies intent (`record_transaction`, `inventory_query`, `financial_query`, `replenishment_check`, `rag_query`), and routes conditionally.
2. **CustomerAgent (`customer_node`)**: Resolves customers, triggers disambiguation (`clarification_needed`) when multiple matches exist, checks credit limits, and updates ledgers.
3. **InventoryAgent (`inventory_node`)**: Resolves bilingual product aliases (`rice` / `चावल`, `flour` / `आटा`), answers stock queries, blocks overselling, and flags items below threshold.
4. **SalesAgent (`sales_node`)**: Validates quantities, prices, payment methods, and due dates, preparing a confirmable `proposed_action` (never mutating SQLite before user confirmation).
5. **ProcurementAgent (`procurement_node`)**: Scans low-stock items, links suppliers, computes restock quantities and costs from `purchase_price`, and proposes purchase orders.
6. **FinancialAgent (`financial_node`)**: Calculates all financial summaries deterministically from SQLite records and flags unusual expenses (`>= 2x` average expense).
7. **KnowledgeRAGAgent (`rag_node`)**: Queries the local FAISS index and returns source-cited answers.

## 6. Local AI Architecture

- **Local LLM Reasoning**: Powered by **Ollama** (`backend/llm.py`, default `llama3.2:1b`, switchable dynamically via the UI Model Manager to any locally pulled Ollama model such as `qwen2.5-coder:7b`).
- **Deterministic Bilingual Safety Layer**: Critical financial calculations, Devanagari/Hindi number-word parsing (`एक`, `दो`, `पाँच`, `ढाई सौ`, etc.), and missing-field validation run deterministically so small local LLMs never hallucinate figures or customer names.

## 7. Whisper Integration

- **Engine**: `faster-whisper` (CTranslate2 `device="cpu"`, `compute_type="int8"`, `local_files_only=True`) in `backend/voice.py` with `ffmpeg` WAV normalization (`16kHz` mono).
- **Multilingual Models**: Configured strictly for multilingual checkpoints (`tiny`, `base`, `small`, `large-v3-turbo` — English-only `.en` checkpoints are rejected).
- **Offline Recording**: Browser `MediaRecorder` (`LocalWhisperRecorder` in `src/services/speechAdapter.ts`) sends recorded audio blobs to `/api/voice/transcribe` with zero cloud calls.

## 8. Hindi and English Support

- **Language Modes**: `English` (default), `हिंदी` (Hindi), and `Auto Detect` (`backend/language.py`).
- **Script Fidelity**: Hindi voice transcripts render in Devanagari (`\u0900-\u097F`); English transcripts render in Latin script.
- **Local TTS (`backend/tts.py`)**: Uses **Piper ONNX** (`piper-tts` + `onnxruntime`) with locally stored `hi_IN-rohan-medium.onnx` (Hindi) and `en_US-lessac-medium.onnx` (English) voices.
- **Indic-TTS & IndicTrans2 Evaluation**: AI4Bharat `Indic-Parler-TTS` (~2.5 GB PyTorch) and `IndicTrans2` (~800 MB+ `transformers`) were evaluated and deferred in favor of fast CPU-friendly Piper ONNX voices and local Ollama + bilingual retail lexicon.

## 9. RAG Architecture

Implemented in `backend/rag.py`:
1. **Document Ingestion**: Supports `.txt`, `.md`, `.csv`, and `.pdf` (`pypdf`) uploads plus direct text paste, persisted in SQLite `rag_documents`.
2. **Chunking**: Overlapping fixed-size character chunks (`chunk_size=420`, `overlap=60`).
3. **Embeddings**: Local Ollama `nomic-embed-text:latest` (`768`-dim normalized vectors), with deterministic offline character-trigram hash-projection fallback if Ollama is stopped.
4. **Vector Index**: `faiss-cpu` (`faiss.IndexFlatIP` cosine similarity) persisted to `backend/data/rag.faiss` and `backend/data/rag_chunks.json`.
5. **Grounded Retrieval**: Top-k chunks are assembled as numbered context with similarity scores and source citations (`[1]`, `[2]`).

## 10. SQLite and Vector Database

- **SQLite (`backend/db.py`)**: Authoritative transactional store (`businesses`, `products`, `inventory`, `customers`, `suppliers`, `sales`, `sale_items`, `purchases`, `purchase_items`, `expenses`, `transactions`, `payments`, `customer_ledgers`, `supplier_balances`, `invoices`, `invoice_items`, `reminders`, `workflow_history`, `agent_execution_logs`, `audit_records`, `rag_documents`, `sync_queue`) with `PRAGMA foreign_keys = ON`, WAL mode, `BEGIN IMMEDIATE` ACID rollbacks, and `idempotency_key` duplicate prevention.
- **FAISS**: Used strictly for semantic retrieval — never as a replacement for relational financial records.

## 11. Supabase Optional Cloud Synchronisation

- Local workflows never block on Supabase or internet connectivity.
- `SupabaseSyncService` (`backend/sync.py`) detects connectivity (`SUNODESK_OFFLINE=1` supported for offline simulation), maps local tables (`payments` -> `payment_records`), and pushes pending `sync_queue` items idempotently (`Prefer: resolution=merge-duplicates`) when Supabase env vars are configured.
- SQL schema & RLS policies live in `supabase/migrations/001_initial_schema.sql`.

## 12. Installation Instructions

Prerequisites: **Node.js 20+**, **Python 3.11+**, **FFmpeg**, and **Ollama**.

```bash
# 1. Install frontend dependencies
npm install

# 2. Install Python backend dependencies
pip install -r requirements.txt

# 3. Copy environment template
cp .env.example .env
```

## 13. Model Download Instructions

Before disconnecting the internet, pull the local models once (they persist on disk and are never re-downloaded on startup):

```bash
# 1. Pull Ollama local LLM & embedding model
ollama pull llama3.2:1b
ollama pull nomic-embed-text:latest

# 2. Download multilingual faster-whisper checkpoint (e.g. small or base)
python -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8')"

# 3. Piper Hindi & English TTS voices can be downloaded via the in-app
#    Settings -> Offline Model Manager UI, or via POST /api/models/download
```

## 14. Running Instructions

```bash
# Terminal 1: Ensure Ollama daemon is running
ollama serve

# Terminal 2: Start both Vite frontend (http://localhost:5174) and Python FastAPI backend (127.0.0.1:8010)
npm run dev
```

Or start each service independently:

```bash
# Backend only
npm run dev:backend

# Frontend only
npm run dev:web
```

## 15. Testing Instructions

```bash
# TypeScript static type check
npm run lint

# Frontend parser & analytics unit tests (Vitest)
npm test

# Backend offline E2E, LangGraph, SQLite ACID, FAISS RAG, Whisper STT & Piper TTS tests
npm run test:py

# Production frontend bundle check
npm run build
```

## 16. Known Limitations

- **Browser Speech API vs Offline Whisper**: Chrome's built-in `Web Speech API` sends audio to Google servers and fails offline; use the **"Offline Whisper"** mode in SunoDesk for 100% offline transcription.
- **Small Local LLM Arithmetic**: Tiny 1B models (`llama3.2:1b`) can make arithmetic errors on multi-number prompts; SunoDesk prevents this by running all financial calculations deterministically in Python/SQLite.
- **Database Entity Names**: Stored customer and product names remain in their saved script (not auto-translated) to preserve authoritative ledger integrity.
- **Cloud Sync**: Live remote synchronization to Supabase `pgvector` and PostgreSQL requires configuring `.env` with valid Supabase credentials and running `supabase/migrations/001_initial_schema.sql`.

## 17. Screenshots

*Screenshots were not captured in this release environment because headless Chrome remote debugging was unavailable; all frontend routes and backend endpoints were verified via `vite build`, Vitest, Python `unittest`, and live HTTP verification.*
