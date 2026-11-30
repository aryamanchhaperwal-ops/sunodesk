"""
SunoDesk Phase 2 — Local AI Reasoning Engine (Ollama + Deterministic Fallback).
Runs 100% offline against locally hosted Ollama models (no OpenAI/Gemini/Claude dependency).
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx

from backend.language import (
    detect_language,
    normalize_numbers_and_units,
    resolve_response_language,
)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
DEFAULT_OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:1b")
DEFAULT_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text:latest")

HINDI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

WEEKDAYS = {
    "sunday": 6, "sun": 6, "ravivar": 6, "रविवार": 6,
    "monday": 0, "mon": 0, "somvar": 0, "सोमवार": 0,
    "tuesday": 1, "tue": 1, "mangalvar": 1, "मंगलवार": 1,
    "wednesday": 2, "wed": 2, "budhvar": 2, "बुधवार": 2,
    "thursday": 3, "thu": 3, "guruvar": 3, "गुरुवार": 3,
    "friday": 4, "fri": 4, "shukravar": 4, "शुक्रवार": 4,
    "saturday": 5, "sat": 5, "shanivar": 5, "शनिवार": 5,
}

NON_NAME_WORDS = {
    "aaj", "kal", "parso", "today", "yesterday", "tomorrow", "maine", "humne",
    "shop", "store", "record", "add", "sale", "sell", "sold", "purchase",
    "bought", "buy", "expense", "kharcha", "kharch", "payment", "udhaar",
    "udhar", "credit", "cash", "upi", "rupaye", "rupees", "rs", "inr",
    "samaan", "saman", "goods", "item", "items", "ko", "se", "ka", "ke", "ki",
    "diya", "liya", "mila", "becha", "kharida", "kiya", "rahul",
}


class LocalLLMClient:
    def __init__(self, base_url: str = OLLAMA_BASE_URL, model: str = DEFAULT_OLLAMA_MODEL):
        self.base_url = base_url
        self.active_model = model

    def set_model(self, model_name: str) -> None:
        self.active_model = model_name

    def get_status(self) -> Dict[str, Any]:
        try:
            res = httpx.get(f"{self.base_url}/api/tags", timeout=2.5)
            res.raise_for_status()
            models = [m.get("name") for m in res.json().get("models", []) if m.get("name")]
            llm_models = [m for m in models if "embed" not in m.lower()]
            embed_models = [m for m in models if "embed" in m.lower()]
            model_ready = self.active_model in models
            if not model_ready and llm_models:
                self.active_model = llm_models[0]
                model_ready = True
            return {
                "available": True,
                "base_url": self.base_url,
                "active_model": self.active_model if model_ready else None,
                "installed_models": llm_models,
                "embedding_models": embed_models,
                "active_embed_model": DEFAULT_EMBED_MODEL if DEFAULT_EMBED_MODEL in models else (embed_models[0] if embed_models else None),
            }
        except Exception as exc:
            return {
                "available": False,
                "base_url": self.base_url,
                "active_model": None,
                "installed_models": [],
                "embedding_models": [],
                "active_embed_model": None,
                "error": str(exc),
            }

    def generate_json(self, system_prompt: str, user_prompt: str, timeout: float = 25.0) -> Optional[Dict[str, Any]]:
        status = self.get_status()
        if not status.get("available") or not status.get("active_model"):
            return None
        try:
            res = httpx.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": status["active_model"],
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.1},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=timeout,
            )
            res.raise_for_status()
            content = res.json().get("message", {}).get("content", "")
            return json.loads(content)
        except Exception:
            return None

    def generate_text(self, system_prompt: str, user_prompt: str, timeout: float = 25.0) -> Optional[str]:
        status = self.get_status()
        if not status.get("available") or not status.get("active_model"):
            return None
        try:
            res = httpx.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": status["active_model"],
                    "stream": False,
                    "options": {"temperature": 0.2},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=timeout,
            )
            res.raise_for_status()
            return (res.json().get("message", {}).get("content") or "").strip() or None
        except Exception:
            return None


def resolve_due_date(text: str) -> tuple[Optional[str], Optional[str]]:
    lower = text.translate(HINDI_DIGITS).lower()
    today = datetime.now().date()
    if re.search(r"(?:^|[\s,.])(kal|tomorrow|कल)(?=$|[\s,.])", lower) and "today" not in lower:
        return (today + timedelta(days=1)).isoformat(), "Tomorrow"
    if re.search(r"(?:^|[\s,.])(parso|day after tomorrow|परसों)(?=$|[\s,.])", lower):
        return (today + timedelta(days=2)).isoformat(), "In 2 days"
    if re.search(r"(?:^|[\s,.])(next week|agle hafte|अगले हफ्ते)(?=$|[\s,.])", lower):
        return (today + timedelta(days=7)).isoformat(), "Next week"
    for name, wd in WEEKDAYS.items():
        if re.search(rf"(?:^|[\s,.]){re.escape(name)}(?=$|[\s,.])", lower):
            diff = (wd - today.weekday() + 7) % 7
            if diff == 0:
                diff = 7
            return (today + timedelta(days=diff)).isoformat(), name.capitalize()
    return None, None


def extract_amount(text: str) -> Optional[float]:
    norm = normalize_numbers_and_units(text)
    patterns = [
        r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)",
        r"([\d,]+(?:\.\d{1,2})?)\s*(?:rupaye|rupees?|rs\.?|inr|रुपये|रुपए|₹)",
        r"(?:^|[\s,.])(?:for|of|worth|ka|ke|ki|में)\s+(?:₹\s*)?([\d,]+(?:\.\d{1,2})?)(?=$|[\s,.!?])",
    ]
    for pat in patterns:
        m = re.search(pat, norm, re.I)
        if m:
            val = float(m.group(1).replace(",", ""))
            if val > 0:
                return val
    nums = [float(x.replace(",", "")) for x in re.findall(r"\b([\d,]+(?:\.\d{1,2})?)\b", norm)]
    nums = [n for n in nums if n >= 10]
    return max(nums) if nums else None


def extract_items_from_text(text: str, products: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    norm = normalize_numbers_and_units(text).lower()
    items: List[Dict[str, Any]] = []
    # Pattern: "<qty> <unit?> <of/का?> <keyword>" e.g. "2 kg of rice", "2 kg चावल"
    matches = re.findall(
        r"(\d+(?:\.\d+)?)\s*(?:kg|kilo|packets?|packs?|bags?|bottles?|pcs?|pieces?|litres?|liters?)?\s*(?:of\s+|का\s+|की\s+|के\s+)?([a-z\u0900-\u097f]{2,24})",
        norm,
        re.I,
    )
    skip_words = {"rupaye", "rupees", "inr", "days", "din", "रुपये", "रुपए", "को", "का", "के", "की", "में"}
    matched_product_ids = set()

    for qty_str, word in matches:
        w = word.lower()
        if w in skip_words:
            continue
        qty = float(qty_str)
        best_prod = None
        for p in products:
            pname = (p.get("name") or "").lower()
            aliases = [a.strip().lower() for a in (p.get("aliases") or "").split(",") if a.strip()]
            if w in aliases or w in pname:
                best_prod = p
                break
        if best_prod and best_prod["id"] not in matched_product_ids:
            matched_product_ids.add(best_prod["id"])
            items.append(
                {
                    "productId": best_prod["id"],
                    "productName": best_prod["name"],
                    "quantity": qty,
                    "unitPrice": float(best_prod.get("selling_price") or 0),
                }
            )
    return items


def match_products_in_query(text: str, products: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    lower = normalize_numbers_and_units(text).lower()
    matched: List[Dict[str, Any]] = []
    for p in products:
        pname = (p.get("name") or "").lower()
        aliases = [a.strip().lower() for a in (p.get("aliases") or "").split(",") if a.strip()]
        tokens = [t for t in aliases if len(t) >= 2]
        if any(re.search(rf"(?:^|[\s,.]){re.escape(tok)}(?=$|[\s,.!?])", lower) for tok in tokens) or pname in lower:
            matched.append(p)
    return matched


def parse_instruction_deterministic(
    instruction: str,
    customers: List[Dict[str, Any]],
    products: List[Dict[str, Any]],
    selected_language: str = "en",
    whisper_detected_lang: Optional[str] = None,
) -> Dict[str, Any]:
    raw = (instruction or "").strip()
    detected_lang = detect_language(raw, whisper_detected_lang=whisper_detected_lang)
    response_lang = resolve_response_language(selected_language, detected_lang)
    norm = normalize_numbers_and_units(raw)
    lower = norm.lower()

    if not raw:
        return {
            "intent": "clarification_needed",
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
            "clarificationQuestion": (
                "कृपया बोलकर या लिखकर निर्देश दें।" if response_lang == "hi"
                else "Please enter or speak an instruction."
            ),
        }

    # 1. Replenishment / procurement check
    if re.search(
        r"(?:^|[\s,.])(replenish|restock|low stock|purchase list|order stock|reorder|रीस्टॉक|स्टॉक मंगाओ|कम स्टॉक)(?=$|[\s,.!?])",
        lower,
    ) and not extract_amount(raw):
        return {
            "intent": "replenishment_check",
            "raw": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 2. Inventory / Stock level query (e.g. "How much stock of rice is remaining?" / "चावल का कितना स्टॉक बचा है?")
    has_stock_word = bool(re.search(r"(?:^|[\s,.])(stock|inventory|स्टॉक|माल)(?=$|[\s,.!?])", lower))
    has_remaining_q = bool(
        re.search(
            r"(?:^|[\s,.])(how much|remaining|left|available|कितना|कितनी|बचा|बची|है)(?=$|[\s,.!?])",
            lower,
        )
    )
    has_sale_cmd = bool(
        re.search(
            r"(?:^|[\s,.])(record|add|create|sold|sell|purchased|बिक्री|बेचना|बेचने|बेचा|दर्ज|खरीदा|रिकॉर्ड)(?=$|[\s,.!?])",
            lower,
        )
    )
    if has_stock_word and has_remaining_q and not has_sale_cmd:
        return {
            "intent": "inventory_query",
            "raw": raw,
            "matchedProducts": match_products_in_query(raw, products),
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 3. Knowledge / RAG query
    if re.search(
        r"(?:^|[\s,.])(policy|policies|document|uploaded|manual|guideline|credit limit|supplier info|who supplies|नियम|पॉलिसी|दस्तावेज़)(?=$|[\s,.!?])",
        lower,
    ):
        return {
            "intent": "rag_query",
            "raw": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 4. Financial / Analytics query (including Hindi receivables & earnings)
    is_q = raw.endswith("?") or raw.endswith("।") or bool(
        re.search(
            r"(?:^|[\s,.])(how much|what are|what were|what was|which|compare|owe|earn|earned|profit|estimated profit|total sales|expenses|kamai|kitna|kitni|kaun|summarize|summary|कितना|कितनी|कमाई|बकाया|पैसा|कुल बिक्री)(?=$|[\s,.!?])",
            lower,
        )
    )
    if is_q and (not has_sale_cmd or "owe" in lower or "earn" in lower or "बकाया" in lower or "कमाई" in lower):
        return {
            "intent": "financial_query",
            "raw": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 5. Transaction Intent
    amount = extract_amount(raw)
    due_date, due_label = resolve_due_date(raw)
    items = extract_items_from_text(raw, products)

    matched_customers: List[Dict[str, Any]] = []
    hindi_alias = {"राहुल": "rahul", "सुनीता": "sunita", "इमरान": "imran", "मीरा": "meera", "विक्रम": "vikram"}
    norm_for_cust = lower
    for k, v in hindi_alias.items():
        norm_for_cust = norm_for_cust.replace(k, v)

    for c in customers:
        cname = (c.get("name") or "").strip()
        if not cname:
            continue
        first = cname.split()[0].lower()
        if cname.lower() in norm_for_cust or (len(first) >= 3 and re.search(rf"(?:^|[\s,.]){re.escape(first)}(?=$|[\s,.])", norm_for_cust)):
            matched_customers.append(c)

    extracted_customer = None
    if len(matched_customers) == 1:
        extracted_customer = matched_customers[0]["name"]
    elif len(matched_customers) == 0:
        m = re.search(r"\b(?:for|to|from)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b", raw)
        if not m:
            m = re.search(r"(?:^|\s)([A-Za-z\u0900-\u097f]{2,20})\s+(?:ko|se|को|से)(?=$|\s|[,.])", raw, re.I)
        if m and m.group(1).lower() not in NON_NAME_WORDS:
            extracted_customer = m.group(1).strip().title()

    has_credit = bool(
        re.search(r"(?:^|[\s,.])(udhaar|udhar|credit|pending|baaki|tomorrow|kal|aayegi|later|will pay|उधार|आएगी|कल\s+देगा)(?=$|[\s,.!?])", lower)
    ) or bool(due_date)
    has_payment_rec = bool(re.search(r"(?:^|[\s,.])(payment received|received payment|mila|vasool|paid back|मिला|प्राप्त)(?=$|[\s,.!?])", lower))
    has_purchase = bool(re.search(r"(?:^|[\s,.])(purchase of|record a purchase|restock|kharida|खरीदा|खरीद|bought from supplier)(?=$|[\s,.!?])", lower))
    has_expense = bool(re.search(r"(?:^|[\s,.])(expense|spent|kharcha|kharch|bijli|rent|bhada|खर्च|खर्चा)(?=$|[\s,.!?])", lower))
    has_sale = bool(re.search(r"(?:^|[\s,.])(sale|sell|sold|purchased|diya|becha|samaan|दिया|बेचा|बेचना|बेचने|बिक्री)(?=$|[\s,.!?])", lower))

    tx_type = "sale"
    if has_payment_rec:
        tx_type = "payment_received"
    elif has_expense:
        tx_type = "expense"
    elif has_purchase:
        tx_type = "purchase"
    elif has_credit and (has_sale or extracted_customer or matched_customers):
        tx_type = "credit_sale"
    elif has_sale:
        tx_type = "credit_sale" if has_credit else "sale"

    if amount is None and items:
        calc = sum(it["quantity"] * it["unitPrice"] for it in items)
        if calc > 0:
            amount = round(calc, 2)

    payment_method = "upi" if "upi" in lower else ("credit" if tx_type == "credit_sale" else "cash")

    return {
        "intent": "record_transaction",
        "detectedLanguage": detected_lang,
        "responseLanguage": response_lang,
        "transactionType": tx_type,
        "amount": amount,
        "customerName": extracted_customer,
        "matchedCustomers": matched_customers,
        "items": items,
        "paymentMethod": payment_method,
        "paymentStatus": "pending" if tx_type == "credit_sale" else "paid",
        "dueDate": due_date,
        "dueDateLabel": due_label,
        "category": (
            "Credit Sale (Udhaar)" if tx_type == "credit_sale"
            else "Business Purchase" if tx_type == "purchase"
            else "General Expense" if tx_type == "expense"
            else "Payment Received" if tx_type == "payment_received"
            else "Retail Sale"
        ),
        "description": raw,
    }
