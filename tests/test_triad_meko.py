"""Automated unit tests for Triad + Meko (ContextCon). Run with: python -m unittest discover -s tests -v"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.providers import chat_completion
from meko_context import MekoContextClient, scrub_secrets


class TestTriadMeko(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "unit_test_store.json"
        self.meko = MekoContextClient(
            datapack="test-pack",
            api_key="",
            store_path=self.store,
            allow_offline_test_store=True,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_live_client_refuses_silent_demo_fallback(self) -> None:
        live = MekoContextClient(datapack="test-pack", mcp_url="https://mcp.mekodata.ai/mcp", api_key="")
        with self.assertRaises(RuntimeError):
            live.add_memory("Atom", "should fail loudly without MEKO_API_KEY")

    def test_cross_session_recall_and_self_learning_loop(self) -> None:
        m1 = self.meko.add_memory("Atom", "Use profile_id UUID for Voicebox MCP bindings.", tags=["voicebox"])
        self.meko.add_memory("Evening", "Unrelated marketing note about colors and layout.", tags=["design"])
        self.meko.add_memory("Ara", "Unrelated note about scheduling reminders.", tags=["ops"])
        self.meko.add_feedback("Celtic", m1["entry"]["id"], outcome="verified", note="Confirmed on live DB.")

        res = self.meko.search("Voicebox UUID bindings", top_k=1)
        self.assertEqual(len(res["results"]), 1)
        self.assertEqual(res["results"][0]["id"], m1["entry"]["id"])
        self.assertEqual(res["results"][0]["confidence"], 2)
        self.assertLess(res["tokens_retrieved"], res["tokens_full_corpus"])

    def test_superseded_memory_excluded_from_search(self) -> None:
        m_old = self.meko.add_memory("Atom", "Old proxy port 9999 note.", tags=["port"])
        self.meko.add_feedback("Evening", m_old["entry"]["id"], outcome="superseded", note="Replaced by 8081.")
        res = self.meko.search("proxy port 9999", top_k=3)
        self.assertEqual(res["results"], [])

    def test_secret_scrubber_redacts_keys_and_uris(self) -> None:
        raw = "key=sk-TESTFAKEKEY1234567890ABCD and mongodb+srv://user:pass@cluster.example.net/db"
        clean = scrub_secrets(raw)
        self.assertNotIn("TESTFAKEKEY", clean)
        self.assertNotIn("user:pass", clean)
        self.assertIn("[REDACTED_SECRET]", clean)

    def test_decision_artifact_and_audit_receipt_export(self) -> None:
        self.meko.record_decision("Atom", "Prompt Mode", "pass_through", "Stops proxy stripping.")
        self.meko.add_artifact("Evening", "Checklist", "Zero secrets; synthetic data.", kind="policy")
        paths = self.meko.export_audit_receipt(out_dir=Path(self.tmp.name) / "artifacts")
        self.assertTrue(Path(paths["markdown"]).exists())
        receipt = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
        self.assertEqual(receipt["stats"]["decisions"], 1)
        self.assertEqual(receipt["stats"]["artifacts"], 1)

    def test_provider_system_prompt_pass_through_and_fallback_disabled(self) -> None:
        dry = chat_completion(
            "Grok 3 Mini",
            "Who are you?",
            system_prompt="EXACT_IDENTITY_STRING_TEST",
            dry_run=True,
        )
        self.assertEqual(dry["system_prompt_mode"], "pass_through")
        self.assertEqual(dry["payload"]["messages"][0], {"role": "system", "content": "EXACT_IDENTITY_STRING_TEST"})
        with self.assertRaises(RuntimeError):
            chat_completion("grok3mini_jan_fallback", "hi")


if __name__ == "__main__":
    unittest.main()
