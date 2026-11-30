"""
SunoDesk Phase 2 — Optional Supabase Cloud Synchronisation Layer.
Local SQLite always executes immediately and never blocks on cloud availability.
When online & Supabase credentials are present, queued items sync idempotently.
"""

from __future__ import annotations

import json
import os
import socket
from typing import Any, Dict, Optional

import httpx

from backend.db import Database, now_iso


class SupabaseSyncService:
    def __init__(self, db: Database):
        self.db = db
        self.supabase_url = (os.getenv("VITE_SUPABASE_URL") or "").strip().rstrip("/")
        self.supabase_key = (
            os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("VITE_SUPABASE_ANON_KEY") or ""
        ).strip()

    @property
    def is_configured(self) -> bool:
        return bool(
            self.supabase_url
            and self.supabase_key
            and "your-project-id" not in self.supabase_url
            and "your-supabase-anon-key" not in self.supabase_key
        )

    def check_internet(self) -> bool:
        if os.getenv("SUNODESK_OFFLINE", "").strip() in ("1", "true", "yes"):
            return False
        try:
            sock = socket.create_connection(("1.1.1.1", 53), timeout=1.5)
            sock.close()
            return True
        except OSError:
            return False

    def get_status(self) -> Dict[str, Any]:
        overview = self.db.get_workflow_overview(limit=1)
        online = self.check_internet() if self.is_configured else self.check_internet()
        return {
            "online": online,
            "supabase_configured": self.is_configured,
            "mode": "hybrid-sync" if (online and self.is_configured) else "offline-local-first",
            "queue": overview["syncStats"],
        }

    def run_sync(self, auth_token: Optional[str] = None) -> Dict[str, Any]:
        if not self.is_configured:
            return {
                "synced": 0,
                "failed": 0,
                "skipped": True,
                "reason": "Supabase URL/Key not configured. Local SQLite remains authoritative.",
            }
        if not self.check_internet():
            return {
                "synced": 0,
                "failed": 0,
                "skipped": True,
                "reason": "Offline mode detected. Changes remain safely queued in SQLite sync_queue.",
            }

        with self.db.connect() as conn:
            pending = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM sync_queue WHERE sync_status IN ('pending', 'failed') ORDER BY created_at ASC LIMIT 50"
                ).fetchall()
            ]

        if not pending:
            return {"synced": 0, "failed": 0, "skipped": False, "message": "Everything already synchronized."}

        token = auth_token or self.supabase_key
        headers = {
            "apikey": self.supabase_key,
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates",
        }

        table_map = {"payments": "payment_records"}
        synced = 0
        failed = 0
        with httpx.Client(timeout=8.0) as client:
            for item in pending:
                table = table_map.get(item["table_name"], item["table_name"])
                payload = json.loads(item["payload_json"])
                if isinstance(payload, dict) and "is_demo" in payload:
                    payload["is_demo"] = bool(payload["is_demo"])
                try:
                    if item["operation"] == "delete":
                        res = client.delete(
                            f"{self.supabase_url}/rest/v1/{table}?id=eq.{item['record_id']}",
                            headers=headers,
                        )
                    else:
                        res = client.post(
                            f"{self.supabase_url}/rest/v1/{table}",
                            headers=headers,
                            json=payload,
                        )
                    res.raise_for_status()
                    with self.db.transaction() as conn:
                        conn.execute(
                            "UPDATE sync_queue SET sync_status = 'synced', synced_at = ?, last_error = NULL WHERE id = ?",
                            (now_iso(), item["id"]),
                        )
                    synced += 1
                except Exception as exc:
                    failed += 1
                    with self.db.transaction() as conn:
                        conn.execute(
                            "UPDATE sync_queue SET sync_status = 'failed', retry_count = retry_count + 1, last_error = ? WHERE id = ?",
                            (str(exc)[:240], item["id"]),
                        )

        return {"synced": synced, "failed": failed, "skipped": False}
