#!/usr/bin/env node
// Use the project's Electron when its binary is available, otherwise the
// system Electron (common on Linux distributions). ELECTRON_BIN overrides both.
import { existsSync } from "node:fs"
import { spawn } from "node:child_process"
import path from "node:path"

const local =
  process.platform === "win32"
    ? path.join("node_modules", "electron", "dist", "electron.exe")
    : process.platform === "darwin"
      ? path.join("node_modules", "electron", "dist", "Electron.app", "Contents", "MacOS", "Electron")
      : path.join("node_modules", "electron", "dist", "electron")

const binary = process.env.ELECTRON_BIN || (existsSync(local) ? local : "electron")
const child = spawn(binary, [".", ...process.argv.slice(2)], { stdio: "inherit" })
for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => child.kill(signal))
}
child.on("exit", (code, signal) => {
  if (signal) process.kill(process.pid, signal)
  else process.exit(code ?? 1)
})
