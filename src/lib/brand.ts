import {
  Archive,
  ArrowDownToLine,
  CalendarClock,
  CircleCheck,
  CirclePause,
  CircleX,
  Clapperboard,
  Clock3,
  File,
  FileText,
  FileVideo2,
  LayoutGrid,
  Music2,
  Pause,
  Play,
  FolderOpen,
  ListVideo,
  RotateCcw,
  Trash2,
  TriangleAlert,
  Video,
  X,
  MonitorPlay,
  type LucideIcon,
} from "lucide-react"

import type { CollectionInfo, CollectionKind, DownloadMode, Job, JobStatus, Quality, SavedFile } from "./types"

export const BRAND = {
  name: "Dotrys",
  wordmark: "dotrys",
  tagline: "Your downloads, under control.",
  description: "A local-first video downloader and file download manager.",
  mark: "/brand/dotrys-mark.svg",
  repository: "https://github.com/yt-dlp/yt-dlp",
  siteList: "https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md",
} as const

export type ViewId =
  | "all"
  | "active"
  | "queued"
  | "completed"
  | "failed"
  | "media"
  | "files"

export interface ViewConfig {
  id: ViewId
  label: string
  shortLabel: string
  icon: LucideIcon
  group: "workspace" | "library"
  countInSidebar: boolean
}

export const VIEWS: ViewConfig[] = [
  { id: "all", label: "All downloads", shortLabel: "All", icon: LayoutGrid, group: "workspace", countInSidebar: true },
  { id: "active", label: "Downloading", shortLabel: "Active", icon: ArrowDownToLine, group: "workspace", countInSidebar: true },
  { id: "queued", label: "Queue", shortLabel: "Queue", icon: Clock3, group: "workspace", countInSidebar: true },
  { id: "completed", label: "Completed", shortLabel: "Completed", icon: CircleCheck, group: "workspace", countInSidebar: true },
  { id: "failed", label: "Needs attention", shortLabel: "Attention", icon: TriangleAlert, group: "workspace", countInSidebar: true },
  { id: "media", label: "Video & audio", shortLabel: "Media", icon: Video, group: "library", countInSidebar: false },
  { id: "files", label: "Files & documents", shortLabel: "Files", icon: FileText, group: "library", countInSidebar: false },
]

export const VIEW_BY_ID = Object.fromEntries(VIEWS.map((view) => [view.id, view])) as Record<ViewId, ViewConfig>

export const ACTIVE_STATUSES: JobStatus[] = ["probing", "downloading", "processing"]
export const RUNNING_STATUSES: JobStatus[] = [...ACTIVE_STATUSES]
export const ATTENTION_STATUSES: JobStatus[] = ["failed"]

export interface StatusConfig {
  label: string
  icon: LucideIcon
  badge: "default" | "secondary" | "destructive" | "outline"
  className: string
}

export const STATUS: Record<JobStatus, StatusConfig> = {
  queued: {
    label: "Queued",
    icon: Clock3,
    badge: "secondary",
    className: "text-muted-foreground",
  },
  probing: {
    label: "Preparing",
    icon: Clock3,
    badge: "outline",
    className: "border-brand/60 bg-brand/10 text-foreground",
  },
  downloading: {
    label: "Downloading",
    icon: ArrowDownToLine,
    badge: "outline",
    className: "border-brand/70 bg-brand/15 text-foreground",
  },
  processing: {
    label: "Processing",
    icon: FileVideo2,
    badge: "outline",
    className: "border-info/40 bg-info/10 text-info",
  },
  paused: {
    label: "Paused",
    icon: CirclePause,
    badge: "outline",
    className: "border-warning/40 bg-warning/10 text-warning",
  },
  completed: {
    label: "Completed",
    icon: CircleCheck,
    badge: "outline",
    className: "border-success/40 bg-success/10 text-success",
  },
  failed: {
    label: "Failed",
    icon: TriangleAlert,
    badge: "destructive",
    className: "",
  },
  cancelled: {
    label: "Cancelled",
    icon: CircleX,
    badge: "secondary",
    className: "text-muted-foreground",
  },
}

export type FileKind = "media" | "audio" | "archive" | "document" | "file"

export const FILE_KIND: Record<FileKind, { icon: LucideIcon; className: string }> = {
  media: { icon: Video, className: "bg-info/10 text-info border-info/20" },
  audio: { icon: Music2, className: "bg-warning/10 text-warning border-warning/20" },
  archive: { icon: Archive, className: "bg-secondary text-secondary-foreground border-border" },
  document: { icon: FileText, className: "bg-accent text-accent-foreground border-border" },
  file: { icon: File, className: "bg-muted text-muted-foreground border-border" },
}

export function fileKind(job: Job): FileKind {
  if (job.engine === "media" || job.mode === "media") {
    return job.quality === "audio" ? "audio" : "media"
  }
  const path = job.title || job.url
  if (/\.(zip|gz|rar|7z|xz|tar|bz2|tgz)(\?|$)/i.test(path)) return "archive"
  if (/\.(pdf|docx?|xlsx?|pptx?|txt|md|csv|json|xml)(\?|$)/i.test(path)) return "document"
  return "file"
}

export const MODE_OPTIONS: { value: DownloadMode; label: string; hint: string }[] = [
  { value: "auto", label: "Auto-detect", hint: "Media sites go to yt-dlp; everything else downloads directly." },
  { value: "media", label: "Video / audio", hint: "Use yt-dlp for a video page, HLS, DASH or playlist." },
  { value: "file", label: "Direct file", hint: "Save the URL's raw HTTP response as a file." },
]

export const QUALITY_OPTIONS: { value: Quality; label: string }[] = [
  { value: "best", label: "Best available" },
  { value: "2160", label: "Up to 4K · 2160p" },
  { value: "1080", label: "Up to 1080p" },
  { value: "720", label: "Up to 720p" },
  { value: "480", label: "Up to 480p" },
  { value: "audio", label: "Audio only · MP3" },
]

export const QUALITY_LABEL = Object.fromEntries(
  QUALITY_OPTIONS.map((option) => [option.value, option.label])
) as Record<Quality, string>

export const PRIORITY_OPTIONS = [
  { value: "10", label: "High" },
  { value: "0", label: "Normal" },
  { value: "-10", label: "Low" },
]

export const SORT_OPTIONS = [
  { value: "newest", label: "Newest first" },
  { value: "oldest", label: "Oldest first" },
  { value: "name", label: "Name A–Z" },
  { value: "size", label: "Largest first" },
] as const

export type SortValue = (typeof SORT_OPTIONS)[number]["value"]

export const TAB_IDS = ["all", "active", "completed"] as const
export type TabId = (typeof TAB_IDS)[number]

export const SCHEDULE_ICON = CalendarClock

export type DiscoverId = "tiktok" | "youtube"

export const DISCOVER: { id: DiscoverId; label: string; icon: LucideIcon; hint: string }[] = [
  {
    id: "tiktok",
    label: "TikTok dramas",
    icon: Clapperboard,
    hint: "Free short dramas · search by link or ID",
  },
  {
    id: "youtube",
    label: "YouTube",
    icon: MonitorPlay,
    hint: "Search videos and playlists",
  },
]

export const YOUTUBE_DISCOVERY_SEEDS = [
  "lofi",
  "short film",
  "documentary",
  "music",
  "technology",
  "comedy",
]

const YOUTUBE_COLLECTION_HOSTS = new Set([
  "youtube.com",
  "www.youtube.com",
  "m.youtube.com",
  "music.youtube.com",
])

export interface CollectionCopy {
  item: string
  items: string
  label: string
  folder: string
  eyebrow: string
  fallbackTitle: string
}

export const COLLECTION_COPY: Record<CollectionKind, CollectionCopy> = {
  "tiktok-shortdrama": {
    item: "episode",
    items: "episodes",
    label: "Short drama collection",
    folder: "Shared drama folder",
    eyebrow: "One collection, every episode",
    fallbackTitle: "Short drama",
  },
  "youtube-playlist": {
    item: "track",
    items: "tracks",
    label: "Playlist collection",
    folder: "Shared track folder",
    eyebrow: "One collection, every track",
    fallbackTitle: "Playlist",
  },
}

export function collectionKindFor(id?: string | null, kind?: string | null): CollectionKind {
  if (kind === "tiktok-shortdrama" || kind === "youtube-playlist") return kind
  return id && /^\d+$/.test(id) ? "tiktok-shortdrama" : "youtube-playlist"
}

export function collectionCopyFor(id?: string | null, kind?: string | null): CollectionCopy {
  return COLLECTION_COPY[collectionKindFor(id, kind)]
}

export function collectionIdOf(collection?: Pick<CollectionInfo, "collection_id" | "drama_id"> | null): string | null {
  return collection?.collection_id ?? collection?.drama_id ?? null
}

export function isShortDramaUrl(value: string): boolean {
  try {
    const parsed = new URL(value)
    const host = parsed.hostname.toLowerCase()
    return (
      (host === "tiktok.com" || host.endsWith(".tiktok.com")) &&
      /^\/shortdrama\//i.test(parsed.pathname)
    )
  } catch {
    return false
  }
}

export function isYouTubePlaylistUrl(value: string): boolean {
  let parsed: URL
  try {
    parsed = new URL(value)
  } catch {
    return false
  }
  if (!YOUTUBE_COLLECTION_HOSTS.has(parsed.hostname.toLowerCase())) return false
  const list = parsed.searchParams.get("list")
  if (list && /^[A-Za-z0-9_-]{2,64}$/.test(list)) return true
  return /^\/(?:playlist|sets)(?:\/|$)|^\/browse\/(?:MPREb_|VL)/i.test(parsed.pathname)
}

export function looksLikePlaylistUrl(value: string): boolean {
  return /[?&]list=|\/playlist(?:\/|\?|$)|\/sets\/|\/album\/|\/browse\/(?:MPREb_|VL)/i.test(value)
}

export function collectionItemLabel(job: Pick<Job, "collection_id" | "collection_kind">, index: number): string {
  const copy = collectionCopyFor(job.collection_id, job.collection_kind)
  return `${copy.item[0].toUpperCase()}${copy.item.slice(1)} ${index}`
}

export function matchesView(job: Job, view: ViewId): boolean {
  switch (view) {
    case "active":
      return ACTIVE_STATUSES.includes(job.status)
    case "queued":
      return job.status === "queued" || job.status === "paused"
    case "completed":
      return job.status === "completed"
    case "failed":
      return ATTENTION_STATUSES.includes(job.status)
    case "media":
      return job.engine === "media" || job.mode === "media"
    case "files":
      return job.engine === "file" || job.mode === "file"
    default:
      return true
  }
}

export type JobAction = "pause" | "resume" | "cancel" | "retry" | "files" | "delete"

export interface JobActionConfig {
  action: JobAction
  label: string
  icon: LucideIcon
  destructive?: boolean
}

export function primaryFile(files: SavedFile[]): SavedFile | null {
  if (!files.length) return null
  return files.reduce((largest, file) => (file.size > largest.size ? file : largest), files[0])
}

export function actionsFor(job: Job): JobActionConfig[] {
  const actions: JobActionConfig[] = []
  if (job.status === "completed") {
    actions.push({ action: "files", label: "Show in folder", icon: FolderOpen })
  }
  if (job.status === "queued" || ACTIVE_STATUSES.includes(job.status)) {
    actions.push({ action: "pause", label: "Pause download", icon: Pause })
  }
  if (job.status === "paused") {
    actions.push({ action: "resume", label: "Resume download", icon: Play })
  }
  if (job.status === "failed" || job.status === "cancelled") {
    actions.push({ action: "retry", label: "Retry download", icon: RotateCcw })
  }
  if (job.playlist && job.status !== "completed") {
    actions.push({ action: "files", label: "Playlist details", icon: ListVideo })
  }
  if (job.status === "queued" || job.status === "paused" || ACTIVE_STATUSES.includes(job.status)) {
    actions.push({ action: "cancel", label: "Cancel download", icon: X, destructive: true })
  }
  if (["completed", "failed", "cancelled", "paused"].includes(job.status)) {
    actions.push({ action: "delete", label: "Remove from history (keep files)", icon: Trash2, destructive: true })
  }
  return actions
}

export const CONFIRM_ACTIONS: Partial<Record<JobAction, { title: string; description: string; confirm: string }>> = {
  cancel: {
    title: "Cancel this download?",
    description: "The transfer stops. Partial data stays on disk, so you can retry it later.",
    confirm: "Cancel download",
  },
  delete: {
    title: "Remove this download from history?",
    description: "Downloaded and partial files remain in your download folder. Only the queue record is removed.",
    confirm: "Remove from history",
  },
}
