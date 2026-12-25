// main.js — Triad + Leo + Celtic · Antigravity-Style Desktop Shell v3.0
// 3-View Layout:
//   Left  (60%): Studio Workbench IDE UI (http://127.0.0.1:8088)
//   Right top (40% x 42px): Native Side-Browser Toolbar (Back/Forward/Reload/URL/Attach/Shot/Dev)
//   Right body (40%): Live interactive Chromium side browser (WebContentsView)
const { app, BrowserWindow, WebContentsView, ipcMain, session } = require("electron");
const path = require("path");
const fs = require("fs");
const cfg = require("./workbench.desktop.json");

// Prevent GPU process crashes (exit_code=34) on older Intel HD drivers
app.disableHardwareAcceleration();
app.commandLine.appendSwitch("disable-gpu");
app.commandLine.appendSwitch("disable-gpu-compositing");

let mainWin = null;
let workbenchView = null;
let barView = null;
let sideView = null;
let sideVisible = true;
const BAR_HEIGHT = 42;
const SHOTS_DIR = path.join(__dirname, "..", "artifacts", "screenshots");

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

function createWindow() {
  session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
    const url = webContents.getURL() || "";
    if (permission === "media" && url.startsWith("http://127.0.0.1:")) {
      return callback(true);
    }
    return callback(false);
  });

  mainWin = new BrowserWindow({
    width: 1580,
    height: 940,
    title: "Triad Studio · Antigravity-Style Agent Desktop v3.0",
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
    fs.appendFileSync(
      path.join(__dirname, "desktop_err.log"),
      `[${new Date().toISOString()}] workbench load failed (${code}): ${desc} @ ${url}\n`
    );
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
app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
