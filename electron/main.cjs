const { app, BrowserWindow, ipcMain, shell, Tray, Menu, nativeImage } = require("electron")
const { spawn } = require("node:child_process")
const fs = require("node:fs")
const net = require("node:net")
const os = require("node:os")
const path = require("node:path")

const projectRoot = path.resolve(__dirname, "..")
const testRoot = app.isPackaged ? path.join(os.tmpdir(), "dotrys-smoke") : path.join(projectRoot, "test-results")
const DEFAULT_BACKEND_PORT = Number(process.env.DOTRYS_BACKEND_PORT) || 8765
const DEFAULT_BACKEND_URL = `http://127.0.0.1:${DEFAULT_BACKEND_PORT}`
const smokeTest = process.argv.includes("--smoke-test")
const smokeOutputArg = process.argv.find((argument) => argument.startsWith("--smoke-output="))
const smokeOutput = smokeOutputArg
  ? path.resolve(smokeOutputArg.split("=")[1])
  : path.join(testRoot, "electron-smoke.png")
const devServerUrl = process.env.VITE_DEV_SERVER_URL
if (smokeTest) {
  app.disableHardwareAcceleration()
  app.setPath("userData", path.join(testRoot, "electron-userdata"))
}

let backendProcess = null
let mainWindow = null
let tray = null
let trayMenu = null
let trayAvailable = false
let closeToTray = true
let backendUrl = process.env.DOTRYS_BACKEND_URL || DEFAULT_BACKEND_URL
let quitting = false

app.setName("Dotrys")

function trayPreferencePath() {
  return path.join(app.getPath("userData"), "tray.json")
}

function loadTrayPreference() {
  try {
    const value = JSON.parse(fs.readFileSync(trayPreferencePath(), "utf8"))
    return typeof value.closeToTray === "boolean" ? value.closeToTray : true
  } catch {
    return true
  }
}

function saveTrayPreference() {
  try {
    fs.mkdirSync(path.dirname(trayPreferencePath()), { recursive: true })
    fs.writeFileSync(trayPreferencePath(), JSON.stringify({ closeToTray }))
  } catch (error) {
    console.error("Could not save the tray preference", error)
  }
}

function showMainWindow() {
  if (!mainWindow) return
  if (mainWindow.isMinimized()) mainWindow.restore()
  mainWindow.show()
  mainWindow.focus()
}

function ensureWindowsDesktopShortcut() {
  if (process.platform !== "win32" || !app.isPackaged) return
  const marker = path.join(app.getPath("userData"), "desktop-shortcut-v1")
  const shortcut = path.join(app.getPath("desktop"), "Dotrys.lnk")
  try {
    if (fs.existsSync(marker)) return
    if (!fs.existsSync(shortcut)) {
      const created = shell.writeShortcutLink(shortcut, "create", {
        target: process.execPath,
        cwd: path.dirname(process.execPath),
        description: "Dotrys — your downloads, under control",
        icon: process.execPath,
        iconIndex: 0,
        appUserModelId: "com.dotrys.app",
      })
      if (!created) {
        console.error("Could not create the Dotrys desktop shortcut")
        return
      }
    }
    fs.mkdirSync(path.dirname(marker), { recursive: true })
    fs.writeFileSync(marker, new Date().toISOString())
  } catch (error) {
    console.error("Could not create the Dotrys desktop shortcut:", error)
  }
}

function createTray() {
  try {
    const icon = nativeImage
      .createFromPath(path.join(__dirname, "assets", "icon.png"))
      .resize({ width: 22, height: 22 })
    tray = new Tray(icon)
    tray.setToolTip("Dotrys")
    tray.setContextMenu(
      (trayMenu = Menu.buildFromTemplate([
        { label: "Show Dotrys", click: showMainWindow },
        {
          label: "New download",
          click: () => {
            showMainWindow()
            mainWindow?.webContents.send("tray:new-download")
          },
        },
        { type: "separator" },
        {
          label: "Quit Dotrys",
          click: () => {
            quitting = true
            app.quit()
          },
        },
      ]))
    )
    // macOS already opens the context menu on left-click because one is set.
    // Windows only opens it on right-click, so show it on left-click too.
    tray.on("click", () => {
      if (process.platform === "darwin" || !trayMenu || !tray || tray.isDestroyed()) return
      try {
        tray.popUpContextMenu(trayMenu)
      } catch (error) {
        console.error("Could not open the tray menu:", error)
      }
    })
    tray.on("double-click", showMainWindow)
    trayAvailable = true
  } catch (error) {
    console.error("System tray is unavailable:", error)
    tray = null
    trayAvailable = false
  }
}

function setTrayEnabled(enabled) {
  closeToTray = enabled
  saveTrayPreference()
  if (enabled && !trayAvailable) createTray()
}

function backendHealthy(url) {
  return fetch(`${url}/api/health`, { signal: AbortSignal.timeout(1500) })
    .then((response) => response.ok)
    .catch(() => false)
}

async function waitUntilHealthy(url, timeout = 30_000) {
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    if (await backendHealthy(url)) return true
    await new Promise((resolve) => setTimeout(resolve, 150))
  }
  return false
}

function portInUse(port) {
  return new Promise((resolve) => {
    const server = net.createServer()
    server.once("error", () => resolve(true))
    server.once("listening", () => server.close(() => resolve(false)))
    server.listen(port, "127.0.0.1")
  })
}

function findFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer()
    server.once("error", reject)
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address()
      server.close(() => resolve(port))
    })
  })
}

function packagedBackend() {
  if (process.env.DOTRYS_BACKEND_EXECUTABLE) {
    if (fs.existsSync(process.env.DOTRYS_BACKEND_EXECUTABLE)) return process.env.DOTRYS_BACKEND_EXECUTABLE
  }
  const name = process.platform === "win32" ? "dotrys-engine.exe" : "dotrys-engine"
  const candidate = path.join(process.resourcesPath, "backend", name)
  if (app.isPackaged && fs.existsSync(candidate)) return candidate
  return null
}

function findPython() {
  if (process.env.DOTRYS_PYTHON) return process.env.DOTRYS_PYTHON
  const candidates =
    process.platform === "win32"
      ? [path.join(projectRoot, ".venv", "Scripts", "python.exe"), "python"]
      : [path.join(projectRoot, ".venv", "bin", "python"), "python3", "python"]
  return candidates.find((candidate) => candidate.includes(path.sep) ? fs.existsSync(candidate) : true)
}

function stopBackend() {
  const child = backendProcess
  backendProcess = null
  if (!child || child.exitCode !== null || child.signalCode !== null) return null
  if (process.platform === "win32") {
    spawn("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore" })
  } else {
    child.kill("SIGTERM")
  }
  return child
}

async function stopBackendAndWait() {
  const child = stopBackend()
  if (!child) return
  await Promise.race([
    new Promise((resolve) => child.once("exit", resolve)),
    new Promise((resolve) => setTimeout(resolve, 6000)),
  ])
  if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL")
}

async function ensureBackend() {
  const backendPort = Number(new URL(backendUrl).port || 80)
  if (process.env.DOTRYS_BACKEND_URL) {
    if (!(await waitUntilHealthy(backendUrl))) {
      throw new Error(`No Dotrys backend responds at ${backendUrl}`)
    }
    return
  }
  if (await backendHealthy(backendUrl)) return
  if (await portInUse(backendPort)) {
    throw new Error(`Port ${backendPort} is used by another application. Stop it or set DOTRYS_BACKEND_URL.`)
  }
  const packaged = packagedBackend()
  const python = packaged ? null : findPython()
  if (!packaged && !python) {
    throw new Error("Python was not found. Set DOTRYS_PYTHON or create a .venv.")
  }
  const backendEnv = { ...process.env, PYTHONUNBUFFERED: "1" }
  if (devServerUrl) {
    backendEnv.DOTRYS_DEV_ORIGIN = new URL(devServerUrl).origin
  }
  if (smokeTest) {
    backendEnv.DOTRYS_DATA_DIR = path.join(testRoot, "electron-data")
    backendEnv.DOTRYS_DOWNLOAD_DIR = path.join(testRoot, "electron-downloads")
    backendEnv.DOTRYS_ALLOW_PRIVATE_NETWORK = "1"
    backendEnv.DOTRYS_DISABLE_UPDATE_CHECK = "1"
  }
  backendProcess = spawn(
    packaged || python,
    packaged
      ? ["--host", "127.0.0.1", "--port", String(backendPort)]
      : ["-m", "dotrys", "--host", "127.0.0.1", "--port", String(backendPort)],
    {
      cwd: packaged ? path.dirname(packaged) : projectRoot,
      env: backendEnv,
      stdio: smokeTest ? ["ignore", "pipe", "pipe"] : "ignore",
      windowsHide: true,
    }
  )
  if (smokeTest) {
    backendProcess.stdout.on("data", (chunk) => process.stdout.write(`[backend] ${chunk}`))
    backendProcess.stderr.on("data", (chunk) => process.stderr.write(`[backend] ${chunk}`))
  }
  backendProcess.once("exit", (code) => {
    if (!quitting && code && !smokeTest) {
      console.error(`Dotrys backend exited with code ${code}`)
    }
    backendProcess = null
  })
  if (!(await waitUntilHealthy(backendUrl))) {
    throw new Error("The Dotrys backend did not become ready. Check Python dependencies and the terminal output.")
  }
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1440,
    height: 960,
    minWidth: 960,
    minHeight: 640,
    show: false,
    frame: false,
    backgroundColor: "#f6f7f2",
    title: "Dotrys",
    icon: path.join(__dirname, "assets", "icon.png"),
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  })
  win.once("ready-to-show", () => win.show())
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url)) void shell.openExternal(url)
    return { action: "deny" }
  })
  win.webContents.on("will-navigate", (event, url) => {
    const allowed = devServerUrl ? url.startsWith(devServerUrl) : url.startsWith(backendUrl)
    if (!allowed) event.preventDefault()
  })
  win.on("close", (event) => {
    if (!quitting && closeToTray && trayAvailable) {
      event.preventDefault()
      win.hide()
    }
  })
  win.on("closed", () => {
    mainWindow = null
  })
  mainWindow = win
  return win
}

async function finishSmoke(code) {
  await stopBackendAndWait()
  app.exit(code)
}

async function runSmokeTest(win) {
  const timeout = setTimeout(() => {
    console.error("Electron smoke test timed out")
    void finishSmoke(1)
  }, 60_000)
  try {
    // createWindow's caller already awaited win.loadURL(), so the renderer has
    // finished loading; wait briefly for the first data poll before capturing.
    await new Promise((resolve) => setTimeout(resolve, 2500))
    const state = await win.webContents.executeJavaScript(
      `({ title: document.title, text: document.body.innerText, heading: document.querySelector("h1")?.textContent, rootChildren: document.getElementById("root")?.children.length, width: innerWidth, height: innerHeight })`
    )
    const image = await win.webContents.capturePage()
    fs.mkdirSync(path.dirname(smokeOutput), { recursive: true })
    fs.writeFileSync(smokeOutput, image.toPNG())
    const report = {
      ...state,
      url: win.webContents.getURL(),
      screenshot: smokeOutput,
      tray: { available: trayAvailable, closeToTray, api: await win.webContents.executeJavaScript("Boolean(window.dotrys?.window?.tray)") },
    }
    fs.writeFileSync(`${smokeOutput}.json`, JSON.stringify(report, null, 2))
    console.log(JSON.stringify(report))
    const passed = state.rootChildren > 0 && Boolean(state.heading) && !state.text.includes("Can’t reach the download engine")
    clearTimeout(timeout)
    await finishSmoke(passed ? 0 : 1)
  } catch (error) {
    clearTimeout(timeout)
    console.error(error)
    await finishSmoke(1)
  }
}

const gotLock = app.requestSingleInstanceLock()
if (!gotLock) {
  app.quit()
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore()
      mainWindow.focus()
    }
  })

  app.whenReady().then(async () => {
    app.setAppUserModelId("com.dotrys.app")
    ensureWindowsDesktopShortcut()
    ipcMain.on("window:minimize", (event) => BrowserWindow.fromWebContents(event.sender)?.minimize())
    ipcMain.on("window:maximize", (event) => {
      const win = BrowserWindow.fromWebContents(event.sender)
      if (!win) return
      win.isMaximized() ? win.unmaximize() : win.maximize()
    })
    ipcMain.on("window:close", (event) => BrowserWindow.fromWebContents(event.sender)?.close())
    ipcMain.handle("tray:get", () => ({ closeToTray, available: trayAvailable }))
    ipcMain.on("tray:set", (_event, enabled) => {
      if (typeof enabled === "boolean") setTrayEnabled(enabled)
    })

    try {
      if (smokeTest) {
        fs.rmSync(path.join(testRoot, "electron-data"), { recursive: true, force: true })
        fs.rmSync(path.join(testRoot, "electron-downloads"), { recursive: true, force: true })
        fs.rmSync(path.join(testRoot, "electron-userdata"), { recursive: true, force: true })
        if (!devServerUrl && !process.env.DOTRYS_BACKEND_URL) {
          backendUrl = `http://127.0.0.1:${await findFreePort()}`
        }
      }
      closeToTray = loadTrayPreference()
      if (closeToTray) {
        createTray()
        if (!trayAvailable) closeToTray = false
      }
      await ensureBackend()
      const win = createWindow()
      await win.loadURL(devServerUrl || `${backendUrl}/`)
      if (smokeTest) await runSmokeTest(win)
    } catch (error) {
      console.error(error)
      const { dialog } = require("electron")
      dialog.showErrorBox("Dotrys could not start", String(error?.message || error))
      await stopBackendAndWait()
      app.exit(1)
    }
  })

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin" && !(closeToTray && trayAvailable)) app.quit()
  })

  let allowQuit = false
  app.on("before-quit", (event) => {
    quitting = true
    if (allowQuit || !backendProcess) return
    event.preventDefault()
    void stopBackendAndWait().finally(() => {
      allowQuit = true
      app.quit()
    })
  })
}
