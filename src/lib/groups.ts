import type { CollectionKind, Job, JobStatus } from "./types"
import { ACTIVE_STATUSES, collectionCopyFor, collectionKindFor } from "./brand"

export interface CollectionGroup {
  kind: "collection"
  id: string
  collectionKind: CollectionKind
  title: string
  jobs: Job[]
  latest: Job
}

export type DownloadEntry = { kind: "job"; job: Job } | CollectionGroup

export interface GroupSummary {
  total: number
  completed: number
  active: number
  paused: number
  queued: number
  failed: number
  cancelled: number
  downloaded: number
  totalBytes: number
  speed: number
  status: JobStatus
}

export function groupDownloads(jobs: Job[]): DownloadEntry[] {
  const collections = new Map<string, Job[]>()
  const singles: Job[] = []
  for (const job of jobs) {
    if (job.collection_id) {
      collections.set(job.collection_id, [...(collections.get(job.collection_id) ?? []), job])
    } else {
      singles.push(job)
    }
  }
  const entries: DownloadEntry[] = []
  for (const [id, members] of collections) {
    members.sort((a, b) => (a.episode ?? 0) - (b.episode ?? 0) || a.created_at.localeCompare(b.created_at))
    if (members.length === 1) {
      entries.push({ kind: "job", job: members[0] })
      continue
    }
    const latest = [...members].sort((a, b) => b.created_at.localeCompare(a.created_at))[0]
    const collectionKind = collectionKindFor(id, members.find((job) => job.collection_kind)?.collection_kind)
    entries.push({
      kind: "collection",
      id,
      collectionKind,
      title:
        members.find((job) => job.collection_title)?.collection_title ||
        collectionCopyFor(id, collectionKind).fallbackTitle,
      jobs: members,
      latest,
    })
  }
  entries.push(...singles.map((job) => ({ kind: "job" as const, job })))
  return entries.sort((a, b) => {
    const left = a.kind === "collection" ? a.latest.created_at : a.job.created_at
    const right = b.kind === "collection" ? b.latest.created_at : b.job.created_at
    return right.localeCompare(left)
  })
}

export function summarizeGroup(group: CollectionGroup): GroupSummary {
  const jobs = group.jobs
  const count = (statuses: JobStatus[]) => jobs.filter((job) => statuses.includes(job.status)).length
  const completed = count(["completed"])
  const active = count(ACTIVE_STATUSES)
  const paused = count(["paused"])
  const queued = count(["queued"])
  const failed = count(["failed"])
  const cancelled = count(["cancelled"])
  const downloaded = jobs.reduce((sum, job) => sum + (job.downloaded || 0), 0)
  const totalBytes = jobs.reduce((sum, job) => sum + (job.total || 0), 0)
  const speed = jobs.reduce((sum, job) => sum + (job.speed || 0), 0)
  let status: JobStatus = "queued"
  if (active) status = jobs.find((job) => ACTIVE_STATUSES.includes(job.status))?.status ?? "downloading"
  else if (paused) status = "paused"
  else if (failed) status = "failed"
  else if (queued) status = "queued"
  else if (cancelled && completed + cancelled === jobs.length) status = "cancelled"
  else if (completed === jobs.length) status = "completed"
  return {
    total: jobs.length,
    completed,
    active,
    paused,
    queued,
    failed,
    cancelled,
    downloaded,
    totalBytes,
    speed,
    status,
  }
}

export function entryMatches(
  entry: DownloadEntry,
  predicate: (job: Job) => boolean,
  query: string
): boolean {
  const needle = query.trim().toLowerCase()
  if (entry.kind === "job") {
    return predicate(entry.job) && (!needle || `${entry.job.title} ${entry.job.url}`.toLowerCase().includes(needle))
  }
  const titleMatches =
    !needle || `${entry.title} ${entry.id}`.toLowerCase().includes(needle) || entry.jobs.some((job) => `${job.title} ${job.url}`.toLowerCase().includes(needle))
  return titleMatches && entry.jobs.some(predicate)
}
