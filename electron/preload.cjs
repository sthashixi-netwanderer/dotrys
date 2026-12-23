const { contextBridge, ipcRenderer } = require("electron")

contextBridge.exposeInMainWorld("dotrys", {
  platform: process.platform,
  window: {
    minimize: () => ipcRenderer.send("window:minimize"),
    maximize: () => ipcRenderer.send("window:maximize"),
    close: () => ipcRenderer.send("window:close"),
    tray: {
      get: () => ipcRenderer.invoke("tray:get"),
      set: (enabled) => ipcRenderer.send("tray:set", enabled),
    },
    onNewDownload: (callback) => {
      const listener = () => callback()
      ipcRenderer.on("tray:new-download", listener)
      return () => ipcRenderer.removeListener("tray:new-download", listener)
    },
  },
})
