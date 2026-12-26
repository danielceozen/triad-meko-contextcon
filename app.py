#!/usr/bin/env python3
"""app.py — Triad Studio v3.3 (Antigravity-Style Agent Desktop + SmartRouterGuard + ForgeGate + Live Meko).

Features:
  - Antigravity-style IDE layout (sleek top bar, left icon activity rail, center Mission timeline + pinned bottom composer)
  - Docked live Chromium side browser in Electron (with Back/Forward/Reload/URL/Attach/Shot/DevTools)
  - Real Playwright & Selenium browser automation + inline PNG screenshots + link/DOM inspector
  - Live Yugabyte Meko MCP (49 real tools, clean contextcon_demo datapack)
  - MIT Voicebox integration (5 exact 30.000s voices, chatterbox_turbo + local Whisper STT)
  - Exact parallel review chain:
      Track A: Atom -> Evening checks Atom -> Ara checks Evening
      Track B: Leo  -> Celtic checks Leo   -> Ara checks Celtic
      Gate:    Ara Final Gatekeeper sign-off across BOTH lanes
  - Direct wake words ("Hey Evening", "Hey Atom", etc.) & sequential 5-voice Headcount
  - Isolated Python Code Sandbox + 2-Qubit Quantum Statevector Simulator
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

import browser_engine as be
import mongo_memory
import voicebox_bridge as vb
from atoms_swarm import extract_urls, run_swarm, safe_fetch_preview
from meko_context import MekoContextClient
from sandbox_runner import run_python_sandbox, simulate_2qubit_circuit, simulate_grover_search
from skills_registry import load_catalog
from swarm_orchestrator import build_headcount, handle_chat_command, handle_direct_command, parse_command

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
<title>Triad Studio v3.3 · Agent Desktop</title>
<style>
  :root {
    --bg:#0d1117; --panel:#161b22; --panel2:#11161d; --border:#262c36; --border2:#30363d;
    --fg:#e6edf3; --dim:#8b949e; --ok:#3fb950; --warn:#d29922; --err:#f85149; --accent:#2f81f7;
    --rail:#0a0e14;
  }
  * { box-sizing:border-box; }
  html, body { margin:0; height:100%; overflow:hidden; background:var(--bg); color:var(--fg); font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; }
  ::-webkit-scrollbar { width:8px; height:8px; }
  ::-webkit-scrollbar-thumb { background:#30363d; border-radius:99px; }
  ::-webkit-scrollbar-track { background:transparent; }

  .app { display:grid; grid-template-rows:42px 1fr; height:100vh; }
  .topbar {
    display:flex; align-items:center; justify-content:space-between; gap:8px;
    padding:0 12px; background:var(--panel); border-bottom:1px solid var(--border); user-select:none;
  }
  .brand { display:flex; align-items:center; gap:8px; font-weight:700; font-size:13px; letter-spacing:.02em; white-space:nowrap; }
  .brand .orb { width:10px; height:10px; border-radius:50%; background:linear-gradient(135deg,#2f81f7,#3fb950); box-shadow:0 0 8px rgba(47,129,247,.6); }
  .pills { display:flex; gap:5px; align-items:center; overflow:hidden; flex-wrap:nowrap; }
  .pill { font-size:10.5px; padding:2px 8px; border-radius:999px; border:1px solid var(--border2); background:var(--panel2); color:var(--dim); white-space:nowrap; display:inline-flex; align-items:center; gap:4px; }
  .pill .dot { width:6px; height:6px; border-radius:50%; background:var(--dim); }
  .pill.ok { border-color:rgba(63,185,80,.45); color:#7ee787; } .pill.ok .dot { background:var(--ok); }
  .pill.warn { border-color:rgba(210,153,34,.5); color:#e3b341; } .pill.warn .dot { background:var(--warn); }
  .pill.err { border-color:rgba(248,81,73,.5); color:#ff7b72; } .pill.err .dot { background:var(--err); }
  .top-actions { display:flex; gap:5px; align-items:center; }

  .shell { display:grid; grid-template-columns:58px 1fr; min-height:0; }
  .rail {
    background:var(--rail); border-right:1px solid var(--border); display:flex; flex-direction:column;
    align-items:center; padding:8px 0; gap:6px; user-select:none;
  }
  .rail button {
    width:46px; height:46px; padding:4px 2px; border-radius:10px; border:1px solid transparent;
    background:transparent; color:var(--dim); font-size:10px; display:flex; flex-direction:column;
    align-items:center; justify-content:center; gap:2px; cursor:pointer;
  }
  .rail button .ico { font-size:16px; line-height:1; }
  .rail button:hover { background:#161b22; color:var(--fg); }
  .rail button.active { background:#1c2838; border-color:rgba(47,129,247,.6); color:#fff; }

  .workspace { display:grid; grid-template-rows:1fr auto; min-height:0; min-width:0; }
  .views { overflow:auto; padding:12px 14px; min-height:0; }
  section.view { display:none; }
  section.view.active { display:grid; gap:10px; }

  .card { background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:12px; }
  .card h2 { font-size:13px; margin:0 0 6px; display:flex; justify-content:space-between; align-items:center; gap:8px; }
  .muted { font-size:11.5px; color:var(--dim); line-height:1.4; }
  .mono { font-family:ui-monospace,Consolas,monospace; font-size:11px; color:var(--dim); word-break:break-all; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:9px; }
  .row { display:flex; gap:7px; align-items:center; flex-wrap:wrap; margin-top:8px; }

  button {
    background:#21262d; color:var(--fg); border:1px solid var(--border2); border-radius:7px;
    padding:6px 10px; font-size:12px; cursor:pointer; white-space:nowrap;
  }
  button:hover { border-color:#58a6ff; }
  button.primary { background:#1f6feb; border-color:#388bfd; color:#fff; font-weight:600; }
  button.primary:hover { background:#388bfd; }
  button.listening { background:#b62324; border-color:#f85149; color:#fff; font-weight:600; }

  input, textarea, select {
    width:100%; background:var(--bg); color:var(--fg); border:1px solid var(--border2);
    border-radius:7px; padding:8px 10px; font-size:12.5px; font-family:inherit; outline:none;
  }
  input:focus, textarea:focus, select:focus { border-color:#388bfd; }
  textarea.code { font-family:ui-monospace,Consolas,monospace; min-height:110px; }
  pre {
    background:var(--bg); border:1px solid var(--border); border-radius:8px; padding:10px;
    font-family:ui-monospace,Consolas,monospace; font-size:11.5px; overflow:auto; max-height:280px; white-space:pre-wrap; margin:8px 0 0;
  }
  audio { width:100%; height:32px; margin-top:7px; }
  .chips { display:flex; flex-wrap:wrap; gap:5px; margin-top:6px; }
  .chip { font-size:10.5px; background:var(--bg); border:1px solid var(--border2); padding:2px 8px; border-radius:6px; color:var(--fg); }

  /* Antigravity-style Mission Feed */
  .feed { display:flex; flex-direction:column; gap:10px; }
  .msg { border:1px solid var(--border); border-radius:10px; padding:11px 12px; background:var(--panel); }
  .msg.user { border-left:3px solid var(--accent); background:#111926; }
  .msg.ok { border-left:3px solid var(--ok); }
  .msg.hold { border-left:3px solid var(--err); }
  .msg-head { display:flex; justify-content:space-between; align-items:center; gap:8px; font-size:12px; font-weight:600; margin-bottom:5px; }
  .chain-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(175px,1fr)); gap:7px; margin-top:8px; }
  .chain-step { background:var(--bg); border:1px solid var(--border2); border-radius:8px; padding:8px; font-size:11.5px; }
  .chain-step.pass { border-color:rgba(63,185,80,.65); }
  .chain-step.hold { border-color:rgba(248,81,73,.75); }
  .shot-img { width:100%; max-height:300px; object-fit:contain; border-radius:8px; border:1px solid var(--border2); background:#000; margin-top:8px; }

  /* Pinned bottom Command Composer */
  .composer {
    border-top:1px solid var(--border); background:var(--panel); padding:10px 14px;
    display:flex; flex-direction:column; gap:7px;
  }
  .voice-strip {
    display:none; align-items:center; gap:8px; background:var(--panel2); border:1px solid var(--border2);
    border-radius:8px; padding:5px 10px; font-size:11.5px;
  }
  .voice-strip.show { display:flex; }
  .voice-strip audio { flex:1; height:26px; margin:0; max-width:340px; }
  details.thoughts {
    margin-top:8px; background:var(--bg); border:1px solid var(--border2); border-radius:8px; padding:7px 10px;
  }
  details.thoughts summary {
    cursor:pointer; font-size:11.5px; font-weight:600; color:#58a6ff; user-select:none;
  }
  .thought-row {
    display:grid; grid-template-columns:68px 150px 1fr; gap:8px; font-size:11.5px;
    padding:4px 0; border-top:1px solid #1b2129; margin-top:4px; line-height:1.35;
  }
  .thought-row .t-agent { font-weight:700; color:#7ee787; }
  .thought-row .t-step { color:#d29922; font-family:ui-monospace,Consolas,monospace; font-size:10.5px; }
  .thought-row .t-detail { color:var(--fg); word-break:break-word; }
  .composer-box { display:flex; gap:8px; align-items:stretch; }
  .composer-box textarea { min-height:54px; max-height:110px; resize:vertical; font-size:13px; }
  .composer-bar { display:flex; gap:7px; align-items:center; flex-wrap:wrap; justify-content:space-between; }
  .composer-bar .grp { display:flex; gap:6px; align-items:center; flex-wrap:wrap; }
  .composer-bar select { width:auto; padding:5px 8px; font-size:12px; }
  .composer-bar label { font-size:11.5px; color:var(--dim); display:inline-flex; align-items:center; gap:4px; cursor:pointer; }
  .composer-bar input[type="checkbox"] { width:auto; }
  .links-list a { color:#58a6ff; text-decoration:none; font-size:11.5px; }
  .links-list a:hover { text-decoration:underline; }
</style>
</head>
<body>
<div class="app">
  <header class="topbar">
    <div class="brand"><span class="orb"></span> TRIAD STUDIO <span style="color:var(--dim);font-weight:400">v3.3</span></div>
    <div class="pills" id="statusPills"><span class="pill">Connecting...</span></div>
    <div class="top-actions">
      <button onclick="runHeadcount()" title="Sequential 5-Voice Roll Call">Headcount</button>
      <button id="sideToggleBtn" style="display:none" onclick="toggleSideBrowser()">Side Browser</button>
      <button id="devBtn" style="display:none" onclick="desktop.toggleDevTools()">Dev</button>
    </div>
  </header>

  <div class="shell">
    <nav class="rail" id="rail">
      <button class="active" data-view="mission" title="Mission Timeline & Chained Squad"><span class="ico">&#9889;</span><span>Mission</span></button>
      <button data-view="browser" title="Playwright & Selenium Automation"><span class="ico">&#127760;</span><span>Browser</span></button>
      <button data-view="agents" title="5 Agents & Voicebox 30s Clones"><span class="ico">&#127908;</span><span>Voices</span></button>
      <button data-view="sandbox" title="Python Sandbox & 2-Qubit Sim"><span class="ico">&#129514;</span><span>Sandbox</span></button>
      <button data-view="meko" title="Live Yugabyte Meko (49 Tools)"><span class="ico">&#129504;</span><span>Meko</span></button>
      <button data-view="skills" title="11 Skills & 42 Twins Tools"><span class="ico">&#128295;</span><span>Skills</span></button>
    </nav>

    <div class="workspace">
      <div class="views">
        <!-- MISSION VIEW (Antigravity-style timeline) -->
        <section class="view active" id="view-mission">
          <div class="msg ok">
            <div class="msg-head">
              <span>Squad Command Ready · Evening = Atom - Ara - Leo - Celtic</span>
              <span class="pill ok"><span class="dot"></span>Review Chain Armed</span>
            </div>
            <div class="muted">
              <b>Track A:</b> Atom &#8594; Evening checks Atom &#8594; Ara checks Evening &nbsp;|&nbsp;
              <b>Track B:</b> Leo &#8594; Celtic checks Leo &#8594; Ara checks Celtic &nbsp;&#8594;&nbsp; <b>Ara Gatekeeper</b>.<br/>
              Click <b>Hands-Free</b> once and just talk (auto-sends on pause), paste any URL, or pick <b>Playwright</b> / <b>Selenium</b> below to drive a real browser + capture screenshots.
            </div>
          </div>
          <div class="feed" id="missionFeed"></div>
        </section>

        <!-- BROWSER AUTOMATION VIEW (Playwright + Selenium) -->
        <section class="view" id="view-browser">
          <div class="card">
            <h2>
              <span>Real Browser Automation · Playwright &amp; Selenium</span>
              <span id="browserEngineBadges" class="pills"></span>
            </h2>
            <div class="row">
              <input id="autoUrl" value="https://mekodata.ai/" placeholder="https://..." style="flex:1;min-width:200px" />
              <select id="autoEngine" style="width:130px">
                <option value="playwright">Playwright</option>
                <option value="selenium">Selenium</option>
              </select>
              <select id="autoAction" style="width:130px">
                <option value="screenshot">Open + Shot</option>
                <option value="click">Click Selector</option>
                <option value="type">Fill Input</option>
                <option value="eval">Run JS</option>
              </select>
            </div>
            <div class="row">
              <input id="autoSelector" placeholder="CSS selector (for click/type), e.g. a, input[name=q], #submit" style="flex:1;min-width:180px" />
              <input id="autoText" placeholder="Text to type OR JS expression (for type/eval)" style="flex:1;min-width:180px" />
            </div>
            <div class="row">
              <button class="primary" onclick="runBrowserAuto()">Run Automation</button>
              <button onclick="openInSideBrowser(document.getElementById('autoUrl').value)">Open in Side Browser</button>
              <button onclick="fetchPreviewOnly()">Fast Text Fetch</button>
              <button onclick="attachUrl(document.getElementById('autoUrl').value)">Attach URL to Composer</button>
              <label style="font-size:12px;color:var(--dim);display:inline-flex;align-items:center;gap:4px">
                <input type="checkbox" id="autoHeadless" checked style="width:auto" /> Headless
              </label>
            </div>
            <div id="autoShotWrap"></div>
            <div id="autoLinks" class="links-list chips"></div>
            <pre id="autoOut">Pick Playwright or Selenium and click "Run Automation" to drive a real browser and capture a live screenshot.</pre>
          </div>
        </section>

        <!-- AGENTS & VOICES VIEW -->
        <section class="view" id="view-agents">
          <div class="grid" id="agentGrid"></div>
          <div class="card">
            <h2>
              <span>Sequential Voicebox Queue (chatterbox_turbo · 30.000s Exact Clones)</span>
              <span class="pill ok" id="queueState">Idle</span>
            </h2>
            <audio id="voicePlayer" controls></audio>
            <pre id="voiceOut">Ready.</pre>
          </div>
        </section>

        <!-- SANDBOX VIEW -->
        <section class="view" id="view-sandbox">
          <div class="grid">
            <div class="card">
              <h2>Isolated Python Code Sandbox</h2>
              <div class="muted">Fresh temp dir, scrubbed env (NO API keys or MONGO_URI exposed).</div>
              <textarea id="sbCode" class="code" style="margin-top:8px">print("Hello from isolated sandbox!")
print("2 ** 10 =", 2 ** 10)</textarea>
              <div class="row"><button class="primary" onclick="runSandbox()">Run Code</button></div>
              <pre id="sbOut">Ready.</pre>
            </div>
            <div class="card">
              <h2>2-Qubit Quantum Statevector Simulator</h2>
              <div class="muted">Real complex linear algebra (H, X, CNOT). Default: Bell state |&#934;+&gt;.</div>
              <textarea id="qGates" class="code" style="margin-top:8px">[
  {"gate": "H", "target": 0},
  {"gate": "CNOT", "control": 0, "target": 1}
]</textarea>
              <div class="row"><button class="primary" onclick="runQuantum()">Simulate Circuit</button></div>
              <pre id="qOut">Ready.</pre>
            </div>
          </div>
        </section>

        <!-- LIVE MEKO VIEW -->
        <section class="view" id="view-meko">
          <div class="grid">
            <div class="card">
              <h2>Search Live Meko</h2>
              <input id="searchQ" placeholder="pass_through, verified, decision..." />
              <div class="row"><button class="primary" onclick="searchMeko()">Search</button></div>
            </div>
            <div class="card">
              <h2>Save Memory (Auto-Scrubbed)</h2>
              <input id="memText" placeholder="Decision, standard, or fix" />
              <div class="row"><button class="primary" onclick="addMem()">Save</button></div>
            </div>
          </div>
          <div class="card">
            <h2>Run Any Live Meko Tool (49)</h2>
            <div class="row">
              <select id="mekoToolSelect" onchange="onMekoToolPick()" style="flex:1;min-width:200px">
                <option value="">Loading 49 live Meko tools...</option>
              </select>
              <button class="primary" onclick="runSelectedMekoTool()">Run Tool</button>
              <button onclick="mekoSelfLearning()">Self-Learning</button>
              <button onclick="listMekoTools()">List 49</button>
            </div>
            <div id="mekoToolDesc" class="muted" style="margin-top:6px"></div>
            <textarea id="mekoToolArgs" class="code" style="min-height:80px;margin-top:6px">{}</textarea>
            <pre id="mekoOut">Ready.</pre>
          </div>
        </section>

        <!-- SKILLS & TOOLS VIEW -->
        <section class="view" id="view-skills">
          <div class="card">
            <h2>Combined Skills (<span id="skillsCnt">0</span>)</h2>
            <div id="skillsList" class="grid"></div>
          </div>
          <div class="card">
            <h2>Twins Tool Catalog (<span id="twinsCnt">0</span> modules)</h2>
            <div id="twinsList" class="chips"></div>
          </div>
        </section>
      </div>

      <!-- PINNED BOTTOM COMPOSER (Antigravity feel) -->
      <div class="composer">
        <div id="voiceStrip" class="voice-strip">
          <span class="pill ok" id="voiceStripBadge"><span class="dot"></span>Voice</span>
          <span id="voiceStripText" class="muted" style="flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">Idle</span>
          <audio id="inlineVoicePlayer" controls></audio>
        </div>
        <div id="attachedLinks" class="chips" style="margin-top:0"></div>
        <div class="composer-box">
          <textarea id="swarmTask" placeholder="Speak or type any mission... ('headcount' | 'Hey Evening, status?' | paste any URL | task for the squad chain)"></textarea>
          <button class="primary" style="min-width:86px;font-size:13px" onclick="runComposer()">Run &#9654;</button>
        </div>
        <div class="composer-bar">
          <div class="grp">
            <button id="micBtn" onclick="toggleMic()">&#127908; Hands-Free</button>
            <button onclick="pasteTask()">Paste</button>
            <select id="composerMode" title="Execution mode">
              <option value="smart">Smart Squad Chain</option>
              <option value="playwright">Drive via Playwright</option>
              <option value="selenium">Drive via Selenium</option>
            </select>
            <span class="pill ok" id="micState"><span class="dot"></span>Mic ready</span>
          </div>
          <div class="grp">
            <label><input type="checkbox" id="swarmCeltic" checked /> Live Celtic</label>
            <label><input type="checkbox" id="speakBack" checked /> Voices ON</label>
            <label><input type="checkbox" id="autoRunMic" checked /> Auto-send</label>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>

<script>
const desktop = window.workbenchDesktop || null;
let sideVisible = true;
let attachedUrlsList = [];

if (desktop && desktop.isDesktop) {
  document.getElementById('sideToggleBtn').style.display = 'inline-block';
  document.getElementById('devBtn').style.display = 'inline-block';
  desktop.onSideUrlAttached((url) => { attachUrl(url); addFeedNote('Attached URL from Side Browser', url); });
  desktop.onSideScreenshot((p) => {
    if (p && p.ok) {
      addFeedCard('Side Browser Screenshot', 'ok', `<div class="muted">${esc(p.title || '')} — ${esc(p.url || '')}</div><img class="shot-img" src="${esc(p.screenshot_url)}?t=${Date.now()}" />`);
    }
  });
}

function toggleSideBrowser() {
  if (!desktop) return;
  sideVisible = !sideVisible;
  desktop.setSideVisible(sideVisible).catch(()=>{});
}

function switchView(name) {
  document.querySelectorAll('#rail button').forEach(b => b.classList.toggle('active', b.dataset.view === name));
  document.querySelectorAll('section.view').forEach(s => s.classList.toggle('active', s.id === 'view-' + name));
}
document.querySelectorAll('#rail button').forEach(b => { b.onclick = () => switchView(b.dataset.view); });

const fmt = o => typeof o === 'string' ? o : JSON.stringify(o, null, 2);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

function extractUrlsFromText(txt) {
  return (String(txt || '').match(/https?:\/\/[^\s<>\"')\]]+/gi) || []).map(u => u.replace(/[.,;:!?]+$/, ''));
}
function renderAttached() {
  document.getElementById('attachedLinks').innerHTML = attachedUrlsList.map((u, i) =>
    `<span class="chip">${esc(u)} ` +
    `<a href="#" style="color:#58a6ff;text-decoration:none" onclick="openInSideBrowser('${esc(u)}');return false;">[open]</a> ` +
    `<a href="#" style="color:#ff7b72;text-decoration:none" onclick="attachedUrlsList.splice(${i},1);renderAttached();return false;">&#10005;</a></span>`
  ).join('');
}
function attachUrl(u) {
  const clean = String(u || '').trim();
  if (!/^https?:\/\//i.test(clean)) return;
  if (!attachedUrlsList.includes(clean)) { attachedUrlsList.push(clean); renderAttached(); }
}
function syncUrlsFromComposer(autoNav) {
  const found = extractUrlsFromText(document.getElementById('swarmTask').value);
  found.forEach(attachUrl);
  if (autoNav && found.length && desktop) desktop.navigateSideBrowser(found[0]).catch(()=>{});
}
function openInSideBrowser(url) {
  const clean = String(url || '').trim();
  if (!clean) return;
  document.getElementById('autoUrl').value = clean;
  if (desktop && desktop.navigateSideBrowser) {
    desktop.navigateSideBrowser(clean).catch(()=>{});
  } else {
    window.open(clean, '_blank', 'noopener');
  }
}

function addFeedCard(title, cls, innerHtml, badgeText) {
  const feed = document.getElementById('missionFeed');
  const div = document.createElement('div');
  div.className = 'msg ' + (cls || '');
  const badge = badgeText ? `<span class="pill ${cls==='hold'?'err':cls==='ok'?'ok':''}"><span class="dot"></span>${esc(badgeText)}</span>` : '';
  div.innerHTML = `<div class="msg-head"><span>${esc(title)}</span>${badge}</div>${innerHtml}`;
  feed.appendChild(div);
  const views = document.querySelector('.views');
  views.scrollTop = views.scrollHeight;
  return div;
}
function addFeedNote(title, text) {
  return addFeedCard(title, '', `<div class="muted">${esc(text)}</div>`);
}

async function pasteTask() {
  try {
    const txt = await navigator.clipboard.readText();
    const box = document.getElementById('swarmTask');
    box.value = txt;
    box.focus();
    syncUrlsFromComposer(true);
  } catch (e) { setMicUI(false, 'Press Ctrl+V', 'warn'); }
}

document.getElementById('swarmTask').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); runComposer(); }
});

// =========================================================================
// Hands-Free VAD Mic Input (Click ONCE -> Talk -> Auto-Transcribes & Auto-Sends!)
//   - Keeps a pre-roll buffer so your first word is never clipped
//   - Waits 1.4s of real silence before cutting the utterance (NO 3-4 word cutoff)
//   - Stays armed across turns; auto-pauses while an agent is speaking (no echo loop)
//   - Encodes native 16kHz mono 16-bit PCM WAV for Voicebox Whisper (/api/transcribe)
// =========================================================================
let recognition = null, micDesired = false, micMode = 'idle';
let mediaStream = null, audioCtx = null, scriptNode = null, pcmSampleRate = 48000;
let preRollChunks = [], utteranceChunks = [], vadSpeaking = false, vadSilenceMs = 0, vadSpeechMs = 0;
let vadBusyTranscribing = false;
let speechPrefix = '', speechCommitted = '';
const VAD_THRESHOLD = 0.018;      // RMS speech energy threshold
const VAD_END_SILENCE_MS = 1400;  // Pause before auto-sending utterance
const VAD_MIN_SPEECH_MS = 350;    // Ignore tiny bumps/clicks
const VAD_MAX_PRE_ROLL = 6;       // ~0.5s pre-roll so first word isn't clipped

function setMicUI(active, label, cls) {
  const btn = document.getElementById('micBtn');
  const pill = document.getElementById('micState');
  btn.innerHTML = active ? '&#9209; Mic ON' : '&#127908; Hands-Free';
  btn.className = active ? 'listening' : '';
  pill.innerHTML = `<span class="dot"></span>${esc(label)}`;
  pill.className = 'pill ' + (cls || 'ok');
}

function encodeWav16k(chunks, srcRate) {
  let total = 0;
  for (let i = 0; i < chunks.length; i++) total += chunks[i].length;
  const merged = new Float32Array(total);
  let off = 0;
  for (let i = 0; i < chunks.length; i++) { merged.set(chunks[i], off); off += chunks[i].length; }
  const dstRate = 16000;
  const ratio = srcRate / dstRate;
  const dstLen = Math.max(1, Math.round(merged.length / ratio));
  const buf = new ArrayBuffer(44 + dstLen * 2);
  const v = new DataView(buf);
  const ws = (p, s) => { for (let i = 0; i < s.length; i++) v.setUint8(p + i, s.charCodeAt(i)); };
  ws(0, 'RIFF'); v.setUint32(4, 36 + dstLen * 2, true); ws(8, 'WAVE');
  ws(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, dstRate, true); v.setUint32(28, dstRate * 2, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  ws(36, 'data'); v.setUint32(40, dstLen * 2, true);
  for (let i = 0; i < dstLen; i++) {
    const idx = Math.min(merged.length - 1, Math.floor(i * ratio));
    const s = Math.max(-1, Math.min(1, merged[idx]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
  }
  return new Blob([buf], { type: 'audio/wav' });
}

async function flushUtteranceToWhisper(chunks) {
  if (!chunks.length || vadBusyTranscribing) return;
  const wavBlob = encodeWav16k(chunks, pcmSampleRate);
  if (wavBlob.size < 4000) return;
  vadBusyTranscribing = true;
  setMicUI(micDesired, 'Transcribing...', 'warn');
  try {
    const resp = await fetch('/api/transcribe', {
      method: 'POST',
      headers: { 'Content-Type': 'audio/wav', 'X-Filename': 'speech.wav' },
      body: wavBlob,
    });
    const data = await resp.json();
    const txt = (data.text || '').trim();
    if (data.ok && txt && !/^(you|thank you\.?|thanks\.?)$/i.test(txt)) {
      const box = document.getElementById('swarmTask');
      if (document.getElementById('autoRunMic').checked) {
        box.value = txt;
        syncUrlsFromComposer(true);
        setMicUI(micDesired, 'Sent: ' + txt.slice(0, 22), 'ok');
        await runComposer();
      } else {
        box.value = (box.value.trim() ? box.value.trim() + ' ' : '') + txt;
        syncUrlsFromComposer(true);
        setMicUI(micDesired, 'Whisper OK', 'ok');
      }
    } else if (!data.ok) {
      const msg = data.error || 'STT failed';
      setMicUI(micDesired, 'STT: ' + msg.slice(0, 22), 'err');
      addFeedNote('Speech-to-Text Error', msg);
    } else if (micDesired) {
      setMicUI(true, 'Listening (hands-free)...', 'ok');
    }
  } catch (e) {
    setMicUI(micDesired, 'STT failed', 'err');
    addFeedNote('Speech-to-Text Error', String(e));
  } finally {
    vadBusyTranscribing = false;
    if (micDesired) setMicUI(true, 'Listening (hands-free)...', 'ok');
  }
}

async function stopHandsFreeMic() {
  const leftover = vadSpeaking ? utteranceChunks : [];
  vadSpeaking = false; utteranceChunks = []; preRollChunks = []; vadSilenceMs = 0; vadSpeechMs = 0;
  try { if (scriptNode) scriptNode.disconnect(); } catch (_) {}
  try { if (audioCtx) await audioCtx.close(); } catch (_) {}
  if (mediaStream) { mediaStream.getTracks().forEach(t => t.stop()); mediaStream = null; }
  scriptNode = null; audioCtx = null; micMode = 'idle';
  if (leftover.length) await flushUtteranceToWhisper(leftover);
  setMicUI(false, 'Mic ready', 'ok');
}

async function startLocalRecorderMic() {
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    pcmSampleRate = audioCtx.sampleRate || 48000;
    preRollChunks = []; utteranceChunks = []; vadSpeaking = false; vadSilenceMs = 0; vadSpeechMs = 0;
    const src = audioCtx.createMediaStreamSource(mediaStream);
    scriptNode = audioCtx.createScriptProcessor(4096, 1, 1);
    const frameMs = (4096 / pcmSampleRate) * 1000;
    scriptNode.onaudioprocess = (ev) => {
      if (!micDesired || vadBusyTranscribing || speechBusy) {
        if (vadSpeaking) { vadSpeaking = false; utteranceChunks = []; vadSilenceMs = 0; vadSpeechMs = 0; }
        return;
      }
      const chunk = new Float32Array(ev.inputBuffer.getChannelData(0));
      let sum = 0;
      for (let i = 0; i < chunk.length; i++) sum += chunk[i] * chunk[i];
      const rms = Math.sqrt(sum / chunk.length);

      if (!vadSpeaking) {
        preRollChunks.push(chunk);
        if (preRollChunks.length > VAD_MAX_PRE_ROLL) preRollChunks.shift();
        if (rms >= VAD_THRESHOLD) {
          vadSpeaking = true;
          vadSilenceMs = 0;
          vadSpeechMs = frameMs;
          utteranceChunks = preRollChunks.slice();
          preRollChunks = [];
          setMicUI(true, 'Hearing you...', 'warn');
        }
      } else {
        utteranceChunks.push(chunk);
        if (rms >= VAD_THRESHOLD) {
          vadSilenceMs = 0;
          vadSpeechMs += frameMs;
        } else {
          vadSilenceMs += frameMs;
          if (vadSilenceMs >= VAD_END_SILENCE_MS) {
            const done = utteranceChunks;
            const spokeMs = vadSpeechMs;
            vadSpeaking = false; utteranceChunks = []; vadSilenceMs = 0; vadSpeechMs = 0;
            if (spokeMs >= VAD_MIN_SPEECH_MS) flushUtteranceToWhisper(done);
            else setMicUI(true, 'Listening (hands-free)...', 'ok');
          }
        }
      }
    };
    src.connect(scriptNode);
    scriptNode.connect(audioCtx.destination);
    micMode = 'local';
    micDesired = true;
    setMicUI(true, 'Listening (hands-free)...', 'ok');
  } catch (e) {
    micDesired = false; micMode = 'idle';
    setMicUI(false, 'Mic denied', 'err');
    addFeedNote('Microphone Error', String(e));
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
    recognition.onstart = () => setMicUI(true, 'Listening...', 'ok');
    recognition.onresult = (ev) => {
      let interim = '';
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const t = ev.results[i][0].transcript;
        if (ev.results[i].isFinal) sessionFinal += t + ' '; else interim += t;
      }
      box.value = [speechPrefix, speechCommitted, sessionFinal, interim].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
    };
    recognition.onerror = (ev) => {
      if (ev.error === 'network' || ev.error === 'service-not-allowed') {
        micDesired = false;
        try { recognition.abort(); } catch (_) {}
        startLocalRecorderMic();
      }
    };
    recognition.onend = () => {
      if (sessionFinal.trim()) speechCommitted = (speechCommitted + ' ' + sessionFinal).trim();
      if (micDesired) setTimeout(() => { if (micDesired) { try { boot(); } catch (_) {} } }, 120);
      else {
        micMode = 'idle';
        syncUrlsFromComposer(true);
        setMicUI(false, box.value.trim() ? 'Captured' : 'Mic ready', 'ok');
        if (box.value.trim() && document.getElementById('autoRunMic').checked) runComposer();
      }
    };
    try { recognition.start(); } catch (_) { startLocalRecorderMic(); }
  };
  boot();
}

function toggleMic() {
  if (micDesired) {
    micDesired = false;
    if (micMode === 'local') stopHandsFreeMic();
    else if (micMode === 'webspeech' && recognition) recognition.stop();
    else setMicUI(false, 'Mic ready', 'ok');
    return;
  }
  if (desktop && desktop.isDesktop) startLocalRecorderMic();
  else startWebSpeechContinuous();
}

// =========================================================================
// Serialized Voice Queue (Visible inline strip + live timer + NO overlapping)
// =========================================================================
const speechQueue = [];
let speechBusy = false;
let speechTimer = null;

function setVoiceStrip(show, badge, cls, text) {
  const strip = document.getElementById('voiceStrip');
  const b = document.getElementById('voiceStripBadge');
  const t = document.getElementById('voiceStripText');
  if (strip) strip.classList.toggle('show', Boolean(show));
  if (b) { b.innerHTML = `<span class="dot"></span>${esc(badge)}`; b.className = 'pill ' + (cls || 'ok'); }
  if (t) t.textContent = text;
}

function enqueueSpeechEvents(events) {
  if (!Array.isArray(events) || !events.length) return;
  events.forEach(ev => { if (ev && ev.speak && ev.text) speechQueue.push(ev); });
  document.getElementById('queueState').textContent = `${speechQueue.length + (speechBusy ? 1 : 0)} queued`;
  if (!speechBusy) drainSpeechQueue();
}

async function drainSpeechQueue() {
  if (speechBusy) return;
  speechBusy = true;
  const out = document.getElementById('voiceOut');
  const qState = document.getElementById('queueState');
  const player = document.getElementById('inlineVoicePlayer') || document.getElementById('voicePlayer');
  const tabPlayer = document.getElementById('voicePlayer');
  while (speechQueue.length) {
    const ev = speechQueue.shift();
    const label = ev.display_name || ev.agent;
    const t0 = Date.now();
    qState.textContent = `Speaking: ${label}`;
    qState.className = 'pill warn';
    setVoiceStrip(true, `Voice: ${label}`, 'warn', `Generating ${label} via Voicebox CPU (~35s)... 0s`);
    clearInterval(speechTimer);
    speechTimer = setInterval(() => {
      const secs = Math.floor((Date.now() - t0) / 1000);
      setVoiceStrip(true, `Voice: ${label}`, 'warn', `Generating ${label} via Voicebox CPU... ${secs}s`);
    }, 1000);
    out.textContent = `Generating ${label} via Voicebox chatterbox_turbo...`;
    try {
      const r = await (await fetch('/api/speak', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ agent: ev.agent, text: ev.text, wait: true }),
      })).json();
      clearInterval(speechTimer);
      out.textContent = fmt(r);
      if (r.ok && r.audio_url) {
        const srcUrl = r.audio_url + '?t=' + Date.now();
        if (tabPlayer && tabPlayer !== player) tabPlayer.src = srcUrl;
        setVoiceStrip(true, r.cached ? `Instant: ${label}` : `Playing: ${label}`, 'ok', ev.text);
        await new Promise((resolve) => {
          const done = () => { player.removeEventListener('ended', done); player.removeEventListener('error', done); resolve(); };
          player.addEventListener('ended', done);
          player.addEventListener('error', done);
          player.src = srcUrl;
          player.play().catch((err) => {
            setVoiceStrip(true, `Click Play`, 'warn', `${label} audio ready (${err.name})`);
            resolve();
          });
        });
      } else {
        const errMsg = r.error || 'Voice generation failed';
        qState.textContent = `Voice err (${ev.agent})`;
        qState.className = 'pill err';
        setVoiceStrip(true, `Voice ERR`, 'err', `${label}: ${errMsg}`);
        addFeedNote(`Voicebox Error (${label})`, errMsg);
      }
    } catch (e) {
      clearInterval(speechTimer);
      out.textContent = String(e);
      qState.textContent = 'Voice err';
      qState.className = 'pill err';
      setVoiceStrip(true, 'Voice ERR', 'err', String(e));
      addFeedNote(`Voicebox Error (${label})`, String(e));
    }
  }
  clearInterval(speechTimer);
  qState.textContent = 'Idle';
  qState.className = 'pill ok';
  speechBusy = false;
}

function renderThoughtsHtml(thoughts) {
  if (!Array.isArray(thoughts) || !thoughts.length) return '';
  return `<details class="thoughts" open><summary>&#129504; Thoughts &amp; Execution Trace (${thoughts.length} steps)</summary>` +
    thoughts.map(t =>
      `<div class="thought-row"><span class="t-agent">${esc(t.agent)}</span><span class="t-step">${esc(t.step)}</span><span class="t-detail">${esc(t.detail)}</span></div>`
    ).join('') + `</details>`;
}
function speakTest(agent, label) {
  enqueueSpeechEvents([{ agent, display_name: label, kind: 'direct', text: `${label} online and ready.`, speak: true }]);
}

// =========================================================================
// Composer Runner (Squad Chain / Direct / Headcount / Playwright / Selenium)
// =========================================================================
async function runHeadcount() {
  switchView('mission');
  const r = await (await fetch('/api/headcount', { method: 'POST' })).json();
  addFeedCard('Roll Call / Headcount', 'ok',
    (r.voice_events || []).map(e => `<div class="muted"><b>${esc(e.display_name)}:</b> ${esc(e.text)}</div>`).join(''),
    '5 VOICES');
  if (r.ok && document.getElementById('speakBack').checked) enqueueSpeechEvents(r.voice_events);
}

async function runComposer() {
  syncUrlsFromComposer(true);
  const mode = document.getElementById('composerMode').value;
  const task = document.getElementById('swarmTask').value.trim();
  const urls = [...attachedUrlsList];

  if (mode === 'playwright' || mode === 'selenium') {
    const targetUrl = urls[0] || extractUrlsFromText(task)[0] || document.getElementById('autoUrl').value;
    switchView('mission');
    addFeedCard(`You (${mode})`, 'user', `<div>${esc(targetUrl)}</div>`);
    const card = addFeedCard(`Running ${mode}...`, '', '<div class="muted">Launching real browser &amp; capturing screenshot...</div>', 'RUNNING');
    const res = await (await fetch('/api/browser/action', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ engine: mode, action: 'screenshot', url: targetUrl, headless: true }),
    })).json();
    if (res.ok) {
      card.className = 'msg ok';
      card.innerHTML = `<div class="msg-head"><span>${esc(mode)} · ${esc(res.title || res.url)}</span><span class="pill ok"><span class="dot"></span>${res.ms}ms</span></div>` +
        `<div class="mono">${esc(res.url)}</div>` +
        `<div class="muted" style="margin-top:4px">${esc((res.text_preview || '').slice(0, 320))}</div>` +
        `<img class="shot-img" src="${esc(res.screenshot_url)}?t=${Date.now()}" />`;
    } else {
      card.className = 'msg hold';
      card.innerHTML = `<div class="msg-head"><span>${esc(mode)} Error</span><span class="pill err"><span class="dot"></span>FAILED</span></div><pre>${esc(res.error)}</pre>`;
    }
    return;
  }

  if (!task) return;
  switchView('mission');
  addFeedCard('You', 'user', `<div>${esc(task)}</div>`);
  const use_live_celtic = document.getElementById('swarmCeltic').checked;
  const sandbox_code = document.getElementById('sbCode').value;
  const card = addFeedCard('Squad Orchestrator', '', '<div class="muted">&#129504; Thinking... Running Track A (Atom &#8594; Evening &#8594; Ara) || Track B (Leo &#8594; Celtic &#8594; Ara) against live Meko...</div>', 'THINKING');

  let res;
  try {
    const resp = await fetch('/api/command', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ task, urls, use_live_celtic, sandbox_code }),
    });
    res = await resp.json();
  } catch (e) {
    card.className = 'msg hold';
    card.innerHTML = `<div class="msg-head"><span>Request Error</span><span class="pill err"><span class="dot"></span>FAIL</span></div><pre>${esc(String(e))}</pre>`;
    return;
  }

  if (!res.ok) {
    card.className = 'msg hold';
    card.innerHTML = `<div class="msg-head"><span>Error</span><span class="pill err"><span class="dot"></span>FAIL</span></div><pre>${esc(fmt(res))}</pre>`;
    return;
  }
  if (res.mode === 'headcount') {
    card.className = 'msg ok';
    card.innerHTML = `<div class="msg-head"><span>Headcount</span><span class="pill ok"><span class="dot"></span>5 VOICES</span></div>` +
      res.voice_events.map(e => `<div class="muted"><b>${esc(e.display_name)}:</b> ${esc(e.text)}</div>`).join('');
  } else if (res.mode === 'direct' || res.mode === 'chat') {
    card.className = 'msg ok';
    const tag = res.mode === 'chat' ? 'CHAT' : esc(res.source);
    card.innerHTML = `<div class="msg-head"><span>${esc(res.display_name)}</span><span class="pill ok"><span class="dot"></span>${tag}</span></div>` +
      `<div>${esc(res.reply)}</div>` + renderThoughtsHtml(res.thoughts);
  } else {
    const ok = Boolean(res.gatekeeper_approved);
    card.className = 'msg ' + (ok ? 'ok' : 'hold');
    const chainHtml = (res.review_chain || []).map((s, i) =>
      `<div class="chain-step ${s.passed?'pass':'hold'}">` +
      `<div><b>${i+1}. ${esc(s.label)}</b> <span class="pill ${s.passed?'ok':'err'}">${esc(s.status)}</span></div>` +
      `<div class="muted" style="margin-top:4px">${esc(s.reason)}</div></div>`
    ).join('');
    card.innerHTML = `<div class="msg-head"><span>Ara Gatekeeper · ${res.total_ms}ms · conv ${esc((res.conversation_id||'').slice(0,10))}</span>` +
      `<span class="pill ${ok?'ok':'err'}"><span class="dot"></span>${ok?'APPROVED':'HOLD'}</span></div>` +
      `<div class="chain-grid">${chainHtml}</div>` +
      `<div class="muted" style="margin-top:7px">${esc(res.spoken_summary || '')}</div>` +
      renderThoughtsHtml(res.thoughts);
  }
  document.getElementById('swarmTask').value = '';
  if (document.getElementById('speakBack').checked) enqueueSpeechEvents(res.voice_events || []);
}

// =========================================================================
// Browser Automation Panel (Playwright / Selenium / Fetch)
// =========================================================================
async function runBrowserAuto() {
  const engine = document.getElementById('autoEngine').value;
  const action = document.getElementById('autoAction').value;
  const url = document.getElementById('autoUrl').value.trim();
  const selector = document.getElementById('autoSelector').value.trim();
  const text = document.getElementById('autoText').value;
  const headless = document.getElementById('autoHeadless').checked;
  document.getElementById('autoOut').textContent = `Running ${engine} (${action}) on ${url}...`;
  document.getElementById('autoShotWrap').innerHTML = '';
  document.getElementById('autoLinks').innerHTML = '';
  const r = await (await fetch('/api/browser/action', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ engine, action, url, selector, text, script: text, headless }),
  })).json();
  document.getElementById('autoOut').textContent = fmt(r);
  if (r.ok && r.screenshot_url) {
    document.getElementById('autoShotWrap').innerHTML = `<img class="shot-img" src="${esc(r.screenshot_url)}?t=${Date.now()}" />`;
  }
  if (Array.isArray(r.links) && r.links.length) {
    document.getElementById('autoLinks').innerHTML = r.links.slice(0, 12).map(l =>
      `<span class="chip"><a href="#" onclick="openInSideBrowser('${esc(l.href)}');return false;">${esc(l.text || l.href.slice(0,36))}</a></span>`
    ).join('');
  }
}
async function fetchPreviewOnly() {
  const url = document.getElementById('autoUrl').value.trim();
  document.getElementById('autoOut').textContent = fmt(await (await fetch('/api/browser/fetch', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url }),
  })).json());
}

// =========================================================================
// Sandbox, Quantum, Meko, Status
// =========================================================================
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
async function searchMeko() {
  const query = document.getElementById('searchQ').value.trim();
  document.getElementById('mekoOut').textContent = fmt(await (await fetch('/api/meko/search', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({query}) })).json());
}
async function addMem() {
  const text = document.getElementById('memText').value.trim();
  document.getElementById('mekoOut').textContent = fmt(await (await fetch('/api/meko/add', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({agent:'Daniel', text}) })).json());
}
async function mekoSelfLearning() { document.getElementById('mekoOut').textContent = fmt(await (await fetch('/api/meko/selflearning')).json()); }
let mekoToolsCache = [];
async function loadMekoToolDropdown() {
  const sel = document.getElementById('mekoToolSelect');
  try {
    const r = await (await fetch('/api/meko/tools')).json();
    const list = ((r.tools && r.tools.tools) ? r.tools.tools : []).slice().sort((a,b) => (a.name||'').localeCompare(b.name||''));
    mekoToolsCache = list;
    sel.innerHTML = list.map(t => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join('') || '<option value="">No tools</option>';
    if (list.some(t => t.name === 'datapack_describe')) sel.value = 'datapack_describe';
    onMekoToolPick();
  } catch (e) { sel.innerHTML = '<option value="">Error loading tools</option>'; }
}
function onMekoToolPick() {
  const spec = mekoToolsCache.find(t => t.name === document.getElementById('mekoToolSelect').value);
  if (!spec) return;
  const req = (spec.inputSchema || {}).required || [];
  document.getElementById('mekoToolDesc').textContent = (spec.description || '').slice(0, 180) + (req.length ? ' | Required: ' + req.join(', ') : '');
  const tmpl = {}; req.forEach(k => tmpl[k] = '');
  document.getElementById('mekoToolArgs').value = JSON.stringify(tmpl, null, 2);
}
async function runSelectedMekoTool() {
  const tool = document.getElementById('mekoToolSelect').value;
  if (!tool) return;
  if (/(delete|revoke|unshare)/i.test(tool) && !confirm(`Run ${tool} on live Meko?`)) return;
  let args = {};
  try { args = JSON.parse(document.getElementById('mekoToolArgs').value || '{}'); }
  catch (e) { document.getElementById('mekoOut').textContent = 'JSON error: ' + e; return; }
  document.getElementById('mekoOut').textContent = `Running ${tool}...`;
  document.getElementById('mekoOut').textContent = fmt(await (await fetch('/api/meko/call', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({tool, args}) })).json());
}
async function listMekoTools() {
  const r = await (await fetch('/api/meko/tools')).json();
  const names = (r.tools && r.tools.tools) ? r.tools.tools.map(t => t.name) : r;
  document.getElementById('mekoOut').textContent = fmt(Array.isArray(names) ? {count: names.length, tools: names} : names);
}

async function refreshStatus() {
  const st = await (await fetch('/api/status')).json();
  const beSt = st.browser_engines || { playwright: {}, selenium: {} };
  const mg = st.mongo || { up: false, count: 0 };
  document.getElementById('statusPills').innerHTML =
    `<span class="pill ${st.meko.configured?'ok':'warn'}"><span class="dot"></span>Meko</span>` +
    `<span class="pill ${mg.up?'ok':'warn'}"><span class="dot"></span>Mongo ${mg.up?mg.count:'OFF'}</span>` +
    `<span class="pill ${st.voicebox.up?'ok':'err'}"><span class="dot"></span>Voicebox ${st.voicebox.up?st.voicebox.profiles.length+'×':'OFF'}</span>` +
    `<span class="pill ${st.xai_key_set?'ok':'warn'}"><span class="dot"></span>Celtic</span>` +
    `<span class="pill ${beSt.playwright.installed?'ok':'warn'}"><span class="dot"></span>Playwright</span>` +
    `<span class="pill ${beSt.selenium.installed?'ok':'warn'}"><span class="dot"></span>Selenium</span>`;

  document.getElementById('browserEngineBadges').innerHTML =
    `<span class="pill ${beSt.playwright.installed?'ok':'err'}"><span class="dot"></span>Playwright ${esc(beSt.playwright.version||'missing')}</span>` +
    `<span class="pill ${beSt.selenium.installed?'ok':'err'}"><span class="dot"></span>Selenium ${esc(beSt.selenium.version||'missing')}</span>`;

  const vbMap = {};
  (st.voicebox.profiles||[]).forEach(p => vbMap[(p.name||'').trim().toLowerCase()] = p);
  document.getElementById('agentGrid').innerHTML = Object.entries(st.agents).map(([k, a]) => {
    const vp = vbMap[k] || vbMap[(a.voicebox_client_id||'').trim().toLowerCase()];
    return `<div class="card"><h2><span>${esc(a.display_name)}</span><span class="pill ${vp?'ok':'warn'}">${vp?'BOUND':'UNBOUND'}</span></h2>` +
      `<div class="muted">${esc(a.role)}</div><div class="mono" style="margin:6px 0">${vp?esc(vp.id):'missing'}</div>` +
      `<button onclick="speakTest('${esc(k)}','${esc(a.display_name)}')">Speak Live</button></div>`;
  }).join('');

  document.getElementById('skillsCnt').textContent = st.catalog.skills_count;
  document.getElementById('skillsList').innerHTML = st.catalog.skills.map(s =>
    `<div class="card" style="padding:9px"><h2><span>${esc(s.id)}</span><span class="pill">${esc(s.owner)}</span></h2><div class="muted">${esc(s.summary)}</div></div>`
  ).join('');
  document.getElementById('twinsCnt').textContent = st.catalog.twins_tools_count;
  document.getElementById('twinsList').innerHTML = st.catalog.twins_tools.map(t => `<span class="chip">${esc(t)}.py</span>`).join('');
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
                "mongo": mongo_memory.status(),
                "voicebox": vb.status(),
                "xai_key_set": bool(os.environ.get("XAI_API_KEY", "").strip()),
                "browser_engines": be.engine_status(),
                "agents": AGENTS_CFG["agents"],
                "review_chain": AGENTS_CFG.get("review_chain", {}),
                "catalog": load_catalog(),
            })
            return
        if path == "/api/browser/engines":
            self._json({"ok": True, **be.engine_status()})
            return
        if path.startswith("/api/browser/screenshot/"):
            fname = path.rsplit("/", 1)[-1]
            try:
                p = be.resolve_screenshot_path(fname)
                self._send(200, p.read_bytes(), "image/png")
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 404)
            return
        if path == "/api/headcount":
            self._json({"ok": True, "mode": "headcount", "voice_events": build_headcount()})
            return
        if path.startswith("/api/voicebox/cache/"):
            cid = path.rsplit("/", 1)[-1]
            try:
                p = vb.get_cached_audio_path(cid)
                self._send(200, p.read_bytes(), "audio/wav")
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 404)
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
                if parsed["mode"] == "chat":
                    self._json(handle_chat_command(
                        task,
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
            if self.path == "/api/browser/action":
                self._json(be.run_browser_action(
                    str(body.get("engine") or "playwright"),
                    str(body.get("action") or "screenshot"),
                    str(body.get("url") or ""),
                    selector=str(body.get("selector") or ""),
                    text=str(body.get("text") or ""),
                    script=str(body.get("script") or ""),
                    headless=bool(body.get("headless", True)),
                ))
                return
            if self.path == "/api/browser/fetch":
                self._json(safe_fetch_preview(str(body.get("url") or "")))
                return
            if self.path == "/api/sandbox/python":
                self._json(run_python_sandbox(str(body.get("code") or "")))
                return
            if self.path == "/api/sandbox/quantum":
                if str(body.get("mode") or "").strip().lower() == "grover":
                    self._json(simulate_grover_search(int(body.get("n_qubits", 10)), body.get("target_index")))
                else:
                    self._json(simulate_2qubit_circuit(body.get("gates")))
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
    print(f"Triad Studio v3.3 running at http://127.0.0.1:{PORT}")
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
