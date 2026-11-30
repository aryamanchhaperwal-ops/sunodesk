"""
Phase 4 Unified Autonomous Voice-First Business Automation Tests.
Verifies all 10 business modules, 12 Hindi + English voice commands,
language preservation, confirmation gates, atomic SQLite persistence,
and local Whisper STT + Piper TTS audio round-trip.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.db import Database
from backend.graph import SunoDeskOrchestrator
from backend.llm import LocalLLMClient
from backend.rag import OfflineRAGStore
from backend.tts import LocalTTSEngine
from backend.voice import LocalWhisperEngine


class Phase4UnifiedVoiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "phase4_test.db"
        self.db = Database(db_path=self.db_path)
        self.llm = LocalLLMClient()
        self.rag = OfflineRAGStore(self.db, self.llm)
        self.orch = SunoDeskOrchestrator(self.db, self.llm, self.rag)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _stock_of(self, product_id: str) -> float:
        snap = self.db.get_snapshot()
        return float(next(p["stock_quantity"] for p in snap["products"] if p["id"] == product_id))

    def _cust_bal(self, name_sub: str) -> float:
        snap = self.db.get_snapshot()
        return float(next(c["outstanding_balance"] for c in snap["customers"] if name_sub.lower() in c["name"].lower()))

    def test_12_unified_voice_commands_end_to_end(self) -> None:
        # 1. Hindi Credit Sale (Multi-module: Sales + Inventory + Customer Ledger + Payment)
        rice_before = self._stock_of("prod-rice-1kg")
        atta_before = self._stock_of("prod-flour-1kg")
        rahul_before = self._cust_bal("Rahul")

        r1 = self.orch.run_instruction(
            "राहुल को दो किलो चावल और एक किलो आटा 250 रुपये में उधार बेचने का रिकॉर्ड बनाओ।",
            language="auto",
        )
        self.assertEqual(r1["intent"], "record_sale")
        self.assertEqual(r1["detected_language"], "hi")
        self.assertEqual(r1["response_language"], "hi")
        self.assertEqual(r1["status"], "awaiting_confirmation")
        self.assertEqual(r1["proposed_action"]["type"], "credit_sale")
        self.assertEqual(float(r1["proposed_action"]["amount"]), 250.0)

        c1 = self.orch.confirm_workflow(r1["workflow_id"])
        self.assertTrue(c1["ok"])
        self.assertEqual(c1["response_language"], "hi")
        self.assertIn("सफलतापूर्वक", c1["final_response"])
        self.assertAlmostEqual(self._stock_of("prod-rice-1kg"), rice_before - 2.0, places=2)
        self.assertAlmostEqual(self._stock_of("prod-flour-1kg"), atta_before - 1.0, places=2)
        self.assertAlmostEqual(self._cust_bal("Rahul"), rahul_before + 250.0, places=2)

        # 2. English Cash Sale
        tea_before = self._stock_of("prod-tea")
        r2 = self.orch.run_instruction(
            "Record a cash sale of 2 packs of Tata Tea Gold for 560 rupees.",
            language="auto",
        )
        self.assertEqual(r2["intent"], "record_sale")
        self.assertEqual(r2["response_language"], "en")
        self.assertEqual(r2["status"], "awaiting_confirmation")
        c2 = self.orch.confirm_workflow(r2["workflow_id"])
        self.assertTrue(c2["ok"])
        self.assertEqual(c2["response_language"], "en")
        self.assertAlmostEqual(self._stock_of("prod-tea"), tea_before - 2.0, places=2)

        # 3. Add New Customer
        r3 = self.orch.run_instruction(
            "Add a new customer named Ananya Verma with phone number 9876543210.",
            language="auto",
        )
        self.assertEqual(r3["intent"], "create_customer")
        self.assertEqual(r3["status"], "answered")
        snap = self.db.get_snapshot()
        ananya = next((c for c in snap["customers"] if c["name"] == "Ananya Verma"), None)
        self.assertIsNotNone(ananya)
        self.assertIn("9876543210", ananya["phone"].replace(" ", ""))

        # 4. Hindi Inventory Update (+20 kg Rice)
        rice_pre_update = self._stock_of("prod-rice-1kg")
        r4 = self.orch.run_instruction("चावल का स्टॉक 20 किलो बढ़ा दो।", language="auto")
        self.assertEqual(r4["intent"], "update_inventory")
        self.assertEqual(r4["response_language"], "hi")
        self.assertEqual(r4["status"], "awaiting_confirmation")
        c4 = self.orch.confirm_workflow(r4["workflow_id"])
        self.assertTrue(c4["ok"])
        self.assertEqual(c4["response_language"], "hi")
        self.assertAlmostEqual(self._stock_of("prod-rice-1kg"), rice_pre_update + 20.0, places=2)

        # 5. Hindi Customer Payment (Rahul ₹250)
        rahul_pre_pay = self._cust_bal("Rahul")
        r5 = self.orch.run_instruction("राहुल को 250 रुपये का भुगतान दर्ज करो।", language="auto")
        self.assertEqual(r5["intent"], "record_payment")
        self.assertEqual(r5["response_language"], "hi")
        self.assertEqual(r5["status"], "awaiting_confirmation")
        c5 = self.orch.confirm_workflow(r5["workflow_id"])
        self.assertTrue(c5["ok"])
        self.assertEqual(c5["response_language"], "hi")
        self.assertIn("भुगतान", c5["final_response"])
        self.assertAlmostEqual(self._cust_bal("Rahul"), max(0.0, rahul_pre_pay - 250.0), places=2)

        # 6. Hindi Expense Recording (Electricity ₹1200)
        r6 = self.orch.run_instruction("आज बिजली के लिए 1200 रुपये का खर्च दर्ज करो।", language="auto")
        self.assertEqual(r6["intent"], "record_expense")
        self.assertEqual(r6["response_language"], "hi")
        self.assertIn("Utilities", r6["proposed_action"]["category"])
        c6 = self.orch.confirm_workflow(r6["workflow_id"])
        self.assertTrue(c6["ok"])
        self.assertEqual(c6["response_language"], "hi")
        snap = self.db.get_snapshot()
        self.assertTrue(
            any(
                t["type"] == "expense" and "Utilities" in (t.get("category") or "") and abs(float(t["amount"]) - 1200.0) < 0.01
                for t in snap["transactions"]
            )
        )
        with self.db.connect() as conn:
            exp_rows = conn.execute("SELECT * FROM expenses WHERE abs(amount - 1200.0) < 0.01").fetchall()
            self.assertGreaterEqual(len(exp_rows), 1)

        # 7. Hindi Procurement Recommendation Check
        r7 = self.orch.run_instruction("कम स्टॉक वाले सामान की जाँच करो और खरीद सूची तैयार करो।", language="auto")
        self.assertEqual(r7["intent"], "replenishment_check")
        self.assertEqual(r7["response_language"], "hi")
        self.assertIn(r7["status"], ("awaiting_confirmation", "answered"))

        # 8. Procurement Purchase from Named Supplier
        sugar_before = self._stock_of("prod-sugar")
        r8 = self.orch.run_instruction("Order 30 kg sugar from Sharma Suppliers.", language="auto")
        self.assertEqual(r8["intent"], "record_purchase")
        self.assertEqual(r8["status"], "awaiting_confirmation")
        self.assertIn("Sharma Suppliers", r8["proposed_action"]["supplierName"])
        self.assertGreater(float(r8["proposed_action"]["amount"]), 500.0)
        c8 = self.orch.confirm_workflow(r8["workflow_id"])
        self.assertTrue(c8["ok"])
        self.assertAlmostEqual(self._stock_of("prod-sugar"), sugar_before + 30.0, places=2)
        snap = self.db.get_snapshot()
        self.assertTrue(any("Sharma Suppliers" in s["name"] for s in snap["suppliers"]))

        # 9. Hindi Generate Invoice for Rahul (2 kg rice + 1 kg atta) without double-deducting today's sale stock
        rice_before_inv = self._stock_of("prod-rice-1kg")
        r9 = self.orch.run_instruction("राहुल के लिए दो किलो चावल और एक किलो आटे का बिल बनाओ।", language="auto")
        self.assertEqual(r9["intent"], "generate_invoice")
        self.assertEqual(r9["response_language"], "hi")
        self.assertEqual(r9["status"], "awaiting_confirmation")
        c9 = self.orch.confirm_workflow(r9["workflow_id"])
        self.assertTrue(c9["ok"])
        self.assertEqual(c9["response_language"], "hi")
        self.assertIn("बिल", c9["final_response"])
        self.assertAlmostEqual(self._stock_of("prod-rice-1kg"), rice_before_inv, places=2)

        # 10. Hindi Pending Customer Payment Query
        r10 = self.orch.run_instruction("किस ग्राहक का पैसा बाकी है?", language="auto")
        self.assertEqual(r10["intent"], "customer_ledger_query")
        self.assertEqual(r10["response_language"], "hi")
        self.assertEqual(r10["status"], "answered")
        self.assertIn("बकाया", r10["final_response"])

        # 11. Hindi Monthly Profit & Expense Query
        r11 = self.orch.run_instruction("इस महीने मेरा कुल मुनाफा और खर्च कितना रहा?", language="auto")
        self.assertEqual(r11["intent"], "financial_query")
        self.assertEqual(r11["response_language"], "hi")
        self.assertEqual(r11["status"], "answered")
        self.assertIn("मुनाफा", r11["final_response"])

        # 12. Hindi Consolidated Business Overview
        r12 = self.orch.run_instruction("मेरे दुकान की स्थिति बताओ और किन बातों पर ध्यान देना चाहिए?", language="auto")
        self.assertEqual(r12["intent"], "business_overview")
        self.assertEqual(r12["response_language"], "hi")
        self.assertEqual(r12["status"], "answered")
        self.assertIn("स्टॉक", r12["final_response"])
        self.assertIn("OverviewAgent", r12["active_agents"])

    def test_language_preference_respects_manual_and_auto(self) -> None:
        # Hindi input with auto -> Hindi reply
        r_auto = self.orch.run_instruction("चावल का कितना स्टॉक बचा है?", language="auto")
        self.assertEqual(r_auto["response_language"], "hi")
        self.assertIn("वर्तमान स्टॉक", r_auto["final_response"])

        # Hindi input when user manually selects English -> English reply
        r_en = self.orch.run_instruction("चावल का कितना स्टॉक बचा है?", language="en")
        self.assertEqual(r_en["response_language"], "en")
        self.assertIn("Current stock", r_en["final_response"])

        # English input when user manually selects Hindi -> Hindi reply
        r_hi = self.orch.run_instruction("How much stock of rice is remaining?", language="hi")
        self.assertEqual(r_hi["response_language"], "hi")
        self.assertIn("वर्तमान स्टॉक", r_hi["final_response"])

    def test_local_audio_whisper_and_piper_roundtrip(self) -> None:
        tts = LocalTTSEngine()
        whisper = LocalWhisperEngine()
        if not tts.get_status()["available"] or not whisper.get_status()["available"]:
            self.skipTest("Local Piper TTS or faster-whisper model not present")

        # Generate spoken English command -> Transcribe via faster-whisper -> Orchestrate -> Synthesize reply WAV
        wav_in = tts.synthesize_wav("How much stock of rice is remaining", language="en")
        self.assertGreater(len(wav_in), 1000)

        stt = whisper.transcribe_bytes(wav_in, filename="cmd.wav", language_hint="auto")
        self.assertTrue(stt["transcript"])
        res = self.orch.run_instruction(stt["transcript"], language="auto", whisper_detected_lang=stt["detected_language"])
        self.assertEqual(res["intent"], "inventory_query")

        wav_out = tts.synthesize_wav(res["final_response"], language=res["response_language"])
        self.assertEqual(wav_out[:4], b"RIFF")

        # Synthesize Hindi response WAV via local Piper Hindi model
        wav_hi = tts.synthesize_wav("राहुल का भुगतान सफलतापूर्वक दर्ज कर दिया गया है।", language="hi")
        self.assertEqual(wav_hi[:4], b"RIFF")
        self.assertGreater(len(wav_hi), 2000)


if __name__ == "__main__":
    unittest.main()
