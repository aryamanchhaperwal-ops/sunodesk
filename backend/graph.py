"""
SunoDesk Phase 4 — Unified Autonomous Voice-First LangGraph Orchestration Engine.
Coordinates all specialized business agents through a typed StateGraph,
validated BusinessTools (SQLite atomic writes), checkpointer persistence,
bilingual Hindi/English response generation, confirmation gates, and audit logging.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from backend.db import Database, new_id, today_ymd
from backend.language import bilingually_format
from backend.llm import LocalLLMClient, parse_instruction_deterministic
from backend.rag import OfflineRAGStore
from backend.tools import BusinessTools


class AgentState(TypedDict, total=False):
    workflow_id: str
    thread_id: str
    business_id: str
    instruction: str
    language: str
    whisper_detected_lang: Optional[str]
    detected_language: str
    response_language: str
    selected_customer_id: Optional[str]
    intent: str
    parsed: Dict[str, Any]
    customer_context: Dict[str, Any]
    inventory_context: Dict[str, Any]
    proposed_action: Optional[Dict[str, Any]]
    status: str  # awaiting_confirmation | clarification_needed | answered | failed
    final_response: str
    clarification_question: Optional[str]
    disambiguation_options: List[Dict[str, Any]]
    metrics_used: List[Dict[str, str]]
    rag_sources: List[Dict[str, Any]]
    active_agents: List[str]
    agent_logs: List[Dict[str, Any]]


def _log_step(
    state: AgentState,
    agent_name: str,
    step_name: str,
    start_ts: float,
    input_summary: str,
    output_summary: str,
    status: str = "ok",
) -> None:
    duration_ms = int((time.perf_counter() - start_ts) * 1000)
    agents = state.setdefault("active_agents", [])
    if agent_name not in agents:
        agents.append(agent_name)
    state.setdefault("agent_logs", []).append(
        {
            "agent_name": agent_name,
            "step_name": step_name,
            "status": status,
            "input_summary": input_summary[:200],
            "output_summary": output_summary[:260],
            "duration_ms": duration_ms,
        }
    )


class SunoDeskOrchestrator:
    def __init__(self, db: Database, llm: LocalLLMClient, rag: OfflineRAGStore):
        self.db = db
        self.llm = llm
        self.rag = rag
        self.tools = BusinessTools(db)
        self.checkpointer = MemorySaver()
        self.graph = self._build_graph()

    # ------------------------------------------------------------------
    # Node 1: Supervisor Agent (Unified 10-Category Intent Router)
    # ------------------------------------------------------------------
    def supervisor_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        snap = self.db.get_snapshot()
        customers = snap["customers"]
        products = snap["products"]
        suppliers = snap.get("suppliers", [])
        instruction = state["instruction"]

        det = parse_instruction_deterministic(
            instruction,
            customers,
            products,
            suppliers=suppliers,
            selected_language=state.get("language", "auto"),
            whisper_detected_lang=state.get("whisper_detected_lang"),
        )
        detected_lang = det.get("detectedLanguage", "en")
        response_lang = det.get("responseLanguage", "en")
        state["detected_language"] = detected_lang
        state["response_language"] = response_lang

        # Optional local LLM enrichment only when deterministic parse flagged clarification_needed
        llm_status = self.llm.get_status()
        llm_used = False
        if llm_status.get("available") and det.get("intent") in ("record_sale", "record_expense", "record_purchase", "clarification_needed"):
            if det.get("amount") is None:
                cust_names = ", ".join(c["name"] for c in customers[:15])
                prod_names = ", ".join(p["name"] for p in products[:15])
                sys_p = (
                    "Extract structured JSON from this Indian retail voice command. "
                    f"Customers: {cust_names}. Products: {prod_names}. "
                    'Keys: intent ("record_sale"|"record_expense"|"record_purchase"|"record_payment"|"financial_query"|"rag_query"), '
                    "amount (number or null), customerName (string or null)."
                )
                llm_json = self.llm.generate_json(sys_p, instruction, timeout=8.0)
                if isinstance(llm_json, dict) and llm_json.get("intent"):
                    llm_used = True
                    if det.get("amount") is None and isinstance(llm_json.get("amount"), (int, float)):
                        det["amount"] = float(llm_json["amount"])
                    if not det.get("customerName") and isinstance(llm_json.get("customerName"), str):
                        cand = llm_json["customerName"].strip()
                        first_tok = cand.split()[0].lower() if cand else ""
                        if first_tok and len(first_tok) >= 3 and first_tok in instruction.lower():
                            det["customerName"] = cand

        intent = det.get("intent", "clarification_needed")
        state["intent"] = intent
        state["parsed"] = det
        state["business_id"] = snap["business"]["id"]

        if intent == "clarification_needed":
            state["status"] = "clarification_needed"
            q_text = bilingually_format(
                response_lang,
                det.get("clarificationQuestionEn") or "Could you clarify which business action, customer, product, or amount you want?",
                det.get("clarificationQuestionHi") or "कृपया स्पष्ट करें कि आप कौन-सा व्यापार कार्य, ग्राहक, उत्पाद या राशि दर्ज करना चाहते हैं?",
            )
            state["clarification_question"] = q_text
            state["final_response"] = q_text
            _log_step(
                state,
                "SupervisorAgent",
                "clarification_required",
                t0,
                instruction,
                f"intent=clarification_needed, lang={response_lang}",
                status="clarification_needed",
            )
            return state

        _log_step(
            state,
            "SupervisorAgent",
            "unified_intent_routing",
            t0,
            instruction,
            f"intent={intent}, detected={detected_lang}, response={response_lang}, llm={llm_used}",
        )
        return state

    # ------------------------------------------------------------------
    # Node 2: Customer & Relationship Agent
    # ------------------------------------------------------------------
    def customer_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        snap = self.db.get_snapshot()
        customers = snap["customers"]
        parsed = state.get("parsed", {})
        intent = state.get("intent")
        lang = state.get("response_language", "en")

        # 2A. Create new customer profile (low-risk reversible profile action)
        if intent == "create_customer":
            cust_name = (parsed.get("customerName") or "").strip()
            phone = (parsed.get("phone") or "").strip()
            if not cust_name:
                state["status"] = "clarification_needed"
                q = bilingually_format(
                    lang,
                    "Please say the new customer's full name (and optionally their 10-digit phone number).",
                    "कृपया नए ग्राहक का पूरा नाम (और चाहें तो 10 अंकों का फोन नंबर) बताएं।",
                )
                state["clarification_question"] = q
                state["final_response"] = q
                _log_step(state, "CustomerAgent", "validate_new_customer", t0, state["instruction"], "Missing customer name", status="clarification_needed")
                return state

            res = self.tools.create_customer(name=cust_name, phone=phone, workflow_id=state.get("workflow_id"))
            self.rag.rebuild_index()
            created = res.get("created", True)
            phone_show = res.get("phone") or "—"
            state["status"] = "answered"
            state["metrics_used"] = [
                {"label": "ग्राहक" if lang == "hi" else "Customer", "value": res["name"]},
                {"label": "फोन" if lang == "hi" else "Phone", "value": phone_show},
            ]
            if created:
                phone_en = f" (Phone: {res['phone']})" if res.get("phone") else ""
                phone_hi = f" (फोन: {res['phone']})" if res.get("phone") else ""
                state["final_response"] = bilingually_format(
                    lang,
                    f"Added new customer '{res['name']}'{phone_en} to the customer ledger.",
                    f"नया ग्राहक '{res['name']}'{phone_hi} सफलतापूर्वक जोड़ दिया गया है।",
                )
            else:
                phone_en = f" (Phone: {res['phone']})" if res.get("phone") else ""
                phone_hi = f" (फोन: {res['phone']})" if res.get("phone") else ""
                state["final_response"] = bilingually_format(
                    lang,
                    f"Updated customer '{res['name']}'{phone_en}.",
                    f"ग्राहक '{res['name']}'{phone_hi} का विवरण अपडेट कर दिया गया है।",
                )
            _log_step(state, "CustomerAgent", "upsert_customer", t0, state["instruction"], state["final_response"])
            return state

        # 2B. Query customer ledgers / pending payments
        if intent == "customer_ledger_query":
            q_name = parsed.get("customerName")
            ledger = self.tools.get_customer_ledger(customer_query=q_name)
            if q_name:
                cust = ledger.get("customer")
                matched_custs = [cust] if cust else (ledger.get("matches") or [])
                total_due = round(sum(float(c["outstanding_balance"]) for c in matched_custs), 2)
                pending_count = len([c for c in matched_custs if float(c["outstanding_balance"]) > 0])
            else:
                matched_custs = ledger.get("pending_customers", [])
                total_due = float(ledger.get("total_outstanding") or 0)
                pending_count = len(matched_custs)

            if q_name and not matched_custs:
                state["status"] = "answered"
                state["final_response"] = bilingually_format(
                    lang,
                    f"No customer named '{q_name}' was found in your ledger.",
                    f"'{q_name}' नाम का कोई ग्राहक खाते में नहीं मिला।",
                )
                _log_step(state, "CustomerAgent", "query_customer_ledger", t0, q_name, state["final_response"])
                return state

            if matched_custs:
                en_parts = []
                hi_parts = []
                for c in matched_custs[:6]:
                    bal_s = f"₹{float(c['outstanding_balance']):,.0f}"
                    due_en = f", due {c['next_due_date']}" if c.get("next_due_date") else ""
                    due_hi = f", देय {c['next_due_date']}" if c.get("next_due_date") else ""
                    en_parts.append(f"{c['name']} ({bal_s}{due_en})")
                    hi_parts.append(f"{c['name']} ({bal_s}{due_hi})")
                en_list = ", ".join(en_parts)
                hi_list = ", ".join(hi_parts)
                answer = bilingually_format(
                    lang,
                    f"Total outstanding credit across {len(matched_custs)} customer(s) is ₹{total_due:,.2f} ({pending_count} pending entries): {en_list}.",
                    f"{len(matched_custs)} ग्राहक(ों) पर कुल बकाया ₹{total_due:,.2f} है ({pending_count} लंबित प्रविष्टियां): {hi_list}।",
                )
            else:
                answer = bilingually_format(
                    lang,
                    "No customers currently have any pending credit balance. Total outstanding is ₹0.",
                    "वर्तमान में किसी भी ग्राहक पर कोई उधार बकाया नहीं है। कुल बकाया ₹0 है।",
                )

            state["status"] = "answered"
            state["metrics_used"] = [
                {"label": "कुल बकाया" if lang == "hi" else "Total Receivable", "value": f"₹{total_due:,.0f}"},
                {"label": "बकाया ग्राहक" if lang == "hi" else "Customers Due", "value": str(len([c for c in matched_custs if float(c["outstanding_balance"]) > 0]))},
            ]
            state["final_response"] = answer
            _log_step(state, "CustomerAgent", "query_customer_ledger", t0, state["instruction"], answer)
            return state

        # 2C. Resolve customer for sales / payment / invoice workflows
        tx_type = parsed.get("transactionType", "sale")
        selected_id = state.get("selected_customer_id")
        matched: List[Dict[str, Any]] = []

        if selected_id:
            matched = [c for c in customers if c["id"] == selected_id]
        else:
            matched = parsed.get("matchedCustomers") or []
            if not matched and parsed.get("customerName"):
                target = parsed["customerName"].strip().lower()
                matched = [
                    c
                    for c in customers
                    if c["name"].lower() == target or c["name"].lower().startswith(target) or target in c["name"].lower()
                ]

        if len(matched) > 1:
            state["status"] = "clarification_needed"
            state["disambiguation_options"] = [
                {
                    "id": c["id"],
                    "name": c["name"],
                    "phone": c.get("phone") or "",
                    "outstanding_balance": c["outstanding_balance"],
                }
                for c in matched
            ]
            q = bilingually_format(
                lang,
                f"Multiple customers match '{parsed.get('customerName')}'. Please select which customer you mean:",
                f"'{parsed.get('customerName')}' नाम से एक से अधिक ग्राहक हैं। कृपया सही ग्राहक चुनें:",
            )
            state["clarification_question"] = q
            state["final_response"] = q
            _log_step(
                state,
                "CustomerAgent",
                "disambiguate_customer",
                t0,
                str(parsed.get("customerName")),
                f"Multiple matches ({len(matched)}) — awaiting selection",
                status="clarification_needed",
            )
            return state

        cust = matched[0] if len(matched) == 1 else None
        needs_customer = (
            intent in ("record_payment", "generate_invoice")
            or tx_type in ("credit_sale", "payment_received")
        )
        if needs_customer and not cust and not parsed.get("customerName"):
            state["status"] = "clarification_needed"
            if intent == "record_payment" or tx_type == "payment_received":
                en_q, hi_q = "Which customer is this payment for?", "यह भुगतान किस ग्राहक के लिए है?"
            elif intent == "generate_invoice":
                en_q, hi_q = "Which customer should this invoice be generated for?", "यह बिल/इनवॉइस किस ग्राहक के लिए बनाना है?"
            else:
                en_q, hi_q = "Which customer is this credit sale for?", "यह उधार बिक्री किस ग्राहक के लिए है?"
            q = bilingually_format(lang, en_q, hi_q)
            state["clarification_question"] = q
            state["final_response"] = q
            _log_step(state, "CustomerAgent", "validate_customer", t0, intent or tx_type, "Missing customer name", status="clarification_needed")
            return state

        credit_warning = None
        if cust and tx_type == "credit_sale":
            projected = float(cust["outstanding_balance"]) + float(parsed.get("amount") or 0)
            limit = float(cust.get("credit_limit") or 25000)
            if projected > limit:
                credit_warning = (
                    f"चेतावनी: नया बकाया ₹{projected:,.0f} क्रेडिट सीमा ₹{limit:,.0f} से अधिक होगा।"
                    if lang == "hi"
                    else f"Warning: New balance ₹{projected:,.0f} exceeds credit limit ₹{limit:,.0f}."
                )

        state["customer_context"] = {
            "customer": cust,
            "customerName": cust["name"] if cust else parsed.get("customerName"),
            "customerId": cust["id"] if cust else None,
            "customerPhone": cust.get("phone") if cust else None,
            "currentBalance": float(cust["outstanding_balance"]) if cust else 0.0,
            "creditWarning": credit_warning,
        }
        _log_step(
            state,
            "CustomerAgent",
            "resolve_customer",
            t0,
            str(parsed.get("customerName") or "Walk-in"),
            f"Resolved: {state['customer_context']['customerName'] or 'Walk-in'} (bal ₹{state['customer_context']['currentBalance']:,.0f})",
        )
        return state

    # ------------------------------------------------------------------
    # Node 3: Inventory Agent
    # ------------------------------------------------------------------
    def inventory_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        if state.get("status") == "clarification_needed":
            return state

        snap = self.db.get_snapshot()
        products = snap["products"]
        intent = state.get("intent")
        parsed = state.get("parsed", {})
        lang = state.get("response_language", "en")

        # 3A. Inventory Query
        if intent == "inventory_query":
            matched = parsed.get("matchedProducts") or []
            stock_info = self.tools.get_stock(matched_products=matched)
            target_prods = stock_info["products"] if matched else (stock_info["low_stock"] or stock_info["products"][:6])

            if matched:
                en_parts = [f"{p['name']}: {p['stock_quantity']:g} {p['unit']} remaining" for p in target_prods]
                hi_parts = [f"{p['name']}: {p['stock_quantity']:g} {p['unit']} बचा है" for p in target_prods]
                answer = bilingually_format(
                    lang,
                    "Current stock — " + "; ".join(en_parts) + ".",
                    "वर्तमान स्टॉक — " + "; ".join(hi_parts) + "।",
                )
            else:
                answer = bilingually_format(
                    lang,
                    f"Showing {len(target_prods)} inventory items: "
                    + "; ".join(f"{p['name']} ({p['stock_quantity']:g} {p['unit']})" for p in target_prods),
                    f"{len(target_prods)} उत्पादों का स्टॉक: "
                    + "; ".join(f"{p['name']} ({p['stock_quantity']:g} {p['unit']})" for p in target_prods),
                )

            state["status"] = "answered"
            state["metrics_used"] = [
                {"label": p["name"], "value": f"{p['stock_quantity']:g} {p['unit']}"}
                for p in target_prods[:4]
            ]
            state["final_response"] = answer
            _log_step(state, "InventoryAgent", "query_stock", t0, state["instruction"], answer)
            return state

        # 3B. Update or Add Inventory Stock Proposal
        if intent == "update_inventory":
            matched_prods = parsed.get("matchedProducts") or []
            prod = matched_prods[0] if matched_prods else None
            prod_name = (prod["name"] if prod else parsed.get("productName")) or ""
            delta_qty = parsed.get("deltaQuantity")
            abs_qty = parsed.get("stockQuantity")

            if not prod_name:
                state["status"] = "clarification_needed"
                q = bilingually_format(
                    lang,
                    "Which product's stock do you want to update, and by what quantity?",
                    "आप किस उत्पाद का स्टॉक बदलना चाहते हैं और कितनी मात्रा जोड़नी/सेट करनी है?",
                )
                state["clarification_question"] = q
                state["final_response"] = q
                _log_step(state, "InventoryAgent", "validate_stock_update", t0, state["instruction"], "Missing product name", status="clarification_needed")
                return state

            if delta_qty is None and abs_qty is None:
                state["status"] = "clarification_needed"
                q = bilingually_format(
                    lang,
                    f"How many units/kg should be added or set for {prod_name}?",
                    f"{prod_name} के लिए कितनी मात्रा जोड़नी या सेट करनी है?",
                )
                state["clarification_question"] = q
                state["final_response"] = q
                _log_step(state, "InventoryAgent", "validate_stock_update", t0, prod_name, "Missing quantity", status="clarification_needed")
                return state

            cur_stock = float(prod["stock_quantity"]) if prod else 0.0
            unit = prod["unit"] if prod else (parsed.get("unit") or "kg")
            new_stock = round(cur_stock + float(delta_qty), 2) if delta_qty is not None else round(float(abs_qty), 2)
            new_stock = max(0.0, new_stock)
            unit_cost = float(prod["purchase_price"]) if prod else float(parsed.get("amount") or 0)
            est_value = round(abs(float(delta_qty if delta_qty is not None else new_stock)) * unit_cost, 2) if unit_cost > 0 else 0.0

            proposed = {
                "workflowType": "update_inventory",
                "type": "purchase" if delta_qty and float(delta_qty) > 0 else "sale",
                "productId": prod["id"] if prod else None,
                "productName": prod_name,
                "unit": unit,
                "currentStock": cur_stock,
                "deltaQuantity": float(delta_qty) if delta_qty is not None else None,
                "stockQuantity": new_stock,
                "amount": est_value,
                "quantity": float(delta_qty if delta_qty is not None else new_stock),
                "items": [
                    {
                        "productId": prod["id"] if prod else None,
                        "productName": prod_name,
                        "quantity": new_stock if abs_qty is not None else float(delta_qty),
                        "unit": unit,
                        "unitCost": unit_cost,
                    }
                ],
                "description": (
                    f"Add {float(delta_qty):g} {unit} to {prod_name} (new stock: {new_stock:g} {unit})"
                    if delta_qty is not None
                    else f"Set {prod_name} stock to {new_stock:g} {unit}"
                ),
                "voiceTranscript": state["instruction"],
                "voiceLanguage": state.get("language", "auto"),
                "responseLanguage": lang,
            }
            state["proposed_action"] = proposed
            state["status"] = "awaiting_confirmation"
            state["final_response"] = bilingually_format(
                lang,
                f"Prepared stock update for {prod_name}: {cur_stock:g} -> {new_stock:g} {unit}. Please confirm to update SQLite inventory.",
                f"{prod_name} का स्टॉक {cur_stock:g} से {new_stock:g} {unit} करने की तैयारी है। कृपया पुष्टि करें।",
            )
            _log_step(state, "InventoryAgent", "prepare_stock_update", t0, prod_name, state["final_response"])
            return state

        # 3C. Replenishment scan
        if intent == "replenishment_check":
            low_items = [p for p in products if float(p["stock_quantity"]) <= float(p["low_stock_threshold"])]
            state["inventory_context"] = {"lowStockItems": low_items}
            _log_step(
                state,
                "InventoryAgent",
                "scan_low_stock",
                t0,
                f"Checking {len(products)} SKUs",
                f"Identified {len(low_items)} low-stock items",
            )
            return state

        # 3D. Stock validation for sales / purchases / invoices
        items = parsed.get("items") or []
        prod_by_id = {p["id"]: p for p in products}
        warnings: List[str] = []
        low_after_sale: List[str] = []
        stock_blocked = False

        if intent == "record_sale":
            for it in items:
                prod = prod_by_id.get(it.get("productId"))
                if not prod:
                    continue
                qty = float(it.get("quantity") or 1)
                cur_stock = float(prod["stock_quantity"])
                if cur_stock < qty:
                    stock_blocked = True
                    warnings.append(
                        f"{prod['name']} का केवल {cur_stock:g} {prod['unit']} स्टॉक उपलब्ध है (मांग: {qty:g})।"
                        if lang == "hi"
                        else f"Insufficient stock for {prod['name']}: only {cur_stock:g} {prod['unit']} available, requested {qty:g}."
                    )
                elif cur_stock - qty <= float(prod["low_stock_threshold"]):
                    low_after_sale.append(
                        f"{prod['name']} will drop to {cur_stock - qty:g} {prod['unit']}"
                    )

        if stock_blocked:
            state["status"] = "clarification_needed"
            q = "अपर्याप्त स्टॉक: " + " ".join(warnings) if lang == "hi" else " ".join(warnings)
            state["clarification_question"] = q
            state["final_response"] = q
            _log_step(state, "InventoryAgent", "validate_stock", t0, f"{len(items)} items", q, status="blocked")
            return state

        state["inventory_context"] = {
            "items": items,
            "lowAfterSale": low_after_sale,
        }
        _log_step(
            state,
            "InventoryAgent",
            "validate_stock",
            t0,
            f"{len(items)} matched items",
            f"Stock validated. Notices: {len(low_after_sale)}",
        )
        return state

    # ------------------------------------------------------------------
    # Node 4: Sales Agent
    # ------------------------------------------------------------------
    def sales_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        if state.get("status") == "clarification_needed":
            return state

        parsed = state.get("parsed", {})
        cust_ctx = state.get("customer_context", {})
        inv_ctx = state.get("inventory_context", {})
        lang = state.get("response_language", "en")

        tx_type = parsed.get("transactionType", "sale")
        if tx_type not in ("sale", "credit_sale"):
            tx_type = "credit_sale" if parsed.get("paymentStatus") == "pending" else "sale"
        amount = parsed.get("amount")
        items = parsed.get("items") or []

        if amount is None or float(amount) <= 0:
            state["status"] = "clarification_needed"
            q = bilingually_format(
                lang,
                f"What is the exact total amount (in ₹) for {cust_ctx.get('customerName') or 'this sale'}?",
                f"{cust_ctx.get('customerName') or 'इस बिक्री'} की कुल राशि (₹ में) कितनी है?",
            )
            state["clarification_question"] = q
            state["final_response"] = q
            _log_step(state, "SalesAgent", "validate_sale", t0, state["instruction"], "Amount missing", status="clarification_needed")
            return state

        cust_name = cust_ctx.get("customerName")
        item_desc = ", ".join(f"{it['quantity']:g} {it.get('unit', '')} {it['productName']}".strip() for it in items)
        desc = item_desc or parsed.get("description") or f"{tx_type.replace('_', ' ').title()}"
        if cust_name and cust_name.lower() not in desc.lower():
            desc = f"{desc} — {cust_name}"

        want_invoice = any(k in state["instruction"].lower() for k in ("invoice", "bill", "receipt", "बिल", "इनवॉइस", "रसीद"))

        proposed = {
            "workflowType": tx_type,
            "type": tx_type,
            "amount": round(float(amount), 2),
            "customerId": cust_ctx.get("customerId"),
            "customerName": cust_name,
            "customerPhone": cust_ctx.get("customerPhone"),
            "items": items,
            "quantity": sum(it["quantity"] for it in items) if items else 1,
            "paymentMethod": "credit" if tx_type == "credit_sale" else parsed.get("paymentMethod", "cash"),
            "paymentStatus": "pending" if tx_type == "credit_sale" else "paid",
            "dueDate": parsed.get("dueDate"),
            "dueDateLabel": parsed.get("dueDateLabel"),
            "category": parsed.get("category", "Retail Sale"),
            "description": desc,
            "generateInvoice": want_invoice,
            "voiceTranscript": state["instruction"],
            "voiceLanguage": state.get("language", "auto"),
            "responseLanguage": lang,
            "warnings": [w for w in [cust_ctx.get("creditWarning"), *(inv_ctx.get("lowAfterSale") or [])] if w],
        }

        state["proposed_action"] = proposed
        state["status"] = "awaiting_confirmation"
        due_part = f" (due {proposed['dueDateLabel'] or proposed['dueDate']})" if proposed.get("dueDate") else ""
        due_part_hi = f" (भुगतान तिथि: {proposed['dueDateLabel'] or proposed['dueDate']})" if proposed.get("dueDate") else ""
        tx_hi = "उधार बिक्री" if tx_type == "credit_sale" else "बिक्री"
        tx_en = "credit sale" if tx_type == "credit_sale" else "cash/UPI sale"

        state["final_response"] = bilingually_format(
            lang,
            (
                f"Prepared {tx_en} of ₹{proposed['amount']:,.2f}"
                f"{f' ({item_desc})' if item_desc else ''}"
                f"{f' for {cust_name}' if cust_name else ''}{due_part}. Please confirm to update sales, inventory, and ledger."
            ),
            (
                f"{f'{cust_name} के नाम ' if cust_name else ''}₹{proposed['amount']:,.2f} की {tx_hi}"
                f"{f' ({item_desc})' if item_desc else ''}{due_part_hi} तैयार है। बिक्री, स्टॉक और खाता अपडेट करने के लिए पुष्टि करें।"
            ),
        )
        _log_step(state, "SalesAgent", "prepare_sale_proposal", t0, f"type={tx_type}, items={len(items)}", state["final_response"])
        return state

    # ------------------------------------------------------------------
    # Node 5: Payment & Ledger Agent
    # ------------------------------------------------------------------
    def payment_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        if state.get("status") == "clarification_needed":
            return state

        parsed = state.get("parsed", {})
        cust_ctx = state.get("customer_context", {})
        lang = state.get("response_language", "en")
        cust_name = cust_ctx.get("customerName")
        cur_bal = float(cust_ctx.get("currentBalance") or 0.0)
        amount = parsed.get("amount")

        if (amount is None or float(amount) <= 0) and cur_bal > 0 and any(
            k in state["instruction"].lower() for k in ("full", "all", "clear", "पूरा", "सारा")
        ):
            amount = cur_bal

        if amount is None or float(amount) <= 0:
            state["status"] = "clarification_needed"
            q = bilingually_format(
                lang,
                f"How much payment (in ₹) was received from {cust_name or 'the customer'}?",
                f"{cust_name or 'ग्राहक'} से कितने रुपये का भुगतान प्राप्त हुआ?",
            )
            state["clarification_question"] = q
            state["final_response"] = q
            _log_step(state, "PaymentAgent", "validate_payment", t0, state["instruction"], "Missing payment amount", status="clarification_needed")
            return state

        amt = round(float(amount), 2)
        projected_bal = max(0.0, round(cur_bal - amt, 2))
        method = parsed.get("paymentMethod") or "cash"
        if method == "credit":
            method = "cash"

        proposed = {
            "workflowType": "payment_received",
            "type": "payment_received",
            "amount": amt,
            "customerId": cust_ctx.get("customerId"),
            "customerName": cust_name,
            "quantity": 1,
            "paymentMethod": method,
            "paymentStatus": "paid",
            "category": "Customer Payment",
            "description": f"Payment received from {cust_name}" if cust_name else "Customer payment received",
            "voiceTranscript": state["instruction"],
            "voiceLanguage": state.get("language", "auto"),
            "responseLanguage": lang,
        }
        state["proposed_action"] = proposed
        state["status"] = "awaiting_confirmation"
        state["final_response"] = bilingually_format(
            lang,
            (
                f"Prepared payment receipt of ₹{amt:,.2f} for {cust_name or 'customer'} via {method.upper()}. "
                f"Remaining balance will become ₹{projected_bal:,.2f}. Please confirm to record."
            ),
            (
                f"{cust_name or 'ग्राहक'} का ₹{amt:,.2f} का भुगतान ({method.upper()}) दर्ज करने के लिए तैयार है। "
                f"बकाया बैलेंस ₹{projected_bal:,.2f} हो जाएगा। कृपया पुष्टि करें।"
            ),
        )
        _log_step(state, "PaymentAgent", "prepare_payment_proposal", t0, f"customer={cust_name}, amount={amt}", state["final_response"])
        return state

    # ------------------------------------------------------------------
    # Node 6: Expense Management Agent
    # ------------------------------------------------------------------
    def expense_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        parsed = state.get("parsed", {})
        lang = state.get("response_language", "en")
        amount = parsed.get("amount")

        if amount is None or float(amount) <= 0:
            state["status"] = "clarification_needed"
            q = bilingually_format(
                lang,
                "What was the exact expense amount in ₹?",
                "इस खर्च की सटीक राशि (₹ में) कितनी थी?",
            )
            state["clarification_question"] = q
            state["final_response"] = q
            _log_step(state, "ExpenseAgent", "validate_expense", t0, state["instruction"], "Missing expense amount", status="clarification_needed")
            return state

        amt = round(float(amount), 2)
        category = parsed.get("category") or "General Expense"
        method = parsed.get("paymentMethod") or "cash"
        if method == "credit":
            method = "cash"
        desc = parsed.get("description") or f"{category} expense"

        proposed = {
            "workflowType": "expense",
            "type": "expense",
            "amount": amt,
            "quantity": 1,
            "paymentMethod": method,
            "paymentStatus": "paid",
            "category": category,
            "description": desc,
            "voiceTranscript": state["instruction"],
            "voiceLanguage": state.get("language", "auto"),
            "responseLanguage": lang,
        }
        state["proposed_action"] = proposed
        state["status"] = "awaiting_confirmation"
        state["final_response"] = bilingually_format(
            lang,
            f"Prepared expense entry of ₹{amt:,.2f} under category '{category}'. Please confirm to save.",
            f"'{category}' श्रेणी में ₹{amt:,.2f} का खर्च दर्ज करने के लिए तैयार है। कृपया पुष्टि करें।",
        )
        _log_step(state, "ExpenseAgent", "prepare_expense", t0, state["instruction"], state["final_response"])
        return state

    # ------------------------------------------------------------------
    # Node 7: Procurement & Supplier Agent
    # ------------------------------------------------------------------
    def procurement_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        if state.get("status") == "clarification_needed":
            return state

        snap = self.db.get_snapshot()
        suppliers = snap.get("suppliers", [])
        intent = state.get("intent")
        parsed = state.get("parsed", {})
        lang = state.get("response_language", "en")

        if intent == "replenishment_check":
            low_items = state.get("inventory_context", {}).get("lowStockItems", [])
            if not low_items:
                state["status"] = "answered"
                state["final_response"] = bilingually_format(
                    lang,
                    "All inventory products are currently above their low-stock thresholds. No replenishment needed right now.",
                    "सभी उत्पाद अभी न्यूनतम स्टॉक सीमा से ऊपर हैं। अभी रीस्टॉक ऑर्डर की आवश्यकता नहीं है।",
                )
                _log_step(state, "ProcurementAgent", "prepare_replenishment", t0, "0 low items", "Stock healthy")
                return state

            order_data = self.tools.create_purchase_order(
                supplier_name=parsed.get("supplierName"),
                items=[
                    {
                        "productId": p["id"],
                        "productName": p["name"],
                        "unit": p["unit"],
                        "quantity": round(max(5.0, max(10.0, float(p["low_stock_threshold"]) * 2.0) - float(p["stock_quantity"])), 2),
                        "unitCost": float(p["purchase_price"]),
                    }
                    for p in low_items
                ],
            )
            order_items = order_data["items"]
            total_cost = order_data["totalAmount"]
            sup_name = order_data["supplierName"]
            sup_id = order_data["supplierId"]

            # Enrich currentStock/threshold for UI clarity
            by_id = {p["id"]: p for p in low_items}
            for oi in order_items:
                p = by_id.get(oi.get("productId"))
                if p:
                    oi["currentStock"] = p["stock_quantity"]
                    oi["threshold"] = p["low_stock_threshold"]

            state["proposed_action"] = {
                "workflowType": "replenishment_order",
                "type": "purchase",
                "amount": total_cost,
                "supplierId": sup_id,
                "supplierName": sup_name,
                "customerName": sup_name,
                "paymentStatus": "paid",
                "items": order_items,
                "description": f"Replenishment order for {len(order_items)} low-stock items via {sup_name}",
                "responseLanguage": lang,
            }
            state["status"] = "awaiting_confirmation"
            names_preview = ", ".join(f"{it['productName']} ({it['quantity']:g} {it['unit']})" for it in order_items[:4])
            state["final_response"] = bilingually_format(
                lang,
                f"Low-stock items found ({names_preview}). Prepared purchase order of ₹{total_cost:,.2f} with {sup_name}. Approve to restock.",
                f"कम स्टॉक वाले उत्पाद मिले ({names_preview})। {sup_name} से ₹{total_cost:,.2f} का रीस्टॉक ऑर्डर तैयार है। पुष्टि करें।",
            )
            _log_step(state, "ProcurementAgent", "prepare_replenishment", t0, f"{len(low_items)} low items", state["final_response"])
            return state

        # Named supplier / direct stock purchase order
        items = parsed.get("items") or []
        amount = parsed.get("amount")
        sup_name = (parsed.get("supplierName") or "").strip()
        sup_match = None
        if sup_name:
            sup_match = next(
                (s for s in suppliers if sup_name.lower() in s["name"].lower() or s["name"].lower() in sup_name.lower()),
                None,
            )
        elif suppliers:
            sup_match = suppliers[0]
            sup_name = sup_match["name"]
        else:
            sup_name = "Local Wholesale Supplier"

        if (amount is None or float(amount) <= 0) and items:
            # Estimate total from product purchase prices
            est = 0.0
            for it in items:
                unit_c = float(it.get("unitCost") or it.get("unitPrice") or 0)
                est += float(it.get("quantity") or 1) * unit_c
            if est > 0:
                amount = round(est, 2)

        if amount is None or float(amount) <= 0:
            state["status"] = "clarification_needed"
            q = bilingually_format(
                lang,
                f"What is the total purchase amount (in ₹) for this order from {sup_name}?",
                f"{sup_name} से इस खरीद ऑर्डर की कुल राशि (₹ में) कितनी है?",
            )
            state["clarification_question"] = q
            state["final_response"] = q
            _log_step(state, "ProcurementAgent", "prepare_purchase", t0, state["instruction"], "Missing amount/items", status="clarification_needed")
            return state

        item_desc = ", ".join(f"{it['quantity']:g} {it.get('unit', '')} {it['productName']}".strip() for it in items)
        state["proposed_action"] = {
            "workflowType": "purchase",
            "type": "purchase",
            "amount": round(float(amount), 2),
            "supplierId": sup_match["id"] if sup_match else None,
            "supplierName": sup_match["name"] if sup_match else sup_name,
            "customerName": sup_match["name"] if sup_match else sup_name,
            "items": items,
            "quantity": sum(it["quantity"] for it in items) if items else 1,
            "paymentMethod": "cash",
            "paymentStatus": "paid",
            "category": "Stock Procurement",
            "description": f"Purchase {item_desc or 'stock'} from {sup_match['name'] if sup_match else sup_name}",
            "voiceTranscript": state["instruction"],
            "voiceLanguage": state.get("language", "auto"),
            "responseLanguage": lang,
        }
        state["status"] = "awaiting_confirmation"
        state["final_response"] = bilingually_format(
            lang,
            (
                f"Prepared purchase order of ₹{float(amount):,.2f}"
                f"{f' ({item_desc})' if item_desc else ''} from {state['proposed_action']['supplierName']}. Confirm to update stock & payables."
            ),
            (
                f"{state['proposed_action']['supplierName']} से ₹{float(amount):,.2f}"
                f"{f' ({item_desc})' if item_desc else ''} की खरीद का ऑर्डर तैयार है। स्टॉक और खाता अपडेट करने के लिए पुष्टि करें।"
            ),
        )
        _log_step(state, "ProcurementAgent", "prepare_purchase", t0, state["instruction"], state["final_response"])
        return state

    # ------------------------------------------------------------------
    # Node 8: Invoice & Billing Agent
    # ------------------------------------------------------------------
    def invoice_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        if state.get("status") == "clarification_needed":
            return state

        intent = state.get("intent")
        parsed = state.get("parsed", {})
        cust_ctx = state.get("customer_context", {})
        lang = state.get("response_language", "en")
        cust_name = cust_ctx.get("customerName") or parsed.get("customerName")

        # 8A. Retrieve Invoices Query
        if intent == "retrieve_invoices":
            invs = self.tools.retrieve_invoices(customer_name=cust_name)
            state["status"] = "answered"
            if not invs:
                state["final_response"] = bilingually_format(
                    lang,
                    f"No invoices found{f' for {cust_name}' if cust_name else ''}.",
                    f"{f'{cust_name} के लिए ' if cust_name else ''}कोई बिल/इनवॉइस नहीं मिला।",
                )
            else:
                en_parts = [f"{i['invoice_number']} ({i['customer_name']}: ₹{i['total_amount']:,.0f}, {i['status']})" for i in invs[:5]]
                hi_parts = [f"{i['invoice_number']} ({i['customer_name']}: ₹{i['total_amount']:,.0f}, {i['status']})" for i in invs[:5]]
                state["final_response"] = bilingually_format(
                    lang,
                    f"Found {len(invs)} invoice(s): " + "; ".join(en_parts) + ".",
                    f"{len(invs)} इनवॉइस मिले: " + "; ".join(hi_parts) + "।",
                )
                state["metrics_used"] = [
                    {"label": i["invoice_number"], "value": f"₹{i['total_amount']:,.0f}"} for i in invs[:4]
                ]
            _log_step(state, "InvoiceAgent", "retrieve_invoices", t0, str(cust_name or "all"), state["final_response"])
            return state

        # 8B. Generate Invoice Proposal
        items = parsed.get("items") or []
        amount = parsed.get("amount")
        snap = self.db.get_snapshot()

        if not cust_name:
            state["status"] = "clarification_needed"
            q = bilingually_format(
                lang,
                "Which customer is this invoice for?",
                "यह बिल/इनवॉइस किस ग्राहक के लिए बनाना है?",
            )
            state["clarification_question"] = q
            state["final_response"] = q
            _log_step(state, "InvoiceAgent", "validate_invoice", t0, state["instruction"], "Missing customer", status="clarification_needed")
            return state

        # Build line items; fallback to customer's most recent sale today if items omitted
        inv_items: List[Dict[str, Any]] = []
        if items:
            for it in items:
                qty = float(it.get("quantity") or 1)
                unit_p = float(it.get("unitPrice") or 0)
                if unit_p <= 0 and amount and len(items) == 1:
                    unit_p = round(float(amount) / max(1.0, qty), 2)
                inv_items.append(
                    {
                        "productId": it.get("productId"),
                        "productName": it["productName"],
                        "description": it["productName"],
                        "quantity": qty,
                        "unit": it.get("unit") or "pcs",
                        "unitPrice": unit_p,
                    }
                )
            computed_sub = round(sum(it["quantity"] * it["unitPrice"] for it in inv_items), 2)
            # If user stated explicit total that differs slightly from catalog subtotal (e.g. ₹250 bundle vs ₹230), adjust last line or note cleanly
            if amount is not None and float(amount) > 0 and computed_sub > 0 and abs(float(amount) - computed_sub) >= 0.5:
                # Re-scale unit prices proportionally so invoice total matches exact stated amount
                scale = float(amount) / computed_sub
                for it in inv_items:
                    it["unitPrice"] = round(it["unitPrice"] * scale, 2)
                computed_sub = float(amount)
            amount = float(amount) if amount and float(amount) > 0 else computed_sub
        elif amount and float(amount) > 0:
            inv_items.append(
                {
                    "productId": None,
                    "productName": parsed.get("description") or f"Goods & Services — {cust_name}",
                    "description": parsed.get("description") or f"Goods & Services — {cust_name}",
                    "quantity": 1,
                    "unit": "pcs",
                    "unitPrice": round(float(amount), 2),
                }
            )
        else:
            # Look up today's sale for this customer so user can say "Rahul ke liye bill banao"
            recent_sale = next(
                (
                    t
                    for t in snap["transactions"]
                    if t["type"] in ("sale", "credit_sale")
                    and (t.get("customer_name") or "").lower() == cust_name.lower()
                ),
                None,
            )
            if recent_sale:
                amount = float(recent_sale["amount"])
                inv_items.append(
                    {
                        "productId": recent_sale.get("product_id"),
                        "productName": recent_sale.get("description") or "Retail Sale Items",
                        "description": recent_sale.get("description") or "Retail Sale Items",
                        "quantity": 1,
                        "unit": "pcs",
                        "unitPrice": amount,
                    }
                )

        if not inv_items or amount is None or float(amount) <= 0:
            state["status"] = "clarification_needed"
            q = bilingually_format(
                lang,
                f"What items or total amount (in ₹) should be included on the invoice for {cust_name}?",
                f"{cust_name} के इनवॉइस में कौन-सी वस्तुएं या कितनी राशि (₹) शामिल करनी है?",
            )
            state["clarification_question"] = q
            state["final_response"] = q
            _log_step(state, "InvoiceAgent", "validate_invoice", t0, cust_name, "Missing items/amount", status="clarification_needed")
            return state

        # Check if a matching sale for this customer (exact amount OR matching item names today) was already recorded today -> avoid double stock deduction
        today_str = today_ymd()
        item_names_lower = [it["productName"].lower() for it in inv_items if it.get("productName")]
        existing_today_sale = next(
            (
                t
                for t in snap["transactions"]
                if t["type"] in ("sale", "credit_sale")
                and t["transaction_date"][:10] == today_str
                and (t.get("customer_name") or "").lower() == cust_name.lower()
                and (
                    abs(float(t["amount"]) - float(amount)) < 0.5
                    or (
                        item_names_lower
                        and all(nm in (t.get("description") or "").lower() for nm in item_names_lower)
                    )
                )
            ),
            None,
        )
        if existing_today_sale and abs(float(existing_today_sale["amount"]) - float(amount)) >= 0.5 and parsed.get("amount") is None:
            # Keep consistency with the recorded sale total if user didn't state a different total
            scale = float(existing_today_sale["amount"]) / max(0.01, float(amount))
            for it in inv_items:
                it["unitPrice"] = round(float(it["unitPrice"]) * scale, 2)
            amount = float(existing_today_sale["amount"])
        skip_txn = existing_today_sale is not None
        inv_status = (
            "paid"
            if (existing_today_sale and existing_today_sale["payment_status"] == "paid") or parsed.get("paymentStatus") == "paid"
            else "pending"
        )
        # If user explicitly asked for credit / didn't mark paid, keep pending if credit sale exists
        if existing_today_sale and existing_today_sale["type"] == "credit_sale":
            inv_status = "pending"

        item_desc = ", ".join(f"{it['quantity']:g} {it.get('unit', '')} {it['productName']}".strip() for it in inv_items)
        state["proposed_action"] = {
            "workflowType": "generate_invoice",
            "type": "credit_sale" if inv_status == "pending" else "sale",
            "amount": round(float(amount), 2),
            "customerId": cust_ctx.get("customerId"),
            "customerName": cust_name,
            "customerPhone": cust_ctx.get("customerPhone"),
            "items": inv_items,
            "status": inv_status,
            "dueDate": parsed.get("dueDate") or (snap["customers"][0].get("next_due_date") if False else None),
            "skipTransaction": skip_txn,
            "notes": f"Voice-generated invoice ({'linked to today sale' if skip_txn else 'standalone billing'})",
            "description": f"Invoice for {cust_name}: {item_desc}",
            "voiceTranscript": state["instruction"],
            "voiceLanguage": state.get("language", "auto"),
            "responseLanguage": lang,
        }
        state["status"] = "awaiting_confirmation"
        state["final_response"] = bilingually_format(
            lang,
            f"Prepared invoice of ₹{float(amount):,.2f} for {cust_name} ({item_desc}). Please confirm to generate.",
            f"{cust_name} के लिए ₹{float(amount):,.2f} का बिल/इनवॉइस ({item_desc}) तैयार है। जनरेट करने के लिए पुष्टि करें।",
        )
        _log_step(state, "InvoiceAgent", "prepare_invoice_proposal", t0, cust_name, state["final_response"])
        return state

    # ------------------------------------------------------------------
    # Node 9: Financial Intelligence Agent
    # ------------------------------------------------------------------
    def financial_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        summary = self.tools.get_financial_summary()
        q = state["instruction"].lower()
        lang = state.get("response_language", "en")

        is_month_q = any(k in q for k in ("month", "monthly", "महीने", "माह", "मासिक"))
        is_today_q = any(k in q for k in ("today", "आज"))
        is_receivables_q = any(k in q for k in ("owe", "pending", "udhaar", "बकाया")) and "profit" not in q and "मुनाफा" not in q

        if is_month_q:
            month_sales = summary["thisMonthSales"]
            month_expenses = summary["thisMonthExpenses"]
            month_purchases = summary["thisMonthPurchases"]
            month_profit = summary["thisMonthProfit"]
            answer = bilingually_format(
                lang,
                (
                    f"This Month Performance — Sales: ₹{month_sales:,.2f}, Expenses: ₹{month_expenses:,.2f}, "
                    f"Stock Purchases: ₹{month_purchases:,.2f}, Estimated Net Profit: ₹{month_profit:,.2f}. "
                    f"(Overall all-time profit: ₹{summary['estimatedProfit']:,.2f}, Customer Outstanding: ₹{summary['totalOutstanding']:,.2f})."
                ),
                (
                    f"इस महीने का वित्तीय सारांश — कुल बिक्री: ₹{month_sales:,.2f}, कुल खर्च: ₹{month_expenses:,.2f}, "
                    f"स्टॉक खरीद: ₹{month_purchases:,.2f}, अनुमानित शुद्ध मुनाफा: ₹{month_profit:,.2f}। "
                    f"(ग्राहक बकाया: ₹{summary['totalOutstanding']:,.2f})।"
                ),
            )
            metrics_chips = [
                {"label": "मासिक बिक्री" if lang == "hi" else "Month Sales", "value": f"₹{month_sales:,.0f}"},
                {"label": "मासिक खर्च" if lang == "hi" else "Month Expenses", "value": f"₹{month_expenses:,.0f}"},
                {"label": "मासिक मुनाफा" if lang == "hi" else "Month Profit", "value": f"₹{month_profit:,.0f}"},
                {"label": "ग्राहक बकाया" if lang == "hi" else "Customer Due", "value": f"₹{summary['totalOutstanding']:,.0f}"},
            ]
        elif is_receivables_q:
            owe_names = ", ".join(f"{c['name']} (₹{c['outstanding_balance']:,.0f})" for c in summary["outstandingCustomers"][:5])
            answer = bilingually_format(
                lang,
                (
                    f"Customers currently owe ₹{summary['totalOutstanding']:,.2f}{f': {owe_names}' if owe_names else '.'} "
                    f"(Today's sales ₹{summary['todaySales']:,.2f}, Estimated Profit ₹{summary['estimatedProfit']:,.2f})."
                ),
                (
                    f"ग्राहकों पर कुल ₹{summary['totalOutstanding']:,.2f} बकाया है{f': {owe_names}' if owe_names else '।'} "
                    f"(आज की बिक्री ₹{summary['todaySales']:,.2f}, कुल मुनाफा ₹{summary['estimatedProfit']:,.2f})।"
                ),
            )
            metrics_chips = [
                {"label": "कुल बकाया" if lang == "hi" else "Total Outstanding", "value": f"₹{summary['totalOutstanding']:,.0f}"},
                {"label": "आज की बिक्री" if lang == "hi" else "Today Sales", "value": f"₹{summary['todaySales']:,.0f}"},
                {"label": "अतिदेय खाते" if lang == "hi" else "Overdue Accounts", "value": str(len(summary["overdueCustomers"]))},
                {"label": "अनुमानित मुनाफा" if lang == "hi" else "Estimated Profit", "value": f"₹{summary['estimatedProfit']:,.0f}"},
            ]
        elif is_today_q:
            answer = bilingually_format(
                lang,
                f"Today — Sales: ₹{summary['todaySales']:,.2f}, Expenses: ₹{summary['todayExpenses']:,.2f}, Net Cash Flow: ₹{summary['todayProfit']:,.2f} (Customer Outstanding: ₹{summary['totalOutstanding']:,.2f}).",
                f"आज का हिसाब — बिक्री: ₹{summary['todaySales']:,.2f}, खर्च: ₹{summary['todayExpenses']:,.2f}, शुद्ध लाभ: ₹{summary['todayProfit']:,.2f} (ग्राहक बकाया: ₹{summary['totalOutstanding']:,.2f})।",
            )
            metrics_chips = [
                {"label": "आज बिक्री" if lang == "hi" else "Today Sales", "value": f"₹{summary['todaySales']:,.0f}"},
                {"label": "आज खर्च" if lang == "hi" else "Today Expenses", "value": f"₹{summary['todayExpenses']:,.0f}"},
                {"label": "शुद्ध लाभ" if lang == "hi" else "Net Today", "value": f"₹{summary['todayProfit']:,.0f}"},
                {"label": "कुल बकाया" if lang == "hi" else "Total Outstanding", "value": f"₹{summary['totalOutstanding']:,.0f}"},
            ]
        else:
            answer = bilingually_format(
                lang,
                (
                    f"Total Sales: ₹{summary['totalSales']:,.2f} (This Month: ₹{summary['thisMonthSales']:,.2f}, Today: ₹{summary['todaySales']:,.2f}), "
                    f"Total Expenses: ₹{summary['totalExpenses']:,.2f}, Purchases: ₹{summary['totalPurchases']:,.2f}, "
                    f"Estimated Profit: ₹{summary['estimatedProfit']:,.2f}, Customer Outstanding: ₹{summary['totalOutstanding']:,.2f}."
                ),
                (
                    f"कुल बिक्री: ₹{summary['totalSales']:,.2f} (इस महीने: ₹{summary['thisMonthSales']:,.2f}, आज: ₹{summary['todaySales']:,.2f}), "
                    f"कुल खर्च: ₹{summary['totalExpenses']:,.2f}, खरीद: ₹{summary['totalPurchases']:,.2f}, "
                    f"अनुमानित मुनाफा: ₹{summary['estimatedProfit']:,.2f}, ग्राहक बकाया: ₹{summary['totalOutstanding']:,.2f}।"
                ),
            )
            metrics_chips = [
                {"label": "कुल बिक्री" if lang == "hi" else "Total Sales", "value": f"₹{summary['totalSales']:,.0f}"},
                {"label": "कुल खर्च" if lang == "hi" else "Total Expenses", "value": f"₹{summary['totalExpenses']:,.0f}"},
                {"label": "अनुमानित मुनाफा" if lang == "hi" else "Estimated Profit", "value": f"₹{summary['estimatedProfit']:,.0f}"},
                {"label": "ग्राहक बकाया" if lang == "hi" else "Outstanding", "value": f"₹{summary['totalOutstanding']:,.0f}"},
            ]

        state["status"] = "answered"
        state["metrics_used"] = metrics_chips
        state["final_response"] = answer
        _log_step(state, "FinancialAgent", "calculate_intelligence", t0, state["instruction"], answer)
        return state

    # ------------------------------------------------------------------
    # Node 10: Consolidated Shop Health & Attention Agent
    # ------------------------------------------------------------------
    def overview_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        lang = state.get("response_language", "en")
        ov = self.tools.get_business_overview()
        fin = ov["financial"]
        low_stock = ov["lowStockItems"]
        top_debtors = ov["topDebtors"]
        unusual = ov["unusualExpenses"]

        # Log specialist tool participation for observability
        _log_step(state, "InventoryAgent", "overview_stock_scan", t0, "Check low stock", f"{len(low_stock)} low-stock items")
        _log_step(state, "CustomerAgent", "overview_credit_scan", t0, "Check receivables", f"₹{fin['totalOutstanding']:,.0f} receivable")
        _log_step(state, "FinancialAgent", "overview_financial_scan", t0, "Check profit/expenses", f"Month profit ₹{fin['thisMonthProfit']:,.0f}")

        low_names_en = ", ".join(f"{p['name']} ({p['stock_quantity']:g} {p['unit']})" for p in low_stock[:4]) or "none"
        low_names_hi = ", ".join(f"{p['name']} ({p['stock_quantity']:g} {p['unit']})" for p in low_stock[:4]) or "कोई नहीं"
        debtor_str = ", ".join(f"{c['name']} (₹{float(c['outstanding_balance']):,.0f})" for c in top_debtors[:3]) or ("none" if lang != "hi" else "कोई नहीं")

        en_notes: List[str] = [
            f"Today's sales are ₹{fin['todaySales']:,.0f} and this month's sales are ₹{fin['thisMonthSales']:,.0f} (estimated month profit ₹{fin['thisMonthProfit']:,.0f}).",
            f"Customer receivables: ₹{fin['totalOutstanding']:,.0f} pending ({ov['overduePaymentsCount']} overdue; top balances: {debtor_str}).",
            f"Inventory alerts: {len(low_stock)} low-stock product(s) needing restock ({low_names_en}).",
        ]
        if unusual:
            en_notes.append(f"Expense spike alert: {unusual[0]['description']} (₹{unusual[0]['amount']:,.0f}).")

        hi_notes: List[str] = [
            f"आज की बिक्री ₹{fin['todaySales']:,.0f} और इस महीने की बिक्री ₹{fin['thisMonthSales']:,.0f} है (मासिक अनुमानित मुनाफा ₹{fin['thisMonthProfit']:,.0f})।",
            f"ग्राहक बकाया: कुल ₹{fin['totalOutstanding']:,.0f} बाकी है ({ov['overduePaymentsCount']} अतिदेय; प्रमुख: {debtor_str})।",
            f"स्टॉक चेतावनी: {len(low_stock)} उत्पाद कम स्टॉक में हैं ({low_names_hi}) — जल्द रीस्टॉक करें।",
        ]
        if unusual:
            hi_notes.append(f"असामान्य खर्च चेतावनी: {unusual[0]['description']} (₹{unusual[0]['amount']:,.0f})।")

        answer = bilingually_format(lang, " ".join(en_notes), " ".join(hi_notes))
        state["status"] = "answered"
        state["metrics_used"] = [
            {"label": "मासिक बिक्री" if lang == "hi" else "Month Sales", "value": f"₹{fin['thisMonthSales']:,.0f}"},
            {"label": "कम स्टॉक" if lang == "hi" else "Low Stock", "value": str(len(low_stock))},
            {"label": "ग्राहक बकाया" if lang == "hi" else "Receivable", "value": f"₹{fin['totalOutstanding']:,.0f}"},
            {"label": "अनुमानित मुनाफा" if lang == "hi" else "Month Profit", "value": f"₹{fin['thisMonthProfit']:,.0f}"},
        ]
        state["final_response"] = answer
        _log_step(state, "OverviewAgent", "consolidate_shop_health", t0, state["instruction"], answer)
        return state

    # ------------------------------------------------------------------
    # Node 11: Offline FAISS Knowledge RAG Agent
    # ------------------------------------------------------------------
    def rag_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        lang = state.get("response_language", "en")
        res = self.rag.answer_query(state["instruction"], top_k=4, response_language=lang)
        state["status"] = "answered"
        state["final_response"] = res["answer"]
        state["rag_sources"] = res["sources"]
        _log_step(
            state,
            "KnowledgeRAGAgent",
            "semantic_search_and_answer",
            t0,
            state["instruction"],
            f"Retrieved {len(res['sources'])} FAISS chunks ({res['embedding_engine']})",
        )
        return state

    # ------------------------------------------------------------------
    # Conditional Graph Routing
    # ------------------------------------------------------------------
    def _route_from_supervisor(self, state: AgentState) -> str:
        if state.get("status") == "clarification_needed":
            return END
        intent = state.get("intent")
        if intent == "business_overview":
            return "overview_agent"
        if intent in ("create_customer", "customer_ledger_query"):
            return "customer_agent"
        if intent in ("inventory_query", "update_inventory", "replenishment_check", "record_purchase"):
            return "inventory_agent"
        if intent == "record_expense":
            return "expense_agent"
        if intent == "retrieve_invoices":
            return "invoice_agent"
        if intent == "financial_query":
            return "financial_agent"
        if intent == "rag_query":
            return "rag_agent"
        # record_sale, record_payment, generate_invoice go through customer_agent first
        return "customer_agent"

    def _route_from_customer(self, state: AgentState) -> str:
        if state.get("status") in ("clarification_needed", "answered", "awaiting_confirmation"):
            return END
        intent = state.get("intent")
        if intent == "record_payment":
            return "payment_agent"
        return "inventory_agent"

    def _route_from_inventory(self, state: AgentState) -> str:
        if state.get("status") in ("clarification_needed", "answered", "awaiting_confirmation"):
            return END
        intent = state.get("intent")
        if intent in ("replenishment_check", "record_purchase"):
            return "procurement_agent"
        if intent == "generate_invoice":
            return "invoice_agent"
        return "sales_agent"

    def _build_graph(self):
        builder = StateGraph(AgentState)
        builder.add_node("supervisor_agent", self.supervisor_node)
        builder.add_node("customer_agent", self.customer_node)
        builder.add_node("inventory_agent", self.inventory_node)
        builder.add_node("sales_agent", self.sales_node)
        builder.add_node("payment_agent", self.payment_node)
        builder.add_node("expense_agent", self.expense_node)
        builder.add_node("procurement_agent", self.procurement_node)
        builder.add_node("invoice_agent", self.invoice_node)
        builder.add_node("financial_agent", self.financial_node)
        builder.add_node("overview_agent", self.overview_node)
        builder.add_node("rag_agent", self.rag_node)

        builder.add_edge(START, "supervisor_agent")
        builder.add_conditional_edges(
            "supervisor_agent",
            self._route_from_supervisor,
            {
                "customer_agent": "customer_agent",
                "inventory_agent": "inventory_agent",
                "expense_agent": "expense_agent",
                "invoice_agent": "invoice_agent",
                "financial_agent": "financial_agent",
                "overview_agent": "overview_agent",
                "rag_agent": "rag_agent",
                END: END,
            },
        )
        builder.add_conditional_edges(
            "customer_agent",
            self._route_from_customer,
            {
                "payment_agent": "payment_agent",
                "inventory_agent": "inventory_agent",
                END: END,
            },
        )
        builder.add_conditional_edges(
            "inventory_agent",
            self._route_from_inventory,
            {
                "sales_agent": "sales_agent",
                "procurement_agent": "procurement_agent",
                "invoice_agent": "invoice_agent",
                END: END,
            },
        )
        for terminal in ("sales_agent", "payment_agent", "expense_agent", "procurement_agent", "invoice_agent", "financial_agent", "overview_agent", "rag_agent"):
            builder.add_edge(terminal, END)

        return builder.compile(checkpointer=self.checkpointer)

    # ------------------------------------------------------------------
    # Public Execution Entrypoints
    # ------------------------------------------------------------------
    def run_instruction(
        self,
        instruction: str,
        language: str = "auto",
        selected_customer_id: Optional[str] = None,
        whisper_detected_lang: Optional[str] = None,
    ) -> Dict[str, Any]:
        workflow_id = new_id("wf")
        thread_id = f"thr-{uuid.uuid4().hex[:10]}"
        initial_state: AgentState = {
            "workflow_id": workflow_id,
            "thread_id": thread_id,
            "instruction": instruction,
            "language": language,
            "whisper_detected_lang": whisper_detected_lang,
            "selected_customer_id": selected_customer_id,
            "active_agents": [],
            "agent_logs": [],
            "disambiguation_options": [],
            "metrics_used": [],
            "rag_sources": [],
        }
        final_state = self.graph.invoke(
            initial_state,
            config={"configurable": {"thread_id": thread_id}},
        )

        self.db.save_workflow_run(
            workflow_id=workflow_id,
            thread_id=thread_id,
            business_id=final_state.get("business_id", "biz-sharma-kirana"),
            workflow_type=final_state.get("intent", "unknown"),
            user_instruction=instruction,
            status=final_state.get("status", "answered"),
            proposed_payload=final_state.get("proposed_action"),
            final_response=final_state.get("final_response", ""),
            active_agents=final_state.get("active_agents", []),
            agent_logs=final_state.get("agent_logs", []),
        )

        return {
            "workflow_id": workflow_id,
            "thread_id": thread_id,
            "intent": final_state.get("intent"),
            "status": final_state.get("status"),
            "detected_language": final_state.get("detected_language", "en"),
            "response_language": final_state.get("response_language", "en"),
            "final_response": final_state.get("final_response"),
            "proposed_action": final_state.get("proposed_action"),
            "clarification_question": final_state.get("clarification_question"),
            "disambiguation_options": final_state.get("disambiguation_options", []),
            "metrics_used": final_state.get("metrics_used", []),
            "rag_sources": final_state.get("rag_sources", []),
            "active_agents": final_state.get("active_agents", []),
            "agent_logs": final_state.get("agent_logs", []),
        }

    def confirm_workflow(self, workflow_id: str, edited_payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        overview = self.db.get_workflow_overview(limit=100)
        wf = next((w for w in overview["workflows"] if w["id"] == workflow_id), None)
        if not wf and not edited_payload:
            raise ValueError("Workflow not found and no payload supplied.")

        base_payload = (wf["proposed_payload"] if wf else None) or {}
        payload = {**base_payload, **(edited_payload or {})}
        if not payload:
            raise ValueError("This workflow has no confirmable action.")

        wf_type = payload.get("workflowType") or payload.get("type") or "sale"
        lang = payload.get("responseLanguage") or ("hi" if payload.get("voiceLanguage") == "hi" else "en")
        executed_ops: List[str] = []

        if wf_type == "update_inventory":
            res = self.tools.update_inventory(
                product_id_or_name=payload.get("productId") or payload.get("productName") or "",
                stock_quantity=payload.get("stockQuantity") if payload.get("deltaQuantity") is None else None,
                delta_quantity=payload.get("deltaQuantity"),
                workflow_id=workflow_id,
            )
            executed_ops = [f"Inventory updated: {res['name']} = {res['stock_quantity']:g} {res['unit']}"]
            final_msg = bilingually_format(
                lang,
                f"Stock updated successfully: {res['name']} is now {res['stock_quantity']:g} {res['unit']}.",
                f"{res['name']} का स्टॉक सफलतापूर्वक अपडेट हो गया है। नया स्टॉक: {res['stock_quantity']:g} {res['unit']}।",
            )
            extra = {"inventory_update": res}

        elif wf_type == "replenishment_order":
            res = self.db.execute_replenishment_purchase(
                items=payload["items"],
                supplier_id=payload.get("supplierId"),
                payment_status=payload.get("paymentStatus", "paid"),
                workflow_id=workflow_id,
            )
            executed_ops = [f"Procurement purchase recorded & {len(payload['items'])} item(s) restocked"]
            final_msg = bilingually_format(
                lang,
                f"Replenishment order executed for {len(payload['items'])} product(s) totalling ₹{float(payload.get('amount') or 0):,.2f}. Stock increased.",
                f"{len(payload['items'])} उत्पादों के लिए ₹{float(payload.get('amount') or 0):,.2f} की खरीद दर्ज कर दी गई है और स्टॉक बढ़ा दिया गया है।",
            )
            extra = res

        elif wf_type == "purchase":
            res = self.tools.record_purchase(payload, workflow_id=workflow_id)
            sup_name = payload.get("supplierName") or "Supplier"
            executed_ops = [f"Purchase order from {sup_name} recorded", "Inventory increased", "Supplier ledger updated"]
            final_msg = bilingually_format(
                lang,
                f"Purchase order of ₹{float(payload.get('amount') or 0):,.2f} from {sup_name} recorded and inventory restocked.",
                f"{sup_name} से ₹{float(payload.get('amount') or 0):,.2f} का खरीद ऑर्डर सफलतापूर्वक दर्ज हो गया है और स्टॉक जोड़ दिया गया है।",
            )
            extra = res

        elif wf_type == "payment_received":
            res = self.tools.record_payment(payload, workflow_id=workflow_id)
            cname = payload.get("customerName") or "Customer"
            executed_ops = [f"Payment received from {cname}", "Customer outstanding reduced", "Payment ledger updated"]
            final_msg = bilingually_format(
                lang,
                f"Recorded ₹{float(payload.get('amount') or 0):,.2f} payment for {cname}. Customer balance has been updated.",
                f"{cname} के लिए ₹{float(payload.get('amount') or 0):,.2f} का भुगतान सफलतापूर्वक दर्ज कर दिया गया है और बकाया बैलेंस अपडेट हो गया है।",
            )
            extra = res

        elif wf_type == "expense":
            res = self.tools.record_expense(payload, workflow_id=workflow_id)
            cat = payload.get("category") or "Expense"
            executed_ops = [f"Expense recorded ({cat})", "Financial profit updated"]
            final_msg = bilingually_format(
                lang,
                f"Saved ₹{float(payload.get('amount') or 0):,.2f} expense under '{cat}'.",
                f"'{cat}' श्रेणी में ₹{float(payload.get('amount') or 0):,.2f} का खर्च सफलतापूर्वक दर्ज कर दिया गया है।",
            )
            extra = res

        elif wf_type == "generate_invoice":
            res = self.tools.generate_invoice(payload, workflow_id=workflow_id)
            inv = res.get("invoice") if isinstance(res.get("invoice"), dict) else res
            inv_num = inv.get("invoice_number") or "Invoice"
            cname = payload.get("customerName") or "Customer"
            executed_ops = [f"Generated invoice {inv_num} for {cname}"]
            final_msg = bilingually_format(
                lang,
                f"Generated invoice {inv_num} of ₹{float(payload.get('amount') or 0):,.2f} for {cname}.",
                f"{cname} के लिए ₹{float(payload.get('amount') or 0):,.2f} का बिल {inv_num} सफलतापूर्वक बन गया है।",
            )
            extra = {"invoice": inv}

        else:
            # sale or credit_sale (with optional invoice generation)
            res = self.tools.record_sale(payload, workflow_id=workflow_id)
            tx_label_hi = "उधार बिक्री" if wf_type == "credit_sale" else "बिक्री"
            tx_label_en = "Credit sale" if wf_type == "credit_sale" else "Sale"
            cname = payload.get("customerName")
            executed_ops = ["Sale transaction saved", "Inventory stock deducted"]
            if wf_type == "credit_sale":
                executed_ops.append("Customer credit balance updated")
            if res.get("invoice"):
                executed_ops.append(f"Invoice {res['invoice']['invoice_number']} generated")
            final_msg = bilingually_format(
                lang,
                f"{tx_label_en} of ₹{float(payload.get('amount') or 0):,.2f}{f' for {cname}' if cname else ''} committed across sales, stock, and ledger.",
                f"{f'{cname} के नाम ' if cname else ''}₹{float(payload.get('amount') or 0):,.2f} की {tx_label_hi} सफलतापूर्वक दर्ज कर दी गई है (बिक्री, स्टॉक और खाता अपडेट)।",
            )
            extra = res

        self.db.update_workflow_status(workflow_id, "completed", final_response=final_msg)
        self.rag.rebuild_index()
        return {
            "ok": True,
            "workflow_id": workflow_id,
            "response_language": lang,
            "final_response": final_msg,
            "executed_operations": executed_ops,
            **extra,
        }

    def compute_financial_summary(self) -> Dict[str, Any]:
        return self.tools.get_financial_summary()
