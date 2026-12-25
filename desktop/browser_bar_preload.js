// browser_bar_preload.js — IPC bridge for docked side-browser toolbar
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("sideBar", {
  nav: (url) => ipcRenderer.invoke("side-browser:navigate", url),
  back: () => ipcRenderer.invoke("side-browser:back"),
  forward: () => ipcRenderer.invoke("side-browser:forward"),
  reload: () => ipcRenderer.invoke("side-browser:reload"),
  attach: () => ipcRenderer.invoke("side-browser:send-url-to-workbench"),
  capture: () => ipcRenderer.invoke("side-browser:capture"),
  devtools: () => ipcRenderer.invoke("side-browser:devtools"),
  hide: () => ipcRenderer.invoke("side-browser:set-visible", false),
  onUrlChanged: (cb) => ipcRenderer.on("side-browser:url-changed", (_e, url) => cb(url))
});
