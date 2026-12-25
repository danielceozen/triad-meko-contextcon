// main.js — Triad + Leo + Celtic Desktop Shell with Docked Live Side Browser
// Uses WebContentsView (Electron 33+) so the workbench stays on the left and the
// live browser sits cleanly docked on the right with independent navigation.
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
let sideView = null;
let sideVisible = true;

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
  if (!mainWin || !workbenchView || !sideView) return;
  const [w, h] = mainWin.getContentSize();
  if (!sideVisible || w < 900) {
    workbenchView.setBounds({ x: 0, y: 0, width: w, height: h });
    sideView.setBounds({ x: w, y: 0, width: 0, height: 0 });
    return;
  }
  const sideWidth = Math.max(360, Math.floor(w * (cfg.browser.side_ratio || 0.36)));
  const mainWidth = Math.max(540, w - sideWidth);
  workbenchView.setBounds({ x: 0, y: 0, width: mainWidth, height: h });
  sideView.setBounds({ x: mainWidth, y: 0, width: sideWidth, height: h });
}

function createWindow() {
  // Allow mic capture strictly for our local workbench origin
  session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
    const url = webContents.getURL() || "";
    if (permission === "media" && url.startsWith("http://127.0.0.1:")) {
      return callback(true);
    }
    return callback(false);
  });

  mainWin = new BrowserWindow({
    width: 1540,
    height: 920,
    title: "Triad + Leo + Celtic · Studio Workbench v2.1",
    backgroundColor: "#0b0f14",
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
  sideView = new WebContentsView({
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  mainWin.contentView.addChildView(workbenchView);
  mainWin.contentView.addChildView(sideView);

  workbenchView.webContents.on("did-fail-load", (_e, code, desc, url) => {
    fs.appendFileSync(
      path.join(__dirname, "desktop_err.log"),
      `[${new Date().toISOString()}] workbench load failed (${code}): ${desc} @ ${url}\n`
    );
  });

  workbenchView.webContents.loadURL(cfg.backend.url);
  const startUrl = safeHttpUrl(cfg.browser.default_url) || "https://mekodata.ai/";
  sideView.webContents.loadURL(startUrl);

  layoutViews();
  mainWin.on("resize", layoutViews);
  mainWin.on("closed", () => { mainWin = null; workbenchView = null; sideView = null; });
}

ipcMain.handle("side-browser:navigate", async (_e, rawUrl) => {
  const url = safeHttpUrl(rawUrl);
  if (!url || !sideView) return { ok: false, error: "Invalid http(s) URL" };
  sideVisible = true;
  layoutViews();
  await sideView.webContents.loadURL(url);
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

ipcMain.handle("side-browser:get-url", () => ({
  ok: true,
  url: sideView ? sideView.webContents.getURL() : ""
}));

ipcMain.handle("side-browser:set-visible", (_e, visible) => {
  sideVisible = Boolean(visible);
  layoutViews();
  return { ok: true, visible: sideVisible };
});

app.whenReady().then(createWindow);
app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
