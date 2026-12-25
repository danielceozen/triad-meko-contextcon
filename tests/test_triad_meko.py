"""Automated unit tests for Triad + Leo + Celtic + Meko Studio v2.0.
Run with: python -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.providers import chat_completion
from meko_context import MekoContextClient, scrub_secrets
from sandbox_runner import run_python_sandbox, simulate_2qubit_circuit
from skills_registry import load_catalog
from voicebox_bridge import normalize_wav_exact_30s


class TestTriadMekoV2(unittest.TestCase):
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
        self.meko.add_memory("Evening", "Unrelated design note.", tags=["design"])
        self.meko.add_feedback("Leo", m1["entry"]["id"], outcome="verified", note="Confirmed on live DB.")
        res = self.meko.search("Voicebox UUID bindings", top_k=1)
        self.assertEqual(res["results"][0]["id"], m1["entry"]["id"])
        self.assertEqual(res["results"][0]["confidence"], 2)
        self.assertLess(res["tokens_retrieved"], res["tokens_full_corpus"])

    def test_secret_scrubber_redacts_all_key_formats(self) -> None:
        raw = "mko_tkn_FAKE12345678 xai-FAKE123456789012345678 sk-FAKE123456789012345678 mongodb+srv://u:p@host/db"
        clean = scrub_secrets(raw)
        for leaked in ("mko_tkn_FAKE", "xai-FAKE", "sk-FAKE", "u:p@host"):
            self.assertNotIn(leaked, clean)

    def test_decision_artifact_and_audit_receipt_export(self) -> None:
        self.meko.record_decision("Atom", "Prompt Mode", "pass_through", "Stops proxy stripping.")
        self.meko.add_artifact("Ara", "Checklist", "Zero secrets; synthetic data.", kind="policy")
        paths = self.meko.export_audit_receipt(out_dir=Path(self.tmp.name) / "artifacts")
        self.assertTrue(Path(paths["markdown"]).exists())
        receipt = json.loads(Path(paths["json"]).read_text(encoding="utf-8"))
        self.assertEqual(receipt["stats"]["decisions"], 1)
        self.assertEqual(receipt["stats"]["artifacts"], 1)

    def test_provider_system_prompt_pass_through_and_fallback_disabled(self) -> None:
        dry = chat_completion("Grok 3 Mini", "Who are you?", system_prompt="EXACT_IDENTITY_STRING_TEST", dry_run=True)
        self.assertEqual(dry["payload"]["messages"][0], {"role": "system", "content": "EXACT_IDENTITY_STRING_TEST"})
        with self.assertRaises(RuntimeError):
            chat_completion("grok3mini_jan_fallback", "hi")

    def test_sandbox_isolates_secrets(self) -> None:
        os.environ["MEKO_API_KEY_TEST_LEAK"] = "should_not_leak"
        try:
            r = run_python_sandbox("import os; print('LEAK=' + str('MEKO_API_KEY_TEST_LEAK' in os.environ))")
            self.assertTrue(r["ok"])
            self.assertIn("LEAK=False", r["stdout"])
        finally:
            os.environ.pop("MEKO_API_KEY_TEST_LEAK", None)

    def test_quantum_bell_state_probabilities(self) -> None:
        res = simulate_2qubit_circuit()
        self.assertAlmostEqual(res["probabilities"]["|00>"], 0.5, places=4)
        self.assertAlmostEqual(res["probabilities"]["|11>"], 0.5, places=4)
        self.assertAlmostEqual(res["probabilities"]["|01>"], 0.0, places=4)
        self.assertAlmostEqual(res["probabilities"]["|10>"], 0.0, places=4)

    def test_voicebox_exact_30s_normalizer(self) -> None:
        src = Path(self.tmp.name) / "short.wav"
        dst = Path(self.tmp.name) / "exact30.wav"
        with wave.open(str(src), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(b"\x00\x00" * 24000)  # 1s silence
        info = normalize_wav_exact_30s(src, dst)
        self.assertEqual(info["action"], "padded")
        with wave.open(str(dst), "rb") as w:
            self.assertEqual(w.getnframes(), 720000)

    def test_catalog_counts(self) -> None:
        cat = load_catalog()
        self.assertGreaterEqual(cat["twins_tools_count"], 42)
        self.assertGreaterEqual(cat["skills_count"], 10)


if __name__ == "__main__":
    unittest.main()
