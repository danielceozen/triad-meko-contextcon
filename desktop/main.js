// main.js — Triad Studio v3.1 (Embedded Managed Voicebox Engine + Backend + Antigravity-Style Shell)
// Directly spawns and owns:
//   - Local Voicebox server binary (voicebox-server-cuda.exe --parent-pid <pid>) when voicebox_url is local
//   - Python workbench backend (app.py) when port 8088 is not already listening
//   - 3-view desktop window:
//       Left  (60%): Studio Workbench IDE UI
//       Right top (40% x 42px): Native Side-Browser Toolbar
//       Right body (40%): Live interactive Chromium side browser (WebContentsView)
//
// Voicebox is integrated under its MIT License (see THIRD_PARTY_NOTICES.md).
const { app, BrowserWindow, WebContentsView, ipcMain, session } = require("electron");
const { spawn } = require("child_process");
const http = require("http");
const os = require("os");
const path = require("path");
const fs = require("fs");
const cfg = require("./workbench.desktop.json");

// Prevent GPU process crashes (exit_code=34) on older Intel HD drivers
app.disableHardwareAcceleration();
app.commandLine.appendSwitch("disable-gpu");
app.commandLine.appendSwitch("disable-gpu-compositing");
// Never block Voicebox <audio> autoplay after async synthesis finishes
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");

let mainWin = null;
let workbenchView = null;
let barView = null;
let sideView = null;
let sideVisible = true;
let backendProc = null;
let voiceProc = null;
let voiceMode = "external"; // "embedded" | "existing_local" | "remote_tailscale" | "missing_binary"

const BAR_HEIGHT = 42;
const REPO_ROOT = path.join(__dirname, "..");
const SHOTS_DIR = path.join(REPO_ROOT, "artifacts", "screenshots");

function httpOk(urlStr, timeoutMs = 1200) {
  return new Promise((resolve) => {
    try {
      const req = http.get(urlStr, { timeout: timeoutMs }, (res) => {
        res.resume();
        resolve(res.statusCode >= 200 && res.statusCode < 500);
      });
      req.on("error", () => resolve(false));
      req.on("timeout", () => { req.destroy(); resolve(false); });
    } catch (_) {
      resolve(false);
    }
  });
}

async function waitForHttp(urlStr, maxWaitMs = 20000) {
  const end = Date.now() + maxWaitMs;
  while (Date.now() < end) {
    if (await httpOk(urlStr, 1000)) return true;
    await new Promise((r) => setTimeout(r, 400));
  }
  return false;
}

function isLocalUrl(rawUrl) {
  try {
    const u = new URL(rawUrl);
    return u.hostname === "127.0.0.1" || u.hostname === "localhost";
  } catch (_) {
    return false;
  }
}

function findPythonExe() {
  for (const cand of ["C:\\Python314\\python.exe", "C:\\Python312\\python.exe"]) {
    if (fs.existsSync(cand)) return cand;
  }
  return "python";
}

function findVoiceboxServerBinary() {
  const appData = process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming");
  const candidates = [
    path.join(appData, "sh.voicebox.app", "backends", "cuda", "voicebox-server-cuda.exe"),
    path.join(appData, "sh.voicebox.app", "backends", "cpu", "voicebox-server.exe"),
    "C:\\Program Files\\Voicebox\\voicebox-server.exe"
  ];
  return candidates.find((p) => fs.existsSync(p)) || null;
}

function logLine(file, msg) {
  try {
    fs.appendFileSync(path.join(__dirname, file), `[${new Date().toISOString()}] ${msg}\n`);
  } catch (_) {}
}

async function ensureEmbeddedVoicebox() {
  const vbUrl = String((cfg.audio && cfg.audio.voicebox_url) || "http://127.0.0.1:17493").trim().replace(/\/+$/, "");
  if (!isLocalUrl(vbUrl)) {
    voiceMode = "remote_tailscale";
    return;
  }
  if (await httpOk(`${vbUrl}/health`, 1200)) {
    voiceMode = "existing_local";
    return;
  }
  const bin = findVoiceboxServerBinary();
  if (!bin) {
    voiceMode = "missing_binary";
    logLine("voicebox_embedded.log", "No Voicebox server binary found to spawn inside Triad Studio.");
    return;
  }
  const appData = process.env.APPDATA || path.join(os.homedir(), "AppData", "Roaming");
  const dataDir = path.join(appData, "sh.voicebox.app");
  const port = new URL(vbUrl).port || "17493";
  const outFd = fs.openSync(path.join(__dirname, "voicebox_embedded.log"), "a");
  try {
    voiceProc = spawn(
      bin,
      ["--data-dir", dataDir, "--port", port, "--parent-pid", String(process.pid), "--host", "0.0.0.0"],
      {
        windowsHide: true,
        stdio: ["ignore", outFd, outFd],
        env: { ...process.env }
      }
    );
    voiceMode = "embedded";
    voiceProc.on("exit", (code) => {
      logLine("voicebox_embedded.log", `Embedded voicebox-server exited (code=${code})`);
      voiceProc = null;
    });
    logLine("voicebox_embedded.log", `Spawned embedded ${bin} (pid=${voiceProc.pid}, parent=${process.pid})`);
    await waitForHttp(`${vbUrl}/health`, 15000);
  } catch (e) {
    voiceMode = "missing_binary";
    logLine("voicebox_embedded.log", `Spawn failed: ${e}`);
  }
}

async function ensureBackendRunning() {
  const apiUrl = String((cfg.backend && cfg.backend.url) || "http://127.0.0.1:8088").trim().replace(/\/+$/, "");
  if (await httpOk(`${apiUrl}/api/status`, 1000)) return;
  const py = findPythonExe();
  const vbUrl = String((cfg.audio && cfg.audio.voicebox_url) || "http://127.0.0.1:17493").trim().replace(/\/+$/, "");
  const outFd = fs.openSync(path.join(__dirname, "backend_embedded.log"), "a");
  backendProc = spawn(py, [path.join(REPO_ROOT, "app.py")], {
    cwd: REPO_ROOT,
    windowsHide: true,
    stdio: ["ignore", outFd, outFd],
    env: { ...process.env, VOICEBOX_URL: vbUrl }
  });
  backendProc.on("exit", (code) => {
    logLine("backend_embedded.log", `Embedded app.py exited (code=${code})`);
    backendProc = null;
  });
  logLine("backend_embedded.log", `Spawned embedded app.py (pid=${backendProc.pid})`);
  await waitForHttp(`${apiUrl}/api/status`, 10000);
}

function stopManagedChildren() {
  if (voiceProc && !voiceProc.killed) {
    try { voiceProc.kill(); } catch (_) {}
    voiceProc = null;
  }
  if (backendProc && !backendProc.killed) {
    try { backendProc.kill(); } catch (_) {}
    backendProc = null;
  }
}

function safeHttpUrl(raw) {
  const s = String(raw || "").trim();
  if (!s) return null;
  const candidate = /^https?:\/\//i.test(s) ? s : `https://${s}`;
  try {
    const u = new URL(candidate);
    if (u.protocol !== "http:" && u.protocol !== "https:") return null;
    return u.toString();
  } catch (_) {
    return null;
  }
}

function layoutViews() {
  if (!mainWin || !workbenchView || !barView || !sideView) return;
  const [w, h] = mainWin.getContentSize();
  if (!sideVisible || w < 900) {
    workbenchView.setBounds({ x: 0, y: 0, width: w, height: h });
    barView.setBounds({ x: w, y: 0, width: 0, height: 0 });
    sideView.setBounds({ x: w, y: 0, width: 0, height: 0 });
    return;
  }
  const sideWidth = Math.max(380, Math.floor(w * (cfg.browser.side_ratio || 0.40)));
  const mainWidth = Math.max(520, w - sideWidth);
  workbenchView.setBounds({ x: 0, y: 0, width: mainWidth, height: h });
  barView.setBounds({ x: mainWidth, y: 0, width: sideWidth, height: BAR_HEIGHT });
  sideView.setBounds({ x: mainWidth, y: BAR_HEIGHT, width: sideWidth, height: Math.max(100, h - BAR_HEIGHT) });
}

function pushUrlUpdate() {
  if (!barView || !sideView) return;
  try {
    const cur = sideView.webContents.getURL();
    if (cur && cur !== "about:blank") {
      barView.webContents.send("side-browser:url-changed", cur);
    }
  } catch (_) {}
}

async function createWindow() {
  session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
    const url = webContents.getURL() || "";
    if (permission === "media" && url.startsWith("http://127.0.0.1:")) {
      return callback(true);
    }
    return callback(false);
  });

  // Start embedded backend + Voicebox inside Triad Studio before painting the UI
  await ensureBackendRunning();
  ensureEmbeddedVoicebox(); // runs async in background so window appears fast!

  mainWin = new BrowserWindow({
    width: 1580,
    height: 940,
    title: "Triad Studio · Integrated Agent Desktop v3.1",
    backgroundColor: "#0d1117",
    autoHideMenuBar: true
  });

  workbenchView = new WebContentsView({
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });
  barView = new WebContentsView({
    webPreferences: {
      preload: path.join(__dirname, "browser_bar_preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });
  sideView = new WebContentsView({
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  mainWin.contentView.addChildView(workbenchView);
  mainWin.contentView.addChildView(barView);
  mainWin.contentView.addChildView(sideView);

  workbenchView.webContents.on("did-fail-load", (_e, code, desc, url) => {
    logLine("desktop_err.log", `workbench load failed (${code}): ${desc} @ ${url}`);
  });

  sideView.webContents.on("did-navigate", pushUrlUpdate);
  sideView.webContents.on("did-navigate-in-page", pushUrlUpdate);

  workbenchView.webContents.loadURL(cfg.backend.url);
  barView.webContents.loadFile(path.join(__dirname, "browser_bar.html"));
  const startUrl = safeHttpUrl(cfg.browser.default_url) || "https://mekodata.ai/";
  sideView.webContents.loadURL(startUrl);

  layoutViews();
  mainWin.on("resize", layoutViews);
  mainWin.on("closed", () => {
    mainWin = null;
    workbenchView = null;
    barView = null;
    sideView = null;
  });
}

ipcMain.handle("runtime:info", () => ({
  ok: true,
  voice_mode: voiceMode,
  voice_pid: voiceProc ? voiceProc.pid : null,
  backend_pid: backendProc ? backendProc.pid : null,
  voicebox_url: (cfg.audio && cfg.audio.voicebox_url) || "http://127.0.0.1:17493"
}));

ipcMain.handle("side-browser:navigate", async (_e, rawUrl) => {
  const url = safeHttpUrl(rawUrl);
  if (!url || !sideView) return { ok: false, error: "Invalid http(s) URL" };
  sideVisible = true;
  layoutViews();
  await sideView.webContents.loadURL(url);
  pushUrlUpdate();
  return { ok: true, url };
});

ipcMain.handle("side-browser:reload", () => {
  if (sideView) sideView.webContents.reload();
  return { ok: true };
});

ipcMain.handle("side-browser:back", () => {
  if (sideView && sideView.webContents.canGoBack()) sideView.webContents.goBack();
  return { ok: true };
});

ipcMain.handle("side-browser:forward", () => {
  if (sideView && sideView.webContents.canGoForward()) sideView.webContents.goForward();
  return { ok: true };
});

ipcMain.handle("side-browser:get-url", () => ({
  ok: true,
  url: sideView ? sideView.webContents.getURL() : ""
}));

ipcMain.handle("side-browser:send-url-to-workbench", () => {
  if (!sideView || !workbenchView) return { ok: false };
  const url = sideView.webContents.getURL();
  if (url && /^https?:\/\//i.test(url)) {
    workbenchView.webContents.send("side-browser:attach-url", url);
    return { ok: true, url };
  }
  return { ok: false, error: "No http(s) URL open" };
});

ipcMain.handle("side-browser:capture", async () => {
  if (!sideView || !workbenchView) return { ok: false, error: "Side browser unavailable" };
  try {
    fs.mkdirSync(SHOTS_DIR, { recursive: true });
    const img = await sideView.webContents.capturePage();
    const fname = `side_${Date.now()}.png`;
    fs.writeFileSync(path.join(SHOTS_DIR, fname), img.toPNG());
    const payload = {
      ok: true,
      url: sideView.webContents.getURL(),
      title: sideView.webContents.getTitle(),
      screenshot: fname,
      screenshot_url: `/api/browser/screenshot/${fname}`
    };
    workbenchView.webContents.send("side-browser:screenshot-saved", payload);
    return payload;
  } catch (e) {
    return { ok: false, error: String(e) };
  }
});

ipcMain.handle("side-browser:devtools", () => {
  if (!sideView) return { ok: false };
  if (sideView.webContents.isDevToolsOpened()) sideView.webContents.closeDevTools();
  else sideView.webContents.openDevTools({ mode: "detach" });
  return { ok: true };
});

ipcMain.handle("side-browser:set-visible", (_e, visible) => {
  sideVisible = Boolean(visible);
  layoutViews();
  return { ok: true, visible: sideVisible };
});

app.whenReady().then(createWindow);
app.on("before-quit", stopManagedChildren);
app.on("window-all-closed", () => {
  stopManagedChildren();
  if (process.platform !== "darwin") app.quit();
});
