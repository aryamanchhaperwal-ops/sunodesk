import tempfile
import unittest
from pathlib import Path

from backend.db import Database
from backend.graph import SunoDeskOrchestrator
from backend.language import detect_language
from backend.llm import LocalLLMClient
from backend.models_manager import ModelManager
from backend.rag import OfflineRAGStore
from backend.tts import LocalTTSEngine
from backend.voice import LocalWhisperEngine


class Phase3BilingualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tts = LocalTTSEngine()
        cls.whisper = LocalWhisperEngine("small")

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self.tmpdir.name) / "phase3_test.db"
        self.db = Database(db_path=self.db_path)
        self.llm = LocalLLMClient()
        self.rag = OfflineRAGStore(self.db, self.llm)
        self.orch = SunoDeskOrchestrator(self.db, self.llm, self.rag)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_01_and_02_equivalent_english_and_hindi_sales(self) -> None:
        # Test 1: English sale
        en_res = self.orch.run_instruction(
            "Record a sale of two kilograms of rice for ₹250.",
            language="en",
        )
        self.assertEqual(en_res["status"], "awaiting_confirmation")
        self.assertEqual(en_res["response_language"], "en")
        en_action = en_res["proposed_action"]
        self.assertEqual(en_action["type"], "sale")
        self.assertEqual(en_action["amount"], 250.0)
        self.assertEqual(en_action["items"][0]["productId"], "prod-rice-1kg")
        self.assertEqual(en_action["items"][0]["quantity"], 2.0)

        # Test 2: Equivalent Hindi sale with auto detection
        hi_res = self.orch.run_instruction(
            "250 रुपये में दो किलो चावल की बिक्री दर्ज करो।",
            language="auto",
        )
        self.assertEqual(hi_res["status"], "awaiting_confirmation")
        self.assertEqual(hi_res["detected_language"], "hi")
        self.assertEqual(hi_res["response_language"], "hi")
        self.assertTrue(any("\u0900" <= ch <= "\u097f" for ch in hi_res["final_response"]))

        hi_action = hi_res["proposed_action"]
        self.assertEqual(hi_action["type"], en_action["type"])
        self.assertEqual(hi_action["amount"], en_action["amount"])
        self.assertEqual(hi_action["items"][0]["productId"], en_action["items"][0]["productId"])
        self.assertEqual(hi_action["items"][0]["quantity"], en_action["items"][0]["quantity"])

        # Commit Hindi sale and verify SQLite stock updates accurately
        self.orch.confirm_workflow(hi_res["workflow_id"])
        snap = self.db.get_snapshot()
        rice = next(p for p in snap["products"] if p["id"] == "prod-rice-1kg")
        self.assertEqual(rice["stock_quantity"], 33.0)

    def test_03_and_04_bilingual_inventory_stock_queries(self) -> None:
        en_stock = self.orch.run_instruction("How much stock of rice is remaining?", language="en")
        self.assertEqual(en_stock["status"], "answered")
        self.assertEqual(en_stock["response_language"], "en")
        self.assertIn("InventoryAgent", en_stock["active_agents"])
        self.assertIn("35", en_stock["final_response"])

        hi_stock = self.orch.run_instruction("चावल का कितना स्टॉक बचा है?", language="auto")
        self.assertEqual(hi_stock["status"], "answered")
        self.assertEqual(hi_stock["detected_language"], "hi")
        self.assertEqual(hi_stock["response_language"], "hi")
        self.assertIn("InventoryAgent", hi_stock["active_agents"])
        self.assertIn("35", hi_stock["final_response"])
        self.assertTrue(any("\u0900" <= ch <= "\u097f" for ch in hi_stock["final_response"]))

    def test_05_and_06_bilingual_customer_receivables_queries(self) -> None:
        en_fin = self.orch.run_instruction("How much money do my customers owe me?", language="en")
        self.assertEqual(en_fin["status"], "answered")
        self.assertEqual(en_fin["response_language"], "en")
        self.assertIn("8,920", en_fin["final_response"])

        hi_fin = self.orch.run_instruction("मेरे ग्राहकों पर कितना पैसा बकाया है?", language="auto")
        self.assertEqual(hi_fin["status"], "answered")
        self.assertEqual(hi_fin["detected_language"], "hi")
        self.assertEqual(hi_fin["response_language"], "hi")
        self.assertIn("8,920", hi_fin["final_response"])
        self.assertTrue(any("\u0900" <= ch <= "\u097f" for ch in hi_fin["final_response"]))

    def test_07_local_tts_and_multilingual_whisper_roundtrip(self) -> None:
        tts_status = self.tts.get_status()
        self.assertTrue(tts_status["voices"]["hi"]["installed"])
        self.assertTrue(tts_status["voices"]["en"]["installed"])

        hi_wav = self.tts.synthesize_wav("चावल का कितना स्टॉक बचा है?", language="hi")
        en_wav = self.tts.synthesize_wav("How much stock of rice is remaining?", language="en")
        self.assertGreater(len(hi_wav), 10000)
        self.assertGreater(len(en_wav), 10000)

        hi_stt = self.whisper.transcribe_bytes(hi_wav, filename="hi.wav", language_hint="auto")
        en_stt = self.whisper.transcribe_bytes(en_wav, filename="en.wav", language_hint="auto")

        self.assertEqual(hi_stt["detected_language"], "hi")
        self.assertTrue(any("\u0900" <= ch <= "\u097f" for ch in hi_stt["transcript"]))
        self.assertEqual(en_stt["detected_language"], "en")
        self.assertIn("rice", en_stt["transcript"].lower())

        # Model Manager status check
        mm = ModelManager(self.whisper, self.tts, self.llm)
        mstat = mm.get_full_status()
        self.assertTrue(mstat["whisper"]["multilingual"])
        self.assertEqual(detect_language("चावल का स्टॉक"), "hi")
        self.assertEqual(detect_language("How much rice"), "en")


if __name__ == "__main__":
    unittest.main()
