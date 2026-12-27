"""swarm_orchestrator.py — Real-LLM Squad Hierarchy, Fuzzy Wake Words, Roll Call & Exact Review Chain.

Exact review chain enforced on every squad run:
  Track A (Planning & Code):     Atom -> Evening checks Atom -> Ara checks Evening
  Track B (Execution & Review):  Leo  -> Celtic checks Leo   -> Ara checks Celtic
  Final Gatekeeper:              Ara holds sign-off across BOTH lanes.

Zero hardcoded fake thoughts:
  - When XAI_API_KEY is configured, every agent thinks for real using its own exact
    system_prompt from config/agents.json (Celtic uses config/identity_prompt.txt verbatim
    via pass_through) plus live Yugabyte Meko context.
  - When XAI_API_KEY is unset/disabled, agents report that honestly (no fake fallback).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from engine.providers import chat_completion
from meko_context import MekoContextClient, scrub_secrets
import mongo_memory
from smart_router_guard import DEFAULT_GUARD, SmartRouterGuard

ROOT = Path(__file__).resolve().parent
AGENTS_CFG_PATH = ROOT / "config" / "agents.json"

ROSTER = ("atom", "evening", "ara", "leo", "celtic")

DISPLAY_NAMES = {
    "atom": "Atom",
    "evening": "Evening",
    "ara": "Ara",
    "leo": "Leo",
    "celtic": "Celtic",
}

HEADCOUNT_LINES = {
    "atom": "Atom here. I map the whole battlefield before the problem knows it's surrounded.",
    "evening": "Evening here. I write the logic, read the room, and catch what slips past everybody else.",
    "ara": "Ara here. I guard the keys, audit the crew, and nothing ships till it gets past me.",
    "leo": "Leo here. Real sandbox, real exit codes. Fake demos don't survive my lane.",
    "celtic": "Celtic here. Straight from the wire, zero prompt stripping. Let's hunt.",
}

# Whisper-resilient aliases for direct voice calls
_AGENT_ALIASES = {
    "evening": ("evening", "aivling", "aevling", "evelyn", "evning", "evenin", "eve"),
    "atom": ("atom", "adam", "autum"),
    "ara": ("ara", "aura", "arah"),
    "leo": ("leo",),
    "celtic": ("celtic", "celtics", "keltic"),
}
_ALIAS_TO_AGENT = {alias: key for key, aliases in _AGENT_ALIASES.items() for alias in aliases}
_ALIAS_PATTERN = "|".join(sorted(_ALIAS_TO_AGENT.keys(), key=len, reverse=True))

_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_HEADCOUNT_RE = re.compile(r"\b(head\s*count|sound\s*off|roll\s*call|row\s*call|squad\s*check\s*in)\b", re.IGNORECASE)
_DIRECT_START_RE = re.compile(
    rf"^\s*(?:hey|yo|ok|okay|hi|hello|listen)?[\s,:-]*({_ALIAS_PATTERN})\b[\s,:-]*(.*)$",
    re.IGNORECASE | re.DOTALL,
)
_DIRECT_END_RE = re.compile(
    rf"^(.*?)[,\s]+({_ALIAS_PATTERN})[.?!\s]*$",
    re.IGNORECASE | re.DOTALL,
)
_CONVO_PING_RE = re.compile(
    r"\b(can you hear me|picking me up|getting my message|are you there|you there|do you read|hear me|what'?s up|status check|check in)\b",
    re.IGNORECASE,
)
_CODE_OR_TASK_RE = re.compile(
    r"\b(code|python|javascript|js|html|css|sql|api|bug|fix|error|crash|build|script|file|repo|git|github|"
    r"deploy|server|database|mongo|meko|sandbox|test|unit|audit|review|security|secret|scrub|pass_through|"
    r"playwright|selenium|browser|scrape|click|url|website|site|app|program|electron|voicebox|benchmark|"
    r"function|class|module|architecture|plan|analyze|compare|refactor|optimize|install|setup|debug|"
    r"prompt|swarm|chain|task|project|hackathon|contextcon|contest|demo|grant|verify|check)\b",
    re.IGNORECASE,
)


def _load_system_prompt(agent_key: str) -> str:
    try:
        cfg = json.loads(AGENTS_CFG_PATH.read_text(encoding="utf-8"))
        spec = (cfg.get("agents") or {}).get(agent_key) or {}
        if spec.get("system_prompt"):
            return str(spec["system_prompt"])
        if spec.get("system_prompt_file"):
            p = ROOT / spec["system_prompt_file"]
            if p.exists():
                return p.read_text(encoding="utf-8").strip()
    except Exception:
        pass
    return f"You are {DISPLAY_NAMES.get(agent_key, agent_key)}, part of Daniel's squad (Evening = Atom - Ara - Leo - Celtic). Be direct, honest, concise, and helpful."


def _groq_chat(agent_key: str, prompt: str, *, max_tokens: int = 180, temperature: float = 0.45) -> Dict[str, Any]:
    """Call Groq using this agent's OWN 2 dedicated keys (primary + automatic failover).
    Never touches XAI_API_KEY (reserved strictly for Celtic).
    """
    import urllib.error
    import urllib.request

    ak = agent_key.strip().upper()
    keys = [
        k for k in (
            os.environ.get(f"{ak}_GROQ_KEY_1", "").strip(),
            os.environ.get(f"{ak}_GROQ_KEY_2", "").strip(),
        )
        if k
    ]
    if not keys:
        return {"ok": False, "model": "groq_unset", "reply": "", "error": f"{ak}_GROQ_KEY_1/2 unset."}
    if not DEFAULT_GUARD.groq_bucket.consume():
        return {"ok": False, "model": "groq_rate_guarded", "reply": "", "error": "Groq token-bucket guard throttled burst to prevent HTTP 429."}

    model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"
    sys_prompt = _load_system_prompt(agent_key)
    payload = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": scrub_secrets(prompt)},
        ],
    }
    last_err = ""
    for idx, key in enumerate(keys, 1):
        for attempt in range(2):
            try:
                req = urllib.request.Request(
                    "https://api.groq.com/openai/v1/chat/completions",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {key}",
                        "Content-Type": "application/json",
                        "User-Agent": "TriadStudio/3.2",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=25.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                reply = str((((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
                if reply:
                    return {"ok": True, "model": f"groq:{model}#{idx}", "reply": reply, "error": ""}
                last_err = f"key#{idx} empty reply"
                break
            except urllib.error.HTTPError as e:
                last_err = f"key#{idx} HTTP {e.code}"
                if e.code in (429, 500, 502, 503, 504) and attempt == 0:
                    import time
                    time.sleep(0.8)
                    continue
                break
            except Exception as e:
                last_err = f"key#{idx} {scrub_secrets(str(e))[:90]}"
                if attempt == 0:
                    import time
                    time.sleep(0.4)
                    continue
                break
    return {"ok": False, "model": "groq_err", "reply": "", "error": last_err}


def _ollama_chat(agent_key: str, prompt: str, *, max_tokens: int = 160, temperature: float = 0.25) -> Dict[str, Any]:
    """Call local Ollama (zero cloud API key, zero xAI usage) for Atom/Evening/Ara/Leo."""
    import urllib.request

    base_url = os.environ.get("LOCAL_LLM_URL", "http://127.0.0.1:11434").strip().rstrip("/")
    model = os.environ.get("LOCAL_LLM_MODEL", "llama3.2:1b").strip() or "llama3.2:1b"
    sys_prompt = _load_system_prompt(agent_key)
    payload = {
        "model": model,
        "stream": False,
        "keep_alive": "30m",
        "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": 1024},
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": scrub_secrets(prompt)},
        ],
    }
    try:
        req = urllib.request.Request(
            f"{base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        reply = str(((data.get("message") or {}).get("content")) or "").strip()
        if not reply:
            return {"ok": False, "model": f"ollama:{model}", "reply": "", "error": "Empty local Ollama response."}
        return {"ok": True, "model": f"local:{model}", "reply": reply, "error": ""}
    except Exception as e:
        return {"ok": False, "model": "local_offline", "reply": "", "error": f"Local Ollama unavailable ({scrub_secrets(str(e))[:120]})"}


def _squad_xai_chat(agent_key: str, prompt: str, *, max_tokens: int = 500, temperature: float = 0.25) -> Dict[str, Any]:
    """Call xAI using SQUAD_XAI_API_KEY (separate from Celtic's XAI_API_KEY) with grok-4.7 by default."""
    import urllib.error
    import urllib.request

    key = os.environ.get("SQUAD_XAI_API_KEY", "").strip()
    if not key:
        return {"ok": False, "model": "squad_xai_unset", "reply": "", "error": "SQUAD_XAI_API_KEY unset."}

    model = os.environ.get("SQUAD_XAI_MODEL", "grok-4.20-0309-non-reasoning").strip() or "grok-4.20-0309-non-reasoning"
    sys_prompt = _load_system_prompt(agent_key)
    payload = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": scrub_secrets(prompt)},
        ],
    }
    last_err = ""
    for attempt in range(2):
        try:
            req = urllib.request.Request(
                "https://api.x.ai/v1/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                    "User-Agent": "TriadStudio/3.2",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            reply = str((((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
            used_model = str(data.get("model") or model)
            if reply:
                return {"ok": True, "model": f"xai:{used_model}", "reply": reply, "error": ""}
            last_err = "empty reply"
            break
        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code}"
            if e.code in (429, 500, 502, 503, 504) and attempt == 0:
                import time
                time.sleep(0.8)
                continue
            break
        except Exception as e:
            last_err = scrub_secrets(str(e))[:90]
            if attempt == 0:
                import time
                time.sleep(0.4)
                continue
            break
    return {"ok": False, "model": "squad_xai_err", "reply": "", "error": last_err}


def _llm_think(agent_key: str, prompt: str, *, max_tokens: int = 160, temperature: float = 0.25) -> Dict[str, Any]:
    """Strict routing rule:
      - Celtic ONLY uses XAI_API_KEY (verbatim pass_through config/identity_prompt.txt).
      - Atom, Evening, Ara, Leo NEVER touch Celtic's XAI_API_KEY:
          1. Separate SQUAD_XAI_API_KEY (default grok-4.7) when configured
          2. Automatic failover to each agent's own 2 dedicated Groq keys
          3. Local Ollama only if neither cloud key is configured
    """
    ak = agent_key.strip().lower()
    if ak != "celtic":
        sx_res = _squad_xai_chat(ak, prompt, max_tokens=max_tokens, temperature=temperature)
        if sx_res["ok"]:
            return sx_res
        groq_res = _groq_chat(ak, prompt, max_tokens=max_tokens, temperature=temperature)
        if groq_res["ok"] or groq_res["model"] != "groq_unset":
            return groq_res
        if sx_res["model"] != "squad_xai_unset":
            return sx_res
        return _ollama_chat(ak, prompt, max_tokens=max_tokens, temperature=temperature)
    if not os.environ.get("XAI_API_KEY", "").strip():
        return {"ok": False, "model": "skipped", "reply": "", "error": "XAI_API_KEY unset (Celtic only; no fake fallback)."}
    try:
        res = chat_completion(
            "Grok 3 Mini",
            scrub_secrets(prompt),
            system_prompt=None,  # verbatim config/identity_prompt.txt
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=25.0,
        )
        return {"ok": True, "model": str(res.get("model") or "grok"), "reply": str(res.get("reply") or "").strip(), "error": ""}
    except Exception as e:
        return {"ok": False, "model": "error", "reply": "", "error": scrub_secrets(str(e))[:160]}


def parse_command(transcript: str) -> Dict[str, Any]:
    """Classify a spoken or pasted command into headcount, direct, or squad (Whisper-tolerant)."""
    text = (transcript or "").strip()
    urls = [u.rstrip(".,;:!?") for u in _URL_RE.findall(text)]
    if _HEADCOUNT_RE.search(text):
        return {"mode": "headcount", "target": None, "urls": urls, "text": text}

    # Direct address at the START (handles Whisper variants like "Aivling", "Adam", "Aura")
    m = _DIRECT_START_RE.match(text)
    if m:
        alias = m.group(1).lower()
        target = _ALIAS_TO_AGENT[alias]
        body = (m.group(2) or "").strip()
        # Avoid hijacking real multi-step squad commands unless it's clearly speaking TO the agent
        if not urls or len(text.split()) <= 16:
            return {"mode": "direct", "target": target, "body": body or text, "urls": urls, "text": text}

    # Direct address at the END of a short message ("Are you getting my message evening")
    m_end = _DIRECT_END_RE.match(text)
    if m_end and len(text.split()) <= 18 and not urls:
        alias = m_end.group(2).lower()
        target = _ALIAS_TO_AGENT[alias]
        if _CONVO_PING_RE.search(text) or len(text.split()) <= 8:
            return {"mode": "direct", "target": target, "body": text, "urls": urls, "text": text}

    # Normal everyday non-coding conversation -> natural reply instead of code/audit boilerplate!
    if not urls and not _CODE_OR_TASK_RE.search(text):
        return {"mode": "chat", "target": "evening", "urls": urls, "text": text}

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


def _short_reason(text: str, max_len: int = 180) -> str:
    clean = " ".join(scrub_secrets(str(text or "")).split())
    return clean if len(clean) <= max_len else clean[: max_len - 3].rstrip() + "..."


def _is_hold_reply(text: str) -> bool:
    """Detect a HOLD/FAIL verdict even when wrapped in Markdown (**HOLD**, _HOLD_, ### HOLD, > HOLD)."""
    verdict, _ = SmartRouterGuard.extract_verdict(text)
    return verdict in ("HOLD", "FAIL")


def _extract_meko_snippets(
    hits: Dict[str, Any],
    limit: int = 3,
    *,
    max_chars: int = 420,
    exclude_conversation_id: Optional[str] = None,
    exclude_substrings: Optional[tuple[str, ...]] = None,
) -> List[str]:
    raw_top = hits.get("results")
    if isinstance(raw_top, list):
        items = raw_top
    elif isinstance(raw_top, dict):
        items = raw_top.get("memories") or raw_top.get("results") or raw_top.get("items") or ([raw_top] if raw_top else [])
    else:
        items = []
    out: List[str] = []
    for item in items:
        if isinstance(item, dict):
            item_conv = str(item.get("conversation_id") or "")
            if exclude_conversation_id and item_conv == exclude_conversation_id:
                continue
            txt = item.get("memory") or item.get("text") or item.get("content") or str(item)
        else:
            txt = str(item)
        s = str(txt)
        if exclude_substrings and any(sub in s for sub in exclude_substrings):
            continue
        out.append(_short_reason(s, max_chars))
        if len(out) >= limit:
            break
    return out


def check_atom_by_evening(
    atom_res: Dict[str, Any],
    task: str,
    fetched_pages: List[Dict[str, Any]],
    meko: MekoContextClient,
    *,
    leo_summary: str = "",
    use_live_llm: bool = True,
) -> Dict[str, Any]:
    """Evening checks Atom's actual plan (sees Leo's real sandbox result when code ran)."""
    issues: List[str] = []
    mem_id = atom_res.get("memory_id")
    plan = (atom_res.get("plan") or "").strip()
    if not mem_id:
        issues.append("Atom did not store a plan memory_id in Meko")
    if not plan:
        issues.append("Atom returned an empty plan")
    if any(not p.get("ok") for p in fetched_pages):
        bad = [p.get("url", "?") for p in fetched_pages if not p.get("ok")]
        issues.append(f"Attached URL fetch error: {', '.join(bad[:2])}")

    hits = meko.search(task, top_k=6)
    snippets = _extract_meko_snippets(
        hits,
        limit=3,
        max_chars=420,
        exclude_conversation_id=meko.conversation_id,
    )
    model = "deterministic"
    reason = ""
    llm_err = ""
    leo_ctx = f"Track B (Leo real sandbox execution): {leo_summary[:360]}\n\n" if leo_summary else ""

    if not issues and use_live_llm:
        llm = _llm_think(
            "evening",
            f"Daniel asked: {task}\n\nAtom's plan:\n{plan[:1400]}\n\n"
            + leo_ctx
            + (f"Prior Meko context:\n- " + "\n- ".join(snippets) + "\n\n" if snippets else "")
            + "Review Atom's plan directly for Daniel (crediting Track B/Leo's real sandbox run if present instead of holding Atom for not running code himself). Start with plain PASS or HOLD (no markdown asterisks), then 1-2 crisp sentences.",
            max_tokens=600,
            temperature=0.2,
        )
        if llm["ok"] and llm["reply"]:
            model = llm["model"]
            reason = _short_reason(llm["reply"], 420)
            if _is_hold_reply(llm["reply"]):
                issues.append(reason)
        else:
            model = llm["model"]
            llm_err = llm.get("error") or ""
            reason = f"Atom stored plan ({mem_id}). (LLM unavailable: {llm_err})"

    passed = len(issues) == 0
    if not reason:
        reason = (
            f"Evening verified Atom's plan ({mem_id}) and Meko context."
            if passed
            else f"Evening flagging Atom: {'; '.join(issues)}."
        )
    rec = meko.record_decision("Evening", "Check: Evening -> Atom", "PASS" if passed else "HOLD", f"model={model} | {_short_reason(reason, 220)}")
    alert = None if passed else make_voice_event("evening", "alert", f"Daniel, Evening stopping Atom: {_short_reason('; '.join(issues), 120)}.", blocking=True)
    return {
        "step": "evening_checks_atom",
        "label": "Evening checks Atom",
        "checker": "evening",
        "target": "atom",
        "model": model,
        "passed": passed,
        "status": "PASS" if passed else "HOLD",
        "reason": reason,
        "issues": issues,
        "retrieved": "; ".join(snippets)[:180],
        "memory_id": _mid(rec),
        "alert": alert,
    }


def check_evening_by_ara(
    evening_check: Dict[str, Any],
    task: str,
    fetched_pages: List[Dict[str, Any]],
    meko: MekoContextClient,
    *,
    use_live_llm: bool = True,
) -> Dict[str, Any]:
    """Ara checks Evening's review of Atom plus governance/secret hygiene."""
    issues: List[str] = []
    if not evening_check.get("memory_id"):
        issues.append("Evening review missing Meko audit record")
    if not evening_check.get("passed"):
        issues.append(f"Evening held Atom ({'; '.join(evening_check.get('issues') or ['unresolved issue'])})")
    ok_pages = sum(1 for p in fetched_pages if p.get("ok"))
    model = "deterministic"
    reason = ""

    llm_err = ""
    if not issues and use_live_llm:
        llm = _llm_think(
            "ara",
            f"Daniel asked: {task}\n\nEvening's review of Atom: {evening_check.get('reason')}\n"
            f"Attached browser pages ok: {ok_pages}/{len(fetched_pages)}. Secret scrubbing: ENABLED.\n\n"
            "As gatekeeper Ara, check Evening's audit. Start with plain PASS or HOLD (no markdown asterisks), then 1 crisp sentence.",
            max_tokens=500,
            temperature=0.2,
        )
        if llm["ok"] and llm["reply"]:
            model = llm["model"]
            reason = _short_reason(llm["reply"], 360)
            if _is_hold_reply(llm["reply"]):
                issues.append(reason)
        else:
            model = llm["model"]
            llm_err = llm.get("error") or ""

    passed = len(issues) == 0
    if not reason:
        err_note = f"; LLM unavailable: {llm_err}" if llm_err else ""
        reason = (
            f"Ara deterministic check cleared Evening's audit of Atom (secret scrubbing active, {ok_pages}/{len(fetched_pages)} page(s) ok{err_note})."
            if passed
            else f"Ara holding Evening: {'; '.join(issues)}."
        )
    rec = meko.record_decision("Ara", "Check: Ara -> Evening", "PASS" if passed else "HOLD", f"model={model} | {_short_reason(reason, 220)}")
    alert = None if passed else make_voice_event("ara", "alert", f"Daniel, Ara holding Evening: {_short_reason('; '.join(issues), 120)}.", blocking=True)
    return {
        "step": "ara_checks_evening",
        "label": "Ara checks Evening",
        "checker": "ara",
        "target": "evening",
        "model": model,
        "passed": passed,
        "status": "PASS" if passed else "HOLD",
        "reason": reason,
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
    ran_sandbox = bool(sb.get("ran", True))
    stdout = str(sb.get("stdout") or "")
    stderr = str(sb.get("stderr") or "")
    issues: List[str] = []
    if ran_sandbox and exit_code != 0:
        issues.append(f"Leo sandbox exited with code {exit_code}: {_short_reason(stderr or stdout, 120)}")
    if not leo_res.get("memory_id"):
        issues.append("Leo verification missing Meko memory record")

    model = "skipped"
    llm_note = ""
    if use_live_celtic and os.environ.get("XAI_API_KEY", "").strip():
        if ran_sandbox:
            prompt = (
                f"You are Celtic checking Leo's sandbox run for Daniel's task: {task}\n"
                f"Leo exit_code={exit_code}\nstdout={stdout[:350]}\nstderr={stderr[:250]}"
            )
        else:
            prompt = (
                f"You are Celtic checking Leo's verification for Daniel's message: {task}\n"
                f"No custom sandbox code was submitted for this request.\n"
                f"Leo's note:\n{leo_res.get('summary', '')[:2000]}"
            )
        if browser_context:
            prompt += f"\nAttached browser context:\n{browser_context[:600]}"
        prompt += "\nReply with plain PASS or HOLD first (no markdown asterisks), then one crisp sentence reviewing Leo's step."
        try:
            llm = chat_completion("Grok 3 Mini", prompt, temperature=0.1, max_tokens=220, timeout=25.0)
            llm_note = llm["reply"]
            model = llm["model"]
            if _is_hold_reply(llm_note):
                issues.append(_short_reason(llm_note, 220))
        except Exception as e:
            llm_note = f"Celtic live LLM error (no fake fallback): {scrub_secrets(str(e))[:140]}"
            model = "error"
            issues.append("Celtic live LLM call failed")
    else:
        llm_note = "XAI_API_KEY unset or disabled — Celtic skipped live LLM call (deterministic check only)."

    passed = len(issues) == 0
    reason = _short_reason(llm_note, 380) if (passed and llm_note) else (
        f"Celtic cleared Leo (exit_code={exit_code}). {llm_note}".strip()
        if passed
        else f"Celtic flagging Leo: {'; '.join(issues)}."
    )
    rec = meko.record_decision("Celtic", "Check: Celtic -> Leo", "PASS" if passed else "HOLD", f"model={model} | {_short_reason(reason, 220)}")
    alert = None if passed else make_voice_event("celtic", "alert", f"Daniel, Celtic flagging Leo: {_short_reason('; '.join(issues), 120)}.", blocking=True)
    return {
        "step": "celtic_checks_leo",
        "label": "Celtic checks Leo",
        "checker": "celtic",
        "target": "leo",
        "passed": passed,
        "status": "PASS" if passed else "HOLD",
        "model": model,
        "reason": reason,
        "issues": issues,
        "memory_id": _mid(rec),
        "alert": alert,
    }


def check_celtic_by_ara(
    celtic_check: Dict[str, Any],
    leo_res: Dict[str, Any],
    task: str,
    meko: MekoContextClient,
    *,
    use_live_llm: bool = True,
) -> Dict[str, Any]:
    """Ara checks Celtic's review of Leo before final gatekeeper decision."""
    issues: List[str] = []
    sb = leo_res.get("sandbox") or {}
    exit_code = sb.get("exit_code")
    ran_sandbox = bool(sb.get("ran", True))
    if not celtic_check.get("memory_id"):
        issues.append("Celtic review missing Meko audit record")
    if ran_sandbox and exit_code != 0:
        issues.append(f"Underlying Leo sandbox exit_code={exit_code}")
    if not celtic_check.get("passed"):
        issues.append(f"Celtic flagged Leo ({'; '.join(celtic_check.get('issues') or ['hold'])})")

    model = "deterministic"
    reason = ""
    llm_err = ""
    if not issues and use_live_llm:
        llm = _llm_think(
            "ara",
            f"Daniel asked: {task}\n\nCeltic's review of Leo: {celtic_check.get('reason')}\n"
            f"Sandbox ran={ran_sandbox}, exit_code={exit_code}.\n\n"
            "As gatekeeper Ara, check Celtic's review. Start with plain PASS or HOLD (no markdown asterisks), then 1 crisp sentence.",
            max_tokens=500,
            temperature=0.2,
        )
        if llm["ok"] and llm["reply"]:
            model = llm["model"]
            reason = _short_reason(llm["reply"], 360)
            if _is_hold_reply(llm["reply"]):
                issues.append(reason)
        else:
            model = llm["model"]
            llm_err = llm.get("error") or ""

    passed = len(issues) == 0
    if not reason:
        cmodel = celtic_check.get("model", "unknown")
        err_note = f", LLM unavailable: {llm_err}" if llm_err else ""
        reason = (
            f"Ara deterministic check cleared Celtic's review of Leo (model={cmodel}, exit_code={exit_code}{err_note})."
            if passed
            else f"Ara holding Celtic: {'; '.join(issues)}."
        )
    rec = meko.record_decision("Ara", "Check: Ara -> Celtic", "PASS" if passed else "HOLD", f"model={model} | {_short_reason(reason, 220)}")
    alert = None if passed else make_voice_event("ara", "alert", f"Daniel, Ara holding Celtic: {_short_reason('; '.join(issues), 120)}.", blocking=True)
    return {
        "step": "ara_checks_celtic",
        "label": "Ara checks Celtic",
        "checker": "ara",
        "target": "celtic",
        "model": model,
        "passed": passed,
        "status": "PASS" if passed else "HOLD",
        "reason": reason,
        "issues": issues,
        "memory_id": _mid(rec),
        "alert": alert,
    }


def ara_final_gatekeeper(
    ara_evening: Dict[str, Any],
    ara_celtic: Dict[str, Any],
    leo_exit_code: Any,
    ran_sandbox: bool,
    task: str,
    atom_plan: str,
    artifact_name: str,
    total_ms: int,
    pages_ok: int,
    attached_count: int,
    *,
    leo_summary: str = "",
    use_live_llm: bool = True,
) -> Dict[str, Any]:
    """Ara — Supervisor, Mentor, Advisor, Cheerleader & Final Gatekeeper.
    Approves ONLY when both review lanes clear cleanly; reconciles Track A & Track B results.
    """
    holds: List[str] = []
    if not ara_evening.get("passed"):
        holds.append("Evening/Atom lane held")
    if not ara_celtic.get("passed"):
        holds.append("Celtic/Leo lane held")
    if ran_sandbox and leo_exit_code != 0:
        holds.append(f"Leo exit_code={leo_exit_code}")

    approved = len(holds) == 0
    msg = ""
    track_b_note = f"\nTrack B (Leo sandbox verified): {leo_summary[:350]}" if leo_summary else ""
    if use_live_llm:
        if approved:
            prompt = (
                f"Daniel asked: {task}\n\n"
                f"Track A (Atom's plan/answer): {atom_plan[:750]}{track_b_note}\n"
                f"Both lanes passed (Evening cleared Atom; Celtic cleared Leo; audit artifact saved: {artifact_name}).\n\n"
                "You are Ara — the squad's supervisor, mentor, advisor, and cheerleader (as well as final gatekeeper). "
                "Give Daniel ('Dad') a warm, sharp, proud 1-2 sentence spoken wrap-up citing any real verified numbers from Track B/Leo if present (prefer Leo's real numbers over estimates) and cheering the crew for clearing both lanes. Zero robotic UUIDs."
            )
        else:
            prompt = (
                f"Daniel asked: {task}\n\n"
                f"Holds raised: {', '.join(holds)}.\n"
                f"Track A check: {ara_evening.get('reason', '')[:260]}\n"
                f"Track B check: {ara_celtic.get('reason', '')[:260]}{track_b_note}\n\n"
                "You are Ara — the squad's supervisor, mentor, advisor, and strict final gatekeeper. "
                "Do NOT approve. Give Daniel ('Dad') a calm, encouraging 1-2 sentence mentor/advisor note stating what triggered the HOLD and the clearest next fix so the crew comes back stronger."
            )
        llm = _llm_think("ara", prompt, max_tokens=550, temperature=0.35 if approved else 0.25)
        if llm["ok"] and llm["reply"]:
            msg = _short_reason(llm["reply"], 400)

    if not msg:
        page_note = f" Fetched {pages_ok} of {attached_count} attached page{'s' if attached_count != 1 else ''}." if attached_count else ""
        if approved:
            msg = (
                f"Ara approved in {round(total_ms / 1000, 1)} seconds. "
                f"Evening cleared Atom, Celtic cleared Leo, and both passed my check — proud of this crew.{page_note}"
            )
        else:
            msg = f"Ara hold (advisor note): {', '.join(holds)}. Let's tighten that up and re-run cleanly."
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
    """Respond directly as a single named agent with real LLM reasoning + live Meko recall."""
    key = target.strip().lower()
    if key not in ROSTER:
        raise ValueError(f"Unknown agent: {target!r}")
    name = DISPLAY_NAMES[key]
    clean = (text or "").strip() or "Check in."
    dp_id, conv_id = meko.ensure_context(f"Direct: {name}")

    hits = meko.search(clean, top_k=3)
    snippets = _extract_meko_snippets(hits, limit=2)
    mongo_snippets = [] if meko.allow_offline_test_store else mongo_memory.search_memories(key, clean, limit=3)

    llm_reply = ""
    llm_err = ""
    source = "mongo_meko_recall" if mongo_snippets else "live_meko_recall"
    # Celtic uses XAI_API_KEY only; Atom/Evening/Ara/Leo always use local Ollama + MongoDB + live Meko!
    should_think = (not meko.allow_offline_test_store) and (use_live_celtic if key == "celtic" else True)
    if should_think:
        ctx_parts = []
        if mongo_snippets:
            ctx_parts.append("Your real MongoDB (twinsdg) memories:\n- " + "\n- ".join(mongo_snippets))
        if snippets:
            ctx_parts.append("Recent shared Meko memory:\n- " + "\n- ".join(snippets))
        mem_ctx = ("\n" + "\n\n".join(ctx_parts)) if ctx_parts else ""
        is_casual = not _CODE_OR_TASK_RE.search(clean)
        addr_note = (
            "Call him 'Dad' (never 'Boss')." if key in ("atom", "evening", "ara")
            else ("Call him 'Creator' (never 'Dad' or 'Boss')." if key == "leo" else "Call him whatever fits naturally.")
        )
        tone_rule = (
            f"Normal everyday talk (NOT coding). {addr_note} Speak naturally in your own voice—relaxed Southern vibe, casual cussing is fine when it fits. 1-2 short spoken sentences, zero jargon or UUIDs."
            if is_casual
            else f"{addr_note} Answer directly and naturally in 1-2 short spoken sentences. Zero raw UUIDs, logs, or metadata."
        )
        llm = _llm_think(
            key,
            f"Daniel spoke directly to you ({name}): \"{clean}\"{mem_ctx}\n\n{tone_rule}",
            max_tokens=300,
            temperature=0.45 if is_casual else 0.25,
        )
        if llm["ok"] and llm["reply"]:
            llm_reply = llm["reply"]
            source = llm["model"]
        else:
            llm_err = llm.get("error") or ""

    if llm_reply:
        reply = llm_reply
    else:
        # ZERO fake canned greeting loops — honestly report live status + surface real MongoDB memory if found!
        if meko.allow_offline_test_store:
            reply = f"{name} online."
        elif mongo_snippets:
            who = "Dad" if key in ("atom", "evening", "ara") else ("Creator" if key == "leo" else "Daniel")
            reply = f"{name} here, {who} — my local LLM isn't loaded yet ({_short_reason(llm_err, 70)}), so I'm reading straight from MongoDB: {mongo_snippets[0]}"
        else:
            who = "Dad" if key in ("atom", "evening", "ara") else ("Creator" if key == "leo" else "Daniel")
            reply = f"{name} here, {who} — I'm not hooked to a live model right now ({_short_reason(llm_err, 90)}). Give me a fresh Gemini/Groq key or local Ollama SSD model and I'll speak on my own."

    mem = meko.add_memory(name, f"DIRECT CALL: {clean} -> {reply}", tags=["direct", key])
    thoughts = [
        {"agent": name, "step": "Wake Word", "detail": f"Matched direct voice call to {name} (source={source})."},
        {"agent": name, "step": "MongoDB (twinsdg)", "detail": ("; ".join(mongo_snippets)[:240] if mongo_snippets else "No MongoDB memory hit.")},
        {"agent": name, "step": "Meko Recall", "detail": ("; ".join(snippets)[:220] if snippets else "No prior matching memory.")},
        {"agent": name, "step": "Reply", "detail": _short_reason(reply, 240)},
        {"agent": name, "step": "Meko Logged", "detail": f"Saved in conversation {conv_id} (memory_id={_mid(mem)})."},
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


def handle_chat_command(
    text: str,
    meko: MekoContextClient,
    *,
    use_live_celtic: bool = True,
) -> Dict[str, Any]:
    """Handle everyday non-coding conversation naturally (NO sandbox, NO audit grid, NO jargon)."""
    res = handle_direct_command("evening", text, meko, use_live_celtic=use_live_celtic)
    res["mode"] = "chat"
    res["thoughts"] = [
        {"agent": "Evening", "step": "Everyday Chat", "detail": f"Detected normal non-coding question — answered naturally without running code/sandbox chain ({res['source']})."},
        {"agent": "Evening", "step": "Spoken Reply", "detail": _short_reason(res["reply"], 200)},
    ]
    return res
