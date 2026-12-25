// preload.js — Safe IPC bridge between Studio Workbench UI and Electron docked side browser
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("workbenchDesktop", {
  isDesktop: true,
  navigateSideBrowser: (url) => ipcRenderer.invoke("side-browser:navigate", url),
  reloadSideBrowser: () => ipcRenderer.invoke("side-browser:reload"),
  backSideBrowser: () => ipcRenderer.invoke("side-browser:back"),
  getSideBrowserUrl: () => ipcRenderer.invoke("side-browser:get-url"),
  setSideVisible: (visible) => ipcRenderer.invoke("side-browser:set-visible", Boolean(visible))
});
