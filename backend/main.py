"""
SunoDesk Phase 2 — FastAPI Local-First Vertical AI Automation Server.
Serves SQLite transactional workflows, LangGraph multi-agent orchestration,
FAISS offline RAG, faster-whisper local speech recognition, and optional Supabase sync.
"""

from __future__ import annotations

import io
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel

from backend.db import Database, now_iso
from backend.graph import SunoDeskOrchestrator
from backend.llm import LocalLLMClient, parse_instruction_deterministic
from backend.models_manager import ModelManager
from backend.rag import OfflineRAGStore
from backend.sync import SupabaseSyncService
from backend.tts import LocalTTSEngine
from backend.voice import LocalWhisperEngine

load_dotenv()

db = Database()
llm = LocalLLMClient()
rag = OfflineRAGStore(db, llm)
orchestrator = SunoDeskOrchestrator(db, llm, rag)
whisper_engine = LocalWhisperEngine()
tts_engine = LocalTTSEngine()
model_manager = ModelManager(whisper_engine, tts_engine, llm)
sync_service = SupabaseSyncService(db)

app = FastAPI(title="SunoDesk Phase 3 Bilingual Offline AI Engine", version="3.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class OrchestrateRequest(BaseModel):
    instruction: str
    language: str = "auto"
    selected_customer_id: Optional[str] = None
    whisper_detected_lang: Optional[str] = None


class ConfirmWorkflowRequest(BaseModel):
    edited_payload: Optional[Dict[str, Any]] = None


class TTSSpeakRequest(BaseModel):
    text: str
    language: str = "en"


class ModelDownloadRequest(BaseModel):
    kind: str
    model_id: str


class RagQueryRequest(BaseModel):
    query: str
    top_k: int = 4


class RagTextUploadRequest(BaseModel):
    title: str
    content: str
    source_type: str = "business_document"


class ModelSwitchRequest(BaseModel):
    model: str


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "ok": True,
        "service": "sunodesk-phase3-bilingual-local",
        "sqlite": {"db_path": str(db.db_path), "ready": True},
        "ollama": llm.get_status(),
        "rag": rag.get_status(),
        "whisper": whisper_engine.get_status(),
        "tts": tts_engine.get_status(),
        "sync": sync_service.get_status(),
    }


@app.get("/api/snapshot")
def get_snapshot() -> Dict[str, Any]:
    return db.get_snapshot()


@app.get("/api/workflows")
def get_workflows(limit: int = 25) -> Dict[str, Any]:
    return db.get_workflow_overview(limit=limit)


@app.post("/api/orchestrate")
def orchestrate(req: OrchestrateRequest) -> Dict[str, Any]:
    return orchestrator.run_instruction(
        instruction=req.instruction,
        language=req.language,
        selected_customer_id=req.selected_customer_id,
        whisper_detected_lang=req.whisper_detected_lang,
    )


@app.post("/api/workflows/{workflow_id}/confirm")
def confirm_workflow(workflow_id: str, req: Optional[ConfirmWorkflowRequest] = None) -> Dict[str, Any]:
    try:
        res = orchestrator.confirm_workflow(
            workflow_id=workflow_id,
            edited_payload=req.edited_payload if req else None,
        )
        return {**res, "snapshot": db.get_snapshot()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/workflows/{workflow_id}/reject")
def reject_workflow(workflow_id: str) -> Dict[str, Any]:
    with db.transaction() as conn:
        conn.execute(
            "UPDATE workflow_history SET status = 'rejected', updated_at = ? WHERE id = ?",
            (now_iso(), workflow_id),
        )
    return {"ok": True, "workflow_id": workflow_id, "status": "rejected"}


@app.post("/api/procurement/replenish")
def trigger_replenishment() -> Dict[str, Any]:
    return orchestrator.run_instruction(
        instruction="Check low stock and prepare replenishment purchase list",
        language="en-IN",
    )


@app.post("/api/transactions")
def create_transaction(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        res = db.execute_transaction_workflow(payload)
        rag.rebuild_index()
        return {"ok": True, **res, "snapshot": db.get_snapshot()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/customers")
def save_customer(payload: Dict[str, Any]) -> Dict[str, Any]:
    cid = db.upsert_customer(payload)
    rag.rebuild_index()
    return {"ok": True, "id": cid, "snapshot": db.get_snapshot()}


@app.post("/api/products")
def save_product(payload: Dict[str, Any]) -> Dict[str, Any]:
    pid = db.upsert_product(payload)
    rag.rebuild_index()
    return {"ok": True, "id": pid, "snapshot": db.get_snapshot()}


@app.delete("/api/products/{product_id}")
def delete_product(product_id: str) -> Dict[str, Any]:
    db.delete_product(product_id)
    rag.rebuild_index()
    return {"ok": True, "snapshot": db.get_snapshot()}


@app.post("/api/invoices")
def create_invoice(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        inv_id = db.create_invoice(payload)
        rag.rebuild_index()
        return {"ok": True, "id": inv_id, "snapshot": db.get_snapshot()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/payments/{payment_id}/settle")
def settle_payment(payment_id: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    try:
        method = (payload or {}).get("method", "upi")
        db.settle_payment(payment_id, method=method)
        rag.rebuild_index()
        return {"ok": True, "snapshot": db.get_snapshot()}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.patch("/api/business")
def update_business(payload: Dict[str, Any]) -> Dict[str, Any]:
    db.update_business(payload)
    return {"ok": True, "snapshot": db.get_snapshot()}


@app.post("/api/demo/reset")
def reset_demo() -> Dict[str, Any]:
    db.reset_demo_database()
    rag.rebuild_index()
    return {"ok": True, "snapshot": db.get_snapshot()}


# ------------------------------------------------------------------
# RAG Endpoints
# ------------------------------------------------------------------
@app.post("/api/rag/query")
def rag_query(req: RagQueryRequest) -> Dict[str, Any]:
    return rag.answer_query(req.query, top_k=req.top_k)


@app.post("/api/rag/ingest-text")
def rag_ingest_text(req: RagTextUploadRequest) -> Dict[str, Any]:
    try:
        return rag.ingest_document(req.title, req.content, source_type=req.source_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/rag/upload")
async def rag_upload_file(file: UploadFile = File(...), title: Optional[str] = Form(None)) -> Dict[str, Any]:
    raw_bytes = await file.read()
    fname = file.filename or "document.txt"
    doc_title = title or fname

    text = ""
    if fname.lower().endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw_bytes))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        text = raw_bytes.decode("utf-8", errors="ignore")

    if not text.strip():
        raise HTTPException(status_code=400, detail="Could not extract readable text from uploaded file.")
    return rag.ingest_document(doc_title, text, source_type="uploaded_file")


@app.post("/api/rag/rebuild")
def rag_rebuild() -> Dict[str, Any]:
    return rag.rebuild_index()


# ------------------------------------------------------------------
# Local Voice (faster-whisper), Local TTS (Piper), & Model Manager
# ------------------------------------------------------------------
@app.post("/api/voice/transcribe")
async def voice_transcribe(
    audio: UploadFile = File(...),
    language: str = Form("auto"),
) -> Dict[str, Any]:
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio payload.")
    try:
        return whisper_engine.transcribe_bytes(
            audio_bytes=audio_bytes,
            filename=audio.filename or "recording.webm",
            language_hint=language,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/tts/speak")
def tts_speak(req: TTSSpeakRequest) -> Response:
    try:
        wav_bytes = tts_engine.synthesize_wav(req.text, language=req.language)
        return Response(content=wav_bytes, media_type="audio/wav")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/models/status")
def models_status() -> Dict[str, Any]:
    return model_manager.get_full_status()


@app.post("/api/models/download")
def models_download(req: ModelDownloadRequest) -> Dict[str, Any]:
    try:
        return model_manager.start_download(req.kind, req.model_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/models/whisper/select")
def select_whisper_model(req: ModelSwitchRequest) -> Dict[str, Any]:
    try:
        whisper_engine.set_model(req.model)
        return whisper_engine.get_status()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/llm/model")
def switch_llm_model(req: ModelSwitchRequest) -> Dict[str, Any]:
    llm.set_model(req.model)
    return llm.get_status()


@app.post("/api/sync/run")
def run_sync(payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return sync_service.run_sync(auth_token=(payload or {}).get("auth_token"))


# ------------------------------------------------------------------
# Backwards-compatible Phase 1 routes (/api/parse-voice, /api/assistant)
# ------------------------------------------------------------------
@app.post("/api/parse-voice")
def legacy_parse_voice(body: Dict[str, Any]) -> Dict[str, Any]:
    transcript = body.get("transcript", "")
    snap = db.get_snapshot()
    parsed = parse_instruction_deterministic(transcript, snap["customers"], snap["products"], suppliers=snap.get("suppliers", []))
    tx_type = parsed.get("transactionType", "sale")
    return {
        "intent": "analytics_query" if parsed.get("intent") in ("financial_query", "rag_query") else "record_transaction",
        "transactionType": tx_type,
        "amount": parsed.get("amount"),
        "customerName": parsed.get("customerName"),
        "productName": (parsed.get("items") or [{}])[0].get("productName"),
        "quantity": (parsed.get("items") or [{}])[0].get("quantity", 1),
        "category": parsed.get("category", "General"),
        "description": parsed.get("description", transcript),
        "paymentStatus": parsed.get("paymentStatus", "paid"),
        "dueDate": parsed.get("dueDate"),
        "dueDateLabel": parsed.get("dueDateLabel"),
        "missingFields": ["amount"] if parsed.get("amount") is None and parsed.get("intent") == "record_transaction" else [],
        "clarificationQuestion": None,
        "confidence": 0.9,
        "engine": "llm" if llm.get_status().get("available") else "deterministic",
        "summaryHindi": parsed.get("description", ""),
        "summaryEnglish": parsed.get("description", ""),
    }


@app.post("/api/assistant")
def legacy_assistant(body: Dict[str, Any]) -> Dict[str, Any]:
    q = body.get("question", "")
    res = orchestrator.run_instruction(q, language=body.get("language", "en-IN"))
    return {
        "text": res.get("final_response", ""),
        "metricsUsed": res.get("metrics_used", []),
        "engine": "llm" if llm.get_status().get("available") else "deterministic",
    }
