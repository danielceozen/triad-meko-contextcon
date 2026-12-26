// preload.js — Safe IPC bridge between Studio Workbench UI and Electron desktop shell
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("workbenchDesktop", {
  isDesktop: true,
  getRuntimeInfo: () => ipcRenderer.invoke("runtime:info"),
  navigateSideBrowser: (url) => ipcRenderer.invoke("side-browser:navigate", url),
  reloadSideBrowser: () => ipcRenderer.invoke("side-browser:reload"),
  backSideBrowser: () => ipcRenderer.invoke("side-browser:back"),
  forwardSideBrowser: () => ipcRenderer.invoke("side-browser:forward"),
  getSideBrowserUrl: () => ipcRenderer.invoke("side-browser:get-url"),
  setSideVisible: (visible) => ipcRenderer.invoke("side-browser:set-visible", Boolean(visible)),
  captureSidePage: () => ipcRenderer.invoke("side-browser:capture"),
  toggleDevTools: () => ipcRenderer.invoke("side-browser:devtools"),
  onSideUrlAttached: (cb) => {
    const fn = (_e, url) => cb(url);
    ipcRenderer.on("side-browser:attach-url", fn);
    return () => ipcRenderer.removeListener("side-browser:attach-url", fn);
  },
  onSideScreenshot: (cb) => {
    const fn = (_e, payload) => cb(payload);
    ipcRenderer.on("side-browser:screenshot-saved", fn);
    return () => ipcRenderer.removeListener("side-browser:screenshot-saved", fn);
  }
});
