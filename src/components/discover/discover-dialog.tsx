import * as React from "react"
import {
  Clapperboard,
  Download,
  Eye,
  Film,
  ListVideo,
  MonitorPlay,
  Search,
} from "lucide-react"
import { toast } from "sonner"

import { useDotrys } from "@/components/dotrys-provider"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from "@/components/ui/input-group"
import { Item, ItemActions, ItemContent, ItemDescription, ItemMedia, ItemTitle } from "@/components/ui/item"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { api } from "@/lib/api"
import { collectionIdOf, collectionKindFor, type DiscoverId } from "@/lib/brand"
import { formatMediaDuration } from "@/lib/format"
import { downloadedKeys, isDownloaded } from "@/lib/identity"
import type { TikTokDrama, YouTubeVideo } from "@/lib/types"

const PAGE_SIZE = 12

interface DiscoverDialogProps {
  open: boolean
  tab: DiscoverId
  onTabChange: (tab: DiscoverId) => void
  onOpenChange: (open: boolean) => void
  youtubeInitialQuery: string
}

interface FeedPage<T> {
  items: T[]
  note: string | null
  has_more: boolean
  next_offset: number
}

function useChunkFeed<T>(
  initialQuery: string,
  fetchPage: (query: string, offset: number, limit: number) => Promise<FeedPage<T>>
) {
  const [items, setItems] = React.useState<T[]>([])
  const [input, setInput] = React.useState(initialQuery)
  const [query, setQuery] = React.useState(initialQuery)
  const [note, setNote] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(false)
  const [hasMore, setHasMore] = React.useState(true)
  const cursor = React.useRef({ offset: 0, query: initialQuery, loading: false, generation: 0 })

  const load = React.useCallback(async (nextQuery: string, reset = false) => {
    if (cursor.current.loading && !reset) return
    const generation = reset ? ++cursor.current.generation : cursor.current.generation
    const offset = reset ? 0 : cursor.current.offset
    cursor.current.loading = true
    setLoading(true)
    try {
      const page = await fetchPage(nextQuery, offset, PAGE_SIZE)
      if (generation !== cursor.current.generation) return
      setItems((previous) => (reset ? page.items : [...previous, ...page.items]))
      cursor.current.offset = page.next_offset
      cursor.current.query = nextQuery
      setQuery(nextQuery)
      setHasMore(page.has_more)
      setNote(page.note)
      setError(null)
    } catch (cause) {
      if (generation === cursor.current.generation) {
        setError(cause instanceof Error ? cause.message : "Discovery failed.")
      }
    } finally {
      if (generation === cursor.current.generation) {
        cursor.current.loading = false
        setLoading(false)
      }
    }
  }, [fetchPage])

  React.useEffect(() => {
    const state = cursor.current
    void load(initialQuery, true)
    return () => {
      state.loading = false
      state.generation += 1
    }
  }, [load, initialQuery])

  return {
    items,
    input,
    setInput,
    query,
    note,
    error,
    loading,
    hasMore,
    loadMore: () => load(cursor.current.query),
    search: (value: string) => {
      setInput(value)
      void load(value, true)
    },
    reload: () => load(cursor.current.query, true),
  }
}

function ResultThumb({ src, icon: Icon }: { src: string | null; icon: typeof Clapperboard }) {
  const [broken, setBroken] = React.useState(false)
  if (src && !broken) {
    return (
      <div className="size-11 shrink-0 overflow-hidden rounded-xl border bg-muted">
        <img
          data-result-thumbnail
          src={src}
          alt=""
          loading="lazy"
          className="size-full object-cover"
          onError={() => setBroken(true)}
        />
      </div>
    )
  }
  return (
    <div className="grid size-11 shrink-0 place-items-center rounded-xl border bg-muted text-muted-foreground">
      <Icon className="size-5" />
    </div>
  )
}

function FeedFooter({
  loading,
  hasMore,
  onLoadMore,
}: {
  loading: boolean
  hasMore: boolean
  onLoadMore: () => void
}) {
  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-4 text-xs text-muted-foreground">
        <Spinner /> Loading more…
      </div>
    )
  }
  if (hasMore) {
    return (
      <div className="flex justify-center py-3">
        <Button variant="ghost" size="sm" onClick={onLoadMore}>
          Load more
        </Button>
      </div>
    )
  }
  return <p className="py-3 text-center text-[0.6875rem] text-muted-foreground">No more results.</p>
}

function TikTokPanel() {
  const { jobs, createJobs, probe } = useDotrys()
  const [busy, setBusy] = React.useState<string | null>(null)
  const feed = useChunkFeed<TikTokDrama>("", React.useCallback(async (query, offset, limit) => {
    const page = await api.discoverTiktok(query, offset, limit)
    return {
      items: page.dramas,
      note: page.note,
      has_more: page.has_more,
      next_offset: page.next_offset,
    }
  }, []))

  const downloaded = React.useMemo(() => downloadedKeys(jobs), [jobs])
  const visible = feed.items.filter((drama) => !isDownloaded(downloaded, drama.url))

  const downloadDrama = async (drama: TikTokDrama) => {
    setBusy(drama.id)
    try {
      const info = await probe(drama.url, "media")
      const collection = info.collection
      const entries = collection?.entries ?? []
      if (!entries.length) {
        toast.error(collection?.message || "No episodes were found for this drama.")
        return
      }
      const known = new Set(jobs.map((job) => job.url))
      const fresh = entries.filter((entry) => !known.has(entry.url))
      if (!fresh.length) {
        toast.info("All episodes of this drama are already in your downloads.")
        return
      }
      const collectionId = collectionIdOf(collection) ?? drama.id
      const { added, failures } = await createJobs(
        fresh.map((entry) => ({
          url: entry.url,
          mode: "media",
          quality: "best",
          collection_id: collectionId,
          collection_kind: collectionKindFor(collectionId, collection?.kind),
          collection_title: info.title,
          episode: entry.index,
        }))
      )
      toast.success(`${added} episode${added === 1 ? "" : "s"} added to the queue.`)
      if (failures.length) toast.error(`${failures.length} episode(s) could not be added.`)
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not add this drama.")
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="space-y-4">
      <form
        onSubmit={(event) => {
          event.preventDefault()
          feed.search(feed.input.trim())
        }}
      >
        <InputGroup>
          <InputGroupAddon>
            <Search />
          </InputGroupAddon>
          <InputGroupInput
            value={feed.input}
            onChange={(event) => feed.setInput(event.target.value)}
            placeholder="Search free TikTok dramas, or paste a link / ID…"
            aria-label="Search TikTok dramas"
            spellCheck={false}
          />
          <InputGroupButton type="submit" variant="secondary" size="sm" disabled={feed.loading}>
            {feed.loading ? <Spinner /> : "Search"}
          </InputGroupButton>
        </InputGroup>
      </form>
      <p className="text-xs text-muted-foreground">
        Free dramas only. Results already in your queue or history are hidden. TikTok’s catalog
        loads automatically; scroll for more.
      </p>

      {feed.error && (
        <Alert variant="destructive">
          <AlertTitle>Couldn’t fetch TikTok dramas</AlertTitle>
          <AlertDescription>{feed.error}</AlertDescription>
        </Alert>
      )}
      {feed.note && (
        <Alert>
          <Clapperboard />
          <AlertTitle>TikTok drama discovery</AlertTitle>
          <AlertDescription>{feed.note}</AlertDescription>
        </Alert>
      )}

      {feed.loading && !feed.items.length ? (
        <div className="space-y-2">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} className="h-16 w-full rounded-xl" />
          ))}
        </div>
      ) : (
        <div
          className="max-h-[46vh] min-h-32 space-y-2 overflow-y-auto pr-1"
          onScroll={(event) => {
            const element = event.currentTarget
            if (element.scrollHeight - element.scrollTop - element.clientHeight < 180) {
              void feed.loadMore()
            }
          }}
          data-testid="tiktok-results"
        >
          {visible.map((drama) => (
            <Item key={drama.id} variant="outline" size="sm" className="bg-card">
              <ItemMedia>
                <ResultThumb src={drama.thumbnail} icon={Clapperboard} />
              </ItemMedia>
              <ItemContent className="min-w-0">
                <ItemTitle className="w-full min-w-0">{drama.title}</ItemTitle>
                <ItemDescription className="flex flex-wrap items-center gap-2">
                  <Badge
                    variant="outline"
                    className={
                      drama.free === true
                        ? "border-success/40 bg-success/10 text-success"
                        : "text-muted-foreground"
                    }
                  >
                    {drama.free === true ? "Free" : "Free status unknown"}
                  </Badge>
                  <span>{drama.episode_count} episodes</span>
                  <span className="text-muted-foreground/60">·</span>
                  <span className="numeric">{drama.id}</span>
                </ItemDescription>
              </ItemContent>
              <ItemActions className="shrink-0">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={busy === drama.id}
                  onClick={() => void downloadDrama(drama)}
                >
                  {busy === drama.id ? <Spinner /> : <Download />} Download
                </Button>
              </ItemActions>
            </Item>
          ))}
          {!visible.length && !feed.loading && (
            <p className="py-6 text-center text-xs text-muted-foreground">
              {feed.items.length
                ? "Every loaded result is already in your downloads. Loading more may find new ones."
                : "No free dramas are available in this catalog right now."}
            </p>
          )}
          <FeedFooter loading={feed.loading && Boolean(feed.items.length)} hasMore={feed.hasMore} onLoadMore={feed.loadMore} />
        </div>
      )}
    </div>
  )
}

function YouTubePanel({ initialQuery }: { initialQuery: string }) {
  const { jobs, createJobs } = useDotrys()
  const [busy, setBusy] = React.useState<string | null>(null)
  const feed = useChunkFeed<YouTubeVideo>(initialQuery, React.useCallback(async (query, offset, limit) => {
    const page = await api.discoverYoutube(query || "trending", offset, limit)
    return {
      items: page.videos,
      note: page.note,
      has_more: page.has_more,
      next_offset: page.next_offset,
    }
  }, []))

  const downloaded = React.useMemo(() => downloadedKeys(jobs), [jobs])
  const visible = feed.items.filter((video) => !isDownloaded(downloaded, video.url))

  const download = async (video: YouTubeVideo) => {
    setBusy(video.url)
    try {
      await createJobs([
        {
          url: video.url,
          mode: "media",
          quality: "best",
          playlist: video.kind === "playlist",
        },
      ])
      toast.success(video.kind === "playlist" ? "Playlist added to the queue." : "Video added to the queue.")
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not add this item.")
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="space-y-4">
      <form
        onSubmit={(event) => {
          event.preventDefault()
          feed.search(feed.input.trim() || "trending")
        }}
      >
        <InputGroup>
          <InputGroupAddon>
            <Search />
          </InputGroupAddon>
          <InputGroupInput
            value={feed.input}
            onChange={(event) => feed.setInput(event.target.value)}
            placeholder="Search YouTube videos and playlists…"
            aria-label="Search YouTube"
            spellCheck={false}
          />
          <InputGroupButton type="submit" variant="secondary" size="sm" disabled={feed.loading}>
            {feed.loading ? <Spinner /> : "Search"}
          </InputGroupButton>
        </InputGroup>
      </form>
      <p className="text-xs text-muted-foreground">
        Free results only. Already-downloaded items are hidden. A random topic loads on open; scroll
        for more.
      </p>

      {feed.error && (
        <Alert variant="destructive">
          <AlertTitle>YouTube search failed</AlertTitle>
          <AlertDescription>{feed.error}</AlertDescription>
        </Alert>
      )}
      {feed.note && (
        <Alert>
          <MonitorPlay />
          <AlertTitle>No results</AlertTitle>
          <AlertDescription>{feed.note}</AlertDescription>
        </Alert>
      )}

      {feed.loading && !feed.items.length ? (
        <div className="space-y-2">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} className="h-16 w-full rounded-xl" />
          ))}
        </div>
      ) : (
        <div
          className="max-h-[46vh] min-h-32 space-y-2 overflow-y-auto pr-1"
          onScroll={(event) => {
            const element = event.currentTarget
            if (element.scrollHeight - element.scrollTop - element.clientHeight < 180) {
              void feed.loadMore()
            }
          }}
          data-testid="youtube-results"
        >
          {visible.map((video) => (
            <Item key={video.url} variant="outline" size="sm" className="bg-card">
              <ItemMedia>
                <ResultThumb src={video.thumbnail} icon={video.kind === "playlist" ? ListVideo : Film} />
              </ItemMedia>
              <ItemContent className="min-w-0">
                <ItemTitle className="w-full min-w-0">{video.title}</ItemTitle>
                <ItemDescription className="flex flex-wrap items-center gap-2">
                  <Badge variant="secondary">{video.kind === "playlist" ? "Playlist" : "Video"}</Badge>
                  {video.channel && <span className="max-w-40 truncate">{video.channel}</span>}
                  {video.duration ? <span>{formatMediaDuration(video.duration)}</span> : null}
                  {video.view_count ? (
                    <span className="inline-flex items-center gap-1">
                      <Eye className="size-3" />{" "}
                      {new Intl.NumberFormat(undefined, { notation: "compact" }).format(video.view_count)} views
                    </span>
                  ) : null}
                </ItemDescription>
              </ItemContent>
              <ItemActions className="shrink-0">
                <Button size="sm" variant="outline" disabled={busy === video.url} onClick={() => void download(video)}>
                  {busy === video.url ? <Spinner /> : <Download />} Download
                </Button>
              </ItemActions>
            </Item>
          ))}
          {!visible.length && !feed.loading && (
            <p className="py-6 text-center text-xs text-muted-foreground">
              {feed.items.length
                ? "Every loaded result is already in your downloads. Loading more may find new ones."
                : "No results matched this search."}
            </p>
          )}
          <FeedFooter loading={feed.loading && Boolean(feed.items.length)} hasMore={feed.hasMore} onLoadMore={feed.loadMore} />
        </div>
      )}
    </div>
  )
}

export function DiscoverDialog({ open, tab, onTabChange, onOpenChange, youtubeInitialQuery }: DiscoverDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="grid-cols-[minmax(0,1fr)] sm:max-w-3xl">
        <DialogHeader>
          <p className="eyebrow">Two windows into the web</p>
          <DialogTitle className="text-2xl tracking-tight">
            Discover<span className="text-primary">.</span>
          </DialogTitle>
          <DialogDescription>
            Search TikTok dramas and YouTube, then queue anything you like without leaving this window.
          </DialogDescription>
        </DialogHeader>
        <Tabs value={tab} onValueChange={(value) => onTabChange(value as DiscoverId)}>
          <TabsList className="w-full">
            <TabsTrigger value="tiktok" className="gap-1.5">
              <Clapperboard /> TikTok dramas
            </TabsTrigger>
            <TabsTrigger value="youtube" className="gap-1.5">
              <MonitorPlay /> YouTube
            </TabsTrigger>
          </TabsList>
          <TabsContent value="tiktok" className="pt-4">
            <TikTokPanel />
          </TabsContent>
          <TabsContent value="youtube" className="pt-4">
            <YouTubePanel initialQuery={youtubeInitialQuery} />
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  )
}
