"""swarm_orchestrator.py — Squad hierarchy, wake words, roll call, and exact review chain.

Exact review chain enforced on every squad run:
  Track A (Command / Co-Lead lane):   Atom  -> Evening checks Atom -> Ara checks Evening
  Track B (Execution / Sandbox lane): Leo   -> Celtic checks Leo   -> Ara checks Celtic
  Final Gatekeeper:                   Ara holds sign-off across BOTH lanes.

Voice behavior rules:
  - "headcount" / "sound off" / "roll call" -> sequential 1-line check-in from all 5 agents.
  - "Hey Evening" / "Hey Atom" / etc.       -> direct reply in that agent's own Voicebox voice.
  - Low-noise mid-run speech                -> full logs stay on screen; speak mid-run ONLY on
                                               blockers/holds/flags, then Ara's closing sign-off.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

from engine.providers import chat_completion
from meko_context import MekoContextClient, scrub_secrets

ROSTER = ("atom", "evening", "ara", "leo", "celtic")

DISPLAY_NAMES = {
    "atom": "Atom",
    "evening": "Evening",
    "ara": "Ara",
    "leo": "Leo",
    "celtic": "Celtic",
}

HEADCOUNT_LINES = {
    "atom": "Atom here. Co-lead online, ready to plan.",
    "evening": "Evening here. Co-lead online, checking Atom's work.",
    "ara": "Ara here. Final gatekeeper watching Evening and Celtic.",
    "leo": "Leo here. Isolated sandbox armed and ready.",
    "celtic": "Celtic here. Direct review ready to check Leo.",
}

_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_HEADCOUNT_RE = re.compile(r"\b(head\s*count|sound\s*off|roll\s*call|squad\s*check\s*in)\b", re.IGNORECASE)
_DIRECT_RE = re.compile(
    r"^\s*(?:hey|yo|ok|okay|hi|hello)?[\s,:-]*(evening|atom|ara|leo|celtic)\b[\s,:-]*(.*)$",
    re.IGNORECASE | re.DOTALL,
)


def parse_command(transcript: str) -> Dict[str, Any]:
    """Classify a spoken or pasted command into headcount, direct, or squad."""
    text = (transcript or "").strip()
    urls = [u.rstrip(".,;:!?") for u in _URL_RE.findall(text)]
    if _HEADCOUNT_RE.search(text):
        return {"mode": "headcount", "target": None, "urls": urls, "text": text}
    m = _DIRECT_RE.match(text)
    if m:
        target = m.group(1).lower()
        body = (m.group(2) or "").strip()
        return {"mode": "direct", "target": target, "body": body, "urls": urls, "text": text}
    return {"mode": "squad", "target": None, "urls": urls, "text": text}


def build_headcount() -> List[Dict[str, Any]]:
    """Return ordered sequential roll-call events for all 5 agents."""
    return [
        {
            "agent": agent,
            "display_name": DISPLAY_NAMES[agent],
            "kind": "roll_call",
            "text": HEADCOUNT_LINES[agent],
            "speak": True,
            "blocking": False,
        }
        for agent in ROSTER
    ]


def make_voice_event(
    agent: str,
    kind: str,
    text: str,
    *,
    speak: bool = True,
    blocking: bool = False,
) -> Dict[str, Any]:
    key = agent.strip().lower()
    return {
        "agent": key,
        "display_name": DISPLAY_NAMES.get(key, agent.strip()),
        "kind": kind,
        "text": scrub_secrets(text).strip(),
        "speak": speak,
        "blocking": blocking,
    }


def _mid(res: Dict[str, Any]) -> Any:
    return (
        res.get("memory_id")
        or (res.get("entry") or {}).get("id")
        or (res.get("record") or {}).get("id")
    )


def _short_reason(text: str, max_len: int = 160) -> str:
    clean = " ".join(scrub_secrets(str(text or "")).split())
    return clean if len(clean) <= max_len else clean[: max_len - 3].rstrip() + "..."


def check_atom_by_evening(
    atom_res: Dict[str, Any],
    task: str,
    fetched_pages: List[Dict[str, Any]],
    meko: MekoContextClient,
) -> Dict[str, Any]:
    """Evening checks Atom's plan and shared Meko memory record."""
    issues: List[str] = []
    mem_id = atom_res.get("memory_id")
    if not mem_id:
        issues.append("Atom did not store a plan memory_id in Meko")
    if not (atom_res.get("plan") or "").strip():
        issues.append("Atom returned an empty plan")
    if any(not p.get("ok") for p in fetched_pages):
        bad = [p.get("url", "?") for p in fetched_pages if not p.get("ok")]
        issues.append(f"Attached URL fetch error: {', '.join(bad[:2])}")

    passed = len(issues) == 0
    reason = (
        f"Evening verified Atom's plan ({mem_id}) and Meko context."
        if passed
        else f"Evening flagging Atom: {'; '.join(issues)}."
    )
    hits = meko.search(task, top_k=3)
    rec = meko.record_decision(
        "Evening",
        "Check: Evening -> Atom",
        "PASS" if passed else "HOLD",
        _short_reason(reason, 220),
    )
    alert = None if passed else make_voice_event("evening", "alert", f"Daniel, Evening stopping Atom: {'; '.join(issues)}.", blocking=True)
    return {
        "step": "evening_checks_atom",
        "label": "Evening checks Atom",
        "checker": "evening",
        "target": "atom",
        "passed": passed,
        "status": "PASS" if passed else "HOLD",
        "reason": _short_reason(reason, 240),
        "issues": issues,
        "retrieved": str(hits.get("results"))[:180],
        "memory_id": _mid(rec),
        "alert": alert,
    }


def check_evening_by_ara(
    evening_check: Dict[str, Any],
    fetched_pages: List[Dict[str, Any]],
    meko: MekoContextClient,
) -> Dict[str, Any]:
    """Ara checks Evening's review of Atom plus governance/secret hygiene."""
    issues: List[str] = []
    if not evening_check.get("memory_id"):
        issues.append("Evening review missing Meko audit record")
    if not evening_check.get("passed"):
        issues.append(f"Evening held Atom ({'; '.join(evening_check.get('issues') or ['unresolved issue'])})")
    ok_pages = sum(1 for p in fetched_pages if p.get("ok"))

    passed = len(issues) == 0
    reason = (
        f"Ara cleared Evening's audit of Atom (secret scrubbing active, {ok_pages}/{len(fetched_pages)} page(s) ok)."
        if passed
        else f"Ara holding Evening: {'; '.join(issues)}."
    )
    rec = meko.record_decision(
        "Ara",
        "Check: Ara -> Evening",
        "PASS" if passed else "HOLD",
        _short_reason(reason, 220),
    )
    alert = None if passed else make_voice_event("ara", "alert", f"Daniel, Ara holding Evening: {'; '.join(issues)}.", blocking=True)
    return {
        "step": "ara_checks_evening",
        "label": "Ara checks Evening",
        "checker": "ara",
        "target": "evening",
        "passed": passed,
        "status": "PASS" if passed else "HOLD",
        "reason": _short_reason(reason, 240),
        "issues": issues,
        "pages_ok": ok_pages,
        "memory_id": _mid(rec),
        "alert": alert,
    }


def check_leo_by_celtic(
    leo_res: Dict[str, Any],
    task: str,
    browser_context: str,
    meko: MekoContextClient,
    *,
    use_live_celtic: bool = True,
) -> Dict[str, Any]:
    """Celtic checks Leo's real sandbox execution (live Grok 3 Mini pass-through when configured)."""
    sb = leo_res.get("sandbox") or {}
    exit_code = sb.get("exit_code")
    stdout = str(sb.get("stdout") or "")
    stderr = str(sb.get("stderr") or "")
    issues: List[str] = []
    if exit_code != 0:
        issues.append(f"Leo sandbox exited with code {exit_code}: {_short_reason(stderr or stdout, 120)}")
    if not leo_res.get("memory_id"):
        issues.append("Leo verification missing Meko memory record")

    model = "skipped"
    llm_note = ""
    if use_live_celtic and os.environ.get("XAI_API_KEY", "").strip():
        prompt = (
            f"You are Celtic checking Leo's sandbox run for task: {task}\n"
            f"Leo exit_code={exit_code}\nstdout={stdout[:350]}\nstderr={stderr[:250]}"
        )
        if browser_context:
            prompt += f"\nAttached browser context:\n{browser_context[:600]}"
        prompt += "\nReply with PASS or HOLD first, then one crisp sentence reviewing Leo's execution."
        try:
            llm = chat_completion("Grok 3 Mini", prompt, temperature=0.1, max_tokens=110, timeout=25.0)
            llm_note = llm["reply"]
            model = llm["model"]
            if re.match(r"^\s*HOLD\b", llm_note, re.IGNORECASE):
                issues.append(_short_reason(llm_note, 140))
        except Exception as e:
            llm_note = f"Celtic live LLM error (no fake fallback): {scrub_secrets(str(e))[:140]}"
            model = "error"
            issues.append("Celtic live LLM call failed")
    else:
        llm_note = "XAI_API_KEY unset or disabled — Celtic skipped live LLM call (deterministic exit-code check only, no fake fallback)."

    passed = len(issues) == 0
    reason = llm_note if (passed and llm_note) else (
        f"Celtic cleared Leo (exit_code={exit_code}). {llm_note}".strip()
        if passed
        else f"Celtic flagging Leo: {'; '.join(issues)}."
    )
    rec = meko.record_decision(
        "Celtic",
        "Check: Celtic -> Leo",
        "PASS" if passed else "HOLD",
        f"model={model} | {_short_reason(reason, 220)}",
    )
    alert = None if passed else make_voice_event("celtic", "alert", f"Daniel, Celtic flagging Leo: {'; '.join(issues)}.", blocking=True)
    return {
        "step": "celtic_checks_leo",
        "label": "Celtic checks Leo",
        "checker": "celtic",
        "target": "leo",
        "passed": passed,
        "status": "PASS" if passed else "HOLD",
        "model": model,
        "reason": _short_reason(reason, 260),
        "issues": issues,
        "memory_id": _mid(rec),
        "alert": alert,
    }


def check_celtic_by_ara(
    celtic_check: Dict[str, Any],
    leo_res: Dict[str, Any],
    meko: MekoContextClient,
) -> Dict[str, Any]:
    """Ara checks Celtic's review of Leo before final gatekeeper decision."""
    issues: List[str] = []
    exit_code = (leo_res.get("sandbox") or {}).get("exit_code")
    if not celtic_check.get("memory_id"):
        issues.append("Celtic review missing Meko audit record")
    if exit_code != 0:
        issues.append(f"Underlying Leo sandbox exit_code={exit_code}")
    if not celtic_check.get("passed"):
        issues.append(f"Celtic flagged Leo ({'; '.join(celtic_check.get('issues') or ['hold'])})")

    passed = len(issues) == 0
    model = celtic_check.get("model", "unknown")
    reason = (
        f"Ara cleared Celtic's review of Leo (model={model}, exit_code={exit_code})."
        if passed
        else f"Ara holding Celtic: {'; '.join(issues)}."
    )
    rec = meko.record_decision(
        "Ara",
        "Check: Ara -> Celtic",
        "PASS" if passed else "HOLD",
        _short_reason(reason, 220),
    )
    alert = None if passed else make_voice_event("ara", "alert", f"Daniel, Ara holding Celtic: {'; '.join(issues)}.", blocking=True)
    return {
        "step": "ara_checks_celtic",
        "label": "Ara checks Celtic",
        "checker": "ara",
        "target": "celtic",
        "passed": passed,
        "status": "PASS" if passed else "HOLD",
        "reason": _short_reason(reason, 240),
        "issues": issues,
        "memory_id": _mid(rec),
        "alert": alert,
    }


def ara_final_gatekeeper(
    ara_evening: Dict[str, Any],
    ara_celtic: Dict[str, Any],
    leo_exit_code: Any,
    artifact_name: str,
    total_ms: int,
    pages_ok: int,
    attached_count: int,
) -> Dict[str, Any]:
    """Ara final sign-off — approves ONLY when both review lanes clear cleanly."""
    holds: List[str] = []
    if not ara_evening.get("passed"):
        holds.append("Evening/Atom lane held")
    if not ara_celtic.get("passed"):
        holds.append("Celtic/Leo lane held")
    if leo_exit_code != 0:
        holds.append(f"Leo exit_code={leo_exit_code}")

    approved = len(holds) == 0
    page_note = f" Fetched {pages_ok} of {attached_count} attached page{'s' if attached_count != 1 else ''}." if attached_count else ""
    if approved:
        msg = (
            f"Ara gatekeeper approved in {round(total_ms / 1000, 1)} seconds. "
            f"Evening cleared Atom, Celtic cleared Leo with exit code 0, and both passed my check.{page_note}"
        )
    else:
        msg = f"Ara gatekeeper hold: {', '.join(holds)}. Fix before closing."
    return {
        "gatekeeper": "ara",
        "approved": approved,
        "status": "APPROVED" if approved else "HOLD",
        "holds": holds,
        "artifact": artifact_name,
        "spoken_event": make_voice_event("ara", "gate_check", msg, speak=True, blocking=not approved),
        "message": msg,
    }


def handle_direct_command(
    target: str,
    text: str,
    meko: MekoContextClient,
    *,
    use_live_celtic: bool = True,
) -> Dict[str, Any]:
    """Respond directly as a single named agent using live Meko recall (and live LLM for Celtic)."""
    key = target.strip().lower()
    if key not in ROSTER:
        raise ValueError(f"Unknown agent: {target!r}")
    name = DISPLAY_NAMES[key]
    clean = (text or "").strip() or "Check in."
    dp_id, conv_id = meko.ensure_context(f"Direct: {name}")

    if key == "celtic" and use_live_celtic and os.environ.get("XAI_API_KEY", "").strip():
        llm = chat_completion(
            "Grok 3 Mini",
            f"Daniel spoke directly to you ({name}). Reply naturally in 1-2 short spoken sentences: {clean}",
            temperature=0.3,
            max_tokens=110,
            timeout=25.0,
        )
        reply = llm["reply"]
        source = f"live_llm:{llm['model']}"
    else:
        hits = meko.search(clean, top_k=2)
        raw_top = hits.get("results")
        if isinstance(raw_top, list):
            top_items = raw_top
        elif isinstance(raw_top, dict):
            top_items = raw_top.get("memories") or raw_top.get("results") or raw_top.get("items") or ([raw_top] if raw_top else [])
        else:
            top_items = []
        role_ack = {
            "atom": "Atom here, co-lead online.",
            "evening": "Evening here, what's up Boss?",
            "ara": "Ara here, gatekeeper listening.",
            "leo": "Leo here, sandbox ready.",
            "celtic": "Celtic here, live LLM key unset so I'm answering from Meko.",
        }[key]
        if top_items:
            first = top_items[0]
            txt = (
                first.get("memory") or first.get("text") or first.get("content") or str(first)
                if isinstance(first, dict)
                else str(first)
            )
            snippet = _short_reason(str(txt), 110)
            reply = f"{role_ack} Closest Meko memory says: {snippet}"
        else:
            reply = f"{role_ack} Got you on: {_short_reason(clean, 90)}. Tell me if you want me to run the squad chain."
        source = "live_meko_recall"

    mem = meko.add_memory(name, f"DIRECT CALL: {clean} -> {reply}", tags=["direct", key])
    thoughts = [
        {"agent": name, "step": "Wake Word", "detail": f"Direct call routed to {name} (source={source})."},
        {"agent": name, "step": "Context Lookup", "detail": _short_reason(f"Query: {clean} | Reply: {reply}", 240)},
        {"agent": name, "step": "Meko Logged", "detail": f"Stored direct turn in conversation {conv_id} (memory_id={_mid(mem)})."},
    ]
    return {
        "ok": True,
        "mode": "direct",
        "agent": key,
        "display_name": name,
        "reply": reply,
        "source": source,
        "datapack_id": dp_id,
        "conversation_id": conv_id,
        "memory_id": _mid(mem),
        "thoughts": thoughts,
        "voice_events": [make_voice_event(key, "direct", reply, speak=True)],
    }
