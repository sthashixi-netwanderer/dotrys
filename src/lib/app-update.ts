import type { AppUpdateInfo } from "./types"

const DISMISSED_KEY = "dotrys.app-update.dismissed"
const RELEASE_PREFIX = "https://github.com/sthashixi-netwanderer/dotrys/releases/"

export function safeReleaseUrl(update: AppUpdateInfo | null | undefined): string | null {
  const url = update?.url
  return typeof url === "string" && url.startsWith(RELEASE_PREFIX) ? url : null
}

export function readDismissedAppVersion(): string | null {
  try {
    return window.localStorage.getItem(DISMISSED_KEY)
  } catch {
    return null
  }
}

export function dismissAppVersion(version: string | null | undefined): void {
  if (!version) return
  try {
    window.localStorage.setItem(DISMISSED_KEY, version)
  } catch {
    // Private mode or disabled storage: the prompt can reappear next launch.
  }
}

export function openAppRelease(update: AppUpdateInfo | null | undefined): boolean {
  const url = safeReleaseUrl(update)
  if (!url) return false
  window.open(url, "_blank", "noopener,noreferrer")
  return true
}
