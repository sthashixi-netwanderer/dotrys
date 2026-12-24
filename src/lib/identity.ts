const YOUTUBE_HOSTS = new Set([
  "youtube.com",
  "www.youtube.com",
  "m.youtube.com",
  "music.youtube.com",
  "youtu.be",
])

function collectionKeys(id: string): string[] {
  return [`collection:${id}`, `collection-suffix:${id.slice(-8)}`]
}

/** Mirror the engine's canonical source keys so UI hiding matches URL variants. */
export function sourceKeys(url: string): Set<string> {
  const keys = new Set<string>()
  let parsed: URL
  try {
    parsed = new URL(url.trim())
  } catch {
    return keys
  }
  const host = parsed.hostname.toLowerCase()
  const path = parsed.pathname || "/"

  if (YOUTUBE_HOSTS.has(host)) {
    const queryVideo = parsed.searchParams.get("v")
    const shortPath = path.replace(/^\/+/, "").split("/")[0]
    let video = host === "youtu.be" && shortPath ? shortPath : queryVideo
    if (!video) {
      const match = path.match(/^\/(?:shorts|embed|live)\/([A-Za-z0-9_-]{6,20})/)
      video = match ? match[1] : null
    }
    const browse = path.match(/^\/browse\/((?:MPREb_|VL)[A-Za-z0-9_-]+)/)
    const playlist = parsed.searchParams.get("list") ?? browse?.[1] ?? null
    if (video) keys.add(`youtube:video:${video}`)
    if (playlist) keys.add(`youtube:playlist:${playlist}`)
  }

  if (host === "tiktok.com" || host.endsWith(".tiktok.com")) {
    const drama = path.match(/\/shortdrama\/(?:episode\/)?(\d{6,25})/)
    if (drama) {
      keys.add(`tiktok:drama:${drama[1]}`)
      for (const key of collectionKeys(drama[1])) keys.add(key)
    }
    const video = path.match(/\/video\/(\d{6,25})/)
    if (video) keys.add(`tiktok:video:${video[1]}`)
  }

  return keys
}

export function downloadedKeys(
  jobs: ReadonlyArray<{ url: string; collection_id?: string | null }>
): Set<string> {
  const keys = new Set<string>()
  for (const job of jobs) {
    for (const key of sourceKeys(job.url)) keys.add(key)
    if (job.collection_id) {
      for (const key of collectionKeys(job.collection_id)) keys.add(key)
    }
  }
  return keys
}

export function isDownloaded(keys: Set<string>, url: string): boolean {
  for (const key of sourceKeys(url)) {
    if (keys.has(key)) return true
  }
  return false
}
