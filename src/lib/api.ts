import type {
  BulkResult,
  CookieStatus,
  Job,
  JobRequest,
  ProbeInfo,
  SavedFile,
  Settings,
  SiteSearch,
  SystemInfo,
  TikTokDiscover,
  UpdateState,
  YouTubeDiscover,
} from "./types"

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? ""
const CLIENT_HEADER = { "X-Dotrys-Client": "dotrys" }
const DEFAULT_TIMEOUT_MS = 20_000

// Each browser-side budget must outlast the backend operation it waits for:
// TikTok catalog browsing runs a headless browser (120s server timeout),
// YouTube search runs yt-dlp (45s), probing runs yt-dlp (45s), update checks
// fetch PyPI (8s per package), and applying updates runs up to two package
// manager commands (300s each).
const REQUEST_TIMEOUTS: Record<string, number> = {
  "/api/discover/tiktok": 130_000,
  "/api/discover/youtube": 60_000,
  "/api/probe": 65_000,
  "/api/updates/check": 30_000,
  "/api/updates/apply": 610_000,
}

export function requestTimeoutMs(path: string): number {
  const pathname = path.split("?", 1)[0]
  return REQUEST_TIMEOUTS[pathname] ?? DEFAULT_TIMEOUT_MS
}

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = "ApiError"
    this.status = status
  }
}

function errorDetail(detail: unknown): string {
  if (typeof detail === "string") return detail
  if (Array.isArray(detail)) {
    return detail
      .map((entry) => {
        if (entry && typeof entry === "object" && "msg" in entry) {
          const location = Array.isArray((entry as { loc?: unknown }).loc)
            ? (entry as { loc: unknown[] }).loc.slice(1).join(".")
            : ""
          return `${location ? `${location}: ` : ""}${String((entry as { msg: unknown }).msg)}`
        }
        return String(entry)
      })
      .join("\n")
  }
  return "The request could not be completed."
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), requestTimeoutMs(path))
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      cache: "no-store",
      ...init,
      signal: init.signal ?? controller.signal,
      headers: {
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...CLIENT_HEADER,
        ...init.headers,
      },
    })
    const data = response.status === 204 ? null : await response.json()
    if (!response.ok) {
      throw new ApiError(errorDetail((data as { detail?: unknown } | null)?.detail), response.status)
    }
    return data as T
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError("The request timed out. The download engine may still be working.", 408)
    }
    throw error
  } finally {
    window.clearTimeout(timeout)
  }
}

export const api = {
  jobs: (signal?: AbortSignal) => request<Job[]>("/api/jobs", { signal }),
  job: (id: string) => request<Job>(`/api/jobs/${id}`),
  files: (id: string) => request<SavedFile[]>(`/api/jobs/${id}/files`),
  openFile: (jobId: string, name: string) =>
    request<{ opened: boolean }>(
      `/api/files/${encodeURIComponent(jobId)}/${encodeURIComponent(name)}/open`,
      { method: "POST" }
    ),
  revealJob: (id: string) =>
    request<{ revealed: boolean; name: string }>(`/api/jobs/${encodeURIComponent(id)}/reveal`, {
      method: "POST",
    }),
  create: (body: JobRequest) =>
    request<Job>("/api/jobs", { method: "POST", body: JSON.stringify(body) }),
  action: (id: string, action: "pause" | "resume" | "cancel" | "retry") =>
    request<Job>(`/api/jobs/${id}/${action}`, { method: "POST" }),
  remove: (id: string) => request<{ deleted: boolean }>(`/api/jobs/${id}`, { method: "DELETE" }),
  bulkAction: (action: "pause" | "resume" | "cancel" | "delete") =>
    request<BulkResult>(`/api/bulk/${action}`, { method: "POST" }),
  settings: () => request<Settings>("/api/settings"),
  saveSettings: (body: Settings) =>
    request<Settings>("/api/settings", { method: "PUT", body: JSON.stringify(body) }),
  cookieStatus: () => request<CookieStatus>("/api/cookies"),
  saveCookies: (content: string) =>
    request<CookieStatus>("/api/cookies", { method: "PUT", body: JSON.stringify({ content }) }),
  deleteCookies: () => request<CookieStatus>("/api/cookies", { method: "DELETE" }),
  system: () => request<SystemInfo>("/api/system"),
  sites: (query: string, signal?: AbortSignal) =>
    request<SiteSearch>(`/api/sites?q=${encodeURIComponent(query)}`, { signal }),
  discoverTiktok: (query: string, offset = 0, limit = 12, signal?: AbortSignal) =>
    request<TikTokDiscover>(
      `/api/discover/tiktok?q=${encodeURIComponent(query)}&offset=${offset}&limit=${limit}`,
      { signal }
    ),
  discoverYoutube: (query: string, offset = 0, limit = 12, signal?: AbortSignal) =>
    request<YouTubeDiscover>(
      `/api/discover/youtube?q=${encodeURIComponent(query)}&offset=${offset}&limit=${limit}`,
      { signal }
    ),
  probe: (url: string, mode: string, playlist = false) =>
    request<ProbeInfo>("/api/probe", { method: "POST", body: JSON.stringify({ url, mode, playlist }) }),
  updates: (signal?: AbortSignal) => request<UpdateState>("/api/updates", { signal }),
  checkUpdates: () => request<UpdateState>("/api/updates/check", { method: "POST" }),
  applyUpdates: () => request<UpdateState>("/api/updates/apply", { method: "POST" }),
  health: () => request<{ status: string }>("/api/health"),
}
