export type JobStatus =
  | "queued"
  | "probing"
  | "downloading"
  | "processing"
  | "paused"
  | "completed"
  | "failed"
  | "cancelled"

export type DownloadMode = "auto" | "media" | "file"
export type Quality = "best" | "2160" | "1080" | "720" | "480" | "audio"
export type CollectionKind = "tiktok-shortdrama" | "youtube-playlist"

export interface Job {
  id: string
  url: string
  mode: DownloadMode
  quality: Quality
  playlist: boolean
  subtitles: boolean
  filename: string | null
  rate_limit: number | null
  priority: number
  scheduled_at: string | null
  status: JobStatus
  title: string
  downloaded: number
  total: number | null
  speed: number
  eta: number | null
  error: string | null
  engine: "media" | "file" | null
  current_item: string | null
  auto_retries?: number
  retry_at?: string | null
  thumbnail_url?: string | null
  collection_id?: string | null
  collection_kind?: CollectionKind | null
  collection_title?: string | null
  episode?: number | null
  created_at: string
  updated_at: string
  completed_at: string | null
  worker_pid?: number | null
}

export interface JobRequest {
  url: string
  mode?: DownloadMode
  quality?: Quality
  playlist?: boolean
  subtitles?: boolean
  filename?: string | null
  rate_limit?: number | null
  priority?: number
  scheduled_at?: string | null
  collection_id?: string | null
  collection_kind?: CollectionKind | null
  collection_title?: string | null
  episode?: number | null
}

export interface BulkResult {
  action: "pause" | "resume" | "cancel" | "delete"
  changed: number
  skipped: number
}

export interface Settings {
  max_concurrent: number
  rate_limit: number
}

export interface SystemInfo {
  name: string
  version: string
  yt_dlp_version: string
  python: string
  platform: string
  ffmpeg: boolean
  ffprobe: boolean
  js_runtime: string | null
  extractor_count: number
  download_dir: string
  disk_free: number
  disk_total: number
  disk_used: number
  cookies_configured: boolean
  proxy_configured: boolean
  private_network_enabled: boolean
  update_check_enabled: boolean
  update_interval: number
}

export interface UpdateEntry {
  package: string
  installed: string | null
  latest: string
}

export interface AppUpdateInfo {
  current: string
  latest: string | null
  available: boolean
  name: string | null
  url: string | null
  published_at: string | null
  checked_at: string | null
  error: string | null
}

export interface UpdateState {
  checked_at: string | null
  installed: Record<string, string | null>
  latest: Record<string, string>
  updates: UpdateEntry[]
  error: string | null
  checking: boolean
  applying: boolean
  restart_required: boolean
  last_result: string | null
  app?: AppUpdateInfo
}

export interface MediaFormat {
  id: string | null
  ext: string | null
  height: number | null
  note: string | null
  size: number | null
}

export interface CollectionEntry {
  index: number
  title: string
  url: string
}

export interface CollectionInfo {
  kind: CollectionKind
  collection_id?: string
  drama_id?: string
  entries: CollectionEntry[]
  episode_count: number | null
  message: string | null
}

export interface ProbeInfo {
  engine: "media" | "file"
  title: string
  duration?: number | null
  extractor?: string | null
  playlist_count?: number | null
  formats?: MediaFormat[]
  size?: number | null
  content_type?: string
  resumable?: boolean
  collection?: CollectionInfo
}

export interface SavedFile {
  name: string
  size: number
  url: string
  media_type?: string | null
  preview_url?: string | null
}

export interface SiteSearch {
  total: number
  sites: string[]
}

export interface TikTokDrama {
  id: string
  title: string
  episode_count: number
  free: boolean | null
  url: string
  thumbnail: string | null
}

export interface TikTokDiscover {
  dramas: TikTokDrama[]
  note: string | null
  offset: number
  next_offset: number
  has_more: boolean
  total?: number
}

export interface YouTubeVideo {
  title: string
  url: string
  channel: string | null
  duration: number | null
  view_count: number | null
  kind: "video" | "playlist"
  thumbnail: string | null
}

export interface YouTubeDiscover {
  videos: YouTubeVideo[]
  note: string | null
  offset: number
  next_offset: number
  has_more: boolean
}

export interface CookieStatus {
  configured: boolean
  source: "environment" | "saved" | null
  size: number
  updated_at: string | null
  domains: string[]
}

export interface WindowApi {
  platform: string
  minimize: () => void
  maximize: () => void
  close: () => void
  tray: {
    get: () => Promise<{ closeToTray: boolean; available: boolean }>
    set: (enabled: boolean) => void
  }
  onNewDownload: (callback: () => void) => () => void
}

declare global {
  interface Window {
    dotrys?: { window?: WindowApi; version?: string }
  }
}
