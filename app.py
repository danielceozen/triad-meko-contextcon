#!/usr/bin/env python3
"""app.py — Triad + Leo + Celtic · Meko Live Studio Workbench v2.1 (ContextCon).

Zero-dependency Python web workbench (stdlib ThreadingHTTPServer) combining:
  - Live Yugabyte Meko MCP (49 real tools: memory, promotion, artifacts, tokens, self-learning)
  - MIT-licensed Jamie Pine Voicebox integration (:17493, chatterbox_turbo + local Whisper STT)
  - Parallel Chained Swarm (one shared live Meko conversation):
      Track A: Atom  -> Evening checks Atom -> Ara checks Evening
      Track B: Leo   -> Celtic checks Leo   -> Ara checks Celtic
      Gate:    Ara Final Gatekeeper sign-off across BOTH lanes
  - Direct wake-word addressing ("Hey Evening", "Hey Atom", etc.) & sequential 5-voice Headcount
  - Isolated Python Code Sandbox (scrubbed env, timeout) + 2-Qubit Statevector Simulator
  - Built-in safe Browser Preview + Electron docked side-browser bridge
  - Combined Tools & Skills Explorer (49 Meko + 42 Twins catalog + 11 Skills)

Run:
  python app.py
Open:
  http://127.0.0.1:8088
"""
from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import voicebox_bridge as vb
from atoms_swarm import extract_urls, run_swarm, safe_fetch_preview
from meko_context import MekoContextClient
from sandbox_runner import run_python_sandbox, simulate_2qubit_circuit
from skills_registry import load_catalog
from swarm_orchestrator import build_headcount, handle_direct_command, parse_command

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


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Triad + Leo + Celtic · Studio Workbench v2.1</title>
<style>
  :root { --bg:#0b0f14; --card:#131922; --panel:#0f141c; --border:#273142; --fg:#e6edf3; --dim:#8b949e; --ok:#3fb950; --warn:#d29922; --err:#f85149; --accent:#58a6ff; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--fg); }
  header { padding:12px 18px; border-bottom:1px solid var(--border); display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; background:var(--panel); }
  h1 { font-size:16px; margin:0; }
  .pills { display:flex; gap:6px; flex-wrap:wrap; }
  .pill { font-size:11px; padding:3px 9px; border-radius:999px; border:1px solid var(--border); background:var(--card); }
  .ok { border-color:var(--ok); color:var(--ok); }
  .warn { border-color:var(--warn); color:var(--warn); }
  .err { border-color:var(--err); color:var(--err); }
  nav { display:flex; gap:6px; padding:9px 18px; border-bottom:1px solid var(--border); background:var(--panel); flex-wrap:wrap; }
  nav button.active { background:#1f6feb; border-color:#388bfd; color:#fff; font-weight:600; }
  main { max-width:1240px; margin:0 auto; padding:14px 18px; }
  section.tab { display:none; }
  section.tab.active { display:grid; gap:12px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(210px,1fr)); gap:10px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:10px; padding:13px; }
  .card h2 { font-size:14px; margin:0 0 6px; display:flex; justify-content:space-between; align-items:center; gap:8px; }
  .role { font-size:12px; color:var(--dim); margin-bottom:7px; line-height:1.35; }
  .uuid { font-family:ui-monospace,Consolas,monospace; font-size:11px; color:var(--dim); word-break:break-all; margin-bottom:8px; }
  button { background:#1c2431; color:var(--fg); border:1px solid var(--border); border-radius:6px; padding:7px 11px; font-size:12.5px; cursor:pointer; }
  button:hover { border-color:var(--accent); }
  button.primary { background:#1f6feb; border-color:#388bfd; color:#fff; font-weight:600; }
  button.listening { background:#b62324; border-color:#f85149; color:#fff; font-weight:600; }
  input, textarea, select { width:100%; background:#0b0f14; color:var(--fg); border:1px solid var(--border); border-radius:6px; padding:8px 10px; font-size:13px; font-family:inherit; }
  textarea { font-family:ui-monospace,Consolas,monospace; min-height:110px; }
  .row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-top:9px; }
  pre { background:#0b0f14; border:1px solid var(--border); border-radius:8px; padding:11px; font-size:11.5px; overflow:auto; max-height:340px; white-space:pre-wrap; margin:9px 0 0; }
  audio { width:100%; margin-top:8px; height:34px; }
  .chips { display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; }
  .chip { font-size:11px; background:#0b0f14; border:1px solid var(--border); padding:3px 8px; border-radius:6px; color:var(--fg); }
  iframe { width:100%; height:360px; border:1px solid var(--border); border-radius:8px; background:#fff; margin-top:9px; }
  .chain-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:8px; margin-top:9px; }
  .chain-step { background:#0b0f14; border:1px solid var(--border); border-radius:8px; padding:9px 10px; font-size:12px; }
  .chain-step.pass { border-color:var(--ok); }
  .chain-step.hold { border-color:var(--err); }
</style>
</head>
<body>
<header>
  <h1>Triad + Leo + Celtic · Studio Workbench v2.1</h1>
  <div class="pills" id="statusPills"><span class="pill">Checking live services...</span></div>
</header>
<nav id="tabs">
  <button class="active" data-tab="squad">Squad & Voices</button>
  <button data-tab="swarm">Review Chain Swarm</button>
  <button data-tab="sandbox">Code & Quantum Sandbox</button>
  <button data-tab="browser">Built-in Browser</button>
  <button data-tab="meko">Live Meko Memory</button>
  <button data-tab="catalog">Tools & Skills</button>
</nav>
<main>
  <div class="card" id="commandBar" style="margin-bottom:12px;border-color:#1f6feb">
    <h2>
      <span>Continuous Voice / Command Bar · Exact Review Chain</span>
      <span class="pill ok" id="micState">Mic ready</span>
    </h2>
    <div class="role">
      Click <b>Speak Task</b> once — keeps listening until you click Stop (auto-restarts in Chrome, local Whisper in desktop app).
      Say <b>"headcount"</b> for all 5 voices, <b>"Hey Evening..."</b> / <b>"Hey Atom..."</b> to talk directly, or give any task/URL to run:
      <b>Evening checks Atom → Ara checks Evening</b> &nbsp;|&nbsp; <b>Celtic checks Leo → Ara checks Celtic</b> → <b>Ara Gatekeeper</b>.
    </div>
    <textarea id="swarmTask" style="min-height:66px;font-family:inherit" placeholder="Speak or paste a command... e.g. 'headcount' | 'Hey Evening, what did we decide?' | 'Check https://mekodata.ai/ and verify sandbox isolation.'"></textarea>
    <div class="row">
      <input id="attachedUrls" placeholder="Attached browser URL(s), comma-separated (links in task auto-attach & open in side browser)" style="flex:1;min-width:220px" />
    </div>
    <div class="row">
      <button id="micBtn" onclick="toggleMic()">Speak Task</button>
      <button onclick="pasteTask()">Paste</button>
      <button class="primary" onclick="runSmartCommand()">Run Command</button>
      <button onclick="runHeadcount()">Headcount (5 Voices)</button>
      <button id="sideToggleBtn" style="display:none" onclick="toggleSideBrowser()">Toggle Side Browser</button>
      <label style="font-size:12px;color:var(--dim)"><input type="checkbox" id="swarmCeltic" checked style="width:auto" /> Live Celtic (Grok 3 Mini)</label>
      <label style="font-size:12px;color:var(--dim)"><input type="checkbox" id="speakBack" checked style="width:auto" /> Voice replies ON</label>
      <label style="font-size:12px;color:var(--dim)"><input type="checkbox" id="autoRunMic" style="width:auto" /> Auto-run on Stop</label>
    </div>
    <div id="attachedLinks" class="chips"></div>
  </div>

  <section class="tab active" id="tab-squad">
    <div class="grid" id="agentGrid"></div>
    <div class="card">
      <h2>
        <span>Live Voicebox Queue (MIT · chatterbox_turbo · 30.000s Exact Clones)</span>
        <span class="pill" id="queueState">Idle</span>
      </h2>
      <div class="role">Sequential playback queue — voices play cleanly one after another without cutting off or talking over each other.</div>
      <audio id="voicePlayer" controls></audio>
      <pre id="voiceOut">Ready.</pre>
    </div>
  </section>

  <section class="tab" id="tab-swarm">
    <div class="card">
      <h2>
        <span>Chained Review Swarm (2 Parallel Lanes → Ara Final Gatekeeper)</span>
        <span class="pill" id="gateBadge">Idle</span>
      </h2>
      <div class="role">Track A: <b>Atom</b> → <b>Evening checks Atom</b> → <b>Ara checks Evening</b> &nbsp;&nbsp;|&nbsp;&nbsp; Track B: <b>Leo</b> → <b>Celtic checks Leo</b> → <b>Ara checks Celtic</b>. Full logs stay here; mid-run voice speaks only on blockers/holds + Ara closing sign-off.</div>
      <div class="row">
        <button class="primary" onclick="runSwarm()">Run Full Review Chain</button>
        <button onclick="runHeadcount()">Test Roll Call (5 Voices)</button>
      </div>
      <div id="reviewChainBoard" class="chain-grid"></div>
      <div id="swarmPages" class="grid" style="margin-top:10px"></div>
      <pre id="swarmOut">Idle. Speak or paste a task above and click "Run Command".</pre>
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
        <button onclick="loadIframe()">Load Frame / Side Pane</button>
        <button onclick="attachCurrentBrowserUrl()">Attach to Squad Task</button>
      </div>
      <pre id="browserOut">Enter an http(s) URL to inspect text or open in the docked side browser.</pre>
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
      <h2>Run Any Live Meko Tool (49)</h2>
      <div class="role">Pick any tool from the live server — <code>conversation_id</code> and <code>datapack_id</code> (<code>contextcon_demo</code>) auto-fill when blank.</div>
      <div class="row">
        <select id="mekoToolSelect" onchange="onMekoToolPick()" style="flex:1;min-width:220px">
          <option value="">Loading 49 live Meko tools...</option>
        </select>
        <button class="primary" onclick="runSelectedMekoTool()">Run Tool</button>
      </div>
      <div id="mekoToolDesc" class="role" style="margin-top:8px"></div>
      <textarea id="mekoToolArgs" style="min-height:90px" placeholder='{"query": "..."}'>{}</textarea>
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
const desktop = window.workbenchDesktop || null;
let sideBrowserVisible = true;
if (desktop && desktop.isDesktop) {
  const sbBtn = document.getElementById('sideToggleBtn');
  if (sbBtn) sbBtn.style.display = 'inline-block';
}
function toggleSideBrowser() {
  if (!desktop || !desktop.setSideVisible) return;
  sideBrowserVisible = !sideBrowserVisible;
  desktop.setSideVisible(sideBrowserVisible).catch(()=>{});
}
document.querySelectorAll('#tabs button').forEach(btn => {
  btn.onclick = () => switchTab(btn.dataset.tab);
});
const fmt = o => typeof o === 'string' ? o : JSON.stringify(o, null, 2);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function switchTab(name) {
  document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('section.tab').forEach(s => s.classList.toggle('active', s.id === 'tab-' + name));
}
function extractUrlsFromText(txt) {
  return (String(txt || '').match(/https?:\/\/[^\s<>\"')\]]+/gi) || []).map(u => u.replace(/[.,;:!?]+$/, ''));
}
function syncUrlsFromTask(autoNavigate) {
  const found = extractUrlsFromText(document.getElementById('swarmTask').value);
  if (!found.length) return;
  const cur = getAttachedUrls();
  let changed = false;
  found.forEach(u => { if (!cur.includes(u)) { cur.push(u); changed = true; } });
  if (changed) {
    document.getElementById('attachedUrls').value = cur.join(', ');
    renderAttachedChips();
  }
  if (autoNavigate && desktop && desktop.navigateSideBrowser) {
    desktop.navigateSideBrowser(found[0]).catch(()=>{});
  }
}
function getAttachedUrls() {
  return (document.getElementById('attachedUrls').value || '')
    .split(/[\s,]+/)
    .map(s => s.trim())
    .filter(s => /^https?:\/\//i.test(s));
}
function renderAttachedChips() {
  const urls = getAttachedUrls();
  document.getElementById('attachedLinks').innerHTML = urls.map(u =>
    `<span class="chip">${esc(u)} <a href="#" style="color:var(--accent);text-decoration:none" data-url="${esc(u)}" onclick="openInBrowserTab(this.dataset.url);return false;">[open]</a></span>`
  ).join('');
}
function openInBrowserTab(url) {
  document.getElementById('browserUrl').value = url;
  if (desktop && desktop.navigateSideBrowser) {
    desktop.navigateSideBrowser(url).catch(()=>{});
  } else {
    switchTab('browser');
    loadIframe();
  }
  fetchPage();
}
function attachCurrentBrowserUrl() {
  const u = (document.getElementById('browserUrl').value || '').trim();
  if (!/^https?:\/\//i.test(u)) return;
  const cur = getAttachedUrls();
  if (!cur.includes(u)) cur.push(u);
  document.getElementById('attachedUrls').value = cur.join(', ');
  renderAttachedChips();
}
document.getElementById('attachedUrls').addEventListener('input', renderAttachedChips);
document.getElementById('swarmTask').addEventListener('blur', () => syncUrlsFromTask(false));

async function pasteTask() {
  try {
    const txt = await navigator.clipboard.readText();
    const box = document.getElementById('swarmTask');
    box.value = txt;
    box.focus();
    syncUrlsFromTask(true);
  } catch (e) {
    document.getElementById('micState').textContent = 'Press Ctrl+V in box';
  }
}

// =========================================================================
// Continuous Mic Input (ZERO 3-4 word cutoff)
//   - Desktop Electron / fallback: continuous MediaRecorder -> local Voicebox Whisper (/api/transcribe)
//   - Chrome/Edge: continuous Web Speech API with auto-restart while micDesired === true
// =========================================================================
let recognition = null, micDesired = false, micMode = 'idle';
let mediaStream = null, mediaRecorder = null, audioChunks = [];
let speechPrefix = '', speechCommitted = '';

function setMicUI(active, label, cls) {
  const btn = document.getElementById('micBtn');
  const pill = document.getElementById('micState');
  btn.textContent = active ? 'Stop Listening' : 'Speak Task';
  btn.className = active ? 'listening' : '';
  pill.textContent = label;
  pill.className = 'pill ' + (cls || 'ok');
}

async function startLocalRecorderMic() {
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    audioChunks = [];
    const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' :
                 MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
    mediaRecorder = mime ? new MediaRecorder(mediaStream, { mimeType: mime }) : new MediaRecorder(mediaStream);
    mediaRecorder.ondataavailable = (ev) => { if (ev.data && ev.data.size > 0) audioChunks.push(ev.data); };
    mediaRecorder.onstop = async () => {
      if (mediaStream) { mediaStream.getTracks().forEach(t => t.stop()); mediaStream = null; }
      const blob = new Blob(audioChunks, { type: mediaRecorder.mimeType || 'audio/webm' });
      audioChunks = [];
      if (blob.size < 400) { setMicUI(false, 'No audio captured', 'warn'); return; }
      setMicUI(false, 'Transcribing locally (Whisper)...', 'warn');
      try {
        const resp = await fetch('/api/transcribe', {
          method: 'POST',
          headers: { 'Content-Type': blob.type || 'audio/webm', 'X-Filename': 'speech.webm' },
          body: blob,
        });
        const data = await resp.json();
        if (data.ok && data.text) {
          const box = document.getElementById('swarmTask');
          box.value = (box.value.trim() ? box.value.trim() + ' ' : '') + data.text.trim();
          syncUrlsFromTask(true);
          setMicUI(false, 'Captured (local Whisper)', 'ok');
          if (document.getElementById('autoRunMic').checked) runSmartCommand();
        } else {
          setMicUI(false, 'STT error: ' + (data.error || 'empty'), 'err');
        }
      } catch (e) {
        setMicUI(false, 'STT failed: ' + e.message, 'err');
      }
      micMode = 'idle';
    };
    micMode = 'local';
    micDesired = true;
    mediaRecorder.start(250);
    setMicUI(true, 'Recording (Local Whisper)... Click Stop', 'ok');
  } catch (e) {
    micDesired = false;
    micMode = 'idle';
    setMicUI(false, 'Mic denied: ' + e.message, 'err');
  }
}

function startWebSpeechContinuous() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { startLocalRecorderMic(); return; }
  const box = document.getElementById('swarmTask');
  speechPrefix = box.value.trim();
  speechCommitted = '';
  micDesired = true;
  micMode = 'webspeech';

  const boot = () => {
    if (!micDesired) return;
    recognition = new SR();
    recognition.lang = 'en-US';
    recognition.continuous = true;
    recognition.interimResults = true;
    let sessionFinal = '';
    recognition.onstart = () => setMicUI(true, 'Listening (Continuous)... Click Stop', 'ok');
    recognition.onresult = (ev) => {
      let interim = '';
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const t = ev.results[i][0].transcript;
        if (ev.results[i].isFinal) sessionFinal += t + ' '; else interim += t;
      }
      const parts = [speechPrefix, speechCommitted, sessionFinal, interim].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
      box.value = parts;
    };
    recognition.onerror = (ev) => {
      if (ev.error === 'network' || ev.error === 'service-not-allowed') {
        micDesired = false;
        try { recognition.abort(); } catch (_) {}
        startLocalRecorderMic();
        return;
      }
      if (ev.error !== 'no-speech' && ev.error !== 'aborted') {
        document.getElementById('micState').textContent = 'Mic: ' + ev.error;
      }
    };
    recognition.onend = () => {
      if (sessionFinal.trim()) speechCommitted = (speechCommitted + ' ' + sessionFinal).trim();
      if (micDesired) {
        setTimeout(() => { if (micDesired) { try { boot(); } catch (_) {} } }, 120);
      } else {
        micMode = 'idle';
        syncUrlsFromTask(true);
        const hasTxt = Boolean(box.value.trim());
        setMicUI(false, hasTxt ? 'Captured voice task' : 'Mic ready', 'ok');
        if (hasTxt && document.getElementById('autoRunMic').checked) runSmartCommand();
      }
    };
    try { recognition.start(); } catch (_) { startLocalRecorderMic(); }
  };
  boot();
}

function toggleMic() {
  if (micDesired) {
    micDesired = false;
    if (micMode === 'local' && mediaRecorder && mediaRecorder.state !== 'inactive') {
      mediaRecorder.stop();
    } else if (micMode === 'webspeech' && recognition) {
      recognition.stop();
    } else {
      setMicUI(false, 'Mic ready', 'ok');
    }
    return;
  }
  // Inside Electron, Google Web Speech lacks API keys — go straight to rock-solid local Whisper.
  if (desktop && desktop.isDesktop) {
    startLocalRecorderMic();
  } else {
    startWebSpeechContinuous();
  }
}

// =========================================================================
// Serialized Voicebox Audio Queue (NO overlapping or silent drops)
// =========================================================================
const speechQueue = [];
let speechBusy = false;

function enqueueSpeechEvents(events) {
  if (!Array.isArray(events) || !events.length) return;
  events.forEach(ev => {
    if (ev && ev.speak && ev.text) speechQueue.push(ev);
  });
  document.getElementById('queueState').textContent = `${speechQueue.length + (speechBusy ? 1 : 0)} queued`;
  if (!speechBusy) drainSpeechQueue();
}

async function drainSpeechQueue() {
  if (speechBusy) return;
  speechBusy = true;
  const out = document.getElementById('voiceOut');
  const qState = document.getElementById('queueState');
  const player = document.getElementById('voicePlayer');
  while (speechQueue.length) {
    const ev = speechQueue.shift();
    qState.textContent = `Speaking: ${ev.display_name || ev.agent} (${speechQueue.length} left)`;
    qState.className = 'pill warn';
    out.textContent = `Generating ${ev.display_name || ev.agent} (${ev.kind || 'reply'}) via Voicebox chatterbox_turbo...`;
    try {
      const r = await (await fetch('/api/speak', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ agent: ev.agent, text: ev.text, wait: true }),
      })).json();
      out.textContent = fmt(r);
      if (r.ok && r.audio_url) {
        await new Promise((resolve) => {
          const done = () => { player.removeEventListener('ended', done); player.removeEventListener('error', done); resolve(); };
          player.addEventListener('ended', done);
          player.addEventListener('error', done);
          player.src = r.audio_url + '?t=' + Date.now();
          player.play().catch(done);
        });
      } else {
        qState.textContent = `Voice error (${ev.agent})`;
        qState.className = 'pill err';
      }
    } catch (e) {
      out.textContent = `Voicebox bridge error for ${ev.agent}: ${e}`;
      qState.className = 'pill err';
    }
  }
  qState.textContent = 'Idle';
  qState.className = 'pill ok';
  speechBusy = false;
}

async function speakText(agent, label, text) {
  enqueueSpeechEvents([{ agent, display_name: label, kind: 'direct', text, speak: true }]);
}
async function speakTest(agent, label) {
  return speakText(agent, label, `${label} online and connected to live Yugabyte Meko.`);
}

async function refreshStatus() {
  const st = await (await fetch('/api/status')).json();
  const models = (st.voicebox.loaded_models || []).join(', ') || 'none';
  document.getElementById('statusPills').innerHTML =
    `<span class="pill ${st.meko.configured?'ok':'warn'}">Meko: ${st.meko.configured?'LIVE':'NEEDS KEY'}</span>` +
    `<span class="pill ${st.voicebox.up?'ok':'err'}">Voicebox: ${st.voicebox.up?st.voicebox.profiles.length+' voices / '+st.voicebox.bindings_count+' binds':'OFFLINE'}</span>` +
    `<span class="pill ${st.xai_key_set?'ok':'warn'}">Celtic XAI: ${st.xai_key_set?'SET':'UNSET'}</span>` +
    `<span class="pill">Engine: ${esc(models)}</span>` +
    `<span class="pill ok">Skills: ${st.catalog.skills_count} · Twins Tools: ${st.catalog.twins_tools_count}</span>`;

  const vbMap = {};
  (st.voicebox.profiles||[]).forEach(p => vbMap[(p.name||'').trim().toLowerCase()] = p);
  document.getElementById('agentGrid').innerHTML = Object.entries(st.agents).map(([k, a]) => {
    const vp = vbMap[k] || vbMap[(a.voicebox_client_id||'').trim().toLowerCase()];
    return `<div class="card"><h2><span>${esc(a.display_name)}</span><span class="pill ${vp?'ok':'warn'}">${vp?'BOUND':'UNBOUND'}</span></h2>` +
      `<div class="role">${esc(a.role)}</div><div class="uuid">${vp?esc(vp.id):'missing'}</div>` +
      `<button onclick="speakTest('${esc(k)}','${esc(a.display_name)}')">Speak Live</button></div>`;
  }).join('');

  document.getElementById('skillsCnt').textContent = st.catalog.skills_count;
  document.getElementById('skillsList').innerHTML = st.catalog.skills.map(s =>
    `<div class="card" style="padding:10px"><h2><span>${esc(s.id)}</span><span class="pill">${esc(s.owner)}</span></h2><div class="role" style="margin:0">${esc(s.summary)}</div></div>`
  ).join('');
  document.getElementById('twinsCnt').textContent = st.catalog.twins_tools_count;
  document.getElementById('twinsList').innerHTML = st.catalog.twins_tools.map(t => `<span class="chip">${esc(t)}.py</span>`).join('');
}

function renderReviewChain(res) {
  const board = document.getElementById('reviewChainBoard');
  const badge = document.getElementById('gateBadge');
  if (!Array.isArray(res.review_chain)) { board.innerHTML = ''; badge.textContent = res.mode || 'Done'; badge.className = 'pill ok'; return; }
  const ok = Boolean(res.gatekeeper_approved);
  badge.textContent = ok ? 'ARA APPROVED' : 'ARA HOLD';
  badge.className = ok ? 'pill ok' : 'pill err';
  board.innerHTML = res.review_chain.map((step, i) =>
    `<div class="chain-step ${step.passed ? 'pass' : 'hold'}">` +
    `<div><b>${i+1}. ${esc(step.label)}</b> <span class="pill ${step.passed?'ok':'err'}">${esc(step.status)}</span></div>` +
    `<div class="role" style="margin:5px 0 0">${esc(step.reason)}</div>` +
    `</div>`
  ).join('');
}

async function runHeadcount() {
  switchTab('squad');
  const r = await (await fetch('/api/headcount', { method: 'POST' })).json();
  document.getElementById('voiceOut').textContent = fmt(r);
  if (r.ok && document.getElementById('speakBack').checked) enqueueSpeechEvents(r.voice_events);
}

async function runSmartCommand() {
  syncUrlsFromTask(true);
  const task = document.getElementById('swarmTask').value.trim();
  const urls = getAttachedUrls();
  const use_live_celtic = document.getElementById('swarmCeltic').checked;
  const sandbox_code = document.getElementById('sbCode').value;
  switchTab('swarm');
  document.getElementById('swarmOut').textContent = 'Routing command through squad orchestrator...';
  const res = await (await fetch('/api/command', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ task, urls, use_live_celtic, sandbox_code }),
  })).json();
  document.getElementById('swarmOut').textContent = fmt(res);
  if (res.mode === 'headcount') {
    document.getElementById('gateBadge').textContent = 'HEADCOUNT';
    document.getElementById('gateBadge').className = 'pill ok';
  } else if (res.mode === 'direct') {
    document.getElementById('gateBadge').textContent = `DIRECT: ${(res.display_name || res.agent || '').toUpperCase()}`;
    document.getElementById('gateBadge').className = 'pill ok';
  } else {
    renderReviewChain(res);
    renderFetchedPages(res.fetched_pages);
  }
  if (res.ok && document.getElementById('speakBack').checked) {
    enqueueSpeechEvents(res.voice_events || []);
  }
}

function renderFetchedPages(pages) {
  const pagesEl = document.getElementById('swarmPages');
  if (!Array.isArray(pages) || !pages.length) { pagesEl.innerHTML = ''; return; }
  pagesEl.innerHTML = pages.map(p =>
    `<div class="card" style="padding:10px"><h2><span>${esc(p.title || p.url)}</span><span class="pill ${p.ok?'ok':'err'}">${p.ok?'HTTP '+p.status:'ERR'}</span></h2>` +
    `<div class="uuid">${esc(p.url)}</div>` +
    `<div class="role" style="margin-bottom:8px">${esc((p.text_preview || p.error || '').slice(0,220))}</div>` +
    `<button data-url="${esc(p.url)}" onclick="openInBrowserTab(this.dataset.url)">Open in Side Browser</button></div>`
  ).join('');
}

async function runSwarm() {
  switchTab('swarm');
  syncUrlsFromTask(true);
  const out = document.getElementById('swarmOut');
  document.getElementById('swarmPages').innerHTML = '';
  document.getElementById('reviewChainBoard').innerHTML = '';
  document.getElementById('gateBadge').textContent = 'Running...';
  document.getElementById('gateBadge').className = 'pill warn';
  out.textContent = 'Running parallel lanes: [Atom -> Evening -> Ara] || [Leo -> Celtic -> Ara]...';
  const task = document.getElementById('swarmTask').value.trim();
  const urls = getAttachedUrls();
  const use_live_celtic = document.getElementById('swarmCeltic').checked;
  const sandbox_code = document.getElementById('sbCode').value;
  const res = await (await fetch('/api/swarm', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ task, urls, use_live_celtic, sandbox_code }),
  })).json();
  out.textContent = fmt(res);
  renderReviewChain(res);
  renderFetchedPages(res.fetched_pages);
  if (res.ok && document.getElementById('speakBack').checked) {
    enqueueSpeechEvents(res.voice_events || []);
  }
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
function loadIframe() {
  const url = document.getElementById('browserUrl').value.trim();
  if (desktop && desktop.navigateSideBrowser) desktop.navigateSideBrowser(url).catch(()=>{});
  document.getElementById('browserFrame').src = url;
}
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
let mekoToolsCache = [];
async function loadMekoToolDropdown() {
  const sel = document.getElementById('mekoToolSelect');
  try {
    const r = await (await fetch('/api/meko/tools')).json();
    const list = ((r.tools && r.tools.tools) ? r.tools.tools : []).slice().sort((a,b) => (a.name||'').localeCompare(b.name||''));
    mekoToolsCache = list;
    sel.innerHTML = list.map(t => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join('') || '<option value="">No tools found</option>';
    if (list.some(t => t.name === 'datapack_describe')) sel.value = 'datapack_describe';
    onMekoToolPick();
  } catch (e) { sel.innerHTML = `<option value="">Error loading tools</option>`; }
}
function onMekoToolPick() {
  const name = document.getElementById('mekoToolSelect').value;
  const spec = mekoToolsCache.find(t => t.name === name);
  const descEl = document.getElementById('mekoToolDesc');
  const argsEl = document.getElementById('mekoToolArgs');
  if (!spec) { descEl.textContent = ''; return; }
  const schema = spec.inputSchema || {};
  const req = schema.required || [];
  const props = Object.keys(schema.properties || {});
  descEl.textContent = `${(spec.description || '').slice(0, 180)}${req.length ? ' | Required: ' + req.join(', ') : ''}${props.length ? ' | Optional: ' + props.filter(p => !req.includes(p)).slice(0, 6).join(', ') : ''}`;
  const template = {};
  req.forEach(k => { template[k] = ''; });
  argsEl.value = JSON.stringify(template, null, 2);
}
async function runSelectedMekoTool() {
  const out = document.getElementById('mekoOut');
  const tool = document.getElementById('mekoToolSelect').value;
  if (!tool) { out.textContent = 'Pick a Meko tool first.'; return; }
  if (/(delete|revoke|unshare)/i.test(tool) && !confirm(`Run ${tool} against live Meko?`)) return;
  let args = {};
  try { args = JSON.parse(document.getElementById('mekoToolArgs').value || '{}'); }
  catch (e) { out.textContent = 'Arguments JSON error: ' + e; return; }
  out.textContent = `Running ${tool} on live Meko...`;
  const r = await (await fetch('/api/meko/call', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({tool, args}) })).json();
  out.textContent = fmt(r);
}
async function listMekoTools() {
  const r = await (await fetch('/api/meko/tools')).json();
  const names = (r.tools && r.tools.tools) ? r.tools.tools.map(t => t.name) : r;
  document.getElementById('mekoOut').textContent = fmt(Array.isArray(names) ? {count: names.length, tools: names} : names);
}

refreshStatus();
loadMekoToolDropdown();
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
                "review_chain": AGENTS_CFG.get("review_chain", {}),
                "catalog": load_catalog(),
            })
            return
        if path == "/api/headcount":
            self._json({"ok": True, "mode": "headcount", "voice_events": build_headcount()})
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
            if self.path == "/api/transcribe":
                n = int(self.headers.get("Content-Length", "0") or 0)
                if n <= 0 or n > 25_000_000:
                    self._json({"ok": False, "error": "Invalid audio upload size."}, 400)
                    return
                audio_bytes = self.rfile.read(n)
                ctype = self.headers.get("Content-Type") or "audio/webm"
                fname = self.headers.get("X-Filename") or "speech.webm"
                self._json(vb.transcribe_audio(audio_bytes, filename=fname, content_type=ctype))
                return

            body = self._read_json()
            if self.path == "/api/speak":
                key = str(body.get("agent") or "atom")
                cid = AGENTS_CFG["agents"].get(key, {}).get("voicebox_client_id", key)
                self._json(vb.generate_speech(key, str(body.get("text") or "Ready."), client_id=cid, wait=bool(body.get("wait", False))))
                return
            if self.path == "/api/headcount":
                self._json({"ok": True, "mode": "headcount", "voice_events": build_headcount()})
                return
            if self.path == "/api/direct":
                meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])
                self._json(handle_direct_command(
                    str(body.get("agent") or "evening"),
                    str(body.get("text") or ""),
                    meko,
                    use_live_celtic=bool(body.get("use_live_celtic", True)),
                ))
                return
            if self.path == "/api/command":
                task = str(body.get("task") or "")
                raw_urls = body.get("urls") if isinstance(body.get("urls"), list) else None
                parsed = parse_command(task)
                if parsed["mode"] == "headcount":
                    self._json({"ok": True, "mode": "headcount", "parsed": parsed, "voice_events": build_headcount()})
                    return
                meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])
                if parsed["mode"] == "direct":
                    self._json(handle_direct_command(
                        parsed["target"],
                        parsed.get("body") or task,
                        meko,
                        use_live_celtic=bool(body.get("use_live_celtic", True)),
                    ))
                    return
                merged_urls = extract_urls(task, extra_urls=raw_urls, limit=3)
                self._json(run_swarm(
                    task,
                    meko,
                    use_live_celtic=bool(body.get("use_live_celtic", True)),
                    sandbox_code=str(body.get("sandbox_code") or ""),
                    urls=merged_urls,
                ))
                return
            if self.path == "/api/swarm":
                meko = MekoContextClient(datapack=AGENTS_CFG["meko_datapack"])
                raw_urls = body.get("urls") if isinstance(body.get("urls"), list) else None
                self._json(run_swarm(
                    str(body.get("task") or ""),
                    meko,
                    use_live_celtic=bool(body.get("use_live_celtic", True)),
                    sandbox_code=str(body.get("sandbox_code") or ""),
                    urls=raw_urls,
                ))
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
            if self.path == "/api/meko/call":
                raw_args = body.get("args") if isinstance(body.get("args"), dict) else {}
                self._json({"ok": True, **MekoContextClient(datapack=AGENTS_CFG["meko_datapack"]).call_tool(str(body.get("tool") or ""), raw_args)})
                return
            self._json({"ok": False, "error": "Not found"}, 404)
        except Exception as e:
            self._json({"ok": False, "error": str(e)}, 500)


def main() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Triad + Leo + Celtic Studio Workbench v2.1 running at http://127.0.0.1:{PORT}")
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
