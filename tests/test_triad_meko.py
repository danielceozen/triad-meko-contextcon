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

from atoms_swarm import extract_urls, run_swarm, safe_fetch_preview
import browser_engine as be
from engine.providers import chat_completion
import forge_gate as fg
from meko_context import MekoContextClient, scrub_secrets
import noncode_packet as ncp
import recall_evidence_packer as rep
from sandbox_runner import run_python_sandbox, simulate_2qubit_circuit, simulate_grover_search
import security_guards as sg
from skills_registry import load_catalog
from smart_router_guard import SmartRouterGuard
from swarm_orchestrator import _extract_meko_snippets, _is_hold_reply, build_headcount, handle_direct_command, parse_command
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

    def test_ensure_context_matches_datapack_name_and_refuses_fallback(self) -> None:
        live = MekoContextClient(datapack="contextcon_demo", mcp_url="https://mcp.mekodata.ai/mcp", api_key="fake-test-key")
        live._initialized = True

        def fake_call(tool: str, args: dict) -> object:
            if tool == "conversation_create":
                return {"conversation_id": "conv-123"}
            if tool == "datapack_list":
                return [
                    {"datapack_id": "dp-private", "datapack_name": "meko_default_datapack"},
                    {"datapack_id": "dp-demo", "datapack_name": "contextcon_demo"},
                ]
            raise AssertionError(f"Unexpected tool: {tool}")

        live._mcp_call = fake_call  # type: ignore[method-assign]
        dp_id, conv_id = live.ensure_context("test")
        self.assertEqual(dp_id, "dp-demo")
        self.assertEqual(conv_id, "conv-123")

        missing = MekoContextClient(datapack="nonexistent_pack", mcp_url="https://mcp.mekodata.ai/mcp", api_key="fake-test-key")
        missing._initialized = True
        missing._mcp_call = fake_call  # type: ignore[method-assign]
        with self.assertRaises(RuntimeError):
            missing.ensure_context("test")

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

    def test_extract_urls_and_safe_fetch_blocks_local_hosts(self) -> None:
        urls = extract_urls(
            "Check https://mekodata.ai/, and also https://github.com/danielceozen/triad-meko-contextcon. Ignore ftp://bad.",
            extra_urls=["https://mekodata.ai/", "javascript:alert(1)"],
        )
        self.assertEqual(urls, ["https://mekodata.ai/", "https://github.com/danielceozen/triad-meko-contextcon"])
        for bad in ("file:///C:/Windows/win.ini", "http://169.254.169.254/latest/meta-data/", "http://127.0.0.1:17493/health"):
            with self.assertRaises(ValueError):
                safe_fetch_preview(bad)

    def test_call_tool_validates_name_and_autofills_context(self) -> None:
        live = MekoContextClient(datapack="contextcon_demo", mcp_url="https://mcp.mekodata.ai/mcp", api_key="fake-test-key")
        live._initialized = True
        captured: dict = {}

        live.list_tools = lambda: {  # type: ignore[method-assign]
            "tools": [
                {
                    "name": "datapack_describe",
                    "inputSchema": {"properties": {"datapack_id": {}, "conversation_id": {}}},
                },
                {
                    "name": "memory_search",
                    "inputSchema": {"properties": {"query": {}, "datapack_id": {}, "conversation_id": {}}},
                },
            ]
        }
        live.ensure_context = lambda title="": setattr(live, "datapack_id", "dp-demo") or setattr(live, "conversation_id", "conv-1") or ("dp-demo", "conv-1")  # type: ignore[method-assign]

        def fake_call(tool: str, args: dict) -> dict:
            captured["tool"] = tool
            captured["args"] = args
            return {"ok": True}

        live._mcp_call = fake_call  # type: ignore[method-assign]
        res = live.call_tool("memory_search", {"query": "leak xai-FAKE123456789012345678"})
        self.assertEqual(res["tool"], "memory_search")
        self.assertEqual(captured["args"]["datapack_id"], "dp-demo")
        self.assertEqual(captured["args"]["conversation_id"], "conv-1")
        self.assertNotIn("xai-FAKE", captured["args"]["query"])

        with self.assertRaises(ValueError):
            live.call_tool("not_a_real_tool", {})

    def test_parse_command_headcount_direct_and_squad(self) -> None:
        self.assertEqual(parse_command("Hey squad, give me a headcount right now")["mode"], "headcount")
        self.assertEqual(parse_command("Sound off")["mode"], "headcount")
        self.assertEqual(parse_command("Evening, are you hearing me? And in a row call.")["mode"], "headcount")
        d = parse_command("Hey Evening, check Atom's code on https://mekodata.ai/")
        self.assertEqual(d["mode"], "direct")
        self.assertEqual(d["target"], "evening")
        self.assertEqual(d["urls"], ["https://mekodata.ai/"])
        s = parse_command("Audit https://github.com/danielceozen/triad-meko-contextcon")
        self.assertEqual(s["mode"], "squad")
        self.assertEqual(s["urls"], ["https://github.com/danielceozen/triad-meko-contextcon"])
        # Whisper mishearing aliases & end-of-sentence direct calls
        self.assertEqual(parse_command("Aivling, are you picking me up on this?")["mode"], "direct")
        self.assertEqual(parse_command("Aivling, are you picking me up on this?")["target"], "evening")
        self.assertEqual(parse_command("Are you getting my message evening")["mode"], "direct")
        self.assertEqual(parse_command("Are you getting my message evening")["target"], "evening")
        self.assertEqual(parse_command("Hey Adam, check the plan")["target"], "atom")
        self.assertEqual(parse_command("Aura, status check")["target"], "ara")
        # Normal everyday non-coding conversation -> chat mode (not code/audit swarm)
        self.assertEqual(parse_command("How are you guys doing today?")["mode"], "chat")
        self.assertEqual(parse_command("Tell me a quick joke to lighten the mood")["mode"], "chat")
        self.assertEqual(parse_command("Fix the Python bug in my server script")["mode"], "squad")

    def test_headcount_and_direct_command(self) -> None:
        hc = build_headcount()
        self.assertEqual([e["agent"] for e in hc], ["atom", "evening", "ara", "leo", "celtic"])
        self.assertTrue(all(e["speak"] and e["text"] for e in hc))
        d = handle_direct_command("evening", "status check", self.meko, use_live_celtic=False)
        self.assertTrue(d["ok"])
        self.assertEqual(d["agent"], "evening")
        self.assertEqual(len(d["voice_events"]), 1)

    def test_exact_review_chain_passes_and_holds_on_leo_failure(self) -> None:
        # Passing run: Evening checks Atom -> Ara checks Evening; Celtic checks Leo -> Ara checks Celtic -> Ara APPROVES
        ok_run = run_swarm(
            "Verify exact review chain",
            self.meko,
            use_live_celtic=False,
            sandbox_code="print('CHAIN_OK')",
        )
        self.assertTrue(ok_run["ok"])
        self.assertEqual(
            [s["step"] for s in ok_run["review_chain"]],
            ["evening_checks_atom", "ara_checks_evening", "celtic_checks_leo", "ara_checks_celtic"],
        )
        self.assertTrue(all(s["passed"] for s in ok_run["review_chain"]))
        self.assertTrue(ok_run["gatekeeper_approved"])
        # Low-noise: passing run speaks ONLY Ara's closing gatekeeper sign-off
        self.assertEqual([e["agent"] for e in ok_run["voice_events"]], ["ara"])
        self.assertEqual(ok_run["voice_events"][0]["kind"], "gate_check")

        # Failing Leo run: Celtic flags Leo -> Ara holds Celtic -> Ara HOLDS final gatekeeper
        bad_run = run_swarm(
            "Verify gatekeeper hold",
            self.meko,
            use_live_celtic=False,
            sandbox_code="import sys; sys.exit(2)",
        )
        self.assertFalse(bad_run["gatekeeper_approved"])
        by_step = {s["step"]: s for s in bad_run["review_chain"]}
        self.assertTrue(by_step["evening_checks_atom"]["passed"])
        self.assertTrue(by_step["ara_checks_evening"]["passed"])
        self.assertFalse(by_step["celtic_checks_leo"]["passed"])
        self.assertFalse(by_step["ara_checks_celtic"]["passed"])
        # Low-noise alerts fired for Celtic holding Leo + Ara holding Celtic + final Ara hold
        self.assertTrue(any(e["agent"] == "celtic" and e["blocking"] for e in bad_run["voice_events"]))
        self.assertTrue(any(e["agent"] == "ara" and e["blocking"] for e in bad_run["voice_events"]))

    def test_hold_markdown_parser_and_exclude_current_conversation(self) -> None:
        for txt in ("HOLD bad plan", "**HOLD** – incomplete", "### HOLD: missing check", "> _HOLD_ wait"):
            self.assertTrue(_is_hold_reply(txt), f"Expected HOLD for {txt!r}")
        for txt in ("PASS looks good", "**PASS** – clear", "No hold issues found"):
            self.assertFalse(_is_hold_reply(txt), f"Did not expect HOLD for {txt!r}")
        hits = {
            "results": [
                {"conversation_id": "conv-now", "memory": "current session self-log"},
                {"conversation_id": "conv-old", "memory": "codified contextcon_demo rule"},
            ]
        }
        snips = _extract_meko_snippets(hits, limit=2, exclude_conversation_id="conv-now")
        self.assertEqual(snips, ["codified contextcon_demo rule"])

    def test_smart_router_guard_ast_math_verdict_and_routing(self) -> None:
        import ast as _ast

        guard_src = (ROOT / "smart_router_guard.py").read_text(encoding="utf-8")
        tree = _ast.parse(guard_src)
        forbidden = [
            n.func.id
            for n in _ast.walk(tree)
            if isinstance(n, _ast.Call) and isinstance(n.func, _ast.Name) and n.func.id in ("eval", "compile", "exec")
        ]
        self.assertEqual(forbidden, [], f"Forbidden calls found: {forbidden}")

        g = SmartRouterGuard(groq_rate=2.0, groq_capacity=2.0)
        # Single-line PASS + exact arithmetic
        c1 = g.create_evidence_contract({"math_expr": "17*4+3"}, {"ran": True, "exit_code": 0, "stdout": "71"}, "PASS: 71")
        self.assertEqual(c1["verified_math"], 71)
        self.assertEqual(c1["final_decision"], "APPROVED")
        # AST escape blocked & float preserved
        bv, bs = g.safe_eval_math("().__class__.__bases__[0].__subclasses__()")
        self.assertIsNone(bv)
        self.assertTrue(bs.startswith("math_error:"))
        fv, fs = g.safe_eval_math("10 / 4")
        self.assertEqual((fv, fs), (2.5, "verified"))
        # Markdown HOLD variants + unclosed fence
        for bad_out in ("**HOLD** — missing tests", "> _HOLD_ wait", "### HOLD: nope", "PASS: ok\n```python\ndef x():"):
            self.assertEqual(g.create_evidence_contract({}, {"ran": False}, bad_out)["final_decision"], "HOLD")
        # Track B exit_code=1 overrides fake reviewer PASS
        c_crash = g.create_evidence_contract({}, {"ran": True, "exit_code": 1}, "PASS: looks good!")
        self.assertEqual(c_crash["final_decision"], "HOLD")
        # Smart router: trivial->local, math/code->never local, burst->grok-4.20, retry->grok-4.7
        self.assertEqual(g.route("say hi", "t1")["model"], "llama3.2:1b-local")
        self.assertEqual(g.route("Compute 4 failed logins + reset + $1 tx score", "t2", prefer_free_groq=True)["model"], "groq:openai/gpt-oss-120b")
        self.assertEqual(g.route("Review python def foo(): pass", "t3", prefer_free_groq=True)["model"], "groq:openai/gpt-oss-120b")
        self.assertEqual(g.route("Review python def bar(): pass", "t4", prefer_free_groq=True)["model"], "grok-4.20-0309-non-reasoning")
        g.record_failure("t4")
        self.assertEqual(g.route("Review python def bar(): pass", "t4", prefer_free_groq=True)["model"], "grok-4.7-deep")

    def test_forge_gate_and_security_guards(self) -> None:
        import sqlite3

        # 1. security_guards (XSS, parameterized SQLi, SSRF incl. trailing dot, slopsquatting)
        escaped = sg.escape_xss("<script>alert(1)</script>")
        self.assertNotIn("<script>", escaped)
        self.assertIn("&lt;script&gt;", escaped)
        with sqlite3.connect(":memory:") as con:
            con.execute("CREATE TABLE users (id TEXT, name TEXT)")
            con.execute("INSERT INTO users VALUES ('u1', 'Alice')")
            self.assertEqual(sg.safe_sql_query(con, "u1"), ["Alice"])
            self.assertEqual(sg.safe_sql_query(con, "u1' OR '1'='1"), [])
        con.close()
        self.assertTrue(sg.validate_external_url("https://example.com"))
        for bad_u in ("http://169.254.169.254/latest/meta-data/", "http://169.254.169.254./", "http://127.0.0.1:8088/", "file:///etc/passwd"):
            self.assertFalse(sg.validate_external_url(bad_u), bad_u)
        self.assertTrue(sg.check_package_allowed("requests", {"requests", "pymongo"}))
        self.assertFalse(sg.check_package_allowed("fake-slop-pkg-999", {"requests", "pymongo"}))

        # 2. forge_gate (path traversal, security scan, dry-run rollback, OwnerGate, tamper-evident ledger)
        repo = Path(self.tmp.name) / "fg_repo"
        repo.mkdir()
        (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        ledger = fg.ForgeLedger(Path(self.tmp.name) / "fg_ledger.jsonl", signing_key=os.urandom(32))

        self.assertEqual(fg.apply_with_dry_run_gate(repo, {"../escape.txt": "x"}, ledger, owner_approved=True)["status"], "BLOCKED")
        evil = "import fake_slop_pkg_999\nKEY = 'xai-" + "A" * 24 + "'\neval('1+1')\nSQL = 'DROP TABLE users'\n"
        r_evil = fg.apply_with_dry_run_gate(repo, {"evil.py": evil}, ledger, owner_approved=True)
        self.assertEqual(r_evil["status"], "BLOCKED")
        self.assertFalse((repo / "evil.py").exists())
        rules = {f["rule"] for f in r_evil["scan"]["findings"]}
        self.assertTrue({"hardcoded_secret", "destructive_sql", "forbidden_call_eval", "unlisted_import:fake_slop_pkg_999"} <= rules)

        r_fail = fg.apply_with_dry_run_gate(
            repo, {"calc.py": "def add(a, b):\n    return a - b\n"}, ledger,
            test_cmd=[sys.executable, "-c", "import calc; assert calc.add(2, 3) == 5"], owner_approved=True,
        )
        self.assertEqual(r_fail["status"], "BLOCKED")
        self.assertIn("a + b", (repo / "calc.py").read_text(encoding="utf-8"))

        good = "def add(a, b):\n    return a + b\ndef mul(a, b):\n    return a * b\n"
        r_wait = fg.apply_with_dry_run_gate(
            repo, {"calc.py": good}, ledger,
            test_cmd=[sys.executable, "-c", "import calc; assert calc.mul(3, 4) == 12"], owner_approved=False,
        )
        self.assertEqual(r_wait["status"], "AWAITING_OWNER")
        self.assertNotIn("mul", (repo / "calc.py").read_text(encoding="utf-8"))

        r_ok = fg.apply_with_dry_run_gate(
            repo, {"calc.py": good}, ledger,
            test_cmd=[sys.executable, "-c", "import calc; assert calc.mul(3, 4) == 12"], owner_approved=True,
        )
        self.assertEqual(r_ok["status"], "APPLIED")
        self.assertIn("mul", (repo / "calc.py").read_text(encoding="utf-8"))
        self.assertTrue(ledger.verify_chain()[0])

        lines = ledger.path.read_text(encoding="utf-8").splitlines()
        lines[0] = lines[0].replace("REJECTED_PATH", "TAMPERED")
        ledger.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertFalse(ledger.verify_chain()[0])

    def test_grover_search_probability_and_query_advantage(self) -> None:
        res = simulate_grover_search(n_qubits=10, target_index=777)
        self.assertTrue(res["found_target"])
        self.assertEqual(res["top_measured_index"], 777)
        self.assertGreater(res["target_probability"], 0.99)
        self.assertLess(res["oracle_calls"], res["classical_avg_checks"] // 10)
        with self.assertRaises(ValueError):
            simulate_grover_search(n_qubits=30)

    def test_recall_evidence_packer_prevents_silent_truncation(self) -> None:
        raw = {
            "results": [
                {"id": "now-1", "conversation_id": "c-now", "memory": "self log ignore"},
                {"id": "m-1", "conversation_id": "c-old1", "memory": "URL host rule: block localhost and 169.254.169.254 SSRF."},
                {"id": "m-2", "conversation_id": "c-old2", "memory": "Secret scrubbing + required datapack: contextcon_demo."},
                {"id": "m-2", "conversation_id": "c-old2", "memory": "DUPLICATE"},
            ]
        }
        ev = rep.extract_recall_evidence(raw, exclude_conv_id="c-now", limit=3, max_total_chars=900)
        self.assertEqual(ev["count"], 2)
        self.assertEqual(ev["ids"], ["m-1", "m-2"])
        summ = rep.build_leo_recall_summary(ev, "Recall URL host, secret scrubbing, and contextcon_demo rules")
        ok, missing = rep.enforce_complete_recall(summ, min_ids=2, required_terms=["169.254.169.254", "scrubbing", "contextcon_demo"])
        self.assertTrue(ok, missing)
        bad_ok, bad_issues = rep.enforce_complete_recall("short partial", min_ids=1, required_terms=["contextcon_demo"])
        self.assertFalse(bad_ok)
        self.assertTrue(any("contextcon_demo" in i for i in bad_issues))

    def test_noncode_packet_builder_and_validator(self) -> None:
        p_ok = ncp.build_track_b_noncode_packet(
            "3-channel outreach + full trace",
            ["m1", "m2", "m1"],
            ["Email/Text: warm 5-min Zen invite", "Flyer: plain-English local note"],
            "conv-123",
            ["Atom", "Evening", "Ara", "Leo", "Celtic", "Ara"],
            "Email: Hey neighbor | Flyer: Free 5-min session | Social: Calm reset",
        )
        self.assertEqual(p_ok["status"], "COMPLETE")
        self.assertEqual(len(p_ok["prior_ids"]), 2)
        ok, miss = ncp.validate_noncode_packet(p_ok)
        self.assertTrue(ok, miss)
        txt = ncp.format_packet_for_celtic(p_ok)
        self.assertIn("conv-123", txt)
        self.assertIn("m1", txt)
        self.assertIn("m2", txt)
        self.assertLessEqual(len(txt), 900)

        p_bad = ncp.build_track_b_noncode_packet("3-channel outreach", ["m1"], ["ref"], "conv-123", ["Atom", "Leo"], "")
        self.assertEqual(p_bad["status"], "INCOMPLETE")
        ok2, miss2 = ncp.validate_noncode_packet(p_bad)
        self.assertFalse(ok2)
        self.assertTrue(len(miss2) >= 1)

    def test_browser_engine_status_and_safety(self) -> None:
        st = be.engine_status()
        self.assertTrue(st["playwright"]["installed"])
        self.assertTrue(st["selenium"]["installed"])
        for bad in ("file:///C:/Windows/win.ini", "http://127.0.0.1:8088/", "http://169.254.169.254/"):
            with self.assertRaises(ValueError):
                be._validate_url(bad)
        with self.assertRaises(ValueError):
            be.resolve_screenshot_path("../app.py")


if __name__ == "__main__":
    unittest.main()
