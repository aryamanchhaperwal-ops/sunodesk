import io
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from backend.db import Database
from backend.graph import SunoDeskOrchestrator
from backend.llm import LocalLLMClient
from backend.rag import OfflineRAGStore
from backend.voice import LocalWhisperEngine


def make_test_wav(duration_sec: float = 0.6, freq: float = 440.0, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(int(duration_sec * sample_rate)):
            val = int(4000 * math.sin(2 * math.pi * freq * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class Phase2OfflineWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.tmpdir.name) / "test_sunodesk.db"
        self.db = Database(db_path=self.db_path)
        self.llm = LocalLLMClient()
        self.rag = OfflineRAGStore(self.db, self.llm)
        self.orch = SunoDeskOrchestrator(self.db, self.llm, self.rag)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_01_multi_item_credit_sale_and_atomic_updates(self) -> None:
        before_snap = self.db.get_snapshot()
        rahul_before = next(c for c in before_snap["customers"] if c["id"] == "cust-rahul")
        rice_before = next(p for p in before_snap["products"] if p["id"] == "prod-rice-1kg")
        flour_before = next(p for p in before_snap["products"] if p["id"] == "prod-flour-1kg")

        res = self.orch.run_instruction(
            "Record a sale for Rahul. He purchased 2 kg rice and 1 kg flour for ₹250. He will pay tomorrow.",
            language="en-IN",
        )
        self.assertEqual(res["status"], "awaiting_confirmation")
        self.assertIn("CustomerAgent", res["active_agents"])
        self.assertIn("InventoryAgent", res["active_agents"])
        self.assertIn("SalesAgent", res["active_agents"])

        action = res["proposed_action"]
        self.assertIsNotNone(action)
        self.assertEqual(action["type"], "credit_sale")
        self.assertEqual(action["amount"], 250.0)
        self.assertEqual(action["customerName"], "Rahul Verma")
        self.assertEqual(len(action["items"]), 2)

        confirm = self.orch.confirm_workflow(res["workflow_id"])
        self.assertTrue(confirm["ok"])

        after_snap = self.db.get_snapshot()
        rahul_after = next(c for c in after_snap["customers"] if c["id"] == "cust-rahul")
        rice_after = next(p for p in after_snap["products"] if p["id"] == "prod-rice-1kg")
        flour_after = next(p for p in after_snap["products"] if p["id"] == "prod-flour-1kg")

        self.assertEqual(rahul_after["outstanding_balance"], rahul_before["outstanding_balance"] + 250.0)
        self.assertEqual(rice_after["stock_quantity"], rice_before["stock_quantity"] - 2.0)
        self.assertEqual(flour_after["stock_quantity"], flour_before["stock_quantity"] - 1.0)

        # Duplicate confirmation must be blocked
        with self.assertRaises(ValueError):
            self.orch.confirm_workflow(res["workflow_id"])

    def test_02_customer_disambiguation(self) -> None:
        self.db.upsert_customer({"name": "Rahul Sharma", "phone": "+91 90000 11111"})
        res = self.orch.run_instruction("Record a sale for Rahul for 300 rupees", language="en-IN")
        self.assertEqual(res["status"], "clarification_needed")
        self.assertGreaterEqual(len(res["disambiguation_options"]), 2)

        # Resolve by selecting Rahul Verma
        resolved = self.orch.run_instruction(
            "Record a sale for Rahul for 300 rupees",
            language="en-IN",
            selected_customer_id="cust-rahul",
        )
        self.assertEqual(resolved["status"], "awaiting_confirmation")
        self.assertEqual(resolved["proposed_action"]["customerId"], "cust-rahul")

    def test_03_inventory_replenishment_and_procurement(self) -> None:
        res = self.orch.run_instruction("Check low stock and prepare replenishment purchase list", language="en-IN")
        self.assertEqual(res["status"], "awaiting_confirmation")
        self.assertIn("InventoryAgent", res["active_agents"])
        self.assertIn("ProcurementAgent", res["active_agents"])
        items = res["proposed_action"]["items"]
        self.assertGreaterEqual(len(items), 1)

        first_item = items[0]
        before_qty = first_item["currentStock"]
        self.orch.confirm_workflow(res["workflow_id"])

        after_snap = self.db.get_snapshot()
        prod_after = next(p for p in after_snap["products"] if p["id"] == first_item["productId"])
        self.assertEqual(prod_after["stock_quantity"], before_qty + first_item["quantity"])

    def test_04_financial_intelligence_and_rollback(self) -> None:
        fin = self.orch.run_instruction(
            "How much did my shop earn today, and how much money do customers owe me?",
            language="en-IN",
        )
        self.assertEqual(fin["status"], "answered")
        self.assertIn("FinancialAgent", fin["active_agents"])
        self.assertGreaterEqual(len(fin["metrics_used"]), 3)

        # Rollback on insufficient stock
        before_snap = self.db.get_snapshot()
        rahul_before = next(c for c in before_snap["customers"] if c["id"] == "cust-rahul")["outstanding_balance"]
        with self.assertRaises(ValueError):
            self.db.execute_transaction_workflow(
                {
                    "type": "credit_sale",
                    "amount": 50000,
                    "customerId": "cust-rahul",
                    "items": [{"productId": "prod-rice-1kg", "productName": "Basmati Rice (Loose 1kg)", "quantity": 9999, "unitPrice": 85}],
                }
            )
        after_snap = self.db.get_snapshot()
        rahul_after = next(c for c in after_snap["customers"] if c["id"] == "cust-rahul")["outstanding_balance"]
        self.assertEqual(rahul_before, rahul_after)

    def test_05_offline_faiss_rag_retrieval(self) -> None:
        ingest = self.rag.ingest_document(
            "Diwali Wholesale Terms",
            "Special Diwali policy: bulk orders above 5000 rupees receive a 5 percent festival discount and free tempo delivery.",
        )
        self.assertGreaterEqual(ingest["chunks_indexed"], 1)
        ans = self.rag.answer_query("What discount applies on Diwali bulk orders?", top_k=3)
        self.assertGreaterEqual(len(ans["sources"]), 1)
        combined = " ".join(s["snippet"] for s in ans["sources"])
        self.assertIn("5 percent", combined)

    def test_06_local_whisper_offline_transcription(self) -> None:
        whisper = LocalWhisperEngine()
        status = whisper.get_status()
        self.assertTrue(status["available"], f"Whisper unavailable: {status.get('error')}")
        self.assertTrue(status["local_files_only"])
        result = whisper.transcribe_bytes(make_test_wav(), filename="tone.wav", language_hint="en-IN")
        self.assertEqual(result["engine"], "faster-whisper")
        self.assertIn("transcript", result)


if __name__ == "__main__":
    unittest.main()
