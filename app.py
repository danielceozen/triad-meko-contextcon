#!/usr/bin/env python3
"""app.py — Triad + Leo + Celtic · Meko Live Studio Workbench v2.0 (ContextCon).

Zero-dependency Python web workbench (stdlib ThreadingHTTPServer) combining:
  - Live Yugabyte Meko MCP (49 real tools: memory, promotion, artifacts, tokens, self-learning)
  - MIT-licensed Jamie Pine Voicebox integration (:17493) with in-browser <audio> playback
  - Atom's Swarm (parallel 5-agent execution into one traced Meko conversation)
  - Isolated Python Code Sandbox (scrubbed env, timeout) + 2-Qubit Statevector Simulator
  - Built-in safe Browser Preview panel (http/https only, zero auth bypass)
  - Combined Tools & Skills Explorer (49 Meko + 42 Twins catalog + 10 Skills)

Run:
  python app.py
Open:
  http://127.0.0.1:8088
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import voicebox_bridge as vb
from atoms_swarm import run_swarm
from meko_context import MekoContextClient
from sandbox_runner import run_python_sandbox, simulate_2qubit_circuit
from skills_registry import load_catalog

AGENTS_CFG = json.loads((ROOT / "config" / "agents.json").read_text(encoding="utf-8"))
PORT = int(os.environ.get("TRIAD_APP_PORT", "8088"))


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


def safe_fetch_preview(raw_url: str) -> Dict[str, Any]:
    parsed = urllib.parse.urlparse(raw_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Only http:// or https:// URLs are allowed.")
    host = (parsed.hostname or "").lower()
    if host in ("169.254.169.254", "metadata.google.internal"):
        raise ValueError("Blocked metadata host.")
    req = urllib.request.Request(raw_url, headers={"User-Agent": "TriadBrowserPreview/2.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        ctype = resp.headers.get("Content-Type") or ""
        body = resp.read(120_000).decode("utf-8", errors="replace")
        title_m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
        title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else parsed.netloc
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body, flags=re.I | re.S)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()[:2500]
        return {"ok": True, "url": raw_url, "status": resp.status, "content_type": ctype, "title": title, "text_preview": text}


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Triad + Leo + Celtic · Studio Workbench v2.0</title>
<style>
  :root { --bg:#0b0f14; --card:#131922; --panel:#0f141c; --border:#273142; --fg:#e6edf3; --dim:#8b949e; --ok:#3fb950; --warn:#d29922; --err:#f85149; --accent:#58a6ff; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--fg); }
  header { padding:14px 22px; border-bottom:1px solid var(--border); display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px; background:var(--panel); }
  h1 { font-size:17px; margin:0; }
  .pills { display:flex; gap:8px; flex-wrap:wrap; }
  .pill { font-size:12px; padding:4px 10px; border-radius:999px; border:1px solid var(--border); background:var(--card); }
  .ok { border-color:var(--ok); color:var(--ok); }
  .warn { border-color:var(--warn); color:var(--warn); }
  .err { border-color:var(--err); color:var(--err); }
  nav { display:flex; gap:6px; padding:10px 22px; border-bottom:1px solid var(--border); background:var(--panel); flex-wrap:wrap; }
  nav button.active { background:#1f6feb; border-color:#388bfd; color:#fff; font-weight:600; }
  main { max-width:1240px; margin:0 auto; padding:18px; }
  section.tab { display:none; }
  section.tab.active { display:grid; gap:14px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:12px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:14px; }
  .card h2 { font-size:14px; margin:0 0 6px; display:flex; justify-content:space-between; align-items:center; }
  .role { font-size:12px; color:var(--dim); margin-bottom:8px; }
  .uuid { font-family:ui-monospace,Consolas,monospace; font-size:11px; color:var(--dim); word-break:break-all; margin-bottom:10px; }
  button { background:#1c2431; color:var(--fg); border:1px solid var(--border); border-radius:6px; padding:7px 12px; font-size:13px; cursor:pointer; }
  button:hover { border-color:var(--accent); }
  button.primary { background:#1f6feb; border-color:#388bfd; color:#fff; font-weight:600; }
  input, textarea { width:100%; background:#0b0f14; color:var(--fg); border:1px solid var(--border); border-radius:6px; padding:9px 11px; font-size:13px; font-family:inherit; }
  textarea { font-family:ui-monospace,Consolas,monospace; min-height:130px; }
  .row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-top:10px; }
  pre { background:#0b0f14; border:1px solid var(--border); border-radius:8px; padding:12px; font-size:12px; overflow:auto; max-height:360px; white-space:pre-wrap; margin:10px 0 0; }
  audio { width:100%; margin-top:8px; height:34px; }
  .chips { display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; }
  .chip { font-size:11px; background:#0b0f14; border:1px solid var(--border); padding:3px 8px; border-radius:6px; color:var(--fg); }
  iframe { width:100%; height:360px; border:1px solid var(--border); border-radius:8px; background:#fff; margin-top:10px; }
</style>
</head>
<body>
<header>
  <h1>Triad + Leo + Celtic · Live Studio Workbench v2.0</h1>
  <div class="pills" id="statusPills"><span class="pill">Checking live services...</span></div>
</header>
<nav id="tabs">
  <button class="active" data-tab="squad">Squad & Voices</button>
  <button data-tab="swarm">Atom's Swarm (5x)</button>
  <button data-tab="sandbox">Code & Quantum Sandbox</button>
  <button data-tab="browser">Built-in Browser</button>
  <button data-tab="meko">Live Meko Memory</button>
  <button data-tab="catalog">Tools & Skills</button>
</nav>
<main>
  <section class="tab active" id="tab-squad">
    <div class="grid" id="agentGrid"></div>
    <div class="card">
      <h2>Live Voicebox Playback (MIT License · 30.000s Exact Clones)</h2>
      <div class="role">Click "Speak Live" on any agent above — audio renders via Voicebox and plays right here.</div>
      <audio id="voicePlayer" controls></audio>
      <pre id="voiceOut">Ready.</pre>
    </div>
  </section>

  <section class="tab" id="tab-swarm">
    <div class="card">
      <h2>Atom's Parallel Swarm (5 Concurrent Agents → One Live Meko Conversation)</h2>
      <input id="swarmTask" value="Verify prompt pass_through, secret scrubbing, and sandbox isolation." />
      <div class="row">
        <button class="primary" onclick="runSwarm()">Launch 5-Agent Swarm (Live Meko)</button>
        <label style="font-size:13px;color:var(--dim)"><input type="checkbox" id="swarmCeltic" /> Call live Celtic (XAI_API_KEY)</label>
      </div>
      <pre id="swarmOut">Idle. Executes Atom, Evening, Ara, Leo (sandbox), and Celtic concurrently.</pre>
    </div>
  </section>

  <section class="tab" id="tab-sandbox">
    <div class="grid">
      <div class="card">
        <h2>Isolated Python Code Sandbox</h2>
        <div class="role">Runs in a fresh temp dir with scrubbed env (NO API keys or MONGO_URI exposed).</div>
        <textarea id="sbCode">print("Hello from isolated sandbox!")
print("2 ** 10 =", 2 ** 10)</textarea>
        <div class="row"><button class="primary" onclick="runSandbox()">Run Code</button></div>
        <pre id="sbOut">Ready.</pre>
      </div>
      <div class="card">
        <h2>2-Qubit Quantum Statevector Simulator</h2>
        <div class="role">Real complex linear algebra (H, X, CNOT). Default: Bell state |Φ+&gt; = (|00&gt;+|11&gt;)/√2.</div>
        <textarea id="qGates">[
  {"gate": "H", "target": 0},
  {"gate": "CNOT", "control": 0, "target": 1}
]</textarea>
        <div class="row"><button class="primary" onclick="runQuantum()">Simulate Circuit</button></div>
        <pre id="qOut">Ready.</pre>
      </div>
    </div>
  </section>

  <section class="tab" id="tab-browser">
    <div class="card">
      <h2>Built-in Safe Browser Interface</h2>
      <div class="row">
        <input id="browserUrl" value="https://mekodata.ai/" style="flex:1" />
        <button class="primary" onclick="fetchPage()">Fetch Preview</button>
        <button onclick="loadIframe()">Load in Sandboxed Frame</button>
      </div>
      <pre id="browserOut">Enter an http(s) URL to inspect text or load inside the sandboxed frame below.</pre>
      <iframe id="browserFrame" sandbox="allow-scripts allow-same-origin" title="Built-in Browser Preview"></iframe>
    </div>
  </section>

  <section class="tab" id="tab-meko">
    <div class="grid">
      <div class="card">
        <h2>Search Live Meko</h2>
        <input id="searchQ" placeholder="pass_through, verified, standard..." />
        <div class="row"><button class="primary" onclick="searchMeko()">Search</button></div>
      </div>
      <div class="card">
        <h2>Save to Live Meko (Auto-Scrubbed)</h2>
        <input id="memText" placeholder="Decision, standard, or fix" />
        <div class="row"><button class="primary" onclick="addMem()">Save</button></div>
      </div>
    </div>
    <div class="card">
      <div class="row" style="margin-top:0">
        <button onclick="mekoSelfLearning()">Self-Learning Status</button>
        <button onclick="listMekoTools()">List Live Meko Tools (49)</button>
        <button onclick="refreshStatus()">Refresh Services</button>
      </div>
      <pre id="mekoOut">Ready.</pre>
    </div>
  </section>

  <section class="tab" id="tab-catalog">
    <div class="card">
      <h2>Combined Skills (<span id="skillsCnt">0</span>)</h2>
      <div id="skillsList" class="grid"></div>
    </div>
    <div class="card">
      <h2>Twins Tool Catalog (<span id="twinsCnt">0</span> modules)</h2>
      <div id="twinsList" class="chips"></div>
    </div>
  </section>
</main>
<script>
document.querySelectorAll('#tabs button').forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll('#tabs button').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('section.tab').forEach(s => s.classList.remove('active'));
    btn.classList.add('active');
    document.getElementById('tab-' + btn.dataset.tab).classList.add('active');
  };
});
const fmt = o => typeof o === 'string' ? o : JSON.stringify(o, null, 2);

async function refreshStatus() {
  const st = await (await fetch('/api/status')).json();
  document.getElementById('statusPills').innerHTML =
    `<span class="pill ${st.meko.configured?'ok':'warn'}">Meko: ${st.meko.configured?'LIVE':'NEEDS KEY'}</span>` +
    `<span class="pill ${st.voicebox.up?'ok':'err'}">Voicebox: ${st.voicebox.up?st.voicebox.profiles.length+' voices / '+st.voicebox.bindings_count+' binds':'OFFLINE'}</span>` +
    `<span class="pill ${st.xai_key_set?'ok':'warn'}">Celtic XAI: ${st.xai_key_set?'SET':'UNSET'}</span>` +
    `<span class="pill">Engine: ${(st.voicebox.loaded_models||[]).join(', ')||'none'}</span>` +
    `<span class="pill ok">Skills: ${st.catalog.skills_count} · Twins Tools: ${st.catalog.twins_tools_count}</span>`;

  const vbMap = {};
  (st.voicebox.profiles||[]).forEach(p => vbMap[(p.name||'').trim().toLowerCase()] = p);
  document.getElementById('agentGrid').innerHTML = Object.entries(st.agents).map(([k, a]) => {
    const vp = vbMap[k] || vbMap[(a.voicebox_client_id||'').trim().toLowerCase()];
    return `<div class="card"><h2><span>${a.display_name}</span><span class="pill ${vp?'ok':'warn'}">${vp?'BOUND':'UNBOUND'}</span></h2>` +
      `<div class="role">${a.role}</div><div class="uuid">${vp?vp.id:'missing'}</div>` +
      `<button onclick="speakTest('${k}','${a.display_name}')">Speak Live</button></div>`;
  }).join('');

  document.getElementById('skillsCnt').textContent = st.catalog.skills_count;
  document.getElementById('skillsList').innerHTML = st.catalog.skills.map(s =>
    `<div class="card" style="padding:10px"><h2><span>${s.id}</span><span class="pill">${s.owner}</span></h2><div class="role" style="margin:0">${s.summary}</div></div>`
  ).join('');
  document.getElementById('twinsCnt').textContent = st.catalog.twins_tools_count;
  document.getElementById('twinsList').innerHTML = st.catalog.twins_tools.map(t => `<span class="chip">${t}.py</span>`).join('');
}

async function speakTest(agent, label) {
  const out = document.getElementById('voiceOut');
  out.textContent = `Generating live ${label} speech via Voicebox (waiting for audio)...`;
  const r = await (await fetch('/api/speak', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({agent, text:`${label} online and connected to live Yugabyte Meko.`, wait:true}) })).json();
  out.textContent = fmt(r);
  if (r.audio_url && r.ok) { const pl = document.getElementById('voicePlayer'); pl.src = r.audio_url + '?t=' + Date.now(); pl.play().catch(()=>{}); }
}

async function runSwarm() {
  const out = document.getElementById('swarmOut'); out.textContent = 'Running 5 concurrent workers against live Meko...';
  const task = document.getElementById('swarmTask').value;
  const use_live_celtic = document.getElementById('swarmCeltic').checked;
  const sandbox_code = document.getElementById('sbCode').value;
  out.textContent = fmt(await (await fetch('/api/swarm', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({task, use_live_celtic, sandbox_code}) })).json());
}

async function runSandbox() {
  const code = document.getElementById('sbCode').value;
  document.getElementById('sbOut').textContent = fmt(await (await fetch('/api/sandbox/python', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({code}) })).json());
}

async function runQuantum() {
  const out = document.getElementById('qOut');
  try {
    const gates = JSON.parse(document.getElementById('qGates').value);
    out.textContent = fmt(await (await fetch('/api/sandbox/quantum', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({gates}) })).json());
  } catch (e) { out.textContent = 'JSON error: ' + e; }
}

async function fetchPage() {
  const url = document.getElementById('browserUrl').value.trim();
  document.getElementById('browserOut').textContent = 'Fetching preview...';
  document.getElementById('browserOut').textContent = fmt(await (await fetch('/api/browser/fetch', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({url}) })).json());
}
function loadIframe() { document.getElementById('browserFrame').src = document.getElementById('browserUrl').value.trim(); }

async function searchMeko() {
  const query = document.getElementById('searchQ').value.trim();
  document.getElementById('mekoOut').textContent = fmt(await (await fetch('/api/meko/search', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({query}) })).json());
}
async function addMem() {
  const text = document.getElementById('memText').value.trim();
  document.getElementById('mekoOut').textContent = fmt(await (await fetch('/api/meko/add', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({agent:'Daniel', text}) })).json());
}
async function mekoSelfLearning() {
  document.getElementById('mekoOut').textContent = fmt(await (await fetch('/api/meko/selflearning')).json());
}
async function listMekoTools() {
  const r = await (await fetch('/api/meko/tools')).json();
  const names = (r.tools && r.tools.tools) ? r.tools.tools.map(t => t.name) : r;
  document.getElementById('mekoOut').textContent = fmt(Array.isArray(names) ? {count: names.length, tools: names} : names);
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
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self._send(200, HTML_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == "/api/status":
            self._json({
                "ok": True,
                "meko": meko_status(),
                "voicebox": vb.status(),
                "xai_key_set": bool(os.environ.get("XAI_API_KEY", "").strip()),
                "agents": AGENTS_CFG["agents"],
                "catalog": load_catalog(),
            })
            return
        if path.startswith("/api/voicebox/audio/"):
            gid = path.rsplit("/", 1)[-1]
            try:
                audio, ctype = vb.fetch_audio_bytes(gid)
                self._send(200, audio, ctype)
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 404)
            return
        if path == "/api/meko/tools":
            try:
                self._json({"ok": True, "tools": MekoContextClient(datapack=AGENTS_CFG["meko_datapack"]).list_tools()})
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 502)
            return
        if path == "/api/meko/selflearning":
            try:
                self._json({"ok": True, "status": MekoContextClient(datapack=AGENTS_CFG["meko_datapack"]).selflearning_status()})
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 502)
            return
        self._json({"ok": False, "error": "Not found"}, 404)

    def do_POST(self) -> None:
        try:
            body = self._read_json()
            if self.path == "/api/speak":
                key = str(body.get("agent") or "atom")
                cid = AGENTS_CFG["agents"].get(key, {}).get("voicebox_client_id", key)
                self._json(vb.generate_speech(key, str(body.get("text") or "Ready."), client_id=cid, wait=bool(body.get("wait", False))))
                return
            if self.path == "/api/swarm":
                meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])
                self._json(run_swarm(str(body.get("task") or ""), meko, use_live_celtic=bool(body.get("use_live_celtic")), sandbox_code=str(body.get("sandbox_code") or "")))
                return
            if self.path == "/api/sandbox/python":
                self._json(run_python_sandbox(str(body.get("code") or "")))
                return
            if self.path == "/api/sandbox/quantum":
                self._json(simulate_2qubit_circuit(body.get("gates")))
                return
            if self.path == "/api/browser/fetch":
                self._json(safe_fetch_preview(str(body.get("url") or "")))
                return
            if self.path == "/api/meko/search":
                self._json({"ok": True, **MekoContextClient(datapack=AGENTS_CFG["meko_datapack"]).search(str(body.get("query") or ""), top_k=5)})
                return
            if self.path == "/api/meko/add":
                self._json({"ok": True, **MekoContextClient(datapack=AGENTS_CFG["meko_datapack"]).add_memory(str(body.get("agent") or "Daniel"), str(body.get("text") or ""), tags=["ui"])})
                return
            self._json({"ok": False, "error": "Not found"}, 404)
        except Exception as e:
            self._json({"ok": False, "error": str(e)}, 500)


def main() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Triad + Leo + Celtic Studio Workbench v2.0 running at http://127.0.0.1:{PORT}")
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
