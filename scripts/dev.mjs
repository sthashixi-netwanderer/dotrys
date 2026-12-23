#!/usr/bin/env node
/**
 * One command for the whole Dotrys dev stack:
 *   npm run dev:all   -> Python engine + Vite + Electron
 *   npm run dev:web   -> Python engine + Vite (browser only)
 *
 * Ctrl+C (or closing Electron) stops every process this script started.
 */
import { spawn } from "node:child_process"
import { existsSync } from "node:fs"
import path from "node:path"
import { setTimeout as sleep } from "node:timers/promises"

const projectRoot = path.resolve(import.meta.dirname, "..")
const webOnly = process.argv.includes("--web-only")
const check = process.argv.includes("--check")
const devOrigin = "http://127.0.0.1:5173"
const backendUrl = "http://127.0.0.1:8765"

const children = new Set()
let backendOwned = false
let shuttingDown = false
let exitCode = 0

function findPython() {
  if (process.env.DOTRYS_PYTHON) return process.env.DOTRYS_PYTHON
  const candidates =
    process.platform === "win32"
      ? [path.join(projectRoot, ".venv", "Scripts", "python.exe"), "python"]
      : [path.join(projectRoot, ".venv", "bin", "python"), "python3", "python"]
  return candidates.find((candidate) =>
    candidate.includes(path.sep) ? existsSync(candidate) : true
  )
}

function start(command, args, options = {}) {
  const child = spawn(command, args, {
    cwd: projectRoot,
    stdio: "inherit",
    env: process.env,
    ...options,
  })
  children.add(child)
  child.once("exit", (code, signal) => {
    children.delete(child)
    if (!shuttingDown) {
      const reason = signal ? `signal ${signal}` : `code ${code}`
      console.error(`\n[dev] ${path.basename(command)} exited with ${reason}; stopping the stack.`)
      exitCode = code || 1
      void shutdown()
    }
  })
  child.once("error", (error) => {
    console.error(`[dev] Could not start ${command}: ${error.message}`)
    exitCode = 1
    void shutdown()
  })
  return child
}

function terminate(child) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return
  if (process.platform === "win32") {
    spawn("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore" })
  } else {
    child.kill("SIGTERM")
  }
}

async function shutdown() {
  if (shuttingDown) return
  shuttingDown = true
  const running = [...children]
  for (const child of running.reverse()) terminate(child)
  const deadline = Date.now() + 8000
  while ([...children].some((child) => child.exitCode === null && child.signalCode === null) && Date.now() < deadline) {
    await sleep(50)
  }
  for (const child of children) {
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL")
  }
  await sleep(100)
  process.exit(exitCode)
}

async function healthy(url) {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(1200) })
    return response.ok
  } catch {
    return false
  }
}

async function devOriginAllowed() {
  try {
    const response = await fetch(`${backendUrl}/api/jobs`, {
      method: "OPTIONS",
      headers: { Origin: devOrigin, "Access-Control-Request-Method": "POST" },
      signal: AbortSignal.timeout(2000),
    })
    return (
      response.status === 204 &&
      response.headers.get("access-control-allow-origin") === devOrigin
    )
  } catch {
    return false
  }
}

async function waitFor(label, check, timeout = 40_000) {
  const deadline = Date.now() + timeout
  while (Date.now() < deadline) {
    if (shuttingDown) throw new Error("Stack is shutting down")
    if (await check()) return
    await sleep(180)
  }
  throw new Error(`Timed out waiting for ${label}`)
}

async function main() {
  process.on("SIGINT", () => void shutdown())
  process.on("SIGTERM", () => void shutdown())

  if (await healthy(`${backendUrl}/api/health`)) {
    console.log("[dev] Reusing the Dotrys engine already running on 127.0.0.1:8765")
    if (!(await devOriginAllowed())) {
      throw new Error(
        "That engine does not allow the Vite origin. Stop it, or restart it with " +
          `DOTRYS_DEV_ORIGIN=${devOrigin}.`
      )
    }
  } else {
    const python = findPython()
    if (!python) throw new Error("Python was not found. Create .venv or set DOTRYS_PYTHON.")
    console.log("[dev] Starting the Python download engine…")
    start(python, ["-m", "dotrys", "--host", "127.0.0.1", "--port", "8765"], {
      env: { ...process.env, DOTRYS_DEV_ORIGIN: devOrigin, PYTHONUNBUFFERED: "1" },
    })
    backendOwned = true
    await waitFor("the download engine", () => healthy(`${backendUrl}/api/health`))
  }

  console.log("[dev] Starting Vite…")
  start(process.execPath, [path.join(projectRoot, "node_modules", "vite", "bin", "vite.js")])
  await waitFor("the Vite frontend", () => healthy("http://127.0.0.1:5173"))

  if (!webOnly) {
    console.log("[dev] Opening the Electron desktop shell…")
    const electronArgs = [path.join(projectRoot, "scripts", "electron-run.mjs")]
    if (check) {
      electronArgs.push("--smoke-test", "--smoke-output=test-results/electron-dev-smoke.png")
    }
    const electron = start(process.execPath, electronArgs, {
      env: { ...process.env, VITE_DEV_SERVER_URL: devOrigin, DOTRYS_BACKEND_URL: backendUrl },
    })
    if (check) {
      exitCode = await new Promise((resolve) => electron.once("exit", (code) => resolve(code ?? 1)))
      await shutdown()
      return
    }
  }

  const stopLabel = backendOwned
    ? webOnly
      ? "stops engine and frontend"
      : "stops engine, frontend and desktop"
    : "leaves the reused engine running"
  console.log(
    [
      "",
      "  Dotrys dev stack is ready",
      `  Frontend  ${devOrigin}`,
      `  Engine    ${backendUrl}`,
      webOnly ? "  Desktop   not opened (web-only mode)" : "  Desktop   Electron window",
      `  Stop      Ctrl+C (${stopLabel})`,
      "",
    ].join("\n")
  )
}

main().catch((error) => {
  console.error(`[dev] ${error.message}`)
  exitCode = 1
  void shutdown()
})
