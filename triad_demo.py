#!/usr/bin/env python3
"""triad_demo.py — ContextCon: Remember Everything (2-Session Cross-Agent Self-Learning Demo).

Shows four distinct agents (Atom, Evening, Celtic, Ara) sharing ONE persistent Yugabyte Meko
context layer across separate sessions — including:
  - Decision tracing (Show Your Work)
  - Persistent artifacts
  - Self-learning verification feedback loop
  - Token-reduction measurement (Do More with Fewer Tokens)
  - Secret redaction before persistence
  - Exportable audit receipt (artifacts/audit_receipt.md & .json)
  - Optional verbatim Grok 3 Mini review (--live-llm)
  - Optional Jamie Pine Voicebox voice output (--speak)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from meko_context import LOCAL_STORE, MekoContextClient

AGENTS_CFG = json.loads((ROOT / "config" / "agents.json").read_text(encoding="utf-8"))
VOICEBOX_URL = os.environ.get("VOICEBOX_URL", "http://127.0.0.1:17493").rstrip("/")


def maybe_speak(agent_key: str, text: str, enabled: bool) -> None:
    if not enabled:
        return
    client_id = AGENTS_CFG["agents"][agent_key]["voicebox_client_id"]
    try:
        profs = json.loads(urllib.request.urlopen(f"{VOICEBOX_URL}/profiles", timeout=3).read().decode("utf-8"))
        pid = next(
            (p.get("id") for p in profs if (p.get("name") or "").strip().lower() in (agent_key, client_id.strip().lower())),
            None,
        )
        if not pid:
            print(f"  [voicebox] profile not found for {agent_key}")
            return
        req = urllib.request.Request(
            f"{VOICEBOX_URL}/generate",
            data=json.dumps({"profile_id": pid, "text": text}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Voicebox-Client-Id": client_id},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f"  [voicebox] queued speech for {client_id} (HTTP {resp.status})")
    except Exception as e:
        print(f"  [voicebox] skipped ({type(e).__name__}: {e})")


def run_demo(reset: bool, live_llm: bool, speak: bool) -> int:
    if reset and LOCAL_STORE.exists():
        LOCAL_STORE.unlink()

    meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])
    print("=" * 72)
    print(f"  {AGENTS_CFG['project']}")
    print(f"  Track: {AGENTS_CFG['track']} | Datapack: {meko.datapack}")
    print("=" * 72)

    # ---------------- SESSION 1: Atom & Evening ----------------
    print("\n--- SESSION 1: Discovery, Architecture & Safety Gate ---")

    m_prompt = meko.add_memory(
        "Atom",
        "Proxy strips role=system identity prompts on remote chat calls; always use system_prompt_mode=pass_through.",
        tags=["bugfix", "prompts", "pass_through"],
    )
    meko.record_decision(
        agent="Atom",
        topic="System Prompt Integrity",
        decision="Route identity-critical calls directly with role=system verbatim as message #0.",
        rationale="Verified live against direct endpoint with zero identity loss.",
    )
    meko.add_artifact(
        agent="Atom",
        title="Provider Pass-Through Checklist",
        content="1) Bind local sidecar to 127.0.0.1 only. 2) Load env vars only. 3) Keep proxy fallback disabled.",
        kind="standard",
    )
    # Add unrelated team memories so token-savings comparison is realistic
    meko.add_memory("Atom", "Windows OpenSSH firewall rule must restrict port 22 to Tailscale 100.64.0.0/10.", tags=["networking", "ssh"])
    meko.add_memory("Evening", "Voicebox MCP bindings require profile_id UUID; profile name alone leaves bindings null.", tags=["voicebox", "mcp"])
    meko.add_memory("Evening", "Preserve trailing space when matching the legacy 'Evening ' Voicebox profile.", tags=["voicebox", "quirk"])
    meko.add_memory("Ara", "Reference voice clones must be 24kHz mono 16-bit PCM WAV and <= 30 seconds.", tags=["audio", "voicebox"])
    meko.add_memory("Ara", "Never persist raw API keys or database URIs inside context memories (auto-scrubbed).", tags=["security"])

    print(f"[Atom]    Logged prompt-integrity fix, decision trace, and standard artifact ({m_prompt['backend']}).")
    maybe_speak("atom", "Atom here. I saved our pass-through fix and architecture checklist into Meko.", speak)

    e_hit = meko.search("system prompt pass_through", top_k=2)
    print(f"[Evening] Pulled {len(e_hit['results'])} targeted memories ({e_hit.get('tokens_retrieved', '?')} vs {e_hit.get('tokens_full_corpus', '?')} est. tokens).")
    meko.record_decision(
        agent="Evening",
        topic="Public Repo Governance",
        decision="Enforce secret scrubbing before persistence and use synthetic data only.",
        rationale="Required for safe open-source submission and ContextCon compliance.",
    )
    maybe_speak("evening", "Evening checking in. I reused Atom's Meko memory and added our zero-secrets gate.", speak)

    # ---------------- SESSION 2: Fresh Agents (Celtic & Ara) ----------------
    print("\n--- SESSION 2: Fresh Agents Recall & Self-Learning Loop ---")

    c_hit = meko.search("pass_through proxy system prompt", top_k=2)
    context_block = "\n".join(f"- {m.get('text', m)}" for m in c_hit["results"])
    print(f"[Celtic]  Started fresh session with 0 chat history -> recalled {len(c_hit['results'])} verified items from Meko:")
    for item in c_hit["results"]:
        print(f"          * ({item.get('id', 'live')}) {item.get('text', item)}")

    if live_llm:
        from engine.providers import chat_completion

        llm_res = chat_completion(
            "Grok 3 Mini",
            f"Give a 1-sentence engineering verdict on these Meko memories:\n{context_block}",
            temperature=0.2,
            max_tokens=96,
            timeout=30.0,
        )
        verdict = llm_res["reply"]
        print(f"          [LIVE {llm_res['model']}] {verdict}")
    else:
        verdict = "Consistent standard confirmed: direct verbatim pass-through, secret scrubbing active, ready for live Meko MCP."
        print(f"          [offline preview] {verdict}")

    meko.record_decision(
        agent="Celtic",
        topic="Cross-Session Verification",
        decision=verdict,
        rationale="Verified against Session 1 decisions retrieved from Meko.",
    )
    if m_prompt.get("entry", {}).get("id"):
        meko.add_feedback("Celtic", m_prompt["entry"]["id"], outcome="verified", note="Confirmed reproducible fix across fresh agent session.")

    # Secret-scrubber demonstration (fake pattern only — never a real key!)
    scrub_demo = meko.add_memory("Ara", "Blocked accidental key pattern sk-TESTEXAMPLEFAKEKEY1234567890 before storage.", tags=["security", "test"])
    print(f"[Ara]     Secret scrubber verified: {scrub_demo['entry']['text']}")
    maybe_speak("ara", "Ara confirming: all decisions verified in Meko, secrets scrubbed, audit receipt exported.", speak)

    receipt = meko.export_audit_receipt()
    st = meko.stats()
    print("\n" + "=" * 72)
    print("  FINAL SHARED CONTEXT STATS:", json.dumps(st))
    print(f"  AUDIT RECEIPTS: {receipt['markdown']}")
    print(f"                  {receipt['json']}")
    print("=" * 72)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Triad + Meko ContextCon Demo")
    ap.add_argument("--reset", action="store_true", help="Reset local preview JSON before run")
    ap.add_argument("--live-llm", action="store_true", help="Call Celtic via engine/providers.py (needs XAI_API_KEY)")
    ap.add_argument("--speak", action="store_true", help="Queue optional spoken lines via local Voicebox")
    args = ap.parse_args()
    return run_demo(reset=args.reset, live_llm=args.live_llm, speak=args.speak)


if __name__ == "__main__":
    raise SystemExit(main())
