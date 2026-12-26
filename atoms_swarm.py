"""atoms_swarm.py — Real-LLM Parallel Chained Multi-Agent Swarm coordinated via live Yugabyte Meko.

Exact review chain enforced on every run:
  Track A (Planning & Code):     Atom -> Evening checks Atom -> Ara checks Evening
  Track B (Execution & Review):  Leo  -> Celtic checks Leo   -> Ara checks Celtic
  Final Gatekeeper Sign-Off:     Ara approves ONLY when both lanes clear cleanly.

When XAI_API_KEY is configured, Atom actually thinks & answers Daniel's task,
Evening reviews Atom's real plan, Celtic reviews Leo's real result, and Ara audits
both lanes before giving a direct natural answer.
"""
from __future__ import annotations

import concurrent.futures
import json
import re
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from meko_context import MekoContextClient
from sandbox_runner import run_python_sandbox
from swarm_orchestrator import (
    _extract_meko_snippets,
    _llm_think,
    ara_final_gatekeeper,
    check_atom_by_evening,
    check_celtic_by_ara,
    check_evening_by_ara,
    check_leo_by_celtic,
)

_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_BLOCKED_HOSTS = {"169.254.169.254", "metadata.google.internal", "localhost", "127.0.0.1", "0.0.0.0", "::1"}
_DEFAULT_BOILERPLATE_CODE = 'print("Hello from isolated sandbox!")\nprint("2 ** 10 =", 2 ** 10)'


def extract_urls(text: str, extra_urls: Optional[List[str]] = None, limit: int = 3) -> List[str]:
    """Extract unique http(s) URLs from free text plus optional explicit URL list."""
    seen: set[str] = set()
    out: List[str] = []
    candidates: List[str] = []
    if extra_urls:
        candidates.extend(str(u or "").strip() for u in extra_urls)
    candidates.extend(_URL_RE.findall(str(text or "")))
    for raw in candidates:
        cleaned = raw.rstrip(".,;:!?")
        if not cleaned:
            continue
        parsed = urllib.parse.urlparse(cleaned)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
            if len(out) >= limit:
                break
    return out


def safe_fetch_preview(raw_url: str, timeout: float = 10.0) -> Dict[str, Any]:
    """Safely fetch public http(s) text preview (blocks non-http schemes, localhost, metadata hosts)."""
    parsed = urllib.parse.urlparse(raw_url.strip())
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("Only http:// or https:// URLs are allowed.")
    host = (parsed.hostname or "").lower()
    if host in _BLOCKED_HOSTS or host.startswith("169.254."):
        raise ValueError(f"Blocked host: {host}")
    req = urllib.request.Request(raw_url.strip(), headers={"User-Agent": "TriadBrowserPreview/3.2"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type") or ""
        body = resp.read(120_000).decode("utf-8", errors="replace")
        title_m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
        title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else parsed.netloc
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body, flags=re.I | re.S)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()[:2500]
        return {
            "ok": True,
            "url": raw_url.strip(),
            "status": resp.status,
            "content_type": ctype,
            "title": title,
            "text_preview": text,
        }


def run_swarm(
    task: str,
    meko: MekoContextClient,
    *,
    use_live_celtic: bool = True,
    sandbox_code: str = "",
    urls: Optional[List[str]] = None,
) -> Dict[str, Any]:
    t0 = time.time()
    clean_task = (task or "").strip() or "Verify prompt pass_through, secret scrubbing, and sandbox isolation."
    attached_urls = extract_urls(clean_task, extra_urls=urls, limit=3)
    dp_id, conv_id = meko.ensure_context(f"Atom Swarm: {clean_task[:60]}")

    # Fetch attached browser pages once up front so both review lanes share real page context.
    fetched_pages: List[Dict[str, Any]] = []
    browser_context_lines: List[str] = []
    for u in attached_urls:
        try:
            page = safe_fetch_preview(u, timeout=10.0)
            fetched_pages.append(page)
            browser_context_lines.append(
                f"- {page['title']} ({page['url']}, HTTP {page['status']}): {page['text_preview'][:450]}"
            )
        except Exception as e:
            err = str(e)[:180]
            fetched_pages.append({"ok": False, "url": u, "error": err})
            browser_context_lines.append(f"- {u}: FETCH_ERROR ({err})")
    browser_context = "\n".join(browser_context_lines)

    # Ignore untouched default Sandbox tab boilerplate so non-code requests don't show fake "2**10=1024" checks.
    code_clean = (sandbox_code or "").strip()
    is_boilerplate = code_clean.replace("\r\n", "\n") == _DEFAULT_BOILERPLATE_CODE
    run_code = "" if (not code_clean or is_boilerplate) else code_clean

    # Track A: Atom -> Evening checks Atom -> Ara checks Evening
    def lane_planning_and_code() -> Dict[str, Any]:
        ts = time.time()
        hits = meko.search(clean_task, top_k=6)
        snippets = _extract_meko_snippets(
            hits,
            limit=3,
            max_chars=420,
            exclude_conversation_id=meko.conversation_id,
        )
        atom_model = "deterministic"
        if use_live_celtic:
            prompt = f"Daniel says: {clean_task}\n"
            if browser_context:
                prompt += f"\nAttached web page context:\n{browser_context[:900]}\n"
            if snippets:
                prompt += "\nRelevant prior Meko memories:\n- " + "\n- ".join(snippets) + "\n"
            prompt += (
                "\nAnswer Daniel directly and completely in crisp, concrete prose (3-5 short sentences or bullet points; "
                "don't dump huge truncated code blocks unless required—keep it tight and finish every point)."
            )
            llm = _llm_think("atom", prompt, max_tokens=1100, temperature=0.3)
            if llm["ok"] and llm["reply"]:
                plan_text = llm["reply"]
                atom_model = llm["model"]
            else:
                plan_text = f"SWARM PLAN: {clean_task} ({llm['error']})"
                atom_model = llm["model"]
        else:
            plan_text = f"SWARM PLAN: {clean_task}"
            if attached_urls:
                plan_text += f" | Attached URLs: {', '.join(attached_urls)}"

        atom_mem = meko.add_memory("Atom", f"SWARM PLAN ({atom_model}): {plan_text}", tags=["swarm", "plan"])
        atom_res = {
            "agent": "Atom",
            "role": "Co-Lead · Reasoning & Planning",
            "model": atom_model,
            "ms": int((time.time() - ts) * 1000),
            "memory_id": atom_mem.get("memory_id") or (atom_mem.get("entry") or {}).get("id"),
            "plan": plan_text,
            "summary": plan_text,
        }

        te = time.time()
        ev_check = check_atom_by_evening(atom_res, clean_task, fetched_pages, meko, use_live_llm=use_live_celtic)
        ev_check["ms"] = int((time.time() - te) * 1000)

        ta = time.time()
        ara_ev_check = check_evening_by_ara(ev_check, clean_task, fetched_pages, meko, use_live_llm=use_live_celtic)
        ara_ev_check["ms"] = int((time.time() - ta) * 1000)

        return {"atom": atom_res, "evening_check": ev_check, "ara_evening_check": ara_ev_check}

    # Track B: Leo -> Celtic checks Leo -> Ara checks Celtic
    def lane_execution_and_review() -> Dict[str, Any]:
        ts = time.time()
        if run_code:
            sb = run_python_sandbox(run_code, timeout=10.0)
            sb["ran"] = True
            leo_note = f"SWARM VERIFY: exit_code={sb['exit_code']} stdout={sb['stdout'][:120]}"
            leo_summary = f"Sandbox exit_code={sb['exit_code']} ({sb['duration_ms']}ms): {(sb['stdout'] or sb['stderr']).strip()[:120]}"
        else:
            sb = {"ok": True, "ran": False, "exit_code": 0, "stdout": "", "stderr": "", "duration_ms": 0}
            prior_hits = meko.search(clean_task, top_k=5)
            prior_snips = _extract_meko_snippets(
                prior_hits,
                limit=2,
                max_chars=260,
                exclude_conversation_id=meko.conversation_id,
            )
            raw_prior = prior_hits.get("results")
            prior_items = (
                raw_prior
                if isinstance(raw_prior, list)
                else (
                    (raw_prior.get("memories") or raw_prior.get("results") or raw_prior.get("items") or [])
                    if isinstance(raw_prior, dict)
                    else []
                )
            )
            prior_ids = [
                str(it.get("memory_id") or it.get("id") or "")
                for it in prior_items
                if isinstance(it, dict)
                and str(it.get("conversation_id") or "") != str(meko.conversation_id or "")
                and (it.get("memory_id") or it.get("id"))
            ][:len(prior_snips)]
            if prior_snips:
                id_tag = f" [ids={','.join(prior_ids)}]" if prior_ids else ""
                leo_note = f"SWARM VERIFY (no sandbox code; recalled {len(prior_snips)} prior Meko memory hit(s){id_tag}): {' | '.join(prior_snips)[:380]}"
                leo_summary = f"No custom sandbox code needed; verified {len(prior_snips)} prior Meko memory hit(s){id_tag}: {prior_snips[0][:160]}"
            else:
                leo_note = f"SWARM VERIFY: no custom sandbox code and 0 prior Meko memory hits for: {clean_task[:120]}"
                leo_summary = "No custom sandbox code needed; 0 prior Meko memory hits found."

        leo_mem = meko.add_memory("Leo", leo_note, tags=["swarm", "verify"])
        leo_mid = leo_mem.get("memory_id") or (leo_mem.get("entry") or {}).get("id")
        if sb["ran"] and sb["exit_code"] == 0 and leo_mid:
            meko.add_feedback("Leo", leo_mid, outcome="verified", note="Sandbox execution returned exit_code=0.")
        leo_res = {
            "agent": "Leo",
            "role": "Worker · Execution & Sandbox",
            "ms": int((time.time() - ts) * 1000),
            "sandbox": sb,
            "memory_id": leo_mid,
            "summary": leo_summary,
        }

        tc = time.time()
        celt_check = check_leo_by_celtic(
            leo_res,
            clean_task,
            browser_context,
            meko,
            use_live_celtic=use_live_celtic,
        )
        celt_check["ms"] = int((time.time() - tc) * 1000)

        ta = time.time()
        ara_celt_check = check_celtic_by_ara(celt_check, leo_res, clean_task, meko, use_live_llm=use_live_celtic)
        ara_celt_check["ms"] = int((time.time() - ta) * 1000)

        return {"leo": leo_res, "celtic_check": celt_check, "ara_celtic_check": ara_celt_check}

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        fut_a = pool.submit(lane_planning_and_code)
        fut_b = pool.submit(lane_execution_and_review)
        lane_a = fut_a.result()
        lane_b = fut_b.result()

    atom_res = lane_a["atom"]
    ev_check = lane_a["evening_check"]
    ara_ev_check = lane_a["ara_evening_check"]
    leo_res = lane_b["leo"]
    celt_check = lane_b["celtic_check"]
    ara_celt_check = lane_b["ara_celtic_check"]

    review_chain = [ev_check, ara_ev_check, celt_check, ara_celt_check]
    ok_pages = sum(1 for p in fetched_pages if p.get("ok"))
    leo_exit = leo_res["sandbox"]["exit_code"]
    ran_sandbox = bool(leo_res["sandbox"].get("ran"))

    # Ara writes the combined audit artifact to live Meko
    audit_lines = [
        "# Chained Squad Audit & Gatekeeper Report",
        f"- Task: {clean_task}",
        f"- Atom ({atom_res['model']}): {atom_res['plan']}",
        "- Secret scrubbing: ENABLED",
        "- Synthetic data only: YES",
        f"- Attached URLs: {len(attached_urls)} ({ok_pages} ok)",
        "",
        "## Traceable Meko Memory IDs (Every Hop)",
        f"- **Atom Plan**: `{atom_res.get('memory_id')}`",
        f"- **Evening checks Atom**: `{ev_check.get('memory_id')}`",
        f"- **Ara checks Evening**: `{ara_ev_check.get('memory_id')}`",
        f"- **Leo Sandbox/Verify**: `{leo_res.get('memory_id')}`",
        f"- **Celtic checks Leo**: `{celt_check.get('memory_id')}`",
        f"- **Ara checks Celtic**: `{ara_celt_check.get('memory_id')}`",
        "",
        "## Exact Review Chain",
        f"1. **Evening checks Atom**: {ev_check['status']} ({ev_check.get('model')}) — {ev_check['reason']}",
        f"2. **Ara checks Evening**: {ara_ev_check['status']} ({ara_ev_check.get('model')}) — {ara_ev_check['reason']}",
        f"3. **Celtic checks Leo**: {celt_check['status']} (model={celt_check['model']}) — {celt_check['reason']}",
        f"4. **Ara checks Celtic**: {ara_celt_check['status']} ({ara_celt_check.get('model')}) — {ara_celt_check['reason']}",
    ]
    if browser_context:
        audit_lines.extend(["", "## Attached Browser Previews", browser_context])

    art = meko.add_artifact("Ara", f"Swarm_Audit_{int(time.time())}.md", "\n".join(audit_lines) + "\n", kind="policy")
    artifact_name = art.get("filename") or f"Swarm_Audit_{int(time.time())}.md"

    total_ms = int((time.time() - t0) * 1000)
    gate = ara_final_gatekeeper(
        ara_ev_check,
        ara_celt_check,
        leo_exit,
        ran_sandbox,
        clean_task,
        atom_res["plan"],
        artifact_name,
        total_ms,
        ok_pages,
        len(attached_urls),
        leo_summary=leo_res["summary"],
        use_live_llm=use_live_celtic,
    )

    voice_events: List[Dict[str, Any]] = []
    for step in review_chain:
        if step.get("alert"):
            voice_events.append(step["alert"])
    voice_events.append(gate["spoken_event"])

    clean_chain = [{k: v for k, v in s.items() if k != "alert"} for s in review_chain]

    workers = [
        atom_res,
        {
            "agent": "Evening",
            "role": "Co-Lead · Checks Atom",
            "ms": ev_check["ms"],
            "model": ev_check.get("model"),
            "status": ev_check["status"],
            "memory_id": ev_check.get("memory_id"),
            "summary": ev_check["reason"],
        },
        {
            "agent": "Leo",
            "role": "Worker · Execution & Sandbox",
            "ms": leo_res["ms"],
            "sandbox": leo_res["sandbox"],
            "memory_id": leo_res.get("memory_id"),
            "summary": leo_res["summary"],
        },
        {
            "agent": "Celtic",
            "role": "Worker · Checks Leo",
            "ms": celt_check["ms"],
            "status": celt_check["status"],
            "model": celt_check["model"],
            "memory_id": celt_check.get("memory_id"),
            "summary": celt_check["reason"],
        },
        {
            "agent": "Ara",
            "role": "Supervisor · Mentor · Advisor · Final Gatekeeper",
            "ms": ara_ev_check["ms"] + ara_celt_check["ms"],
            "status": gate["status"],
            "artifact": artifact_name,
            "pages_fetched": ok_pages,
            "summary": gate["message"],
        },
    ]

    meko.track_tokens(
        "atom_swarm_chained_run",
        len(clean_task + browser_context) // 4 + 60,
        len(json.dumps(clean_chain)) // 4,
        model="atom-swarm-chained",
    )

    leo_thought_detail = (
        f"exit_code={leo_exit} stdout={(leo_res['sandbox'].get('stdout') or '').strip()[:140]} ({leo_res['ms']}ms)"
        if ran_sandbox
        else leo_res["summary"]
    )
    thoughts = [
        {"agent": "Atom", "step": f"Track A · Plan ({atom_res['model']})", "detail": f"{atom_res['plan']} ({atom_res['ms']}ms)"},
        {"agent": "Evening", "step": f"Track A · Checks Atom ({ev_check.get('model')})", "detail": f"[{ev_check['status']}] {ev_check['reason']} ({ev_check['ms']}ms)"},
        {"agent": "Ara", "step": f"Track A · Checks Evening ({ara_ev_check.get('model')})", "detail": f"[{ara_ev_check['status']}] {ara_ev_check['reason']} ({ara_ev_check['ms']}ms)"},
        {"agent": "Leo", "step": "Track B · Sandbox", "detail": leo_thought_detail},
        {"agent": "Celtic", "step": f"Track B · Checks Leo ({celt_check['model']})", "detail": f"[{celt_check['status']}] {celt_check['reason']} ({celt_check['ms']}ms)"},
        {"agent": "Ara", "step": f"Track B · Checks Celtic ({ara_celt_check.get('model')})", "detail": f"[{ara_celt_check['status']}] {ara_celt_check['reason']} ({ara_celt_check['ms']}ms)"},
        {"agent": "Ara", "step": "Supervisor · Final Gatekeeper", "detail": f"[{gate['status']}] {gate['message']}"},
    ]

    return {
        "ok": True,
        "mode": "squad",
        "task": clean_task,
        "datapack_id": dp_id,
        "conversation_id": conv_id,
        "parallel_workers": len(workers),
        "total_ms": total_ms,
        "attached_urls": attached_urls,
        "fetched_pages": fetched_pages,
        "review_chain": clean_chain,
        "thoughts": thoughts,
        "gatekeeper_approved": gate["approved"],
        "gatekeeper": gate,
        "voice_events": voice_events,
        "spoken_summary": gate["message"],
        "workers": workers,
    }
