#!/usr/bin/env python3
"""triad_run.py — LIVE Triad + Yugabyte Meko runner (NO demo mode, NO silent fallbacks).

Requires a REAL live Yugabyte Meko MCP server:
  - Cloud: set MEKO_API_KEY (User env var) for https://mcp.mekodata.ai/mcp
  - Local: set MEKO_MCP_URL=http://127.0.0.1:7777/mcp (WSL2 / Linux / macOS)

Requires XAI_API_KEY for live Celtic (Grok 3 Mini direct verbatim pass-through).
Optional --speak queues spoken turns on local Voicebox (http://127.0.0.1:17493).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.providers import chat_completion
from meko_context import MekoContextClient

AGENTS_CFG = json.loads((ROOT / "config" / "agents.json").read_text(encoding="utf-8"))
VOICEBOX_URL = os.environ.get("VOICEBOX_URL", "http://127.0.0.1:17493").rstrip("/")


def maybe_speak(agent_key: str, text: str, enabled: bool) -> None:
    if not enabled:
        return
    client_id = AGENTS_CFG["agents"][agent_key]["voicebox_client_id"]
    profs = json.loads(urllib.request.urlopen(f"{VOICEBOX_URL}/profiles", timeout=4).read().decode("utf-8"))
    pid = next(
        (p.get("id") for p in profs if (p.get("name") or "").strip().lower() in (agent_key, client_id.strip().lower())),
        None,
    )
    if not pid:
        raise RuntimeError(f"Voicebox profile not found for {agent_key!r}")
    req = urllib.request.Request(
        f"{VOICEBOX_URL}/generate",
        data=json.dumps({"profile_id": pid, "text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Voicebox-Client-Id": client_id},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        print(f"  [voicebox] queued speech for {client_id} (HTTP {resp.status})")


def run_live(speak: bool, inspect_tools: bool) -> int:
    meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])

    if inspect_tools:
        print(json.dumps(meko.list_tools(), indent=2))
        return 0

    meko.ensure_initialized()
    session_log: List[Dict[str, Any]] = []
    print("=" * 72)
    print(f"  LIVE: {AGENTS_CFG['project']}")
    print(f"  Meko Endpoint: {meko.mcp_url} | Datapack: {meko.datapack}")
    print("=" * 72)

    # 1) ATOM writes real engineering decision & standard to live Meko
    atom_text = "All Triad model calls use system_prompt_mode=pass_through so identity prompts reach the model verbatim."
    meko.record_decision(
        agent="Atom",
        topic="System Prompt Integrity",
        decision="Bypass prompt-stripping proxies; pass role=system verbatim as message #0.",
        rationale="Prevents silent loss of agent identity across remote APIs.",
    )
    meko.add_memory("Atom", atom_text, tags=["standard", "prompts", "pass_through"])
    session_log.append({"agent": "Atom", "action": "add_memory+decision", "summary": atom_text})
    print(f"\n[Atom]    Stored live decision + memory in Meko ({meko.mcp_url}).")
    maybe_speak("atom", "Atom here. I saved our pass-through prompt standard into live Meko.", speak)

    # 2) EVENING searches live Meko and records safety gate
    e_hit = meko.search("system prompt pass_through", top_k=3)
    session_log.append({"agent": "Evening", "action": "search", "summary": f"Queried live Meko for 'system prompt pass_through'"})
    meko.record_decision(
        agent="Evening",
        topic="Public Repo Governance",
        decision="Enforce secret scrubbing before persistence and use synthetic data only.",
        rationale="Required for safe open-source submission and ContextCon compliance.",
    )
    print(f"[Evening] Retrieved live context from Meko and logged governance decision.")
    maybe_speak("evening", "Evening here. I retrieved Atom's live Meko context and logged our safety gate.", speak)

    # 3) CELTIC calls LIVE Grok 3 Mini direct pass-through (no fallback!)
    c_hit = meko.search("pass_through safety governance", top_k=5)
    llm_res = chat_completion(
        "Grok 3 Mini",
        f"Review these live Meko search results and give a 1-sentence engineering readiness verdict:\n{json.dumps(c_hit['results'])[:2000]}",
        temperature=0.2,
        max_tokens=96,
        timeout=30.0,
    )
    verdict = llm_res["reply"]
    meko.record_decision(agent="Celtic", topic="Live Readiness Verdict", decision=verdict, rationale="Reviewed live Meko context via verbatim Grok 3 Mini pass-through.")
    session_log.append({"agent": "Celtic", "action": "live_llm_review", "summary": f"[{llm_res['model']}] {verdict}"})
    print(f"[Celtic]  LIVE {llm_res['model']}: {verdict}")
    maybe_speak("ara", "Ara confirming: all three agents completed live against Yugabyte Meko.", speak)

    receipt = meko.export_audit_receipt(session_log=session_log)
    print("\n" + "=" * 72)
    print(f"  LIVE AUDIT RECEIPTS: {receipt['markdown']}")
    print(f"                       {receipt['json']}")
    print("=" * 72)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Live Triad + Yugabyte Meko Runner (no demo mode)")
    ap.add_argument("--speak", action="store_true", help="Speak turns live through local Voicebox (:17493)")
    ap.add_argument("--list-tools", action="store_true", help="Inspect live Meko MCP tool names & schemas")
    args = ap.parse_args()
    return run_live(speak=args.speak, inspect_tools=args.list_tools)


if __name__ == "__main__":
    raise SystemExit(main())
