"""
SunoDesk Phase 4 — Local AI Reasoning & Unified 10-Category Intent Router.
Runs 100% offline against Ollama with deterministic bilingual rules for
sales, inventory, customers, payments, expenses, procurement, invoices,
financial intelligence, business overview, and RAG assistance.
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
    "diya", "liya", "mila", "becha", "kharida", "kiya", "electricity", "bill",
    "invoice", "customer", "customers", "client", "stock", "inventory", "order",
    "ग्राहक", "ग्राहकों", "दुकान", "सामान", "बिजली", "किराया", "भुगतान", "बिल",
    "इनवॉइस", "स्टॉक", "चावल", "आटा", "चीनी", "नमक", "तेल", "किस", "कौन",
    "मेरा", "मेरे", "इस", "महीने", "खर्च", "खर्चा", "बिक्री", "मुनाफा", "रुपये",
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

    def generate_json(self, system_prompt: str, user_prompt: str, timeout: float = 20.0) -> Optional[Dict[str, Any]]:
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

    def generate_text(self, system_prompt: str, user_prompt: str, timeout: float = 20.0) -> Optional[str]:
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
        r"(?:^|[\s,.])(?:for|of|worth|ka|ke|ki|में|on|at)\s+(?:₹\s*)?([\d,]+(?:\.\d{1,2})?)(?=$|[\s,.!?])",
    ]
    for pat in patterns:
        m = re.search(pat, norm, re.I)
        if m:
            val = float(m.group(1).replace(",", ""))
            if val > 0:
                return val
    # Strip quantity+unit tokens before numeric fallback so "30 kg" isn't mistaken for ₹30
    no_qty_norm = re.sub(
        r"\b[\d,]+(?:\.\d+)?\s*(?:kg|kilo|grams?|g|packets?|packs?|bags?|bottles?|pcs?|pieces?|litres?|liters?)\b",
        " ",
        norm,
        flags=re.I,
    )
    # Exclude 10-digit phone numbers from amounts!
    nums = [
        float(x.replace(",", ""))
        for x in re.findall(r"\b([\d,]+(?:\.\d{1,2})?)\b", no_qty_norm)
        if len(x.replace(",", "")) <= 7
    ]
    nums = [n for n in nums if n >= 10]
    return max(nums) if nums else None


def extract_phone(text: str) -> str:
    m = re.search(r"(?:\+91[\s-]?)?([6-9]\d{9})\b", text.replace(" ", ""))
    if m:
        return f"+91 {m.group(1)[:5]} {m.group(1)[5:]}"
    m2 = re.search(r"\b(\d{10})\b", text)
    if m2:
        return m2.group(1)
    return ""


def extract_items_from_text(text: str, products: List[Dict[str, Any]], use_purchase_price: bool = False) -> List[Dict[str, Any]]:
    norm = normalize_numbers_and_units(text).lower()
    items: List[Dict[str, Any]] = []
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
            price = float(best_prod.get("purchase_price" if use_purchase_price else "selling_price") or 0)
            items.append(
                {
                    "productId": best_prod["id"],
                    "productName": best_prod["name"],
                    "quantity": qty,
                    "unitPrice": price,
                    "unitCost": float(best_prod.get("purchase_price") or 0),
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


def _resolve_customers(raw: str, lower: str, customers: List[Dict[str, Any]]) -> tuple[Optional[str], List[Dict[str, Any]]]:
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
        patterns = [
            r"\badd\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+(?:as\s+a\s+customer|to\s+customers?)\b",
            r"\b(?:named|called)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b",
            r"\bcustomer\s+(?:named\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b",
            r"\b(?:for|to|from)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b",
            r"(?:^|\s)([A-Za-z\u0900-\u097f]{2,20})\s+(?:ko|se|ka|की|को|से|का)(?=$|\s|[,.])",
        ]
        for pat in patterns:
            m = re.search(pat, raw)
            if m and m.group(1).lower() not in NON_NAME_WORDS:
                extracted_customer = m.group(1).strip().title()
                break
    return extracted_customer, matched_customers


def _detect_expense_category(lower: str) -> str:
    if any(k in lower for k in ("electricity", "bijli", "light", "बिजली", "मीटर")):
        return "Electricity & Utilities"
    if any(k in lower for k in ("rent", "kiraya", "किराया")):
        return "Shop Rent"
    if any(k in lower for k in ("salary", "wages", "staff", "helper", "वेतन", "सैलरी")):
        return "Staff & Wages"
    if any(k in lower for k in ("tempo", "transport", "delivery", "petrol", "diesel", "bhada", "भाड़ा")):
        return "Transport & Delivery"
    if any(k in lower for k in ("chai", "tea", "snacks", "चाय")):
        return "Refreshments"
    return "General Expense"


def _extract_supplier_name(raw: str, suppliers: List[Dict[str, Any]]) -> Optional[str]:
    lower = raw.lower()
    for s in suppliers:
        if s["name"].lower() in lower:
            return s["name"]
    m = re.search(r"\bfrom\s+([A-Z][A-Za-z\s]{2,35}(?:Suppliers?|Wholesale|Traders|Distributors?))\b", raw)
    if m:
        return m.group(1).strip()
    m2 = re.search(r"([A-Za-z\u0900-\u097f\s]{2,30})\s+(?:से|se)\s+\d+", raw)
    if m2:
        cand = m2.group(1).strip()
        if cand.lower() not in NON_NAME_WORDS:
            return cand
    return None


def parse_instruction_deterministic(
    instruction: str,
    customers: List[Dict[str, Any]],
    products: List[Dict[str, Any]],
    suppliers: Optional[List[Dict[str, Any]]] = None,
    selected_language: str = "auto",
    whisper_detected_lang: Optional[str] = None,
) -> Dict[str, Any]:
    raw = (instruction or "").strip()
    suppliers = suppliers or []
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

    # 1. Business Overview ("Check my shop and tell me what needs attention today")
    if re.search(
        r"(?:check my shop|needs attention|business health|business overview|overall summary|shop status|दुकान की (?:जांच|स्थिति|हालत)|बातों पर ध्यान|ध्यान देना|किस पर ध्यान|आज क्या ध्यान|बिज़नेस रिपोर्ट)",
        lower,
    ):
        return {
            "intent": "business_overview",
            "raw": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 2. Customer Profile Creation ("Add Amit Sharma as a customer. His phone number is 9876543210.")
    if re.search(r"(?:^|[\s,.])(add|create|new|जोड़ो|बनाओ)\b", lower) and re.search(
        r"(?:^|[\s,.])(customer|client|ग्राहक)(?=$|[\s,.!?])", lower
    ):
        cust_name, _ = _resolve_customers(raw, lower, customers)
        if not cust_name:
            for mpat in (
                r"(?:named|called)\s+([A-Za-z\u0900-\u097f]+(?:\s+[A-Za-z\u0900-\u097f]+)?)(?=\s+(?:with|phone|number|mobile|,|$))",
                r"([A-Za-z\u0900-\u097f]+(?:\s+[A-Za-z\u0900-\u097f]+)?)\s+(?:नाम\s+का|को)\s+(?:नया\s+)?ग्राहक",
                r"नया\s+ग्राहक\s+([A-Za-z\u0900-\u097f]+(?:\s+[A-Za-z\u0900-\u097f]+)?)",
            ):
                m = re.search(mpat, raw, re.I)
                if m:
                    cust_name = m.group(1).strip()
                    break
        phone = extract_phone(raw)
        return {
            "intent": "create_customer",
            "customerName": cust_name,
            "phone": phone,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 3. Invoice Generation / Retrieval ("Generate an invoice for Rahul for 2 kg rice")
    if re.search(r"(?:^|[\s,.])(invoice|invoices|bill|receipt|बिल|इनवॉइस|रसीद)(?=$|[\s,.!?])", lower):
        cust_name, matched_custs = _resolve_customers(raw, lower, customers)
        is_retrieve = bool(re.search(r"(?:^|[\s,.])(show|list|get|find|retrieve|view|दिखाओ|बताओ|देखो)(?=$|[\s,.!?])", lower))
        items = extract_items_from_text(raw, products)
        return {
            "intent": "retrieve_invoices" if is_retrieve else "generate_invoice",
            "customerName": cust_name,
            "matchedCustomers": matched_custs,
            "items": items,
            "amount": extract_amount(raw),
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 4. Procurement / Supplier Order ("Order 50 kilograms of rice from Sharma Suppliers" / "Check low stock...")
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

    has_order_from_supplier = bool(
        re.search(r"(?:^|[\s,.])(order|purchase|buy|restock|ऑर्डर|मंगाओ|खरीदो|खरीद|खरीदा)(?=$|[\s,.!?])", lower)
    ) and (bool(_extract_supplier_name(raw, suppliers)) or "supplier" in lower or "सप्लायर" in lower)
    if has_order_from_supplier:
        sup_name = _extract_supplier_name(raw, suppliers)
        items = extract_items_from_text(raw, products, use_purchase_price=True)
        amt = extract_amount(raw)
        if amt is None and items:
            amt = round(sum(it["quantity"] * it["unitCost"] for it in items), 2)
        return {
            "intent": "record_purchase",
            "supplierName": sup_name or "Wholesale Supplier",
            "items": items,
            "amount": amt,
            "description": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 5. Inventory Stock Query vs Inventory Update
    has_stock_word = bool(re.search(r"(?:^|[\s,.])(stock|inventory|स्टॉक|माल)(?=$|[\s,.!?])", lower))
    has_remaining_q = bool(
        re.search(r"(?:^|[\s,.])(how much|remaining|left|available|कितना|कितनी|बचा|बची|है)(?=$|[\s,.!?])", lower)
    )
    has_sale_cmd = bool(
        re.search(r"(?:^|[\s,.])(record|sold|sell|purchased|बिक्री|बेचना|बेचने|बेच|बेचा|दर्ज|रिकॉर्ड)(?=$|[\s,.!?])", lower)
    )
    if has_stock_word and has_remaining_q and not has_sale_cmd:
        return {
            "intent": "inventory_query",
            "raw": raw,
            "matchedProducts": match_products_in_query(raw, products),
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    has_inv_update = has_stock_word and bool(
        re.search(r"(?:^|[\s,.])(add|increase|update|set|adjust|जोड़ो|जोड़ दो|बढ़ाओ|बढ़ा दो|बढ़ा|कम करो|अपडेट|कर दो|सेट)(?=$|[\s,.!?।])", lower)
    ) and not has_sale_cmd
    if has_inv_update:
        items = extract_items_from_text(raw, products)
        matched_prods = match_products_in_query(raw, products)
        norm_text = normalize_numbers_and_units(raw)
        qty_match = re.search(
            r"(\d+(?:\.\d+)?)\s*(?:kg|kilo|packets?|packs?|bags?|bottles?|pcs?|pieces?|litres?|liters?)",
            norm_text,
            re.I,
        )
        first_qty = (
            items[0]["quantity"]
            if items
            else (float(qty_match.group(1)) if qty_match else extract_amount(raw))
        )
        prod_name = (
            items[0]["productName"]
            if items
            else (matched_prods[0]["name"] if matched_prods else None)
        )
        unit = (
            items[0].get("unit")
            if items
            else (matched_prods[0]["unit"] if matched_prods else "pcs")
        )
        is_set_mode = bool(
            re.search(r"(?:^|[\s,.])(to|set|कर दो|सेट)(?=$|[\s,.!?।])", lower)
            and not re.search(r"(?:^|[\s,.])(add|increase|जोड़ो|जोड़|बढ़ाओ|बढ़ा)(?=$|[\s,.!?।])", lower)
        )
        return {
            "intent": "update_inventory",
            "items": items,
            "matchedProducts": matched_prods,
            "productName": prod_name,
            "unit": unit,
            "deltaQuantity": None if is_set_mode else first_qty,
            "stockQuantity": first_qty if is_set_mode else None,
            "updateMode": "set" if is_set_mode else "add",
            "raw": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 6. Knowledge / RAG Query
    if re.search(
        r"(?:^|[\s,.])(policy|policies|document|uploaded|manual|guideline|credit limit|supplier info|who supplies|नियम|पॉलिसी|दस्तावेज़)(?=$|[\s,.!?।])",
        lower,
    ):
        return {
            "intent": "rag_query",
            "raw": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 7. Customer Ledger / Overdue Payments Query
    cust_name, matched_custs = _resolve_customers(raw, lower, customers)
    has_action_verb = bool(
        re.search(r"(?:^|[\s,.])(record|paid|payment|expense|spent|order|buy|purchase|दर्ज करो|दर्ज|बनाओ|भुगतान|खर्च|खर्चा|बिजली)(?=$|[\s,.!?।])", lower)
    )
    if re.search(r"(?:^|[\s,.])(ledger|history|overdue|pending payments|खाता|इतिहास|बकाया ग्राहक|किस ग्राहक|पैसा बाकी)(?=$|[\s,.!?।])", lower) and not extract_amount(raw):
        return {
            "intent": "customer_ledger_query",
            "customerName": cust_name,
            "matchedCustomers": matched_custs,
            "raw": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 8. Financial Intelligence Query (Daily / Weekly / Monthly / Total)
    is_q = raw.endswith("?") or bool(
        re.search(
            r"(?:^|[\s,.])(how much|what are|what were|what was|which|compare|owe|earn|earned|profit|estimated profit|total sales|expenses|monthly|performance|kamai|kitna|kitni|kaun|summarize|summary|कितना|कितनी|कमाई|कुल बिक्री|महीने|मासिक|प्रदर्शन|मुनाफा)(?=$|[\s,.!?।])",
            lower,
        )
    )
    if is_q and (not has_sale_cmd and not has_action_verb or any(w in lower for w in ("owe", "earn", "profit", "monthly", "मुनाफा", "कमाई", "महीने"))):
        return {
            "intent": "financial_query",
            "raw": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    # 9. Payment / Expense / Purchase / Sale Transaction Intents
    amount = extract_amount(raw)
    due_date, due_label = resolve_due_date(raw)
    items = extract_items_from_text(raw, products)

    has_payment_rec = bool(
        re.search(r"(?:^|[\s,.])(payment|paid|received payment|mila|vasool|chukaya|भुगतान|मिला|प्राप्त|पेमेंट)(?=$|[\s,.!?])", lower)
    ) and not re.search(r"(?:^|[\s,.])(will pay|tomorrow|friday|kal|आएगी|उधार|udhaar|udhar|credit)(?=$|[\s,.!?])", lower)
    has_expense = bool(
        re.search(r"(?:^|[\s,.])(expense|spent|spend|kharcha|kharch|bijli|electricity|rent|salary|bhada|खर्च|खर्चा|बिजली|किराया)(?=$|[\s,.!?])", lower)
    )
    has_purchase = bool(
        re.search(r"(?:^|[\s,.])(purchase of|record a purchase|restock|kharida|खरीदा|खरीद)(?=$|[\s,.!?])", lower)
    )
    has_credit = bool(
        re.search(r"(?:^|[\s,.])(udhaar|udhar|credit|pending|baaki|tomorrow|kal|aayegi|later|will pay|उधार|आएगी|कल\s+देगा)(?=$|[\s,.!?])", lower)
    ) or bool(due_date)
    has_sale = bool(
        re.search(r"(?:^|[\s,.])(sale|sell|sold|purchased|diya|becha|samaan|दिया|बेचा|बेचना|बेचने|बेच|बिक्री)(?=$|[\s,.!?])", lower)
    )

    if has_payment_rec and not has_sale:
        return {
            "intent": "record_payment",
            "transactionType": "payment_received",
            "amount": amount,
            "customerName": cust_name,
            "matchedCustomers": matched_custs,
            "paymentMethod": "upi" if "upi" in lower else "cash",
            "description": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    if has_expense and not has_sale:
        return {
            "intent": "record_expense",
            "transactionType": "expense",
            "amount": amount,
            "category": _detect_expense_category(lower),
            "paymentMethod": "upi" if "upi" in lower else "cash",
            "description": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    if has_purchase and not has_sale:
        return {
            "intent": "record_purchase",
            "transactionType": "purchase",
            "amount": amount,
            "supplierName": _extract_supplier_name(raw, suppliers) or "Wholesale Supplier",
            "items": extract_items_from_text(raw, products, use_purchase_price=True),
            "description": raw,
            "detectedLanguage": detected_lang,
            "responseLanguage": response_lang,
        }

    tx_type = "credit_sale" if (has_credit and (has_sale or cust_name or matched_custs)) else "sale"
    if amount is None and items:
        calc = sum(it["quantity"] * it["unitPrice"] for it in items)
        if calc > 0:
            amount = round(calc, 2)

    payment_method = "upi" if "upi" in lower else ("credit" if tx_type == "credit_sale" else "cash")
    wants_invoice = bool(re.search(r"(?:^|[\s,.])(with invoice|generate invoice|receipt|बिल|रसीद)(?=$|[\s,.!?])", lower))

    return {
        "intent": "record_sale",
        "transactionType": tx_type,
        "amount": amount,
        "customerName": cust_name,
        "matchedCustomers": matched_custs,
        "items": items,
        "paymentMethod": payment_method,
        "paymentStatus": "pending" if tx_type == "credit_sale" else "paid",
        "dueDate": due_date,
        "dueDateLabel": due_label,
        "generateInvoice": wants_invoice,
        "category": "Credit Sale (Udhaar)" if tx_type == "credit_sale" else "Retail Sale",
        "description": raw,
        "detectedLanguage": detected_lang,
        "responseLanguage": response_lang,
    }
