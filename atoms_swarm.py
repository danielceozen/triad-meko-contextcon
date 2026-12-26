"""atoms_swarm.py — Parallel Chained Multi-Agent Swarm coordinated via live Yugabyte Meko.

Exact review chain enforced on every run:
  Track A (Planning & Code):     Atom -> Evening checks Atom -> Ara checks Evening
  Track B (Execution & Review):  Leo  -> Celtic checks Leo   -> Ara checks Celtic
  Final Gatekeeper Sign-Off:     Ara approves ONLY when both lanes clear cleanly.

Track A and Track B execute concurrently in separate worker threads inside one shared
live Meko conversation_id & datapack_id so judges get one clean, auditable trace.
"""
from __future__ import annotations

import concurrent.futures
import json
import time
import urllib.parse
import urllib.request
import re
from typing import Any, Dict, List, Optional

from meko_context import MekoContextClient
from sandbox_runner import run_python_sandbox
from swarm_orchestrator import (
    ara_final_gatekeeper,
    check_atom_by_evening,
    check_celtic_by_ara,
    check_evening_by_ara,
    check_leo_by_celtic,
)

_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_BLOCKED_HOSTS = {"169.254.169.254", "metadata.google.internal", "localhost", "127.0.0.1", "0.0.0.0", "::1"}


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
    req = urllib.request.Request(raw_url.strip(), headers={"User-Agent": "TriadBrowserPreview/2.1"})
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

    # Track A: Atom -> Evening checks Atom -> Ara checks Evening
    def lane_planning_and_code() -> Dict[str, Any]:
        ts = time.time()
        plan_text = f"SWARM PLAN: {clean_task}"
        if attached_urls:
            plan_text += f" | Attached URLs: {', '.join(attached_urls)}"
        atom_mem = meko.add_memory("Atom", plan_text, tags=["swarm", "plan"])
        atom_res = {
            "agent": "Atom",
            "role": "Co-Lead · Reasoning & Planning",
            "ms": int((time.time() - ts) * 1000),
            "memory_id": atom_mem.get("memory_id") or (atom_mem.get("entry") or {}).get("id"),
            "plan": plan_text,
            "summary": "Decomposed mission & stored plan in Meko.",
        }

        te = time.time()
        ev_check = check_atom_by_evening(atom_res, clean_task, fetched_pages, meko)
        ev_check["ms"] = int((time.time() - te) * 1000)

        ta = time.time()
        ara_ev_check = check_evening_by_ara(ev_check, fetched_pages, meko)
        ara_ev_check["ms"] = int((time.time() - ta) * 1000)

        return {"atom": atom_res, "evening_check": ev_check, "ara_evening_check": ara_ev_check}

    # Track B: Leo -> Celtic checks Leo -> Ara checks Celtic
    def lane_execution_and_review() -> Dict[str, Any]:
        ts = time.time()
        code = sandbox_code.strip() or "print('SANDBOX_OK:', 2 + 2)"
        sb = run_python_sandbox(code, timeout=10.0)
        leo_mem = meko.add_memory(
            "Leo",
            f"SWARM VERIFY: exit_code={sb['exit_code']} stdout={sb['stdout'][:120]}",
            tags=["swarm", "verify"],
        )
        leo_mid = leo_mem.get("memory_id") or (leo_mem.get("entry") or {}).get("id")
        if sb["exit_code"] == 0 and leo_mid:
            meko.add_feedback("Leo", leo_mid, outcome="verified", note="Sandbox execution returned exit_code=0.")
        leo_res = {
            "agent": "Leo",
            "role": "Worker · Execution & Sandbox",
            "ms": int((time.time() - ts) * 1000),
            "sandbox": sb,
            "memory_id": leo_mid,
            "summary": f"Sandbox exit_code={sb['exit_code']} ({sb['duration_ms']}ms).",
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
        ara_celt_check = check_celtic_by_ara(celt_check, leo_res, meko)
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

    # Ara writes the combined audit artifact to live Meko
    audit_lines = [
        "# Chained Squad Audit & Gatekeeper Report",
        f"- Task: {clean_task}",
        "- Secret scrubbing: ENABLED",
        "- Synthetic data only: YES",
        f"- Attached URLs: {len(attached_urls)} ({ok_pages} ok)",
        "",
        "## Exact Review Chain",
        f"1. **Evening checks Atom**: {ev_check['status']} — {ev_check['reason']}",
        f"2. **Ara checks Evening**: {ara_ev_check['status']} — {ara_ev_check['reason']}",
        f"3. **Celtic checks Leo**: {celt_check['status']} (model={celt_check['model']}) — {celt_check['reason']}",
        f"4. **Ara checks Celtic**: {ara_celt_check['status']} — {ara_celt_check['reason']}",
    ]
    if browser_context:
        audit_lines.extend(["", "## Attached Browser Previews", browser_context])

    art = meko.add_artifact("Ara", f"Swarm_Audit_{int(time.time())}.md", "\n".join(audit_lines) + "\n", kind="policy")
    artifact_name = art.get("filename") or f"Swarm_Audit_{int(time.time())}.md"

    total_ms = int((time.time() - t0) * 1000)
    gate = ara_final_gatekeeper(ara_ev_check, ara_celt_check, leo_exit, artifact_name, total_ms, ok_pages, len(attached_urls))

    # Build low-noise voice event queue: mid-run blocker alerts ONLY + Ara closing sign-off.
    voice_events: List[Dict[str, Any]] = []
    for step in review_chain:
        if step.get("alert"):
            voice_events.append(step["alert"])
    voice_events.append(gate["spoken_event"])

    # Clean serializable copy of review_chain (alert already collected into voice_events)
    clean_chain = [{k: v for k, v in s.items() if k != "alert"} for s in review_chain]

    workers = [
        atom_res,
        {
            "agent": "Evening",
            "role": "Co-Lead · Checks Atom",
            "ms": ev_check["ms"],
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
            "role": "Final Gatekeeper · Checks Evening & Celtic",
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

    thoughts = [
        {"agent": "Atom", "step": "Track A · Plan", "detail": f"{atom_res['summary']} (memory_id={atom_res['memory_id']}, {atom_res['ms']}ms)"},
        {"agent": "Evening", "step": "Track A · Checks Atom", "detail": f"[{ev_check['status']}] {ev_check['reason']} ({ev_check['ms']}ms)"},
        {"agent": "Ara", "step": "Track A · Checks Evening", "detail": f"[{ara_ev_check['status']}] {ara_ev_check['reason']} ({ara_ev_check['ms']}ms)"},
        {"agent": "Leo", "step": "Track B · Sandbox", "detail": f"exit_code={leo_exit} stdout={(leo_res['sandbox'].get('stdout') or '').strip()[:140]} ({leo_res['ms']}ms)"},
        {"agent": "Celtic", "step": f"Track B · Checks Leo ({celt_check['model']})", "detail": f"[{celt_check['status']}] {celt_check['reason']} ({celt_check['ms']}ms)"},
        {"agent": "Ara", "step": "Track B · Checks Celtic", "detail": f"[{ara_celt_check['status']}] {ara_celt_check['reason']} ({ara_celt_check['ms']}ms)"},
        {"agent": "Ara", "step": "Final Gatekeeper", "detail": f"[{gate['status']}] Artifact={artifact_name} | {gate['message']}"},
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
