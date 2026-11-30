"""
SunoDesk Phase 2 — Offline FAISS Vector Database & RAG Engine.
Uses FAISS (IndexFlatIP cosine similarity) stored locally on disk + Ollama `nomic-embed-text:latest`
embeddings (with deterministic offline hash-projection fallback if Ollama is stopped).
Retrieves strictly from SQLite-derived records and uploaded business documents.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import faiss
import httpx
import numpy as np

from backend.db import DATA_DIR, Database
from backend.llm import DEFAULT_EMBED_MODEL, OLLAMA_BASE_URL, LocalLLMClient

RAG_INDEX_PATH = DATA_DIR / "rag.faiss"
RAG_META_PATH = DATA_DIR / "rag_chunks.json"
EMBED_DIM = 768


def chunk_text(text: str, chunk_size: int = 420, overlap: int = 60) -> List[str]:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]
    chunks: List[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        chunks.append(cleaned[start:end].strip())
        if end >= len(cleaned):
            break
        start = max(0, end - overlap)
    return chunks


def _deterministic_hash_embed(text: str, dim: int = EMBED_DIM) -> np.ndarray:
    """Offline character-trigram + word-token projection fallback when Ollama embeddings are unavailable."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = re.findall(r"[a-z0-9\u0900-\u097f]+", text.lower())
    grams: List[str] = list(tokens)
    for tok in tokens:
        if len(tok) >= 3:
            grams.extend(tok[i : i + 3] for i in range(len(tok) - 2))
    for g in grams:
        digest = hashlib.blake2b(g.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


class OfflineRAGStore:
    def __init__(self, db: Database, llm: LocalLLMClient):
        self.db = db
        self.llm = llm
        self.chunks: List[Dict[str, Any]] = []
        self.index: Optional[faiss.IndexFlatIP] = None
        self.embedding_engine: str = "uninitialized"
        self.uploaded_docs: List[Dict[str, str]] = [
            {
                "id": "policy-credit",
                "source_type": "policy",
                "title": "Store Credit & Procurement Policy",
                "text": (
                    "Sharma Kirana Store Policies: Retail customers have a default credit (udhaar) limit of ₹25,000. "
                    "Credit sales should have an agreed payment due date within 7 days. "
                    "Inventory replenishment is triggered automatically whenever stock falls at or below low_stock_threshold. "
                    "All sales and purchases require owner confirmation before updating SQLite ledgers."
                ),
            }
        ]
        self._load_or_build()

    def _embed_texts(self, texts: List[str]) -> tuple[np.ndarray, str]:
        if not texts:
            return np.zeros((0, EMBED_DIM), dtype=np.float32), "none"

        status = self.llm.get_status()
        embed_model = status.get("active_embed_model") or DEFAULT_EMBED_MODEL
        if status.get("available") and embed_model:
            vectors: List[np.ndarray] = []
            try:
                with httpx.Client(timeout=20.0) as client:
                    for txt in texts:
                        res = client.post(
                            f"{OLLAMA_BASE_URL}/api/embeddings",
                            json={"model": embed_model, "prompt": txt},
                        )
                        res.raise_for_status()
                        emb = np.array(res.json()["embedding"], dtype=np.float32)
                        norm = float(np.linalg.norm(emb))
                        if norm > 0:
                            emb /= norm
                        vectors.append(emb)
                return np.vstack(vectors), f"ollama:{embed_model}"
            except Exception:
                pass

        # Deterministic offline fallback (only if Ollama embedding service is stopped)
        vecs = np.vstack([_deterministic_hash_embed(t) for t in texts])
        return vecs, "offline-hash-projection"

    def _collect_business_documents(self) -> List[Dict[str, str]]:
        snap = self.db.get_snapshot()
        docs: List[Dict[str, str]] = list(self.uploaded_docs)
        seen_ids = {d["id"] for d in docs}
        for persisted in self.db.get_persisted_rag_documents():
            if persisted["id"] not in seen_ids and persisted.get("text"):
                docs.append(
                    {
                        "id": persisted["id"],
                        "source_type": persisted["source_type"],
                        "title": persisted["title"],
                        "text": persisted["text"],
                    }
                )

        # Products catalogue
        prod_lines = []
        for p in snap["products"]:
            status = "LOW STOCK" if p["stock_quantity"] <= p["low_stock_threshold"] else "IN STOCK"
            prod_lines.append(
                f"Product {p['name']} (SKU {p.get('sku')}, Category {p['category']}): "
                f"Stock {p['stock_quantity']} {p['unit']} ({status}, threshold {p['low_stock_threshold']}), "
                f"Purchase Price ₹{p['purchase_price']}, Selling Price ₹{p['selling_price']}."
            )
        if prod_lines:
            docs.append({"id": "cat-products", "source_type": "product_catalogue", "title": "Product Catalogue & Inventory", "text": " ".join(prod_lines)})

        # Suppliers
        sup_lines = [
            f"Supplier {s['name']} ({s['category']}): Phone {s['phone']}, Address {s.get('address')}, "
            f"Payable Balance ₹{s['outstanding_balance']}. Notes: {s.get('notes', '')}"
            for s in snap.get("suppliers", [])
        ]
        if sup_lines:
            docs.append({"id": "cat-suppliers", "source_type": "supplier_record", "title": "Supplier Directory & Balances", "text": " ".join(sup_lines)})

        # Customers
        cust_lines = [
            f"Customer {c['name']}: Phone {c.get('phone')}, Pending Udhaar ₹{c['outstanding_balance']}, "
            f"Next Due {c.get('next_due_date') or 'None'}. Notes: {c.get('notes') or ''}"
            for c in snap["customers"]
        ]
        if cust_lines:
            docs.append({"id": "cat-customers", "source_type": "customer_record", "title": "Customer Profiles & Credit Balances", "text": " ".join(cust_lines)})

        # Recent Transactions
        txn_lines = [
            f"Transaction {t['transaction_date'][:10]} [{t['type']}]: {t['description']} for ₹{t['amount']} "
            f"(Status: {t['payment_status']}, Customer: {t.get('customer_name') or 'Walk-in'})."
            for t in snap["transactions"][:30]
        ]
        if txn_lines:
            docs.append({"id": "cat-txns", "source_type": "transaction_history", "title": "Historical Transactions", "text": " ".join(txn_lines)})

        # Purchases
        pur_lines = [
            f"Purchase from {p['supplier_name']} on {p['created_at'][:10]}: ₹{p['total_amount']} ({p['payment_status']}). {p.get('notes') or ''}"
            for p in snap.get("purchases", [])
        ]
        if pur_lines:
            docs.append({"id": "cat-purchases", "source_type": "purchase_history", "title": "Purchase History", "text": " ".join(pur_lines)})

        return docs

    def rebuild_index(self) -> Dict[str, Any]:
        docs = self._collect_business_documents()
        all_chunks: List[Dict[str, Any]] = []
        for doc in docs:
            for idx, piece in enumerate(chunk_text(doc["text"])):
                all_chunks.append(
                    {
                        "chunk_id": f"{doc['id']}#{idx}",
                        "source_type": doc["source_type"],
                        "title": doc["title"],
                        "text": piece,
                    }
                )

        if not all_chunks:
            self.chunks = []
            self.index = faiss.IndexFlatIP(EMBED_DIM)
            return {"chunks": 0, "embedding_engine": "none"}

        vectors, engine = self._embed_texts([c["text"] for c in all_chunks])
        dim = vectors.shape[1]
        index = faiss.IndexFlatIP(dim)
        index.add(vectors)

        self.chunks = all_chunks
        self.index = index
        self.embedding_engine = engine

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        faiss.write_index(index, str(RAG_INDEX_PATH))
        RAG_META_PATH.write_text(
            json.dumps({"embedding_engine": engine, "chunks": all_chunks}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {"chunks": len(all_chunks), "embedding_engine": engine}

    def _load_or_build(self) -> None:
        if RAG_INDEX_PATH.exists() and RAG_META_PATH.exists():
            try:
                meta = json.loads(RAG_META_PATH.read_text(encoding="utf-8"))
                self.chunks = meta.get("chunks", [])
                self.embedding_engine = meta.get("embedding_engine", "unknown")
                self.index = faiss.read_index(str(RAG_INDEX_PATH))
                if self.index.ntotal == len(self.chunks) and len(self.chunks) > 0:
                    return
            except Exception:
                pass
        self.rebuild_index()

    def ingest_document(self, title: str, content: str, source_type: str = "uploaded_document") -> Dict[str, Any]:
        chunks = chunk_text(content)
        if not chunks:
            raise ValueError("Uploaded document contains no extractable text.")
        doc_id = self.db.register_rag_document(title, source_type, len(chunks), content)
        self.uploaded_docs.append(
            {
                "id": doc_id,
                "source_type": source_type,
                "title": title,
                "text": content,
            }
        )
        stats = self.rebuild_index()
        return {"document_id": doc_id, "title": title, "chunks_indexed": len(chunks), **stats}

    def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        if not self.index or self.index.ntotal == 0 or not self.chunks:
            return []

        q_vec, q_engine = self._embed_texts([query])
        # If stored index used a different engine or dim mismatch, rebuild on the fly
        if q_vec.shape[1] != self.index.d or (
            self.embedding_engine.startswith("ollama:") != q_engine.startswith("ollama:")
        ):
            self.rebuild_index()
            q_vec, _ = self._embed_texts([query])

        k = min(top_k, len(self.chunks))
        scores, indices = self.index.search(q_vec, k)
        results: List[Dict[str, Any]] = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self.chunks):
                continue
            chunk = self.chunks[idx]
            results.append(
                {
                    "chunk_id": chunk["chunk_id"],
                    "source_type": chunk["source_type"],
                    "title": chunk["title"],
                    "snippet": chunk["text"],
                    "score": round(float(score), 4),
                }
            )
        return results

    def answer_query(self, query: str, top_k: int = 4, response_language: str = "en") -> Dict[str, Any]:
        hits = self.search(query, top_k=top_k)
        if not hits:
            return {
                "answer": (
                    "स्थानीय नॉलेज बेस में कोई मेल खाने वाला रिकॉर्ड नहीं मिला।"
                    if response_language == "hi"
                    else "No matching business records or documents were found in the local knowledge base."
                ),
                "sources": [],
                "embedding_engine": self.embedding_engine,
                "llm_used": False,
            }

        context_block = "\n\n".join(
            f"[{i+1}] ({h['source_type']} — {h['title']}): {h['snippet']}" for i, h in enumerate(hits)
        )
        lang_instruction = (
            "Respond strictly in Hindi (Devanagari script)."
            if response_language == "hi"
            else "Respond strictly in English."
        )
        system_prompt = (
            "You are SunoDesk's grounded offline business assistant. "
            f"{lang_instruction} "
            "Answer concisely using ONLY the retrieved context below. "
            "Cite source numbers like [1], [2]. Never invent numbers, prices, or customer balances."
        )
        user_prompt = f"Context:\n{context_block}\n\nQuestion: {query}"
        llm_answer = self.llm.generate_text(system_prompt, user_prompt)

        if llm_answer:
            return {
                "answer": llm_answer,
                "sources": hits,
                "embedding_engine": self.embedding_engine,
                "llm_used": True,
            }

        # Deterministic grounded synthesis when Ollama LLM is offline
        top_snippets = " | ".join(f"[{i+1}] {h['title']}: {h['snippet'][:180]}" for i, h in enumerate(hits[:3]))
        return {
            "answer": f"Retrieved from local FAISS knowledge base ({self.embedding_engine}): {top_snippets}",
            "sources": hits,
            "embedding_engine": self.embedding_engine,
            "llm_used": False,
        }

    def get_status(self) -> Dict[str, Any]:
        return {
            "vector_db": "FAISS (IndexFlatIP)",
            "index_path": str(RAG_INDEX_PATH),
            "indexed_chunks": len(self.chunks),
            "embedding_engine": self.embedding_engine,
        }
