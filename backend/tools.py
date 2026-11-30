"""
SunoDesk Phase 4 — Authoritative Business Tool Layer.
All LangGraph specialized agents and REST endpoints route business operations
through these validated, ACID-transactional tools backed by SQLite.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from backend.db import Database, new_id, now_iso


class BusinessTools:
    def __init__(self, db: Database):
        self.db = db

    # ------------------------------------------------------------------
    # Customer Tools
    # ------------------------------------------------------------------
    def create_customer(
        self,
        name: str,
        phone: str = "",
        email: Optional[str] = None,
        notes: Optional[str] = None,
        workflow_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Customer name is required.")

        snap = self.db.get_snapshot()
        existing = next(
            (c for c in snap["customers"] if c["name"].lower() == clean_name.lower()),
            None,
        )
        if existing:
            # Update phone/notes if provided
            if (phone and phone.strip() != (existing.get("phone") or "").strip()) or email or notes:
                updated = self.update_customer(
                    existing["id"],
                    phone=phone or None,
                    email=email,
                    notes=notes,
                    workflow_id=workflow_id,
                )
                return {**updated, "already_existed": True, "created": False}
            return {**existing, "already_existed": True, "created": False}

        cid = self.db.upsert_customer(
            {
                "name": clean_name,
                "phone": phone.strip(),
                "email": email,
                "notes": notes or "Added via SunoDesk Voice OS",
            }
        )
        with self.db.transaction() as conn:
            biz_id = conn.execute("SELECT id FROM businesses LIMIT 1").fetchone()["id"]
            self.db._write_audit(
                conn,
                biz_id,
                workflow_id,
                "CustomerAgent",
                "create_customer",
                "customer",
                cid,
                None,
                {"name": clean_name, "phone": phone},
            )
        after = self.db.get_snapshot()
        created = next(c for c in after["customers"] if c["id"] == cid)
        return {**created, "already_existed": False, "created": True}

    def update_customer(
        self,
        customer_id: str,
        name: Optional[str] = None,
        phone: Optional[str] = None,
        email: Optional[str] = None,
        notes: Optional[str] = None,
        workflow_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        snap = self.db.get_snapshot()
        cur = next((c for c in snap["customers"] if c["id"] == customer_id), None)
        if not cur:
            raise ValueError(f"Customer '{customer_id}' not found.")

        payload = {
            "id": customer_id,
            "name": (name or cur["name"]).strip(),
            "phone": phone if phone is not None else cur.get("phone", ""),
            "email": email if email is not None else cur.get("email"),
            "notes": notes if notes is not None else cur.get("notes"),
            "next_due_date": cur.get("next_due_date"),
        }
        self.db.upsert_customer(payload)
        with self.db.transaction() as conn:
            self.db._write_audit(
                conn,
                cur["business_id"],
                workflow_id,
                "CustomerAgent",
                "update_customer",
                "customer",
                customer_id,
                {"phone": cur.get("phone"), "notes": cur.get("notes")},
                {"phone": payload["phone"], "notes": payload["notes"]},
            )
        after = self.db.get_snapshot()
        return next(c for c in after["customers"] if c["id"] == customer_id)

    def get_customer_ledger(self, customer_query: Optional[str] = None) -> Dict[str, Any]:
        snap = self.db.get_snapshot()
        customers = snap["customers"]
        if customer_query:
            q = customer_query.strip().lower()
            matches = [c for c in customers if c["name"].lower() == q or q in c["name"].lower()]
            if not matches:
                return {"found": False, "matches": [], "overdue": [c for c in customers if c["outstanding_balance"] > 0]}
            cust = matches[0]
            with self.db.connect() as conn:
                entries = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT * FROM customer_ledgers WHERE customer_id = ? ORDER BY created_at DESC LIMIT 20",
                        (cust["id"],),
                    ).fetchall()
                ]
            txns = [t for t in snap["transactions"] if t.get("customer_id") == cust["id"]][:15]
            return {"found": True, "customer": cust, "ledger_entries": entries, "transactions": txns}

        today = datetime.now().strftime("%Y-%m-%d")
        pending = [c for c in customers if float(c["outstanding_balance"]) > 0]
        overdue = [
            c for c in pending if c.get("next_due_date") and str(c["next_due_date"]) < today
        ]
        return {
            "found": True,
            "pending_customers": pending,
            "overdue_customers": overdue,
            "total_outstanding": round(sum(float(c["outstanding_balance"]) for c in pending), 2),
        }

    # ------------------------------------------------------------------
    # Sales, Payment, Expense & Purchase Tools
    # ------------------------------------------------------------------
    def record_sale(self, payload: Dict[str, Any], workflow_id: Optional[str] = None) -> Dict[str, Any]:
        res = self.db.execute_transaction_workflow(payload, workflow_id=workflow_id)
        invoice_info = None
        if payload.get("generateInvoice") and payload.get("customerName"):
            items = payload.get("items") or [
                {
                    "productId": None,
                    "description": payload.get("description") or "Retail Sale",
                    "quantity": float(payload.get("quantity") or 1),
                    "unitPrice": float(payload["amount"]) / max(1.0, float(payload.get("quantity") or 1)),
                }
            ]
            inv_id = self.db.create_invoice(
                {
                    "customerId": payload.get("customerId"),
                    "customerName": payload["customerName"],
                    "status": "pending" if payload.get("type") == "credit_sale" else "paid",
                    "dueDate": payload.get("dueDate"),
                    "taxPercent": 0,
                    "skipTransaction": True,
                    "workflowId": workflow_id,
                    "notes": "Generated automatically from voice sale workflow",
                    "items": [
                        {
                            "productId": it.get("productId"),
                            "description": it.get("productName") or it.get("description") or "Item",
                            "quantity": float(it.get("quantity") or 1),
                            "unitPrice": float(it.get("unitPrice") or (float(payload["amount"]) / max(1.0, float(payload.get("quantity") or 1)))),
                        }
                        for it in items
                    ],
                }
            )
            snap = self.db.get_snapshot()
            invoice_info = next((i for i in snap["invoices"] if i["id"] == inv_id), None)
        return {**res, "invoice": invoice_info}

    def record_payment(self, payload: Dict[str, Any], workflow_id: Optional[str] = None) -> Dict[str, Any]:
        pay_payload = {
            **payload,
            "type": "payment_received",
            "paymentStatus": "paid",
            "category": "Payment Received",
        }
        return self.db.execute_transaction_workflow(pay_payload, workflow_id=workflow_id)

    def record_expense(self, payload: Dict[str, Any], workflow_id: Optional[str] = None) -> Dict[str, Any]:
        exp_payload = {
            **payload,
            "type": "expense",
            "paymentStatus": "paid",
        }
        return self.db.execute_transaction_workflow(exp_payload, workflow_id=workflow_id)

    def record_purchase(self, payload: Dict[str, Any], workflow_id: Optional[str] = None) -> Dict[str, Any]:
        if payload.get("workflowType") == "replenishment_order":
            return self.db.execute_replenishment_purchase(
                items=payload["items"],
                supplier_id=payload.get("supplierId"),
                payment_status=payload.get("paymentStatus", "paid"),
                workflow_id=workflow_id,
            )
        pur_payload = {
            **payload,
            "type": "purchase",
        }
        return self.db.execute_transaction_workflow(pur_payload, workflow_id=workflow_id)

    # ------------------------------------------------------------------
    # Inventory Tools
    # ------------------------------------------------------------------
    def get_stock(self, matched_products: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        snap = self.db.get_snapshot()
        products = snap["products"]
        low_stock = [p for p in products if float(p["stock_quantity"]) <= float(p["low_stock_threshold"])]
        target = matched_products if matched_products else products
        return {
            "products": target,
            "low_stock": low_stock,
            "total_skus": len(products),
            "total_units": round(sum(float(p["stock_quantity"]) for p in products), 2),
        }

    def add_inventory(
        self,
        product_name: str,
        quantity: float,
        unit: str = "pcs",
        purchase_price: float = 0.0,
        selling_price: float = 0.0,
        category: str = "General",
        low_stock_threshold: float = 10.0,
        workflow_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if quantity < 0:
            raise ValueError("Stock quantity cannot be negative.")
        snap = self.db.get_snapshot()
        clean = product_name.strip().lower()
        existing = next(
            (
                p
                for p in snap["products"]
                if p["name"].lower() == clean
                or clean in p["name"].lower()
                or any(a.strip().lower() == clean for a in (p.get("aliases") or "").split(","))
            ),
            None,
        )
        if existing:
            return self.update_inventory(
                existing["id"],
                delta_quantity=quantity,
                purchase_price=purchase_price or None,
                selling_price=selling_price or None,
                workflow_id=workflow_id,
            )
        pid = self.db.upsert_product(
            {
                "name": product_name.strip(),
                "category": category,
                "unit": unit,
                "stock_quantity": quantity,
                "low_stock_threshold": low_stock_threshold,
                "purchase_price": purchase_price,
                "selling_price": selling_price,
            }
        )
        with self.db.transaction() as conn:
            biz_id = conn.execute("SELECT id FROM businesses LIMIT 1").fetchone()["id"]
            self.db._write_audit(
                conn,
                biz_id,
                workflow_id,
                "InventoryAgent",
                "add_inventory",
                "product",
                pid,
                None,
                {"name": product_name, "stock_quantity": quantity},
            )
        after = self.db.get_snapshot()
        return next(p for p in after["products"] if p["id"] == pid)

    def update_inventory(
        self,
        product_id_or_name: str,
        stock_quantity: Optional[float] = None,
        delta_quantity: Optional[float] = None,
        purchase_price: Optional[float] = None,
        selling_price: Optional[float] = None,
        workflow_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        snap = self.db.get_snapshot()
        key = product_id_or_name.strip().lower()
        prod = next(
            (
                p
                for p in snap["products"]
                if p["id"].lower() == key
                or p["name"].lower() == key
                or key in p["name"].lower()
                or any(a.strip().lower() == key for a in (p.get("aliases") or "").split(","))
            ),
            None,
        )
        if not prod:
            raise ValueError(f"Product '{product_id_or_name}' not found in inventory.")

        before_qty = float(prod["stock_quantity"])
        if stock_quantity is not None:
            next_qty = float(stock_quantity)
        elif delta_quantity is not None:
            next_qty = before_qty + float(delta_quantity)
        else:
            next_qty = before_qty

        if next_qty < 0:
            raise ValueError(f"Insufficient stock for {prod['name']}: available {before_qty} {prod['unit']}.")

        self.db.upsert_product(
            {
                "id": prod["id"],
                "name": prod["name"],
                "sku": prod.get("sku"),
                "category": prod["category"],
                "unit": prod["unit"],
                "stock_quantity": round(next_qty, 3),
                "low_stock_threshold": prod["low_stock_threshold"],
                "purchase_price": float(purchase_price) if purchase_price is not None else prod["purchase_price"],
                "selling_price": float(selling_price) if selling_price is not None else prod["selling_price"],
            }
        )
        with self.db.transaction() as conn:
            self.db._write_audit(
                conn,
                prod["business_id"],
                workflow_id,
                "InventoryAgent",
                "update_inventory",
                "inventory",
                prod["id"],
                {"stock_quantity": before_qty, "selling_price": prod["selling_price"]},
                {"stock_quantity": round(next_qty, 3), "selling_price": selling_price or prod["selling_price"]},
            )
        after = self.db.get_snapshot()
        return next(p for p in after["products"] if p["id"] == prod["id"])

    # ------------------------------------------------------------------
    # Procurement & Invoice Tools
    # ------------------------------------------------------------------
    def create_purchase_order(
        self,
        supplier_name: Optional[str] = None,
        items: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        snap = self.db.get_snapshot()
        suppliers = snap.get("suppliers", [])
        products = snap["products"]

        matched_sup = None
        if supplier_name:
            sname = supplier_name.strip().lower()
            matched_sup = next(
                (s for s in suppliers if s["name"].lower() == sname or sname in s["name"].lower()),
                None,
            )
        if not matched_sup and not supplier_name and suppliers:
            matched_sup = suppliers[0]

        order_items: List[Dict[str, Any]] = []
        if items:
            prod_by_id = {p["id"]: p for p in products}
            for it in items:
                prod = prod_by_id.get(it.get("productId"))
                qty = float(it.get("quantity") or 1)
                unit_cost = float(
                    it.get("unitCost")
                    or (prod["purchase_price"] if prod else 0)
                    or 50.0
                )
                order_items.append(
                    {
                        "productId": prod["id"] if prod else None,
                        "productName": prod["name"] if prod else it.get("productName", "Stock Item"),
                        "currentStock": prod["stock_quantity"] if prod else 0,
                        "unit": prod["unit"] if prod else "pcs",
                        "quantity": qty,
                        "unitCost": unit_cost,
                        "lineTotal": round(qty * unit_cost, 2),
                    }
                )
        else:
            low_items = [p for p in products if float(p["stock_quantity"]) <= float(p["low_stock_threshold"])]
            for p in low_items:
                target_qty = max(10.0, float(p["low_stock_threshold"]) * 2.0)
                rec_qty = round(max(5.0, target_qty - float(p["stock_quantity"])), 2)
                unit_cost = float(p["purchase_price"])
                order_items.append(
                    {
                        "productId": p["id"],
                        "productName": p["name"],
                        "currentStock": p["stock_quantity"],
                        "threshold": p["low_stock_threshold"],
                        "unit": p["unit"],
                        "quantity": rec_qty,
                        "unitCost": unit_cost,
                        "lineTotal": round(rec_qty * unit_cost, 2),
                    }
                )

        total_cost = round(sum(it["lineTotal"] for it in order_items), 2)
        return {
            "supplierId": matched_sup["id"] if matched_sup else None,
            "supplierName": matched_sup["name"] if matched_sup else (supplier_name or "Wholesale Supplier"),
            "items": order_items,
            "totalAmount": total_cost,
        }

    def generate_invoice(self, payload: Dict[str, Any], workflow_id: Optional[str] = None) -> Dict[str, Any]:
        inv_id = self.db.create_invoice({**payload, "workflowId": workflow_id})
        snap = self.db.get_snapshot()
        return next(i for i in snap["invoices"] if i["id"] == inv_id)

    def retrieve_invoices(self, customer_name: Optional[str] = None) -> List[Dict[str, Any]]:
        snap = self.db.get_snapshot()
        invs = snap["invoices"]
        if customer_name:
            q = customer_name.strip().lower()
            return [i for i in invs if q in i["customer_name"].lower()]
        return invs[:10]

    # ------------------------------------------------------------------
    # Financial & Business Overview Tools
    # ------------------------------------------------------------------
    def get_financial_summary(self) -> Dict[str, Any]:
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
        this_month_expenses = sum(t["amount"] for t in txns if t["type"] == "expense" and t["transaction_date"][:7] == cur_ym)
        this_month_purchases = sum(t["amount"] for t in txns if t["type"] == "purchase" and t["transaction_date"][:7] == cur_ym)
        last_month_sales = sum(t["amount"] for t in txns if is_sale(t) and t["transaction_date"][:7] == prev_month)
        total_sales = sum(t["amount"] for t in txns if is_sale(t))
        total_expenses = sum(t["amount"] for t in txns if t["type"] == "expense")
        total_purchases = sum(t["amount"] for t in txns if t["type"] == "purchase")
        total_cash_received = sum(t["amount"] for t in txns if t["type"] in ("sale", "payment_received"))

        expense_txns = [t for t in txns if t["type"] == "expense"]
        avg_exp = (sum(t["amount"] for t in expense_txns) / len(expense_txns)) if expense_txns else 0.0
        unusual = [t for t in expense_txns if avg_exp > 0 and t["amount"] >= avg_exp * 2.0]

        outstanding_custs = sorted(
            [c for c in customers if float(c["outstanding_balance"]) > 0],
            key=lambda c: float(c["outstanding_balance"]),
            reverse=True,
        )
        total_outstanding = sum(float(c["outstanding_balance"]) for c in outstanding_custs)
        overdue_custs = [
            c for c in outstanding_custs if c.get("next_due_date") and str(c["next_due_date"]) < today_str
        ]
        supplier_payables = sum(float(s["outstanding_balance"]) for s in suppliers)
        low_stock = [p for p in products if float(p["stock_quantity"]) <= float(p["low_stock_threshold"])]

        return {
            "businessName": snap["business"]["name"],
            "todaySales": round(today_sales, 2),
            "todayExpenses": round(today_expenses, 2),
            "todayProfit": round(today_sales - today_expenses, 2),
            "weekSales": round(week_sales, 2),
            "thisMonthSales": round(this_month_sales, 2),
            "thisMonthExpenses": round(this_month_expenses, 2),
            "thisMonthPurchases": round(this_month_purchases, 2),
            "thisMonthProfit": round(this_month_sales - this_month_expenses - this_month_purchases, 2),
            "lastMonthSales": round(last_month_sales, 2),
            "totalSales": round(total_sales, 2),
            "totalExpenses": round(total_expenses, 2),
            "totalPurchases": round(total_purchases, 2),
            "cashInflow": round(total_cash_received, 2),
            "estimatedProfit": round(total_sales - total_expenses - total_purchases, 2),
            "totalOutstanding": round(total_outstanding, 2),
            "outstandingCustomers": outstanding_custs,
            "overdueCustomers": overdue_custs,
            "supplierPayables": round(supplier_payables, 2),
            "lowStockItems": low_stock,
            "lowStockCount": len(low_stock),
            "overduePaymentsCount": len([p for p in payments if p["status"] == "overdue"]),
            "unusualExpenses": unusual,
        }

    def get_business_overview(self) -> Dict[str, Any]:
        fin = self.get_financial_summary()
        po = self.create_purchase_order()
        return {
            "financial": fin,
            "replenishment": po,
            "lowStockItems": fin["lowStockItems"],
            "topDebtors": fin["outstandingCustomers"][:5],
            "overduePaymentsCount": fin["overduePaymentsCount"],
            "unusualExpenses": fin["unusualExpenses"],
        }
