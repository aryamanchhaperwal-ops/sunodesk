"""
SunoDesk Phase 2 — LangGraph Multi-Agent Orchestration Engine.
Coordinates 6 specialized agents through typed StateGraph, conditional routing,
checkpointer persistence, structured confirmation gates, and full audit logging.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Literal, Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from backend.db import Database, new_id
from backend.language import bilingually_format
from backend.llm import LocalLLMClient, parse_instruction_deterministic
from backend.rag import OfflineRAGStore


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
            "output_summary": output_summary[:240],
            "duration_ms": duration_ms,
        }
    )


class SunoDeskOrchestrator:
    def __init__(self, db: Database, llm: LocalLLMClient, rag: OfflineRAGStore):
        self.db = db
        self.llm = llm
        self.rag = rag
        self.checkpointer = MemorySaver()
        self.graph = self._build_graph()

    # ------------------------------------------------------------------
    # Node 1: Business Assistant / Supervisor Agent
    # ------------------------------------------------------------------
    def supervisor_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        snap = self.db.get_snapshot()
        customers = snap["customers"]
        products = snap["products"]
        instruction = state["instruction"]

        # Deterministic bilingual parse first (guarantees Hindi/English precision)
        det = parse_instruction_deterministic(
            instruction,
            customers,
            products,
            selected_language=state.get("language", "en"),
            whisper_detected_lang=state.get("whisper_detected_lang"),
        )
        detected_lang = det.get("detectedLanguage", "en")
        response_lang = det.get("responseLanguage", "en")
        state["detected_language"] = detected_lang
        state["response_language"] = response_lang

        # Optional enrichment from Local Ollama LLM for complex phrasing
        llm_status = self.llm.get_status()
        llm_used = False
        if llm_status.get("available") and det.get("intent") == "record_transaction":
            cust_names = ", ".join(c["name"] for c in customers[:15])
            prod_names = ", ".join(p["name"] for p in products[:15])
            sys_p = (
                "Extract structured JSON from this Indian retail voice command. "
                f"Customers: {cust_names}. Products: {prod_names}. "
                'Keys: intent ("record_transaction"|"financial_query"|"replenishment_check"|"rag_query"), '
                'transactionType ("sale"|"credit_sale"|"purchase"|"expense"|"payment_received"), '
                "amount (number or null), customerName (string or null), category (string)."
            )
            llm_json = self.llm.generate_json(sys_p, instruction, timeout=12.0)
            if isinstance(llm_json, dict) and llm_json.get("intent"):
                llm_used = True
                if det.get("amount") is None and isinstance(llm_json.get("amount"), (int, float)):
                    det["amount"] = float(llm_json["amount"])
                if not det.get("customerName") and isinstance(llm_json.get("customerName"), str):
                    cand = llm_json["customerName"].strip()
                    first_tok = cand.split()[0].lower() if cand else ""
                    if first_tok and len(first_tok) >= 3 and first_tok in instruction.lower():
                        det["customerName"] = cand

        intent = det.get("intent", "record_transaction")
        state["intent"] = intent
        state["parsed"] = det
        state["business_id"] = snap["business"]["id"]

        _log_step(
            state,
            "SupervisorAgent",
            "intent_and_routing",
            t0,
            instruction,
            f"intent={intent}, detected={detected_lang}, response={response_lang}, llm={llm_used}",
        )
        return state

    # ------------------------------------------------------------------
    # Node 2: Customer Agent
    # ------------------------------------------------------------------
    def customer_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        snap = self.db.get_snapshot()
        customers = snap["customers"]
        parsed = state.get("parsed", {})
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
                    c for c in customers
                    if c["name"].lower() == target or c["name"].lower().startswith(target)
                ]

        # Disambiguation check if multiple customers match
        lang = state.get("response_language", "en")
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
            state["clarification_question"] = bilingually_format(
                lang,
                f"Multiple customers match '{parsed.get('customerName')}'. Please select which customer you mean:",
                f"'{parsed.get('customerName')}' नाम से एक से अधिक ग्राहक हैं। कृपया सही ग्राहक चुनें:",
            )
            state["final_response"] = state["clarification_question"]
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
        if tx_type in ("credit_sale", "payment_received") and not cust and not parsed.get("customerName"):
            state["status"] = "clarification_needed"
            state["clarification_question"] = bilingually_format(
                lang,
                "Which customer is this credit sale for?" if tx_type == "credit_sale" else "Which customer made this payment?",
                "यह उधार बिक्री किस ग्राहक के लिए है?" if tx_type == "credit_sale" else "यह पेमेंट किस ग्राहक से प्राप्त हुआ है?",
            )
            state["final_response"] = state["clarification_question"]
            _log_step(
                state,
                "CustomerAgent",
                "validate_customer",
                t0,
                tx_type,
                "Missing customer name for credit/payment workflow",
                status="clarification_needed",
            )
            return state

        credit_warning = None
        if cust and tx_type == "credit_sale":
            projected = float(cust["outstanding_balance"]) + float(parsed.get("amount") or 0)
            limit = float(cust.get("credit_limit") or 25000)
            if projected > limit:
                credit_warning = f"Warning: New balance ₹{projected:,.0f} exceeds credit limit ₹{limit:,.0f}."

        state["customer_context"] = {
            "customer": cust,
            "customerName": cust["name"] if cust else parsed.get("customerName"),
            "customerId": cust["id"] if cust else None,
            "currentBalance": cust["outstanding_balance"] if cust else 0.0,
            "creditWarning": credit_warning,
        }
        _log_step(
            state,
            "CustomerAgent",
            "resolve_customer",
            t0,
            str(parsed.get("customerName") or "Walk-in"),
            f"Resolved: {state['customer_context']['customerName'] or 'Walk-in'} (bal ₹{state['customer_context']['currentBalance']})",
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
        lang = state.get("response_language", "en")

        if intent == "inventory_query":
            matched = state.get("parsed", {}).get("matchedProducts") or []
            target_prods = matched if matched else [
                p for p in products if float(p["stock_quantity"]) <= float(p["low_stock_threshold"])
            ]
            if not target_prods:
                target_prods = products[:5]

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
                    f"Showing {len(target_prods)} inventory items: " + "; ".join(f"{p['name']} ({p['stock_quantity']:g} {p['unit']})" for p in target_prods),
                    f"{len(target_prods)} उत्पादों का स्टॉक: " + "; ".join(f"{p['name']} ({p['stock_quantity']:g} {p['unit']})" for p in target_prods),
                )

            state["status"] = "answered"
            state["metrics_used"] = [
                {"label": p["name"], "value": f"{p['stock_quantity']:g} {p['unit']}"}
                for p in target_prods[:4]
            ]
            state["final_response"] = answer
            _log_step(state, "InventoryAgent", "query_stock", t0, state["instruction"], answer)
            return state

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

        parsed = state.get("parsed", {})
        tx_type = parsed.get("transactionType", "sale")
        items = parsed.get("items") or []
        prod_by_id = {p["id"]: p for p in products}

        warnings: List[str] = []
        low_after_sale: List[str] = []
        stock_blocked = False

        for it in items:
            prod = prod_by_id.get(it.get("productId"))
            if not prod:
                continue
            qty = float(it.get("quantity") or 1)
            cur_stock = float(prod["stock_quantity"])
            if tx_type in ("sale", "credit_sale"):
                if cur_stock < qty:
                    stock_blocked = True
                    warnings.append(
                        f"Insufficient stock for {prod['name']}: only {cur_stock} {prod['unit']} available, requested {qty}."
                    )
                elif cur_stock - qty <= float(prod["low_stock_threshold"]):
                    low_after_sale.append(
                        f"{prod['name']} will drop to {cur_stock - qty:g} {prod['unit']} (threshold {prod['low_stock_threshold']})"
                    )

        if stock_blocked:
            state["status"] = "clarification_needed"
            state["clarification_question"] = (
                "अपर्याप्त स्टॉक: " + " ".join(warnings) if lang == "hi" else " ".join(warnings)
            )
            state["final_response"] = state["clarification_question"]
            _log_step(
                state,
                "InventoryAgent",
                "validate_stock",
                t0,
                f"{len(items)} items",
                state["clarification_question"],
                status="blocked",
            )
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
            f"Stock OK. Low-stock notices: {len(low_after_sale)}",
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
        amount = parsed.get("amount")
        items = parsed.get("items") or []

        if amount is None or float(amount) <= 0:
            state["status"] = "clarification_needed"
            state["clarification_question"] = bilingually_format(
                lang,
                f"What is the exact total amount (in ₹) for {cust_ctx.get('customerName') or 'this transaction'}?",
                f"{cust_ctx.get('customerName') or 'इस लेन-देन'} की कुल राशि (₹ में) कितनी है?",
            )
            state["final_response"] = state["clarification_question"]
            _log_step(
                state,
                "SalesAgent",
                "validate_sale",
                t0,
                state["instruction"],
                "Amount missing — requesting clarification",
                status="clarification_needed",
            )
            return state

        # Build clean human description
        cust_name = cust_ctx.get("customerName")
        item_desc = ", ".join(f"{it['quantity']:g} {it['productName']}" for it in items)
        desc = item_desc or parsed.get("description") or f"{tx_type.replace('_', ' ').title()}"
        if cust_name and cust_name.lower() not in desc.lower():
            desc = f"{desc} — {cust_name}"

        proposed = {
            "workflowType": tx_type,
            "type": tx_type,
            "amount": round(float(amount), 2),
            "customerId": cust_ctx.get("customerId"),
            "customerName": cust_name,
            "items": items,
            "quantity": sum(it["quantity"] for it in items) if items else 1,
            "paymentMethod": parsed.get("paymentMethod", "cash"),
            "paymentStatus": "pending" if tx_type == "credit_sale" else "paid",
            "dueDate": parsed.get("dueDate"),
            "dueDateLabel": parsed.get("dueDateLabel"),
            "category": parsed.get("category", "Retail Sale"),
            "description": desc,
            "voiceTranscript": state["instruction"],
            "voiceLanguage": state.get("language", "hinglish"),
            "warnings": [
                w for w in [cust_ctx.get("creditWarning"), *(inv_ctx.get("lowAfterSale") or [])] if w
            ],
        }

        state["proposed_action"] = proposed
        state["status"] = "awaiting_confirmation"
        due_part = f" (due {proposed['dueDateLabel'] or proposed['dueDate']})" if proposed.get("dueDate") else ""
        due_part_hi = f" (भुगतान: {proposed['dueDateLabel'] or proposed['dueDate']})" if proposed.get("dueDate") else ""
        tx_hi_label = {
            "sale": "बिक्री",
            "credit_sale": "उधार बिक्री",
            "payment_received": "पेमेंट प्राप्ति",
        }.get(tx_type, "लेन-देन")
        state["final_response"] = bilingually_format(
            lang,
            (
                f"Prepared {tx_type.replace('_', ' ')} of ₹{proposed['amount']:,.2f}"
                f"{f' for {cust_name}' if cust_name else ''}{due_part}. Please confirm to commit to SQLite."
            ),
            (
                f"{f'{cust_name} के लिए ' if cust_name else ''}₹{proposed['amount']:,.2f} की {tx_hi_label}"
                f"{f' ({item_desc})' if item_desc else ''}{due_part_hi} तैयार है। कृपया पुष्टि करें।"
            ),
        )
        _log_step(
            state,
            "SalesAgent",
            "prepare_sale_proposal",
            t0,
            f"type={tx_type}, items={len(items)}",
            state["final_response"],
        )
        return state

    # ------------------------------------------------------------------
    # Node 5: Procurement Agent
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
                    "सभी उत्पाद अभी न्यूनतम स्टॉक सीमा से ऊपर हैं। अभी रीस्टॉक की आवश्यकता नहीं है।",
                )
                _log_step(state, "ProcurementAgent", "prepare_replenishment", t0, "0 low items", "Stock healthy")
                return state

            order_items = []
            total_cost = 0.0
            for p in low_items:
                target_qty = max(10.0, float(p["low_stock_threshold"]) * 2.0)
                rec_qty = round(max(5.0, target_qty - float(p["stock_quantity"])), 2)
                unit_cost = float(p["purchase_price"])
                line_cost = round(rec_qty * unit_cost, 2)
                total_cost += line_cost
                order_items.append(
                    {
                        "productId": p["id"],
                        "productName": p["name"],
                        "currentStock": p["stock_quantity"],
                        "threshold": p["low_stock_threshold"],
                        "unit": p["unit"],
                        "quantity": rec_qty,
                        "unitCost": unit_cost,
                        "lineTotal": line_cost,
                    }
                )

            primary_supplier = suppliers[0] if suppliers else None
            state["proposed_action"] = {
                "workflowType": "replenishment_order",
                "type": "purchase",
                "amount": round(total_cost, 2),
                "supplierId": primary_supplier["id"] if primary_supplier else None,
                "supplierName": primary_supplier["name"] if primary_supplier else "Wholesale Supplier",
                "paymentStatus": "paid",
                "items": order_items,
                "description": f"Automated replenishment for {len(order_items)} low-stock items",
            }
            state["status"] = "awaiting_confirmation"
            state["final_response"] = bilingually_format(
                lang,
                (
                    f"Prepared replenishment list for {len(order_items)} low-stock products "
                    f"totalling ₹{total_cost:,.2f} via {state['proposed_action']['supplierName']}. Approve to record purchase & restock."
                ),
                (
                    f"{len(order_items)} कम स्टॉक उत्पादों के लिए ₹{total_cost:,.2f} की खरीद सूची "
                    f"({state['proposed_action']['supplierName']}) तैयार है। स्टॉक बढ़ाने के लिए पुष्टि करें।"
                ),
            )
            _log_step(state, "ProcurementAgent", "prepare_replenishment", t0, f"{len(low_items)} low items", state["final_response"])
            return state

        # Direct purchase instruction
        amount = parsed.get("amount")
        if amount is None or float(amount) <= 0:
            state["status"] = "clarification_needed"
            state["clarification_question"] = "What is the purchase amount in ₹?"
            state["final_response"] = state["clarification_question"]
            _log_step(state, "ProcurementAgent", "prepare_purchase", t0, state["instruction"], "Missing amount", status="clarification_needed")
            return state

        sup = suppliers[0] if suppliers else None
        items = parsed.get("items") or []
        state["proposed_action"] = {
            "workflowType": "purchase",
            "type": "purchase",
            "amount": round(float(amount), 2),
            "supplierId": sup["id"] if sup else None,
            "supplierName": sup["name"] if sup else "Local Wholesale Supplier",
            "items": items,
            "quantity": sum(it["quantity"] for it in items) if items else 1,
            "paymentMethod": "cash",
            "paymentStatus": "paid",
            "category": "Business Purchase",
            "description": parsed.get("description") or "Business stock purchase",
            "voiceTranscript": state["instruction"],
            "voiceLanguage": state.get("language", "hinglish"),
        }
        state["status"] = "awaiting_confirmation"
        state["final_response"] = (
            f"Prepared stock purchase of ₹{float(amount):,.2f}. Please confirm to record in SQLite & update stock."
        )
        _log_step(state, "ProcurementAgent", "prepare_purchase", t0, state["instruction"], state["final_response"])
        return state

    # ------------------------------------------------------------------
    # Node 6: Financial Intelligence Agent
    # ------------------------------------------------------------------
    def financial_node(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        parsed = state.get("parsed", {})
        intent = state.get("intent")

        if intent == "record_transaction" and parsed.get("transactionType") == "expense":
            amount = parsed.get("amount")
            if amount is None or float(amount) <= 0:
                state["status"] = "clarification_needed"
                state["clarification_question"] = "What was the expense amount in ₹?"
                state["final_response"] = state["clarification_question"]
                _log_step(state, "FinancialAgent", "prepare_expense", t0, state["instruction"], "Missing expense amount", status="clarification_needed")
                return state

            state["proposed_action"] = {
                "workflowType": "expense",
                "type": "expense",
                "amount": round(float(amount), 2),
                "quantity": 1,
                "paymentMethod": parsed.get("paymentMethod", "cash"),
                "paymentStatus": "paid",
                "category": parsed.get("category", "General Expense"),
                "description": parsed.get("description") or "Shop expense",
                "voiceTranscript": state["instruction"],
                "voiceLanguage": state.get("language", "hinglish"),
            }
            state["status"] = "awaiting_confirmation"
            state["final_response"] = (
                f"Prepared expense entry of ₹{float(amount):,.2f} ({parsed.get('category')}). Please confirm to save."
            )
            _log_step(state, "FinancialAgent", "prepare_expense", t0, state["instruction"], state["final_response"])
            return state

        # Financial intelligence query — strictly calculated from SQLite
        summary = self.compute_financial_summary()
        q = state["instruction"].lower()
        lang = state.get("response_language", "en")

        metrics_chips = [
            {"label": "कुल बिक्री" if lang == "hi" else "Total Sales", "value": f"₹{summary['totalSales']:,.0f}"},
            {"label": "कुल खर्च" if lang == "hi" else "Total Expenses", "value": f"₹{summary['totalExpenses']:,.0f}"},
            {"label": "अनुमानित लाभ" if lang == "hi" else "Estimated Profit", "value": f"₹{summary['estimatedProfit']:,.0f}"},
            {"label": "ग्राहक बकाया" if lang == "hi" else "Outstanding Credit", "value": f"₹{summary['totalOutstanding']:,.0f}"},
        ]

        owe_names = ", ".join(
            f"{c['name']} (₹{c['outstanding_balance']:,.0f})" for c in summary["outstandingCustomers"][:5]
        )
        anomaly_note = (
            f" Unusual expense alert: {summary['unusualExpenses'][0]['description']} (₹{summary['unusualExpenses'][0]['amount']:,.0f})."
            if summary["unusualExpenses"]
            else ""
        )
        anomaly_note_hi = (
            f" असामान्य खर्च चेतावनी: {summary['unusualExpenses'][0]['description']} (₹{summary['unusualExpenses'][0]['amount']:,.0f})।"
            if summary["unusualExpenses"]
            else ""
        )

        is_receivables_q = any(k in q for k in ("owe", "pending", "udhaar", "बकाया", "ग्राहक", "ग्राहकों", "पैसा")) and "total sales" not in q
        if is_receivables_q:
            det_answer = bilingually_format(
                lang,
                (
                    f"Customers currently owe a total of ₹{summary['totalOutstanding']:,.0f}"
                    f"{f': {owe_names}' if owe_names else '.'} "
                    f"(Today's sales ₹{summary['todaySales']:,.0f}, net earnings ₹{summary['todayProfit']:,.0f}).{anomaly_note}"
                ),
                (
                    f"ग्राहकों पर कुल ₹{summary['totalOutstanding']:,.0f} बकाया है"
                    f"{f': {owe_names}' if owe_names else '।'} "
                    f"(आज की बिक्री ₹{summary['todaySales']:,.0f}, शुद्ध कमाई ₹{summary['todayProfit']:,.0f})।{anomaly_note_hi}"
                ),
            )
        else:
            det_answer = bilingually_format(
                lang,
                (
                    f"Total Sales: ₹{summary['totalSales']:,.0f} (Today: ₹{summary['todaySales']:,.0f}, 7-Day: ₹{summary['weekSales']:,.0f}), "
                    f"Total Expenses: ₹{summary['totalExpenses']:,.0f}, Stock Purchases: ₹{summary['totalPurchases']:,.0f}, "
                    f"Outstanding Customer Credit: ₹{summary['totalOutstanding']:,.0f}, Estimated Profit: ₹{summary['estimatedProfit']:,.0f}.{anomaly_note}"
                ),
                (
                    f"कुल बिक्री: ₹{summary['totalSales']:,.0f} (आज: ₹{summary['todaySales']:,.0f}), "
                    f"कुल खर्च: ₹{summary['totalExpenses']:,.0f}, स्टॉक खरीद: ₹{summary['totalPurchases']:,.0f}, "
                    f"ग्राहक बकाया: ₹{summary['totalOutstanding']:,.0f}, अनुमानित लाभ: ₹{summary['estimatedProfit']:,.0f}।{anomaly_note_hi}"
                ),
            )

        # Use authoritative deterministic SQLite answer directly so local 1B LLMs never alter/subtract figures.
        answer = det_answer

        state["status"] = "answered"
        state["metrics_used"] = metrics_chips
        state["final_response"] = answer
        _log_step(state, "FinancialAgent", "calculate_intelligence", t0, state["instruction"], answer)
        return state

    # ------------------------------------------------------------------
    # Node 7: RAG Knowledge Agent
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
    # Conditional Edges & Graph Compilation
    # ------------------------------------------------------------------
    def _route_from_supervisor(self, state: AgentState) -> str:
        intent = state.get("intent")
        if intent == "financial_query":
            return "financial_agent"
        if intent == "rag_query":
            return "rag_agent"
        if intent in ("replenishment_check", "inventory_query"):
            return "inventory_agent"
        tx_type = state.get("parsed", {}).get("transactionType", "sale")
        if tx_type == "purchase":
            return "inventory_agent"
        if tx_type == "expense":
            return "financial_agent"
        return "customer_agent"

    def _route_from_inventory(self, state: AgentState) -> str:
        if state.get("status") == "clarification_needed":
            return END
        if state.get("intent") == "inventory_query":
            return END
        if state.get("intent") == "replenishment_check":
            return "procurement_agent"
        if state.get("parsed", {}).get("transactionType") == "purchase":
            return "procurement_agent"
        return "sales_agent"

    def _build_graph(self):
        builder = StateGraph(AgentState)
        builder.add_node("supervisor_agent", self.supervisor_node)
        builder.add_node("customer_agent", self.customer_node)
        builder.add_node("inventory_agent", self.inventory_node)
        builder.add_node("sales_agent", self.sales_node)
        builder.add_node("procurement_agent", self.procurement_node)
        builder.add_node("financial_agent", self.financial_node)
        builder.add_node("rag_agent", self.rag_node)

        builder.add_edge(START, "supervisor_agent")
        builder.add_conditional_edges(
            "supervisor_agent",
            self._route_from_supervisor,
            {
                "customer_agent": "customer_agent",
                "inventory_agent": "inventory_agent",
                "financial_agent": "financial_agent",
                "rag_agent": "rag_agent",
            },
        )
        builder.add_edge("customer_agent", "inventory_agent")
        builder.add_conditional_edges(
            "inventory_agent",
            self._route_from_inventory,
            {
                "sales_agent": "sales_agent",
                "procurement_agent": "procurement_agent",
                END: END,
            },
        )
        builder.add_edge("sales_agent", END)
        builder.add_edge("procurement_agent", END)
        builder.add_edge("financial_agent", END)
        builder.add_edge("rag_agent", END)

        return builder.compile(checkpointer=self.checkpointer)

    # ------------------------------------------------------------------
    # Public Execution Entrypoints
    # ------------------------------------------------------------------
    def run_instruction(
        self,
        instruction: str,
        language: str = "en",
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
        overview = self.db.get_workflow_overview(limit=50)
        wf = next((w for w in overview["workflows"] if w["id"] == workflow_id), None)
        if not wf and not edited_payload:
            raise ValueError("Workflow not found and no payload supplied.")

        payload = edited_payload or (wf["proposed_payload"] if wf else None)
        if not payload:
            raise ValueError("This workflow has no confirmable action.")

        if payload.get("workflowType") == "replenishment_order":
            result = self.db.execute_replenishment_purchase(
                items=payload["items"],
                supplier_id=payload.get("supplierId"),
                payment_status=payload.get("paymentStatus", "paid"),
                workflow_id=workflow_id,
            )
        else:
            result = self.db.execute_transaction_workflow(payload, workflow_id=workflow_id)

        # Refresh local FAISS index so RAG immediately knows about the new sale/stock/balance
        self.rag.rebuild_index()
        return {"ok": True, "workflow_id": workflow_id, **result}

    def compute_financial_summary(self) -> Dict[str, Any]:
        snap = self.db.get_snapshot()
        txns = snap["transactions"]
        customers = snap["customers"]
        products = snap["products"]
        payments = snap["payments"]
        suppliers = snap.get("suppliers", [])

        today_str = datetime.now().strftime("%Y-%m-%d")
        week_cutoff = (datetime.now() - timedelta(days=6)).strftime("%Y-%m-%d")
        cur_ym = datetime.now().strftime("%Y-%m")
        prev_month = (datetime.now().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")

        def is_sale(t: Dict[str, Any]) -> bool:
            return t["type"] in ("sale", "credit_sale")

        today_sales = sum(t["amount"] for t in txns if is_sale(t) and t["transaction_date"][:10] == today_str)
        today_expenses = sum(t["amount"] for t in txns if t["type"] == "expense" and t["transaction_date"][:10] == today_str)
        week_sales = sum(t["amount"] for t in txns if is_sale(t) and t["transaction_date"][:10] >= week_cutoff)
        this_month_sales = sum(t["amount"] for t in txns if is_sale(t) and t["transaction_date"][:7] == cur_ym)
        last_month_sales = sum(t["amount"] for t in txns if is_sale(t) and t["transaction_date"][:7] == prev_month)
        total_sales = sum(t["amount"] for t in txns if is_sale(t))
        total_expenses = sum(t["amount"] for t in txns if t["type"] == "expense")
        total_purchases = sum(t["amount"] for t in txns if t["type"] == "purchase")

        expense_txns = [t for t in txns if t["type"] == "expense"]
        avg_exp = (sum(t["amount"] for t in expense_txns) / len(expense_txns)) if expense_txns else 0.0
        unusual = [t for t in expense_txns if avg_exp > 0 and t["amount"] >= avg_exp * 2.0]

        outstanding_custs = [c for c in customers if float(c["outstanding_balance"]) > 0]
        total_outstanding = sum(float(c["outstanding_balance"]) for c in outstanding_custs)
        supplier_payables = sum(float(s["outstanding_balance"]) for s in suppliers)
        low_stock = [p for p in products if float(p["stock_quantity"]) <= float(p["low_stock_threshold"])]

        return {
            "businessName": snap["business"]["name"],
            "todaySales": round(today_sales, 2),
            "todayExpenses": round(today_expenses, 2),
            "todayProfit": round(today_sales - today_expenses, 2),
            "weekSales": round(week_sales, 2),
            "thisMonthSales": round(this_month_sales, 2),
            "lastMonthSales": round(last_month_sales, 2),
            "totalSales": round(total_sales, 2),
            "totalExpenses": round(total_expenses, 2),
            "totalPurchases": round(total_purchases, 2),
            "estimatedProfit": round(total_sales - total_expenses - total_purchases, 2),
            "totalOutstanding": round(total_outstanding, 2),
            "outstandingCustomers": outstanding_custs,
            "supplierPayables": round(supplier_payables, 2),
            "lowStockCount": len(low_stock),
            "overduePaymentsCount": len([p for p in payments if p["status"] == "overdue"]),
            "unusualExpenses": unusual,
        }
