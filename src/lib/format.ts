export function formatBytes(value: number | null | undefined, precision = 1): string {
  if (value == null || !Number.isFinite(value)) return "—"
  if (value === 0) return "0 B"
  const units = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"]
  const exponent = Math.min(Math.floor(Math.log(Math.max(1, value)) / Math.log(1024)), units.length - 1)
  const scaled = value / 1024 ** exponent
  return `${scaled.toFixed(exponent === 0 ? 0 : precision)} ${units[exponent]}`
}

export function formatSpeed(value: number | null | undefined): string {
  return value ? `${formatBytes(value)}/s` : "0 B/s"
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return "Calculating…"
  if (seconds < 60) return `${Math.ceil(seconds)}s left`
  if (seconds < 3600) return `${Math.ceil(seconds / 60)}m left`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ${Math.ceil((seconds % 3600) / 60)}m left`
  return `${Math.floor(seconds / 86400)}d left`
}

export function formatMediaDuration(seconds: number | null | undefined): string | null {
  if (seconds == null || !Number.isFinite(seconds)) return null
  const total = Math.round(seconds)
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const remaining = total % 60
  return hours
    ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remaining).padStart(2, "0")}`
    : `${minutes}:${String(remaining).padStart(2, "0")}`
}

export function formatPercent(downloaded: number, total: number | null | undefined): number | null {
  if (!total) return null
  return Math.min(100, Math.max(0, (downloaded / total) * 100))
}

export function hostname(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "")
  } catch {
    return "Unknown source"
  }
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—"
  return new Date(value).toLocaleDateString(undefined, { month: "short", day: "numeric" })
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—"
  return new Date(value).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  })
}

export function kibPerSecondToBytes(value: number): number {
  return Math.max(0, Math.round(value * 1024))
}

export function bytesToKibPerSecond(value: number): number {
  return Math.round((value / 1024) * 10) / 10
}

export function toLocalDateTimeInput(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0")
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}
