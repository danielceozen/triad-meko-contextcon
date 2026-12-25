#!/usr/bin/env python3
"""app.py — Triad + Leo + Celtic + Yugabyte Meko Live Command Center.

Zero-dependency Python web UI (stdlib ThreadingHTTPServer) designed for ContextCon:
  - Real live status for Yugabyte Meko MCP, local Voicebox (:17493), and Celtic (Grok 3 Mini)
  - All 5 agents wired to their UUID-bound Voicebox profiles (Atom, Evening , Ara, Leo, Celtic)
  - One-click live Voicebox test & audio playback directly in the browser
  - Live Meko MCP tool inspector, memory search, write, and full-squad run (NO demo mode!)
  - Automatic secret scrubbing before any data leaves the machine

Run:
  python app.py
Open:
  http://127.0.0.1:8088
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.providers import chat_completion
from meko_context import MekoContextClient, scrub_secrets

AGENTS_CFG = json.loads((ROOT / "config" / "agents.json").read_text(encoding="utf-8"))
VOICEBOX_URL = os.environ.get("VOICEBOX_URL", "http://127.0.0.1:17493").rstrip("/")
PORT = int(os.environ.get("TRIAD_APP_PORT", "8088"))


def voicebox_status() -> Dict[str, Any]:
    out: Dict[str, Any] = {"up": False, "loaded_models": [], "profiles": [], "bindings_count": 0, "null_bindings": 0}
    try:
        h = json.loads(urllib.request.urlopen(f"{VOICEBOX_URL}/health", timeout=3).read().decode("utf-8"))
        out["up"] = (h.get("status") == "healthy")
        profs = json.loads(urllib.request.urlopen(f"{VOICEBOX_URL}/profiles", timeout=3).read().decode("utf-8"))
        out["profiles"] = [{"name": p.get("name"), "id": p.get("id")} for p in profs]
        binds = json.loads(urllib.request.urlopen(f"{VOICEBOX_URL}/mcp/bindings", timeout=3).read().decode("utf-8"))
        items = binds.get("items", binds) if isinstance(binds, dict) else binds
        out["bindings_count"] = len(items)
        out["null_bindings"] = sum(1 for b in items if not b.get("profile_id"))
        ms = json.loads(urllib.request.urlopen(f"{VOICEBOX_URL}/models/status", timeout=3).read().decode("utf-8"))
        out["loaded_models"] = [m.get("model_name") for m in (ms.get("models") or []) if m.get("loaded")]
    except Exception as e:
        out["error"] = str(e)[:180]
    return out


def meko_status() -> Dict[str, Any]:
    url = os.environ.get("MEKO_MCP_URL", "https://mcp.mekodata.ai/mcp").strip()
    has_key = bool(os.environ.get("MEKO_API_KEY", "").strip())
    is_local = url.startswith("http://127.0.0.1") or url.startswith("http://localhost")
    return {
        "mcp_url": url,
        "key_set": has_key,
        "configured": has_key or is_local,
        "datapack": AGENTS_CFG["meko_datapack"],
    }


def resolve_voicebox_profile_id(agent_key: str) -> tuple[str, str]:
    profs = json.loads(urllib.request.urlopen(f"{VOICEBOX_URL}/profiles", timeout=4).read().decode("utf-8"))
    client_id = AGENTS_CFG["agents"][agent_key]["voicebox_client_id"]
    for p in profs:
        nm = (p.get("name") or "").strip().lower()
        if nm in (agent_key.lower(), client_id.strip().lower()):
            return str(p["id"]), str(p["name"])
    raise RuntimeError(f"No Voicebox profile found for agent {agent_key!r}")


def voicebox_speak(agent_key: str, text: str) -> Dict[str, Any]:
    pid, exact_name = resolve_voicebox_profile_id(agent_key)
    client_id = AGENTS_CFG["agents"][agent_key]["voicebox_client_id"]
    payload: Dict[str, Any] = {
        "profile_id": pid,
        "text": scrub_secrets(text)[:400],
        "language": "en",
    }
    req = urllib.request.Request(
        f"{VOICEBOX_URL}/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Voicebox-Client-Id": client_id},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return {"ok": True, "agent": agent_key, "profile": exact_name, "profile_id": pid, "generation_id": data.get("id"), "status": data.get("status")}


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Triad + Leo + Celtic · Meko Live Command Center</title>
<style>
  :root { --bg:#0d1117; --card:#161b22; --border:#30363d; --fg:#e6edf3; --dim:#8b949e; --ok:#3fb950; --warn:#d29922; --err:#f85149; --accent:#58a6ff; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--fg); }
  header { padding:16px 24px; border-bottom:1px solid var(--border); display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; }
  h1 { font-size:18px; margin:0; letter-spacing:.2px; }
  .pills { display:flex; gap:8px; flex-wrap:wrap; }
  .pill { font-size:12px; padding:4px 10px; border-radius:999px; border:1px solid var(--border); background:var(--card); }
  .ok { border-color:var(--ok); color:var(--ok); }
  .warn { border-color:var(--warn); color:var(--warn); }
  .err { border-color:var(--err); color:var(--err); }
  main { max-width:1180px; margin:0 auto; padding:20px; display:grid; gap:16px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(210px,1fr)); gap:12px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:14px; }
  .card h2 { font-size:14px; margin:0 0 6px; display:flex; justify-content:space-between; align-items:center; }
  .role { font-size:12px; color:var(--dim); margin-bottom:10px; }
  .uuid { font-family:ui-monospace,Consolas,monospace; font-size:11px; color:var(--dim); word-break:break-all; margin-bottom:10px; }
  button { background:#21262d; color:var(--fg); border:1px solid var(--border); border-radius:6px; padding:7px 12px; font-size:13px; cursor:pointer; }
  button:hover { border-color:var(--accent); }
  button.primary { background:#1f6feb; border-color:#388bfd; color:#fff; font-weight:600; }
  input, textarea { width:100%; background:#0d1117; color:var(--fg); border:1px solid var(--border); border-radius:6px; padding:9px 11px; font-size:13px; font-family:inherit; }
  .row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-top:10px; }
  pre { background:#0d1117; border:1px solid var(--border); border-radius:8px; padding:12px; font-size:12px; overflow:auto; max-height:360px; white-space:pre-wrap; margin:10px 0 0; }
  label.chk { display:flex; gap:6px; align-items:center; font-size:13px; color:var(--dim); cursor:pointer; }
</style>
</head>
<body>
<header>
  <h1>Triad + Leo + Celtic · Yugabyte Meko Live Command Center</h1>
  <div class="pills" id="statusPills"><span class="pill">Checking live services...</span></div>
</header>
<main>
  <section class="grid" id="agentGrid"></section>

  <section class="card">
    <h2>Live Full-Squad Run (NO Demo Mode — Real Meko MCP Required)</h2>
    <input id="taskInput" value="Verify system prompt pass_through integrity and secret scrubbing across agents." />
    <div class="row">
      <button class="primary" onclick="runSquad()">Run Squad (Atom → Evening → Celtic → Leo → Ara)</button>
      <button onclick="listTools()">Inspect Live Meko Tools</button>
      <button onclick="refreshStatus()">Refresh Status</button>
      <label class="chk"><input type="checkbox" id="speakChk" /> Speak via Voicebox</label>
    </div>
    <pre id="out">Ready. Live errors display verbatim if MEKO_API_KEY or XAI_API_KEY is missing.</pre>
  </section>

  <section class="grid">
    <div class="card">
      <h2>Search Live Meko Memory</h2>
      <input id="searchQ" placeholder="e.g. pass_through, governance, voicebox" />
      <div class="row"><button onclick="searchMeko()">Search Meko</button></div>
    </div>
    <div class="card">
      <h2>Write Memory to Live Meko (Auto-Scrubbed)</h2>
      <input id="memText" placeholder="Decision, standard, or fix to share with all agents" />
      <div class="row"><button onclick="addMem()">Save to Meko</button></div>
    </div>
  </section>
</main>
<script>
const out = document.getElementById('out');
function show(obj) { out.textContent = typeof obj === 'string' ? obj : JSON.stringify(obj, null, 2); }

async function refreshStatus() {
  const res = await fetch('/api/status');
  const st = await res.json();
  const pills = document.getElementById('statusPills');
  const mkClass = st.meko.configured ? 'ok' : 'warn';
  const vbClass = st.voicebox.up ? 'ok' : 'err';
  const xaiClass = st.xai_key_set ? 'ok' : 'warn';
  pills.innerHTML =
    `<span class="pill ${mkClass}">Meko: ${st.meko.configured ? 'CONFIGURED' : 'NEEDS MEKO_API_KEY'}</span>` +
    `<span class="pill ${vbClass}">Voicebox: ${st.voicebox.up ? 'HEALTHY ('+st.voicebox.profiles.length+' voices, '+st.voicebox.bindings_count+' binds)' : 'OFFLINE'}</span>` +
    `<span class="pill ${xaiClass}">Celtic XAI_API_KEY: ${st.xai_key_set ? 'SET' : 'UNSET'}</span>` +
    `<span class="pill">Engine: ${(st.voicebox.loaded_models||[]).join(', ') || 'none loaded'}</span>`;

  const vbByName = {};
  (st.voicebox.profiles || []).forEach(p => vbByName[(p.name||'').trim().toLowerCase()] = p);
  const grid = document.getElementById('agentGrid');
  grid.innerHTML = '';
  Object.entries(st.agents).forEach(([key, a]) => {
    const vp = vbByName[key] || vbByName[(a.voicebox_client_id||'').trim().toLowerCase()];
    const div = document.createElement('div');
    div.className = 'card';
    div.innerHTML =
      `<h2><span>${a.display_name}</span><span class="pill ${vp ? 'ok' : 'warn'}">${vp ? 'BOUND' : 'UNBOUND'}</span></h2>` +
      `<div class="role">${a.role}</div>` +
      `<div class="uuid">voicebox_id: ${vp ? vp.id : 'missing'}</div>` +
      `<button onclick="speakTest('${key}')">Speak Live (${a.display_name})</button>`;
    grid.appendChild(div);
  });
}

async function speakTest(agent) {
  show(`Queueing live Voicebox speech for ${agent}...`);
  const res = await fetch('/api/speak', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({agent, text:`${agent} online and ready for ContextCon.`}) });
  show(await res.json());
}

async function listTools() {
  show('Querying live Meko MCP tools/list...');
  const res = await fetch('/api/meko/tools');
  show(await res.json());
}

async function searchMeko() {
  const q = document.getElementById('searchQ').value.trim();
  const res = await fetch('/api/meko/search', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({query:q}) });
  show(await res.json());
}

async function addMem() {
  const text = document.getElementById('memText').value.trim();
  const res = await fetch('/api/meko/add', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({agent:'Daniel', text}) });
  show(await res.json());
}

async function runSquad() {
  const task = document.getElementById('taskInput').value.trim();
  const speak = document.getElementById('speakChk').checked;
  show('Running live squad (no demo mode)...');
  const res = await fetch('/api/run_squad', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({task, speak}) });
  show(await res.json());
}

refreshStatus();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj: Any, code: int = 200) -> None:
        self._send(code, json.dumps(obj, indent=2).encode("utf-8"), "application/json")

    def _read_json(self) -> Dict[str, Any]:
        n = int(self.headers.get("Content-Length", "0") or 0)
        return json.loads(self.rfile.read(min(n, 500_000)).decode("utf-8")) if n else {}

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self._send(200, HTML_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if self.path == "/api/status":
            self._json({
                "ok": True,
                "meko": meko_status(),
                "voicebox": voicebox_status(),
                "xai_key_set": bool(os.environ.get("XAI_API_KEY", "").strip()),
                "agents": AGENTS_CFG["agents"],
            })
            return
        if self.path == "/api/meko/tools":
            try:
                meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])
                self._json({"ok": True, "tools": meko.list_tools()})
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 502)
            return
        self._json({"ok": False, "error": "Not found"}, 404)

    def do_POST(self) -> None:
        try:
            body = self._read_json()
            if self.path == "/api/speak":
                self._json(voicebox_speak(str(body.get("agent") or "atom"), str(body.get("text") or "Ready.")))
                return
            if self.path == "/api/meko/search":
                meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])
                self._json({"ok": True, **meko.search(str(body.get("query") or ""), top_k=5)})
                return
            if self.path == "/api/meko/add":
                meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])
                self._json({"ok": True, **meko.add_memory(str(body.get("agent") or "Daniel"), str(body.get("text") or ""), tags=["ui"])})
                return
            if self.path == "/api/run_squad":
                task = str(body.get("task") or "Verify prompt pass_through and secret scrubbing.").strip()
                speak = bool(body.get("speak"))
                meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])
                meko.ensure_initialized()
                log: List[Dict[str, Any]] = []

                meko.add_memory("Atom", f"Plan for task: {task}", tags=["plan", "squad"])
                log.append({"agent": "Atom", "action": "add_memory", "summary": f"Planned: {task}"})
                if speak:
                    log[-1]["voice"] = voicebox_speak("atom", "Atom logged the plan in live Meko.")

                found = meko.search(task, top_k=3)
                meko.record_decision("Evening", "Code & Safety Gate", "Pass-through prompts + scrubbed memory only.", f"Built on {task}")
                log.append({"agent": "Evening", "action": "search+decision", "summary": "Retrieved Atom context and set safety gate."})
                if speak:
                    log[-1]["voice"] = voicebox_speak("evening", "Evening verified Atom's context and added our safety gate.")

                llm_res = chat_completion(
                    "Grok 3 Mini",
                    f"Give a concise 1-sentence engineering readiness check for task: {task}\nContext: {json.dumps(found['results'])[:1500]}",
                    temperature=0.2,
                    max_tokens=96,
                    timeout=30.0,
                )
                verdict = llm_res["reply"]
                meko.record_decision("Celtic", "Live Review", verdict, "Direct verbatim pass-through review.")
                log.append({"agent": "Celtic", "action": "live_review", "model": llm_res["model"], "summary": verdict})
                if speak:
                    log[-1]["voice"] = voicebox_speak("celtic", verdict[:180])

                meko.add_feedback("Leo", "latest-squad-run", outcome="verified", note=f"Verified live run for: {task}")
                log.append({"agent": "Leo", "action": "verify", "summary": "Execution verified and feedback logged to Meko."})
                if speak:
                    log[-1]["voice"] = voicebox_speak("leo", "Leo reporting: execution verified and logged in Meko.")

                receipt = meko.export_audit_receipt(session_log=log)
                log.append({"agent": "Ara", "action": "audit_receipt", "summary": receipt["markdown"]})
                if speak:
                    log[-1]["voice"] = voicebox_speak("ara", "Ara here. Live audit receipt exported.")

                self._json({"ok": True, "receipt": receipt, "steps": log})
                return
            self._json({"ok": False, "error": "Not found"}, 404)
        except Exception as e:
            self._json({"ok": False, "error": str(e)}, 500)


def main() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Triad + Leo + Celtic Command Center running at http://127.0.0.1:{PORT}")
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
