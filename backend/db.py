"""
SunoDesk Phase 2 — Local-First Transactional SQLite Database Layer.
All core business operations execute atomically in SQLite with ACID guarantees,
audit logging, idempotency protection, and an offline sync queue.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

DATA_DIR = Path(__file__).resolve().parent / "data"
DB_PATH = DATA_DIR / "sunodesk.db"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today_ymd() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def date_offset_ymd(days: int) -> str:
    return (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")


def days_ago_iso(days: int, hour: int = 11, minute: int = 30) -> str:
    dt = datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0) - timedelta(days=days)
    return dt.astimezone().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class Database:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_if_empty()
        self._ensure_bilingual_aliases()

    @contextmanager
    def connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.transaction() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS businesses (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'Kirana & Daily Essentials',
                    phone TEXT,
                    address TEXT,
                    gstin TEXT,
                    currency TEXT NOT NULL DEFAULT 'INR',
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS products (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    aliases TEXT DEFAULT '',
                    sku TEXT,
                    category TEXT NOT NULL DEFAULT 'General',
                    unit TEXT NOT NULL DEFAULT 'pcs',
                    low_stock_threshold REAL NOT NULL DEFAULT 10 CHECK (low_stock_threshold >= 0),
                    purchase_price REAL NOT NULL DEFAULT 0 CHECK (purchase_price >= 0),
                    selling_price REAL NOT NULL DEFAULT 0 CHECK (selling_price >= 0),
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS inventory (
                    product_id TEXT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    stock_quantity REAL NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0),
                    reserved_quantity REAL NOT NULL DEFAULT 0 CHECK (reserved_quantity >= 0),
                    last_restocked_at TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS customers (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    phone TEXT DEFAULT '',
                    email TEXT,
                    notes TEXT,
                    credit_limit REAL NOT NULL DEFAULT 25000,
                    outstanding_balance REAL NOT NULL DEFAULT 0 CHECK (outstanding_balance >= 0),
                    next_due_date TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS suppliers (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    phone TEXT DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'Wholesale',
                    address TEXT,
                    outstanding_balance REAL NOT NULL DEFAULT 0 CHECK (outstanding_balance >= 0),
                    notes TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sales (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    customer_id TEXT REFERENCES customers(id) ON DELETE SET NULL,
                    customer_name TEXT,
                    subtotal REAL NOT NULL DEFAULT 0,
                    discount_amount REAL NOT NULL DEFAULT 0,
                    total_amount REAL NOT NULL CHECK (total_amount > 0),
                    payment_method TEXT NOT NULL DEFAULT 'cash',
                    payment_status TEXT NOT NULL DEFAULT 'paid' CHECK (payment_status IN ('paid', 'pending', 'overdue')),
                    due_date TEXT,
                    notes TEXT,
                    workflow_id TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sale_items (
                    id TEXT PRIMARY KEY,
                    sale_id TEXT NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
                    product_id TEXT REFERENCES products(id) ON DELETE SET NULL,
                    product_name TEXT NOT NULL,
                    quantity REAL NOT NULL CHECK (quantity > 0),
                    unit_price REAL NOT NULL CHECK (unit_price >= 0),
                    line_total REAL NOT NULL CHECK (line_total >= 0)
                );

                CREATE TABLE IF NOT EXISTS purchases (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    supplier_id TEXT REFERENCES suppliers(id) ON DELETE SET NULL,
                    supplier_name TEXT NOT NULL,
                    total_amount REAL NOT NULL CHECK (total_amount > 0),
                    payment_status TEXT NOT NULL DEFAULT 'paid' CHECK (payment_status IN ('paid', 'pending')),
                    notes TEXT,
                    workflow_id TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS purchase_items (
                    id TEXT PRIMARY KEY,
                    purchase_id TEXT NOT NULL REFERENCES purchases(id) ON DELETE CASCADE,
                    product_id TEXT REFERENCES products(id) ON DELETE SET NULL,
                    product_name TEXT NOT NULL,
                    quantity REAL NOT NULL CHECK (quantity > 0),
                    unit_cost REAL NOT NULL CHECK (unit_cost >= 0),
                    line_total REAL NOT NULL CHECK (line_total >= 0)
                );

                CREATE TABLE IF NOT EXISTS expenses (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    category TEXT NOT NULL,
                    amount REAL NOT NULL CHECK (amount > 0),
                    description TEXT NOT NULL,
                    payment_method TEXT NOT NULL DEFAULT 'cash',
                    expense_date TEXT NOT NULL,
                    workflow_id TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS transactions (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    customer_id TEXT REFERENCES customers(id) ON DELETE SET NULL,
                    customer_name TEXT,
                    product_id TEXT REFERENCES products(id) ON DELETE SET NULL,
                    product_name TEXT,
                    sale_id TEXT REFERENCES sales(id) ON DELETE SET NULL,
                    purchase_id TEXT REFERENCES purchases(id) ON DELETE SET NULL,
                    type TEXT NOT NULL CHECK (type IN ('sale', 'credit_sale', 'purchase', 'expense', 'payment_received')),
                    amount REAL NOT NULL CHECK (amount > 0),
                    quantity REAL NOT NULL DEFAULT 1,
                    category TEXT NOT NULL DEFAULT 'General',
                    description TEXT NOT NULL,
                    payment_status TEXT NOT NULL DEFAULT 'paid' CHECK (payment_status IN ('paid', 'pending', 'overdue')),
                    due_date TEXT,
                    voice_transcript TEXT,
                    voice_language TEXT,
                    idempotency_key TEXT UNIQUE,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    transaction_date TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS payments (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    customer_id TEXT REFERENCES customers(id) ON DELETE SET NULL,
                    transaction_id TEXT REFERENCES transactions(id) ON DELETE SET NULL,
                    invoice_id TEXT,
                    customer_name TEXT NOT NULL,
                    amount REAL NOT NULL CHECK (amount > 0),
                    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'received', 'overdue')),
                    payment_method TEXT NOT NULL DEFAULT 'upi',
                    due_date TEXT,
                    paid_at TEXT,
                    notes TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS customer_ledgers (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    customer_id TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                    entry_type TEXT NOT NULL CHECK (entry_type IN ('debit', 'credit')),
                    amount REAL NOT NULL CHECK (amount > 0),
                    balance_after REAL NOT NULL CHECK (balance_after >= 0),
                    reference_id TEXT,
                    note TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS supplier_balances (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    supplier_id TEXT NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
                    entry_type TEXT NOT NULL CHECK (entry_type IN ('credit_payable', 'payment_made')),
                    amount REAL NOT NULL CHECK (amount > 0),
                    balance_after REAL NOT NULL CHECK (balance_after >= 0),
                    purchase_id TEXT,
                    note TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS invoices (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    customer_id TEXT REFERENCES customers(id) ON DELETE SET NULL,
                    invoice_number TEXT NOT NULL,
                    customer_name TEXT NOT NULL,
                    customer_phone TEXT,
                    issue_date TEXT NOT NULL,
                    due_date TEXT,
                    subtotal REAL NOT NULL DEFAULT 0,
                    tax_amount REAL NOT NULL DEFAULT 0,
                    total_amount REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('paid', 'pending', 'overdue', 'draft')),
                    notes TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE (business_id, invoice_number)
                );

                CREATE TABLE IF NOT EXISTS invoice_items (
                    id TEXT PRIMARY KEY,
                    invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
                    product_id TEXT REFERENCES products(id) ON DELETE SET NULL,
                    description TEXT NOT NULL,
                    quantity REAL NOT NULL CHECK (quantity > 0),
                    unit_price REAL NOT NULL CHECK (unit_price >= 0),
                    line_total REAL NOT NULL CHECK (line_total >= 0)
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    customer_id TEXT REFERENCES customers(id) ON DELETE SET NULL,
                    title TEXT NOT NULL,
                    amount REAL NOT NULL DEFAULT 0,
                    due_date TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'sent', 'completed')),
                    channel TEXT NOT NULL DEFAULT 'voice_alert',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workflow_history (
                    id TEXT PRIMARY KEY,
                    thread_id TEXT NOT NULL,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    workflow_type TEXT NOT NULL,
                    user_instruction TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('awaiting_confirmation', 'completed', 'rejected', 'failed', 'clarification_needed', 'answered')),
                    proposed_payload_json TEXT,
                    final_response TEXT,
                    active_agents_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS agent_execution_logs (
                    id TEXT PRIMARY KEY,
                    workflow_id TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    agent_name TEXT NOT NULL,
                    step_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    input_summary TEXT,
                    output_summary TEXT,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_records (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    workflow_id TEXT,
                    actor_agent TEXT NOT NULL,
                    action TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    before_json TEXT,
                    after_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rag_documents (
                    id TEXT PRIMARY KEY,
                    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    content_preview TEXT,
                    full_content TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sync_queue (
                    id TEXT PRIMARY KEY,
                    table_name TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    operation TEXT NOT NULL CHECK (operation IN ('upsert', 'delete')),
                    payload_json TEXT NOT NULL,
                    sync_status TEXT NOT NULL DEFAULT 'pending' CHECK (sync_status IN ('pending', 'synced', 'failed')),
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    synced_at TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_txn_biz_date ON transactions(business_id, transaction_date DESC);
                CREATE INDEX IF NOT EXISTS idx_cust_biz_name ON customers(business_id, name);
                CREATE INDEX IF NOT EXISTS idx_prod_biz_name ON products(business_id, name);
                CREATE INDEX IF NOT EXISTS idx_sync_status ON sync_queue(sync_status, created_at);
                CREATE INDEX IF NOT EXISTS idx_wf_created ON workflow_history(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_records(created_at DESC);
                """
            )

    def _ensure_bilingual_aliases(self) -> None:
        alias_updates = {
            "prod-rice-1kg": "rice,chawal,basmati,चावल,बासमती",
            "prod-flour-1kg": "flour,atta,aata,gehu,आटा,गेहूं,गेहूँ",
            "prod-atta": "aashirvaad,atta 10kg,आशीर्वाद आटा",
            "prod-oil": "oil,tel,mustard oil,तेल,सरसों",
            "prod-tea": "tea,chai,tata tea,चाय",
            "prod-sugar": "sugar,cheeni,चीनी,शक्कर",
            "prod-dal": "dal,toor dal,arhar,दाल,तूर दाल",
            "prod-butter": "butter,makkhan,amul,मक्खन",
            "prod-surf": "surf,detergent,washing powder,सर्फ,डिटर्जेंट",
        }
        with self.transaction() as conn:
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(rag_documents)").fetchall()]
            if "full_content" not in cols:
                conn.execute("ALTER TABLE rag_documents ADD COLUMN full_content TEXT;")
            for pid, aliases in alias_updates.items():
                conn.execute("UPDATE products SET aliases = ? WHERE id = ?", (aliases, pid))

    def _seed_if_empty(self) -> None:
        with self.connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM businesses").fetchone()[0]
            if count > 0:
                return

        biz_id = "biz-sharma-kirana"
        ts = now_iso()

        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO businesses (id, owner_id, name, category, phone, address, gstin, currency, is_demo, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    biz_id,
                    "local-owner-001",
                    "Sharma Kirana & General Store",
                    "Kirana & Daily Essentials",
                    "+91 98290 45120",
                    "Shop 14, Johari Bazar Road, Jaipur, RJ 302003",
                    "08AABCS1429B1Z5",
                    "INR",
                    1,
                    days_ago_iso(90),
                    ts,
                ),
            )

            suppliers = [
                ("sup-agro", biz_id, "Rajasthan Agro Wholesale", "+91 98281 30112", "Staples & Grains", "Kukerkheda Mandi, Jaipur", 4200.0, "Primary supplier for rice, wheat flour, sugar & pulses", 1),
                ("sup-oil", biz_id, "Jaipur Oil & Dairy Distributors", "+91 94142 55008", "Edible Oils & Dairy", "Vishwakarma Industrial Area, Jaipur", 1850.0, "Weekly delivery for mustard oil & Amul dairy", 1),
                ("sup-fmcg", biz_id, "Metro FMCG Traders", "+91 99820 66231", "Beverages & Home Care", "MI Road Wholesale Hub, Jaipur", 0.0, "Tea, detergent & packaged goods", 1),
            ]
            for s in suppliers:
                conn.execute(
                    """
                    INSERT INTO suppliers (id, business_id, name, phone, category, address, outstanding_balance, notes, is_demo, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*s, days_ago_iso(60), ts),
                )

            products = [
                ("prod-rice-1kg", biz_id, "Basmati Rice (Loose 1kg)", "rice,chawal,basmati,चावल,बासमती", "GRN-100", "Staples & Grains", "kg", 35.0, 15.0, 68.0, 85.0, 1),
                ("prod-flour-1kg", biz_id, "Whole Wheat Flour (Atta 1kg)", "flour,atta,aata,gehu,आटा,गेहूं,गेहूँ", "GRN-102", "Staples & Grains", "kg", 40.0, 15.0, 38.0, 48.0, 1),
                ("prod-atta", biz_id, "Aashirvaad Atta 10kg", "aashirvaad,atta 10kg,आशीर्वाद आटा", "GRN-101", "Staples & Grains", "bags", 6.0, 10.0, 385.0, 440.0, 1),
                ("prod-oil", biz_id, "Fortune Mustard Oil 1L", "oil,tel,mustard oil,तेल,सरसों", "OIL-204", "Edible Oils", "bottles", 4.0, 12.0, 138.0, 165.0, 1),
                ("prod-rice-5kg", biz_id, "India Gate Basmati Rice 5kg", "india gate,rice 5kg", "GRN-108", "Staples & Grains", "bags", 18.0, 8.0, 460.0, 540.0, 1),
                ("prod-tea", biz_id, "Tata Tea Gold 500g", "tea,chai,tata tea,चाय", "BEV-302", "Beverages", "packs", 5.0, 8.0, 235.0, 275.0, 1),
                ("prod-sugar", biz_id, "Refined Sugar 1kg", "sugar,cheeni,चीनी,शक्कर", "GRN-115", "Staples & Grains", "kg", 42.0, 15.0, 41.0, 48.0, 1),
                ("prod-dal", biz_id, "Toor Dal Premium 1kg", "dal,toor dal,arhar,दाल,तूर दाल", "PLS-401", "Pulses & Lentils", "packs", 22.0, 10.0, 132.0, 158.0, 1),
                ("prod-butter", biz_id, "Amul Butter 500g", "butter,makkhan,amul,मक्खन", "DRY-501", "Dairy", "packs", 3.0, 8.0, 255.0, 285.0, 1),
                ("prod-surf", biz_id, "Surf Excel Easy Wash 1kg", "surf,detergent,washing powder,सर्फ,डिटर्जेंट", "HOM-601", "Home Care", "packs", 19.0, 6.0, 112.0, 135.0, 1),
            ]
            for pid, bid, name, aliases, sku, cat, unit, qty, thresh, p_price, s_price, demo in products:
                conn.execute(
                    """
                    INSERT INTO products (id, business_id, name, aliases, sku, category, unit, low_stock_threshold, purchase_price, selling_price, is_demo, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (pid, bid, name, aliases, sku, cat, unit, thresh, p_price, s_price, demo, days_ago_iso(60), ts),
                )
                conn.execute(
                    """
                    INSERT INTO inventory (product_id, business_id, stock_quantity, reserved_quantity, last_restocked_at, updated_at)
                    VALUES (?, ?, ?, 0, ?, ?)
                    """,
                    (pid, bid, qty, days_ago_iso(7), ts),
                )

            customers = [
                ("cust-rahul", biz_id, "Rahul Verma", "+91 98765 43210", "rahul.verma@example.in", "Regular monthly household ration buyer", 25000.0, 1850.0, date_offset_ymd(3), 1),
                ("cust-sunita", biz_id, "Sunita Devi", "+91 97841 22019", None, "Runs nearby tiffin center — buys oil & atta in bulk", 30000.0, 3400.0, date_offset_ymd(-2), 1),
                ("cust-imran", biz_id, "Imran Khan", "+91 99280 11342", None, "Tea stall owner — daily milk & sugar pickup", 15000.0, 920.0, date_offset_ymd(5), 1),
                ("cust-meera", biz_id, "Meera Joshi", "+91 94140 88512", "meera.j@example.in", "Always pays via UPI on delivery", 15000.0, 0.0, None, 1),
                ("cust-vikram", biz_id, "Vikram Singh", "+91 96102 77431", None, "Hostel mess supply account", 50000.0, 2750.0, date_offset_ymd(1), 1),
            ]
            for c in customers:
                conn.execute(
                    """
                    INSERT INTO customers (id, business_id, name, phone, email, notes, credit_limit, outstanding_balance, next_due_date, is_demo, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*c, days_ago_iso(40), ts),
                )

            txns = [
                ("txn-01", biz_id, "cust-meera", "Meera Joshi", "prod-rice-5kg", "India Gate Basmati Rice 5kg", "sale", 1620.0, 3.0, "Retail Sale", "3x India Gate Basmati Rice 5kg (UPI)", "paid", None, "Meera ji ko 3 Basmati Rice 5kg 1620 rupaye mein becha UPI se", "hinglish", 1, days_ago_iso(0, 9, 45)),
                ("txn-02", biz_id, "cust-rahul", "Rahul Verma", "prod-atta", "Aashirvaad Atta 10kg", "credit_sale", 880.0, 2.0, "Credit Sale (Udhaar)", "2x Aashirvaad Atta 10kg on credit", "pending", date_offset_ymd(3), "Rahul ko 2 packet Aashirvaad Atta 880 ka udhaar diya", "hinglish", 1, days_ago_iso(0, 10, 20)),
                ("txn-03", biz_id, None, None, None, None, "expense", 650.0, 1.0, "Transport & Delivery", "Tempo delivery charges from mandi", "paid", None, "Aaj 650 rupaye tempo bhada kharch hua", "hinglish", 1, days_ago_iso(0, 11, 10)),
                ("txn-04", biz_id, None, "Walk-in Customer", "prod-dal", "Toor Dal Premium 1kg", "sale", 1240.0, 4.0, "Retail Sale", "Morning counter cash sales — dal, tea & sugar", "paid", None, None, None, 1, days_ago_iso(0, 12, 5)),
                ("txn-05", biz_id, "cust-sunita", "Sunita Devi", "prod-oil", "Fortune Mustard Oil 1L", "credit_sale", 3400.0, 20.0, "Credit Sale (Udhaar)", "Tiffin center bulk oil & staples", "overdue", date_offset_ymd(-2), None, None, 1, days_ago_iso(5, 16, 15)),
                ("txn-06", biz_id, None, None, "prod-sugar", "Refined Sugar 1kg", "purchase", 4100.0, 100.0, "Stock Purchase", "Wholesale stock restock — Refined Sugar 100kg", "paid", None, None, None, 1, days_ago_iso(1, 14, 30)),
                ("txn-07", biz_id, "cust-vikram", "Vikram Singh", None, None, "sale", 4850.0, 1.0, "Wholesale Sale", "Hostel weekly ration supply (paid)", "paid", None, None, None, 1, days_ago_iso(1, 17, 45)),
                ("txn-08", biz_id, "cust-imran", "Imran Khan", "prod-tea", "Tata Tea Gold 500g", "sale", 3150.0, 6.0, "Retail Sale", "Tea & sugar counter billing", "paid", None, None, None, 1, days_ago_iso(2, 11, 20)),
                ("txn-09", biz_id, None, None, None, None, "expense", 1450.0, 1.0, "Electricity & Utilities", "Shop electricity & cold-storage meter bill", "paid", None, None, None, 1, days_ago_iso(2, 15, 0)),
                ("txn-10", biz_id, "cust-vikram", "Vikram Singh", None, None, "credit_sale", 2750.0, 1.0, "Credit Sale (Udhaar)", "Hostel dry ration balance order", "pending", date_offset_ymd(1), None, None, 1, days_ago_iso(3, 18, 10)),
                ("txn-11", biz_id, None, "Walk-in Customers", None, None, "sale", 5420.0, 1.0, "Retail Sale", "Evening peak hours counter sales", "paid", None, None, None, 1, days_ago_iso(4, 19, 30)),
                ("txn-12", biz_id, None, "Walk-in Customers", None, None, "sale", 3980.0, 1.0, "Retail Sale", "Weekend grocery counter sales", "paid", None, None, None, 1, days_ago_iso(6, 13, 15)),
                ("txn-13", biz_id, None, "Last Month Bulk Sales", None, None, "sale", 18400.0, 1.0, "Retail Sale", "Prior month consolidated festival retail sales", "paid", None, None, None, 1, days_ago_iso(33, 16, 0)),
                ("txn-14", biz_id, None, None, None, None, "expense", 6200.0, 1.0, "Staff & Rent", "Prior month helper salary & shop maintenance", "paid", None, None, None, 1, days_ago_iso(35, 11, 0)),
            ]
            for t in txns:
                conn.execute(
                    """
                    INSERT INTO transactions (id, business_id, customer_id, customer_name, product_id, product_name, type, amount, quantity, category, description, payment_status, due_date, voice_transcript, voice_language, is_demo, transaction_date, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*t, t[16]),
                )

            payments = [
                ("pay-01", biz_id, "cust-rahul", "txn-02", None, "Rahul Verma", 1850.0, "pending", "upi", date_offset_ymd(3), None, "Includes ₹880 atta + ₹970 prior balance", 1, days_ago_iso(0, 10, 20)),
                ("pay-02", biz_id, "cust-sunita", "txn-05", "inv-1002", "Sunita Devi", 3400.0, "overdue", "cash", date_offset_ymd(-2), None, "2 days overdue — follow up on WhatsApp", 1, days_ago_iso(5, 16, 15)),
                ("pay-03", biz_id, "cust-imran", None, None, "Imran Khan", 920.0, "pending", "upi", date_offset_ymd(5), None, "Weekly milk & tea credit ledger", 1, days_ago_iso(4, 9, 10)),
                ("pay-04", biz_id, "cust-vikram", "txn-10", "inv-1003", "Vikram Singh", 2750.0, "pending", "bank_transfer", date_offset_ymd(1), None, "Due tomorrow", 1, days_ago_iso(3, 18, 10)),
                ("pay-05", biz_id, "cust-meera", "txn-01", "inv-1001", "Meera Joshi", 1620.0, "received", "upi", date_offset_ymd(0), days_ago_iso(0, 9, 45), "Instant UPI settlement", 1, days_ago_iso(0, 9, 45)),
            ]
            for p in payments:
                conn.execute(
                    """
                    INSERT INTO payments (id, business_id, customer_id, transaction_id, invoice_id, customer_name, amount, status, payment_method, due_date, paid_at, notes, is_demo, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    p,
                )

            # Seed ledger entries matching opening balances
            conn.execute(
                "INSERT INTO customer_ledgers (id, business_id, customer_id, entry_type, amount, balance_after, reference_id, note, created_at) VALUES (?, ?, ?, 'debit', ?, ?, ?, ?, ?)",
                ("led-rahul-1", biz_id, "cust-rahul", 1850.0, 1850.0, "txn-02", "Opening credit balance + 2x Aashirvaad Atta 10kg", days_ago_iso(0, 10, 20)),
            )
            conn.execute(
                "INSERT INTO customer_ledgers (id, business_id, customer_id, entry_type, amount, balance_after, reference_id, note, created_at) VALUES (?, ?, ?, 'debit', ?, ?, ?, ?, ?)",
                ("led-sunita-1", biz_id, "cust-sunita", 3400.0, 3400.0, "txn-05", "Bulk Mustard Oil order", days_ago_iso(5, 16, 15)),
            )

            # Seed sample invoices
            conn.execute(
                """
                INSERT INTO invoices (id, business_id, customer_id, invoice_number, customer_name, customer_phone, issue_date, due_date, subtotal, tax_amount, total_amount, status, notes, is_demo, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                ("inv-1001", biz_id, "cust-meera", "SD-2026-1001", "Meera Joshi", "+91 94140 88512", today_ymd(), today_ymd(), 1620.0, 0.0, 1620.0, "paid", "Paid via Google Pay UPI.", days_ago_iso(0, 9, 50)),
            )
            conn.execute(
                "INSERT INTO invoice_items (id, invoice_id, product_id, description, quantity, unit_price, line_total) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("item-1", "inv-1001", "prod-rice-5kg", "India Gate Basmati Rice 5kg", 3, 540.0, 1620.0),
            )
            conn.execute(
                """
                INSERT INTO invoices (id, business_id, customer_id, invoice_number, customer_name, customer_phone, issue_date, due_date, subtotal, tax_amount, total_amount, status, notes, is_demo, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                ("inv-1002", biz_id, "cust-sunita", "SD-2026-1002", "Sunita Devi", "+91 97841 22019", date_offset_ymd(-5), date_offset_ymd(-2), 3400.0, 0.0, 3400.0, "overdue", "Tiffin center bulk supply.", days_ago_iso(5, 16, 20)),
            )
            conn.execute(
                "INSERT INTO invoice_items (id, invoice_id, product_id, description, quantity, unit_price, line_total) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("item-2", "inv-1002", "prod-oil", "Fortune Mustard Oil 1L", 20, 165.0, 3300.0),
            )

            # Seed sample reminder
            conn.execute(
                "INSERT INTO reminders (id, business_id, customer_id, title, amount, due_date, status, channel, created_at) VALUES (?, ?, ?, ?, ?, ?, 'scheduled', 'voice_alert', ?)",
                ("rem-01", biz_id, "cust-sunita", "Collect overdue payment from Sunita Devi", 3400.0, date_offset_ymd(-2), ts),
            )

            # Seed business policy doc record
            conn.execute(
                "INSERT INTO rag_documents (id, business_id, title, source_type, chunk_count, content_preview, created_at) VALUES (?, ?, ?, 'policy', 3, ?, ?)",
                ("doc-policy-1", biz_id, "Store Credit & Procurement Policy", "Udhaar limit ₹25,000 per retail customer; restock alerts trigger below threshold; credit sales due within 7 days.", ts),
            )

    # ------------------------------------------------------------------
    # Read APIs
    # ------------------------------------------------------------------
    def get_business(self) -> Dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM businesses LIMIT 1").fetchone()
            return dict(row) if row else {}

    def get_snapshot(self) -> Dict[str, Any]:
        with self.connect() as conn:
            business = dict(conn.execute("SELECT * FROM businesses LIMIT 1").fetchone())
            bid = business["id"]

            customers = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM customers WHERE business_id = ? ORDER BY name ASC", (bid,)
                ).fetchall()
            ]
            for c in customers:
                c["is_demo"] = bool(c["is_demo"])

            products = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT p.*, COALESCE(i.stock_quantity, 0) AS stock_quantity, i.last_restocked_at
                    FROM products p
                    LEFT JOIN inventory i ON i.product_id = p.id
                    WHERE p.business_id = ?
                    ORDER BY p.name ASC
                    """,
                    (bid,),
                ).fetchall()
            ]
            for p in products:
                p["is_demo"] = bool(p["is_demo"])

            transactions = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM transactions WHERE business_id = ? ORDER BY transaction_date DESC, created_at DESC",
                    (bid,),
                ).fetchall()
            ]
            for t in transactions:
                t["is_demo"] = bool(t["is_demo"])

            inv_rows = conn.execute(
                "SELECT * FROM invoices WHERE business_id = ? ORDER BY created_at DESC", (bid,)
            ).fetchall()
            invoices: List[Dict[str, Any]] = []
            for inv in inv_rows:
                d = dict(inv)
                d["is_demo"] = bool(d["is_demo"])
                d["items"] = [
                    dict(it)
                    for it in conn.execute(
                        "SELECT * FROM invoice_items WHERE invoice_id = ?", (d["id"],)
                    ).fetchall()
                ]
                invoices.append(d)

            payments = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM payments WHERE business_id = ? ORDER BY created_at DESC", (bid,)
                ).fetchall()
            ]
            for p in payments:
                p["is_demo"] = bool(p["is_demo"])

            suppliers = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM suppliers WHERE business_id = ? ORDER BY name ASC", (bid,)
                ).fetchall()
            ]

            purchases = []
            for pur in conn.execute(
                "SELECT * FROM purchases WHERE business_id = ? ORDER BY created_at DESC", (bid,)
            ).fetchall():
                pd = dict(pur)
                pd["items"] = [
                    dict(it)
                    for it in conn.execute(
                        "SELECT * FROM purchase_items WHERE purchase_id = ?", (pd["id"],)
                    ).fetchall()
                ]
                purchases.append(pd)

            reminders = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM reminders WHERE business_id = ? ORDER BY due_date ASC", (bid,)
                ).fetchall()
            ]

            business["is_demo"] = bool(business["is_demo"])

            return {
                "business": business,
                "customers": customers,
                "products": products,
                "transactions": transactions,
                "invoices": invoices,
                "payments": payments,
                "suppliers": suppliers,
                "purchases": purchases,
                "reminders": reminders,
            }

    def get_workflow_overview(self, limit: int = 25) -> Dict[str, Any]:
        with self.connect() as conn:
            workflows = []
            for r in conn.execute(
                "SELECT * FROM workflow_history ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall():
                d = dict(r)
                d["proposed_payload"] = json.loads(d["proposed_payload_json"]) if d["proposed_payload_json"] else None
                d["active_agents"] = json.loads(d["active_agents_json"]) if d["active_agents_json"] else []
                workflows.append(d)

            agent_logs = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM agent_execution_logs ORDER BY created_at DESC LIMIT ?", (limit * 3,)
                ).fetchall()
            ]
            audit_records = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM audit_records ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
            ]
            rag_documents = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM rag_documents ORDER BY created_at DESC"
                ).fetchall()
            ]
            sync_pending = conn.execute(
                "SELECT COUNT(*) FROM sync_queue WHERE sync_status = 'pending'"
            ).fetchone()[0]
            sync_failed = conn.execute(
                "SELECT COUNT(*) FROM sync_queue WHERE sync_status = 'failed'"
            ).fetchone()[0]
            sync_synced = conn.execute(
                "SELECT COUNT(*) FROM sync_queue WHERE sync_status = 'synced'"
            ).fetchone()[0]

            return {
                "workflows": workflows,
                "agentLogs": agent_logs,
                "auditRecords": audit_records,
                "ragDocuments": rag_documents,
                "syncStats": {
                    "pending": sync_pending,
                    "failed": sync_failed,
                    "synced": sync_synced,
                },
            }

    # ------------------------------------------------------------------
    # Workflow Logging & Sync Queue Helpers
    # ------------------------------------------------------------------
    def _enqueue_sync(self, conn: sqlite3.Connection, table_name: str, record_id: str, operation: str, payload: Dict[str, Any]) -> None:
        conn.execute(
            """
            INSERT INTO sync_queue (id, table_name, record_id, operation, payload_json, sync_status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (new_id("sync"), table_name, record_id, operation, json.dumps(payload, default=str), now_iso()),
        )

    def _write_audit(
        self,
        conn: sqlite3.Connection,
        business_id: str,
        workflow_id: Optional[str],
        actor_agent: str,
        action: str,
        entity_type: str,
        entity_id: str,
        before: Any = None,
        after: Any = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO audit_records (id, business_id, workflow_id, actor_agent, action, entity_type, entity_id, before_json, after_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("aud"),
                business_id,
                workflow_id,
                actor_agent,
                action,
                entity_type,
                entity_id,
                json.dumps(before, default=str) if before is not None else None,
                json.dumps(after, default=str) if after is not None else None,
                now_iso(),
            ),
        )

    def save_workflow_run(
        self,
        workflow_id: str,
        thread_id: str,
        business_id: str,
        workflow_type: str,
        user_instruction: str,
        status: str,
        proposed_payload: Optional[Dict[str, Any]],
        final_response: str,
        active_agents: List[str],
        agent_logs: List[Dict[str, Any]],
    ) -> None:
        ts = now_iso()
        with self.transaction() as conn:
            existing = conn.execute("SELECT id FROM workflow_history WHERE id = ?", (workflow_id,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE workflow_history
                    SET status = ?, proposed_payload_json = ?, final_response = ?, active_agents_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        status,
                        json.dumps(proposed_payload, default=str) if proposed_payload else None,
                        final_response,
                        json.dumps(active_agents),
                        ts,
                        workflow_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO workflow_history (id, thread_id, business_id, workflow_type, user_instruction, status, proposed_payload_json, final_response, active_agents_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        workflow_id,
                        thread_id,
                        business_id,
                        workflow_type,
                        user_instruction,
                        status,
                        json.dumps(proposed_payload, default=str) if proposed_payload else None,
                        final_response,
                        json.dumps(active_agents),
                        ts,
                        ts,
                    ),
                )

            for log in agent_logs:
                conn.execute(
                    """
                    INSERT INTO agent_execution_logs (id, workflow_id, thread_id, agent_name, step_name, status, input_summary, output_summary, duration_ms, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id("alog"),
                        workflow_id,
                        thread_id,
                        log.get("agent_name", "SupervisorAgent"),
                        log.get("step_name", "step"),
                        log.get("status", "ok"),
                        log.get("input_summary", ""),
                        log.get("output_summary", ""),
                        int(log.get("duration_ms", 0)),
                        ts,
                    ),
                )

    def update_workflow_status(self, workflow_id: str, status: str, final_response: Optional[str] = None) -> None:
        ts = now_iso()
        with self.transaction() as conn:
            if final_response is not None:
                conn.execute(
                    "UPDATE workflow_history SET status = ?, final_response = ?, updated_at = ? WHERE id = ?",
                    (status, final_response, ts, workflow_id),
                )
            else:
                conn.execute(
                    "UPDATE workflow_history SET status = ?, updated_at = ? WHERE id = ?",
                    (status, ts, workflow_id),
                )

    # ------------------------------------------------------------------
    # Transactional Business Mutations (ACID SQLite)
    # ------------------------------------------------------------------
    def execute_transaction_workflow(self, payload: Dict[str, Any], workflow_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Atomically executes a validated financial workflow (sale, credit_sale, purchase, expense, payment_received).
        Prevents duplicates via idempotency_key and rolls back on any validation/stock/DB error.
        """
        amount = float(payload.get("amount") or 0)
        if amount <= 0:
            raise ValueError("Transaction amount must be greater than ₹0.")

        tx_type = payload.get("type", "sale")
        if tx_type not in ("sale", "credit_sale", "purchase", "expense", "payment_received"):
            raise ValueError(f"Unsupported transaction type: {tx_type}")

        ts = now_iso()
        idempotency_key = payload.get("idempotencyKey") or (f"wf:{workflow_id}" if workflow_id else None)

        with self.transaction() as conn:
            business = conn.execute("SELECT * FROM businesses LIMIT 1").fetchone()
            if not business:
                raise RuntimeError("No business profile initialized.")
            biz_id = business["id"]

            if idempotency_key:
                dup = conn.execute(
                    "SELECT id FROM transactions WHERE idempotency_key = ?", (idempotency_key,)
                ).fetchone()
                if dup:
                    raise ValueError("Duplicate transaction prevented: this workflow was already recorded.")

            # Resolve or create customer if provided
            customer_row = None
            cust_id = payload.get("customerId")
            cust_name = (payload.get("customerName") or "").strip() or None
            if cust_id:
                row = conn.execute("SELECT * FROM customers WHERE id = ?", (cust_id,)).fetchone()
                if row:
                    customer_row = dict(row)
            elif cust_name:
                row = conn.execute(
                    "SELECT * FROM customers WHERE business_id = ? AND lower(name) = lower(?)",
                    (biz_id, cust_name),
                ).fetchone()
                if not row:
                    row = conn.execute(
                        "SELECT * FROM customers WHERE business_id = ? AND lower(name) LIKE lower(?)",
                        (biz_id, f"{cust_name}%"),
                    ).fetchone()
                if row:
                    customer_row = dict(row)
                elif tx_type in ("sale", "credit_sale", "payment_received"):
                    new_cid = new_id("cust")
                    conn.execute(
                        """
                        INSERT INTO customers (id, business_id, name, phone, notes, outstanding_balance, next_due_date, is_demo, created_at, updated_at)
                        VALUES (?, ?, ?, '', 'Created from voice workflow', 0, ?, 0, ?, ?)
                        """,
                        (new_cid, biz_id, cust_name, payload.get("dueDate"), ts, ts),
                    )
                    customer_row = dict(conn.execute("SELECT * FROM customers WHERE id = ?", (new_cid,)).fetchone())
                    self._write_audit(conn, biz_id, workflow_id, "CustomerAgent", "create_customer", "customer", new_cid, None, customer_row)
                    self._enqueue_sync(conn, "customers", new_cid, "upsert", customer_row)

            if tx_type in ("credit_sale", "payment_received") and not customer_row:
                raise ValueError("Customer name is required for credit sales and payment receipts.")

            # Resolve line items or single product
            line_items = payload.get("items") or []
            if not line_items and payload.get("productName"):
                line_items = [
                    {
                        "productId": payload.get("productId"),
                        "productName": payload.get("productName"),
                        "quantity": float(payload.get("quantity") or 1),
                        "unitPrice": amount / max(1.0, float(payload.get("quantity") or 1)),
                    }
                ]

            resolved_items = []
            for item in line_items:
                p_row = None
                if item.get("productId"):
                    p_row = conn.execute("SELECT * FROM products WHERE id = ?", (item["productId"],)).fetchone()
                elif item.get("productName"):
                    pname = item["productName"].strip().lower()
                    p_row = conn.execute(
                        "SELECT * FROM products WHERE business_id = ? AND (lower(name) = ? OR lower(name) LIKE ? OR lower(aliases) LIKE ?)",
                        (biz_id, pname, f"%{pname}%", f"%{pname}%"),
                    ).fetchone()

                qty = float(item.get("quantity") or 1)
                if p_row:
                    p_dict = dict(p_row)
                    inv_row = dict(
                        conn.execute("SELECT * FROM inventory WHERE product_id = ?", (p_dict["id"],)).fetchone()
                    )
                    before_qty = float(inv_row["stock_quantity"])
                    if tx_type in ("sale", "credit_sale"):
                        if before_qty < qty:
                            raise ValueError(
                                f"Insufficient stock for {p_dict['name']}: available {before_qty} {p_dict['unit']}, requested {qty}."
                            )
                        after_qty = round(before_qty - qty, 3)
                        conn.execute(
                            "UPDATE inventory SET stock_quantity = ?, updated_at = ? WHERE product_id = ?",
                            (after_qty, ts, p_dict["id"]),
                        )
                        self._write_audit(
                            conn,
                            biz_id,
                            workflow_id,
                            "InventoryAgent",
                            "deduct_stock",
                            "inventory",
                            p_dict["id"],
                            {"stock_quantity": before_qty},
                            {"stock_quantity": after_qty},
                        )
                    elif tx_type == "purchase":
                        after_qty = round(before_qty + qty, 3)
                        conn.execute(
                            "UPDATE inventory SET stock_quantity = ?, last_restocked_at = ?, updated_at = ? WHERE product_id = ?",
                            (after_qty, ts, ts, p_dict["id"]),
                        )
                        self._write_audit(
                            conn,
                            biz_id,
                            workflow_id,
                            "InventoryAgent",
                            "restock",
                            "inventory",
                            p_dict["id"],
                            {"stock_quantity": before_qty},
                            {"stock_quantity": after_qty},
                        )

                    unit_price = float(item.get("unitPrice") or (p_dict["purchase_price"] if tx_type == "purchase" else p_dict["selling_price"]))
                    resolved_items.append(
                        {
                            "product_id": p_dict["id"],
                            "product_name": p_dict["name"],
                            "quantity": qty,
                            "unit_price": unit_price,
                            "line_total": round(qty * unit_price, 2),
                        }
                    )
                else:
                    unit_price = float(item.get("unitPrice") or amount)
                    resolved_items.append(
                        {
                            "product_id": None,
                            "product_name": item.get("productName") or "General Item",
                            "quantity": qty,
                            "unit_price": unit_price,
                            "line_total": round(qty * unit_price, 2),
                        }
                    )

            sale_id = None
            purchase_id = None
            discount_amount = float(payload.get("discountAmount") or 0)
            payment_method = payload.get("paymentMethod") or ("credit" if tx_type == "credit_sale" else "cash")
            payment_status = "pending" if tx_type == "credit_sale" else payload.get("paymentStatus", "paid")
            due_date = payload.get("dueDate")

            if tx_type in ("sale", "credit_sale"):
                sale_id = new_id("sale")
                conn.execute(
                    """
                    INSERT INTO sales (id, business_id, customer_id, customer_name, subtotal, discount_amount, total_amount, payment_method, payment_status, due_date, notes, workflow_id, is_demo, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        sale_id,
                        biz_id,
                        customer_row["id"] if customer_row else None,
                        customer_row["name"] if customer_row else cust_name,
                        amount + discount_amount,
                        discount_amount,
                        amount,
                        payment_method,
                        payment_status,
                        due_date,
                        payload.get("description"),
                        workflow_id,
                        ts,
                    ),
                )
                for it in resolved_items:
                    conn.execute(
                        """
                        INSERT INTO sale_items (id, sale_id, product_id, product_name, quantity, unit_price, line_total)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (new_id("sitem"), sale_id, it["product_id"], it["product_name"], it["quantity"], it["unit_price"], it["line_total"]),
                    )
                self._write_audit(conn, biz_id, workflow_id, "SalesAgent", "create_sale", "sale", sale_id, None, {"total_amount": amount, "items": resolved_items})

            elif tx_type == "expense":
                exp_id = new_id("exp")
                conn.execute(
                    """
                    INSERT INTO expenses (id, business_id, category, amount, description, payment_method, expense_date, workflow_id, is_demo, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (exp_id, biz_id, payload.get("category") or "General Expense", amount, payload.get("description") or "Expense", payment_method, today_ymd(), workflow_id, ts),
                )
                self._write_audit(conn, biz_id, workflow_id, "FinancialAgent", "record_expense", "expense", exp_id, None, {"amount": amount})

            elif tx_type == "purchase":
                purchase_id = new_id("pur")
                sup_id = payload.get("supplierId")
                sup_name = (payload.get("supplierName") or "").strip() or "Local Wholesale Supplier"
                if sup_id:
                    srow = conn.execute("SELECT * FROM suppliers WHERE id = ?", (sup_id,)).fetchone()
                    if srow:
                        sup_name = srow["name"]
                elif sup_name != "Local Wholesale Supplier":
                    srow = conn.execute(
                        "SELECT * FROM suppliers WHERE business_id = ? AND (lower(name) = lower(?) OR lower(name) LIKE lower(?))",
                        (biz_id, sup_name, f"%{sup_name}%"),
                    ).fetchone()
                    if srow:
                        sup_id = srow["id"]
                        sup_name = srow["name"]
                    else:
                        sup_id = new_id("sup")
                        conn.execute(
                            """
                            INSERT INTO suppliers (id, business_id, name, phone, category, address, outstanding_balance, notes, is_demo, created_at, updated_at)
                            VALUES (?, ?, ?, '', 'Wholesale', '', 0, 'Created from voice procurement', 0, ?, ?)
                            """,
                            (sup_id, biz_id, sup_name, ts, ts),
                        )
                        self._write_audit(conn, biz_id, workflow_id, "ProcurementAgent", "create_supplier", "supplier", sup_id, None, {"name": sup_name})
                conn.execute(
                    """
                    INSERT INTO purchases (id, business_id, supplier_id, supplier_name, total_amount, payment_status, notes, workflow_id, is_demo, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (purchase_id, biz_id, sup_id, sup_name, amount, "paid" if payment_status == "paid" else "pending", payload.get("description"), workflow_id, ts),
                )
                for it in resolved_items:
                    conn.execute(
                        """
                        INSERT INTO purchase_items (id, purchase_id, product_id, product_name, quantity, unit_cost, line_total)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (new_id("pitem"), purchase_id, it["product_id"], it["product_name"], it["quantity"], it["unit_price"], it["line_total"]),
                    )
                if sup_id and payment_status == "pending":
                    srow = dict(conn.execute("SELECT * FROM suppliers WHERE id = ?", (sup_id,)).fetchone())
                    new_sup_bal = round(float(srow["outstanding_balance"]) + amount, 2)
                    conn.execute("UPDATE suppliers SET outstanding_balance = ?, updated_at = ? WHERE id = ?", (new_sup_bal, ts, sup_id))
                    conn.execute(
                        "INSERT INTO supplier_balances (id, business_id, supplier_id, entry_type, amount, balance_after, purchase_id, note, created_at) VALUES (?, ?, ?, 'credit_payable', ?, ?, ?, ?, ?)",
                        (new_id("sbal"), biz_id, sup_id, amount, new_sup_bal, purchase_id, payload.get("description"), ts),
                    )
                self._write_audit(conn, biz_id, workflow_id, "ProcurementAgent", "record_purchase", "purchase", purchase_id, None, {"total_amount": amount, "supplier": sup_name})

            # Unified transaction row
            txn_id = new_id("txn")
            primary_prod = resolved_items[0] if resolved_items else None
            total_qty = sum(it["quantity"] for it in resolved_items) if resolved_items else float(payload.get("quantity") or 1)
            txn_row = {
                "id": txn_id,
                "business_id": biz_id,
                "customer_id": customer_row["id"] if customer_row else None,
                "customer_name": customer_row["name"] if customer_row else cust_name,
                "product_id": primary_prod["product_id"] if primary_prod else None,
                "product_name": primary_prod["product_name"] if primary_prod else None,
                "sale_id": sale_id,
                "purchase_id": purchase_id,
                "type": tx_type,
                "amount": amount,
                "quantity": total_qty,
                "category": payload.get("category") or "General",
                "description": payload.get("description") or f"{tx_type} ₹{amount}",
                "payment_status": payment_status,
                "due_date": due_date,
                "voice_transcript": payload.get("voiceTranscript"),
                "voice_language": payload.get("voiceLanguage"),
                "idempotency_key": idempotency_key,
                "is_demo": 0,
                "transaction_date": ts,
                "created_at": ts,
            }
            conn.execute(
                """
                INSERT INTO transactions (id, business_id, customer_id, customer_name, product_id, product_name, sale_id, purchase_id, type, amount, quantity, category, description, payment_status, due_date, voice_transcript, voice_language, idempotency_key, is_demo, transaction_date, created_at)
                VALUES (:id, :business_id, :customer_id, :customer_name, :product_id, :product_name, :sale_id, :purchase_id, :type, :amount, :quantity, :category, :description, :payment_status, :due_date, :voice_transcript, :voice_language, :idempotency_key, :is_demo, :transaction_date, :created_at)
                """,
                txn_row,
            )
            self._enqueue_sync(conn, "transactions", txn_id, "upsert", txn_row)

            # Customer Ledger & Payment Records
            if tx_type == "credit_sale" and customer_row:
                before_bal = float(customer_row["outstanding_balance"])
                after_bal = round(before_bal + amount, 2)
                conn.execute(
                    "UPDATE customers SET outstanding_balance = ?, next_due_date = COALESCE(?, next_due_date), updated_at = ? WHERE id = ?",
                    (after_bal, due_date, ts, customer_row["id"]),
                )
                conn.execute(
                    "INSERT INTO customer_ledgers (id, business_id, customer_id, entry_type, amount, balance_after, reference_id, note, created_at) VALUES (?, ?, ?, 'debit', ?, ?, ?, ?, ?)",
                    (new_id("led"), biz_id, customer_row["id"], amount, after_bal, txn_id, txn_row["description"], ts),
                )
                pay_id = new_id("pay")
                pay_row = {
                    "id": pay_id,
                    "business_id": biz_id,
                    "customer_id": customer_row["id"],
                    "transaction_id": txn_id,
                    "invoice_id": None,
                    "customer_name": customer_row["name"],
                    "amount": amount,
                    "status": "pending",
                    "payment_method": payment_method if payment_method != "credit" else "upi",
                    "due_date": due_date,
                    "paid_at": None,
                    "notes": txn_row["description"],
                    "is_demo": 0,
                    "created_at": ts,
                }
                conn.execute(
                    """
                    INSERT INTO payments (id, business_id, customer_id, transaction_id, invoice_id, customer_name, amount, status, payment_method, due_date, paid_at, notes, is_demo, created_at)
                    VALUES (:id, :business_id, :customer_id, :transaction_id, :invoice_id, :customer_name, :amount, :status, :payment_method, :due_date, :paid_at, :notes, :is_demo, :created_at)
                    """,
                    pay_row,
                )
                if due_date:
                    conn.execute(
                        "INSERT INTO reminders (id, business_id, customer_id, title, amount, due_date, status, channel, created_at) VALUES (?, ?, ?, ?, ?, ?, 'scheduled', 'voice_alert', ?)",
                        (new_id("rem"), biz_id, customer_row["id"], f"Follow up credit payment from {customer_row['name']}", amount, due_date, ts),
                    )
                self._write_audit(
                    conn,
                    biz_id,
                    workflow_id,
                    "CustomerAgent",
                    "credit_ledger_debit",
                    "customer",
                    customer_row["id"],
                    {"outstanding_balance": before_bal},
                    {"outstanding_balance": after_bal},
                )
                self._enqueue_sync(conn, "customers", customer_row["id"], "upsert", {"id": customer_row["id"], "outstanding_balance": after_bal})

            elif tx_type == "payment_received" and customer_row:
                before_bal = float(customer_row["outstanding_balance"])
                after_bal = max(0.0, round(before_bal - amount, 2))
                conn.execute(
                    "UPDATE customers SET outstanding_balance = ?, next_due_date = CASE WHEN ? = 0 THEN NULL ELSE next_due_date END, updated_at = ? WHERE id = ?",
                    (after_bal, after_bal, ts, customer_row["id"]),
                )
                conn.execute(
                    "INSERT INTO customer_ledgers (id, business_id, customer_id, entry_type, amount, balance_after, reference_id, note, created_at) VALUES (?, ?, ?, 'credit', ?, ?, ?, ?, ?)",
                    (new_id("led"), biz_id, customer_row["id"], amount, after_bal, txn_id, txn_row["description"], ts),
                )
                # Settle oldest matching pending payments
                remaining = amount
                for pr in conn.execute(
                    "SELECT * FROM payments WHERE customer_id = ? AND status != 'received' ORDER BY created_at ASC",
                    (customer_row["id"],),
                ).fetchall():
                    if remaining >= float(pr["amount"]):
                        conn.execute(
                            "UPDATE payments SET status = 'received', paid_at = ? WHERE id = ?",
                            (ts, pr["id"]),
                        )
                        remaining -= float(pr["amount"])
                conn.execute(
                    """
                    INSERT INTO payments (id, business_id, customer_id, transaction_id, invoice_id, customer_name, amount, status, payment_method, due_date, paid_at, notes, is_demo, created_at)
                    VALUES (?, ?, ?, ?, NULL, ?, ?, 'received', ?, NULL, ?, ?, 0, ?)
                    """,
                    (new_id("pay"), biz_id, customer_row["id"], txn_id, customer_row["name"], amount, payment_method, ts, txn_row["description"], ts),
                )
                self._write_audit(
                    conn,
                    biz_id,
                    workflow_id,
                    "CustomerAgent",
                    "credit_ledger_settlement",
                    "customer",
                    customer_row["id"],
                    {"outstanding_balance": before_bal},
                    {"outstanding_balance": after_bal},
                )

            if workflow_id:
                conn.execute(
                    "UPDATE workflow_history SET status = 'completed', updated_at = ? WHERE id = ?",
                    (ts, workflow_id),
                )

            return {"transaction_id": txn_id, "sale_id": sale_id, "purchase_id": purchase_id}

    def execute_replenishment_purchase(self, items: List[Dict[str, Any]], supplier_id: Optional[str], payment_status: str = "paid", workflow_id: Optional[str] = None) -> Dict[str, Any]:
        """Atomically confirms a multi-item procurement replenishment order."""
        if not items:
            raise ValueError("Replenishment order must contain at least one item.")
        total_amount = sum(float(it["quantity"]) * float(it["unitCost"]) for it in items)
        if total_amount <= 0:
            raise ValueError("Total replenishment cost must be greater than ₹0.")

        desc = ", ".join(f"{it['quantity']}x {it['productName']}" for it in items)
        return self.execute_transaction_workflow(
            {
                "type": "purchase",
                "amount": round(total_amount, 2),
                "supplierId": supplier_id,
                "paymentStatus": payment_status,
                "category": "Procurement Replenishment",
                "description": f"Restock order: {desc}",
                "items": [
                    {
                        "productId": it.get("productId"),
                        "productName": it["productName"],
                        "quantity": float(it["quantity"]),
                        "unitPrice": float(it["unitCost"]),
                    }
                    for it in items
                ],
            },
            workflow_id=workflow_id,
        )

    # ------------------------------------------------------------------
    # CRUD Helpers for Modules
    # ------------------------------------------------------------------
    def upsert_customer(self, payload: Dict[str, Any]) -> str:
        ts = now_iso()
        with self.transaction() as conn:
            biz_id = conn.execute("SELECT id FROM businesses LIMIT 1").fetchone()["id"]
            cid = payload.get("id")
            if cid:
                conn.execute(
                    """
                    UPDATE customers SET name = ?, phone = ?, email = ?, notes = ?, next_due_date = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (payload["name"].strip(), payload.get("phone", ""), payload.get("email"), payload.get("notes"), payload.get("next_due_date"), ts, cid),
                )
            else:
                cid = new_id("cust")
                conn.execute(
                    """
                    INSERT INTO customers (id, business_id, name, phone, email, notes, outstanding_balance, next_due_date, is_demo, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (cid, biz_id, payload["name"].strip(), payload.get("phone", ""), payload.get("email"), payload.get("notes"), float(payload.get("outstanding_balance") or 0), payload.get("next_due_date"), ts, ts),
                )
            self._enqueue_sync(conn, "customers", cid, "upsert", payload)
            return cid

    def upsert_product(self, payload: Dict[str, Any]) -> str:
        ts = now_iso()
        with self.transaction() as conn:
            biz_id = conn.execute("SELECT id FROM businesses LIMIT 1").fetchone()["id"]
            pid = payload.get("id")
            qty = max(0.0, float(payload.get("stock_quantity") or 0))
            if pid:
                conn.execute(
                    """
                    UPDATE products SET name = ?, sku = ?, category = ?, unit = ?, low_stock_threshold = ?, purchase_price = ?, selling_price = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (payload["name"].strip(), payload.get("sku"), payload.get("category", "General"), payload.get("unit", "pcs"), float(payload.get("low_stock_threshold") or 5), float(payload.get("purchase_price") or 0), float(payload.get("selling_price") or 0), ts, pid),
                )
                conn.execute(
                    "UPDATE inventory SET stock_quantity = ?, updated_at = ? WHERE product_id = ?",
                    (qty, ts, pid),
                )
            else:
                pid = new_id("prod")
                conn.execute(
                    """
                    INSERT INTO products (id, business_id, name, sku, category, unit, low_stock_threshold, purchase_price, selling_price, is_demo, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (pid, biz_id, payload["name"].strip(), payload.get("sku") or f"SKU-{uuid.uuid4().hex[:4].upper()}", payload.get("category", "General"), payload.get("unit", "pcs"), float(payload.get("low_stock_threshold") or 5), float(payload.get("purchase_price") or 0), float(payload.get("selling_price") or 0), ts, ts),
                )
                conn.execute(
                    "INSERT INTO inventory (product_id, business_id, stock_quantity, reserved_quantity, last_restocked_at, updated_at) VALUES (?, ?, ?, 0, ?, ?)",
                    (pid, biz_id, qty, ts, ts),
                )
            self._enqueue_sync(conn, "products", pid, "upsert", payload)
            return pid

    def delete_product(self, product_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
            self._enqueue_sync(conn, "products", product_id, "delete", {"id": product_id})

    def create_invoice(self, payload: Dict[str, Any]) -> str:
        ts = now_iso()
        items = payload.get("items") or []
        if not items:
            raise ValueError("Invoice must contain at least one line item.")
        subtotal = sum(float(it["quantity"]) * float(it["unitPrice"]) for it in items)
        tax_pct = float(payload.get("taxPercent") or 0)
        tax_amount = round(subtotal * tax_pct / 100.0, 2)
        total_amount = round(subtotal + tax_amount, 2)
        status = payload.get("status", "pending")
        skip_txn = bool(payload.get("skipTransaction", False))

        with self.transaction() as conn:
            biz_id = conn.execute("SELECT id FROM businesses LIMIT 1").fetchone()["id"]
            # Duplicate invoice prevention for same customer + exact total on same issue date
            existing_dup = conn.execute(
                """
                SELECT id, invoice_number FROM invoices
                WHERE business_id = ? AND lower(customer_name) = lower(?) AND abs(total_amount - ?) < 0.01 AND issue_date = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (biz_id, payload["customerName"].strip(), total_amount, today_ymd()),
            ).fetchone()
            if existing_dup and not payload.get("allowDuplicate"):
                raise ValueError(
                    f"Duplicate invoice prevented: {existing_dup['invoice_number']} for {payload['customerName'].strip()} (₹{total_amount:,.2f}) already exists today."
                )

            inv_count = conn.execute("SELECT COUNT(*) FROM invoices WHERE business_id = ?", (biz_id,)).fetchone()[0]
            inv_num = f"SD-{datetime.now().year}-{1001 + inv_count}"
            inv_id = new_id("inv")
            conn.execute(
                """
                INSERT INTO invoices (id, business_id, customer_id, invoice_number, customer_name, customer_phone, issue_date, due_date, subtotal, tax_amount, total_amount, status, notes, is_demo, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (inv_id, biz_id, payload.get("customerId"), inv_num, payload["customerName"].strip(), payload.get("customerPhone"), today_ymd(), payload.get("dueDate"), subtotal, tax_amount, total_amount, status, payload.get("notes"), ts),
            )
            for it in items:
                line_total = round(float(it["quantity"]) * float(it["unitPrice"]), 2)
                conn.execute(
                    "INSERT INTO invoice_items (id, invoice_id, product_id, description, quantity, unit_price, line_total) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (new_id("item"), inv_id, it.get("productId"), it["description"], float(it["quantity"]), float(it["unitPrice"]), line_total),
                )
            self._write_audit(conn, biz_id, payload.get("workflowId"), "InvoiceAgent", "generate_invoice", "invoice", inv_id, None, {"invoice_number": inv_num, "total_amount": total_amount})

        if status != "draft" and not skip_txn:
            self.execute_transaction_workflow(
                {
                    "type": "sale" if status == "paid" else "credit_sale",
                    "amount": total_amount,
                    "customerId": payload.get("customerId"),
                    "customerName": payload["customerName"].strip(),
                    "paymentStatus": "paid" if status == "paid" else "pending",
                    "dueDate": payload.get("dueDate"),
                    "category": "Invoice Sale" if status == "paid" else "Credit Invoice",
                    "description": f"Invoice {inv_num} — {payload['customerName'].strip()}",
                    "items": [
                        {
                            "productId": it.get("productId"),
                            "productName": it["description"],
                            "quantity": float(it["quantity"]),
                            "unitPrice": float(it["unitPrice"]),
                        }
                        for it in items
                    ],
                }
            )
        return inv_id

    def settle_payment(self, payment_id: str, method: str = "upi") -> None:
        ts = now_iso()
        with self.transaction() as conn:
            pay = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
            if not pay:
                raise ValueError("Payment record not found")
            pay = dict(pay)
            if pay["status"] == "received":
                return

            conn.execute(
                "UPDATE payments SET status = 'received', payment_method = ?, paid_at = ? WHERE id = ?",
                (method, ts, payment_id),
            )
            if pay.get("transaction_id"):
                conn.execute("UPDATE transactions SET payment_status = 'paid' WHERE id = ?", (pay["transaction_id"],))
            if pay.get("invoice_id"):
                conn.execute("UPDATE invoices SET status = 'paid' WHERE id = ?", (pay["invoice_id"],))

            if pay.get("customer_id"):
                crow = dict(conn.execute("SELECT * FROM customers WHERE id = ?", (pay["customer_id"],)).fetchone())
                new_bal = max(0.0, round(float(crow["outstanding_balance"]) - float(pay["amount"]), 2))
                conn.execute(
                    "UPDATE customers SET outstanding_balance = ?, next_due_date = CASE WHEN ? = 0 THEN NULL ELSE next_due_date END, updated_at = ? WHERE id = ?",
                    (new_bal, new_bal, ts, crow["id"]),
                )
                conn.execute(
                    "INSERT INTO customer_ledgers (id, business_id, customer_id, entry_type, amount, balance_after, reference_id, note, created_at) VALUES (?, ?, ?, 'credit', ?, ?, ?, ?, ?)",
                    (new_id("led"), pay["business_id"], crow["id"], float(pay["amount"]), new_bal, payment_id, f"Payment settled via {method.upper()}", ts),
                )

            txn_id = new_id("txn")
            conn.execute(
                """
                INSERT INTO transactions (id, business_id, customer_id, customer_name, type, amount, quantity, category, description, payment_status, is_demo, transaction_date, created_at)
                VALUES (?, ?, ?, ?, 'payment_received', ?, 1, 'Payment Settlement', ?, 'paid', 0, ?, ?)
                """,
                (txn_id, pay["business_id"], pay.get("customer_id"), pay["customer_name"], float(pay["amount"]), f"Payment received from {pay['customer_name']} ({method.upper()})", ts, ts),
            )
            self._write_audit(conn, pay["business_id"], None, "CustomerAgent", "settle_payment", "payment", payment_id, {"status": pay["status"]}, {"status": "received", "method": method})
            self._enqueue_sync(conn, "payments", payment_id, "upsert", {"id": payment_id, "status": "received", "paid_at": ts})

    def update_business(self, updates: Dict[str, Any]) -> None:
        ts = now_iso()
        with self.transaction() as conn:
            row = conn.execute("SELECT id FROM businesses LIMIT 1").fetchone()
            if not row:
                return
            conn.execute(
                """
                UPDATE businesses SET name = COALESCE(?, name), category = COALESCE(?, category), phone = COALESCE(?, phone), address = COALESCE(?, address), gstin = COALESCE(?, gstin), updated_at = ?
                WHERE id = ?
                """,
                (updates.get("name"), updates.get("category"), updates.get("phone"), updates.get("address"), updates.get("gstin"), ts, row["id"]),
            )

    def reset_demo_database(self) -> None:
        with self.transaction() as conn:
            for tbl in (
                "sync_queue",
                "rag_documents",
                "audit_records",
                "agent_execution_logs",
                "workflow_history",
                "reminders",
                "invoice_items",
                "invoices",
                "supplier_balances",
                "customer_ledgers",
                "payments",
                "transactions",
                "expenses",
                "purchase_items",
                "purchases",
                "sale_items",
                "sales",
                "inventory",
                "products",
                "suppliers",
                "customers",
                "businesses",
            ):
                conn.execute(f"DELETE FROM {tbl};")
        self._seed_if_empty()

    def register_rag_document(self, title: str, source_type: str, chunk_count: int, preview: str) -> str:
        ts = now_iso()
        with self.transaction() as conn:
            biz_id = conn.execute("SELECT id FROM businesses LIMIT 1").fetchone()["id"]
            doc_id = new_id("doc")
            conn.execute(
                "INSERT INTO rag_documents (id, business_id, title, source_type, chunk_count, content_preview, full_content, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (doc_id, biz_id, title, source_type, chunk_count, preview[:240], preview, ts),
            )
            return doc_id

    def get_persisted_rag_documents(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, title, source_type, COALESCE(full_content, content_preview) AS text FROM rag_documents WHERE COALESCE(full_content, '') != ''"
            ).fetchall()
            return [dict(r) for r in rows]
