import os
import tempfile
import unittest
from pathlib import Path

from backend.db import Database
from backend.graph import SunoDeskOrchestrator
from backend.llm import LocalLLMClient
from backend.rag import OfflineRAGStore
from backend.sync import SupabaseSyncService
from backend.tts import LocalTTSEngine
from backend.voice import LocalWhisperEngine


class ReleaseEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tts = LocalTTSEngine()
        cls.whisper = LocalWhisperEngine("small")

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.tmpdir.name) / "release_e2e.db"
        self.db = Database(db_path=self.db_path)
        self.llm = LocalLLMClient()
        self.rag = OfflineRAGStore(self.db, self.llm)
        self.orch = SunoDeskOrchestrator(self.db, self.llm, self.rag)
        self.sync = SupabaseSyncService(self.db)

    def tearDown(self) -> None:
        os.environ.pop("SUNODESK_OFFLINE", None)
        self.tmpdir.cleanup()

    def test_01_english_credit_sale(self) -> None:
        res = self.orch.run_instruction(
            "Record a sale for Rahul. He purchased 2 kg rice and 1 kg flour for ₹250. He will pay tomorrow.",
            language="en",
        )
        self.assertEqual(res["status"], "awaiting_confirmation")
        act = res["proposed_action"]
        self.assertEqual(act["customerName"], "Rahul Verma")
        self.assertEqual(act["type"], "credit_sale")
        self.assertEqual(act["amount"], 250.0)
        self.assertEqual(len(act["items"]), 2)

        self.orch.confirm_workflow(res["workflow_id"])
        snap = self.db.get_snapshot()
        rahul = next(c for c in snap["customers"] if c["id"] == "cust-rahul")
        rice = next(p for p in snap["products"] if p["id"] == "prod-rice-1kg")
        flour = next(p for p in snap["products"] if p["id"] == "prod-flour-1kg")
        self.assertEqual(rahul["outstanding_balance"], 2100.0)
        self.assertEqual(rice["stock_quantity"], 33.0)
        self.assertEqual(flour["stock_quantity"], 39.0)

    def test_02_hindi_credit_sale_equivalent(self) -> None:
        res = self.orch.run_instruction(
            "राहुल को दो किलो चावल और एक किलो आटा 250 रुपये में उधार बेचने का रिकॉर्ड बनाओ।",
            language="auto",
        )
        self.assertEqual(res["status"], "awaiting_confirmation")
        self.assertEqual(res["detected_language"], "hi")
        self.assertEqual(res["response_language"], "hi")
        self.assertTrue(any("\u0900" <= ch <= "\u097f" for ch in res["final_response"]))

        act = res["proposed_action"]
        self.assertEqual(act["customerName"], "Rahul Verma")
        self.assertEqual(act["type"], "credit_sale")
        self.assertEqual(act["amount"], 250.0)
        self.assertEqual(len(act["items"]), 2)

        self.orch.confirm_workflow(res["workflow_id"])
        snap = self.db.get_snapshot()
        rahul = next(c for c in snap["customers"] if c["id"] == "cust-rahul")
        rice = next(p for p in snap["products"] if p["id"] == "prod-rice-1kg")
        flour = next(p for p in snap["products"] if p["id"] == "prod-flour-1kg")
        self.assertEqual(rahul["outstanding_balance"], 2100.0)
        self.assertEqual(rice["stock_quantity"], 33.0)
        self.assertEqual(flour["stock_quantity"], 39.0)

    def test_03_and_04_bilingual_inventory_queries(self) -> None:
        en_res = self.orch.run_instruction("How much rice is remaining in stock?", language="en")
        hi_res = self.orch.run_instruction("चावल का कितना स्टॉक बचा है?", language="auto")
        self.assertEqual(en_res["status"], "answered")
        self.assertEqual(hi_res["status"], "answered")
        self.assertIn("35", en_res["final_response"])
        self.assertIn("35", hi_res["final_response"])
        self.assertEqual(hi_res["response_language"], "hi")

    def test_05_procurement_replenishment_workflow(self) -> None:
        res = self.orch.run_instruction("Check low stock and prepare replenishment purchase list", language="en")
        self.assertEqual(res["status"], "awaiting_confirmation")
        self.assertIn("ProcurementAgent", res["active_agents"])
        items = res["proposed_action"]["items"]
        self.assertGreaterEqual(len(items), 4)
        first = items[0]
        self.orch.confirm_workflow(res["workflow_id"])
        snap = self.db.get_snapshot()
        prod = next(p for p in snap["products"] if p["id"] == first["productId"])
        self.assertEqual(prod["stock_quantity"], first["currentStock"] + first["quantity"])

    def test_06_financial_intelligence_all_metrics(self) -> None:
        res = self.orch.run_instruction(
            "What are my total sales, expenses, outstanding credit and estimated profit?",
            language="en",
        )
        self.assertEqual(res["status"], "answered")
        txt = res["final_response"]
        self.assertIn("Total Sales", txt)
        self.assertIn("Total Expenses", txt)
        self.assertIn("Outstanding", txt)
        self.assertIn("Estimated Profit", txt)

    def test_07_rag_persistent_document_and_grounded_answer(self) -> None:
        self.rag.ingest_document(
            "Vendor Return Policy",
            "Damaged oil bottles must be returned to Jaipur Oil Distributors within 48 hours for a full credit note.",
        )
        # Verify persisted in SQLite across index rebuild
        self.rag.uploaded_docs.clear()
        self.rag.rebuild_index()
        ans = self.rag.answer_query("What is the return policy for damaged oil bottles?", top_k=3)
        self.assertGreaterEqual(len(ans["sources"]), 1)
        joined = " ".join(s["snippet"] for s in ans["sources"])
        self.assertIn("48 hours", joined)

    def test_08_offline_simulation_and_voice_pipeline(self) -> None:
        os.environ["SUNODESK_OFFLINE"] = "1"
        sync_status = self.sync.get_status()
        self.assertFalse(sync_status["online"])
        self.assertEqual(sync_status["mode"], "offline-local-first")

        # Synthesize Hindi & English speech offline, transcribe offline, execute offline
        hi_audio = self.tts.synthesize_wav("चावल का कितना स्टॉक बचा है?", language="hi")
        en_audio = self.tts.synthesize_wav("How much rice is remaining in stock?", language="en")

        hi_stt = self.whisper.transcribe_bytes(hi_audio, filename="hi.wav", language_hint="auto")
        en_stt = self.whisper.transcribe_bytes(en_audio, filename="en.wav", language_hint="auto")

        self.assertEqual(hi_stt["detected_language"], "hi")
        self.assertEqual(en_stt["detected_language"], "en")

        # Execute local financial query & sale offline
        fin = self.orch.run_instruction("How much money do my customers owe me?", language="en")
        self.assertIn("8,920", fin["final_response"])


if __name__ == "__main__":
    unittest.main()
