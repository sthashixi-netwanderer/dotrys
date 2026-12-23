import * as React from "react"
import { ArrowDownToLine, ChevronDown, ListVideo, Search, Sparkles } from "lucide-react"
import { toast } from "sonner"

import { useDotrys } from "@/components/dotrys-provider"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import { MODE_OPTIONS, PRIORITY_OPTIONS, QUALITY_OPTIONS } from "@/lib/brand"
import { formatBytes, formatMediaDuration, kibPerSecondToBytes } from "@/lib/format"
import type { DownloadMode, JobRequest, ProbeInfo, Quality } from "@/lib/types"

interface NewDownloadDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  initialUrl?: string
}

const MAX_URLS = 50
const SHORTDRAMA_URL = /tiktok\.com\/shortdrama\//i

function splitUrls(value: string): string[] {
  return value
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
}

export function NewDownloadDialog({ open, onOpenChange, initialUrl = "" }: NewDownloadDialogProps) {
  const { createJobs, probe } = useDotrys()
  const [urls, setUrls] = React.useState(initialUrl)
  const [mode, setMode] = React.useState<DownloadMode>("auto")
  const [quality, setQuality] = React.useState<Quality>("best")
  const [playlist, setPlaylist] = React.useState(false)
  const [subtitles, setSubtitles] = React.useState(false)
  const [filename, setFilename] = React.useState("")
  const [rate, setRate] = React.useState("")
  const [priority, setPriority] = React.useState("0")
  const [schedule, setSchedule] = React.useState("")
  const [advanced, setAdvanced] = React.useState(false)
  const [probing, setProbing] = React.useState(false)
  const [probeInfo, setProbeInfo] = React.useState<ProbeInfo | null>(null)
  const [selectedEpisodes, setSelectedEpisodes] = React.useState<Set<string>>(new Set())
  const [error, setError] = React.useState<string | null>(null)
  const [submitting, setSubmitting] = React.useState(false)
  const autoProbed = React.useRef(new Set<string>())

  const selectedMode = MODE_OPTIONS.find((option) => option.value === mode) ?? MODE_OPTIONS[0]
  const collection = probeInfo?.collection
  const allEpisodesSelected = Boolean(
    collection?.entries.length && collection.entries.every((entry) => selectedEpisodes.has(entry.url))
  )
  const firstUrl = splitUrls(urls)[0] ?? ""
  const looksLikePlaylist =
    !collection && /[?&]list=|\/playlist(?:\/|\?|$)|\/sets\/|\/album\//i.test(firstUrl)

  const inspect = React.useCallback(async (source?: string) => {
    const url = source ?? splitUrls(urls)[0]
    if (!url) {
      setError("Paste a link first.")
      return
    }
    setProbing(true)
    setProbeInfo(null)
    setSelectedEpisodes(new Set())
    setError(null)
    try {
      const info = await probe(url, mode, playlist)
      setProbeInfo(info)
      setSelectedEpisodes(new Set(info.collection?.entries.map((entry) => entry.url) ?? []))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not inspect this link.")
    } finally {
      setProbing(false)
    }
  }, [mode, playlist, probe, urls])

  React.useEffect(() => {
    const first = splitUrls(urls)[0]
    if (!first || !SHORTDRAMA_URL.test(first) || autoProbed.current.has(first)) return
    const timer = window.setTimeout(() => {
      autoProbed.current.add(first)
      void inspect(first)
    }, 450)
    return () => window.clearTimeout(timer)
  }, [urls, inspect])

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    const pasted = splitUrls(urls)
    if (!pasted.length) {
      setError("Add at least one link.")
      return
    }
    if (!collection) {
      if (pasted.length > MAX_URLS) {
        setError(`Add at most ${MAX_URLS} links at a time.`)
        return
      }
      const invalid = pasted.find((entry) => {
        try {
          const parsed = new URL(entry)
          return !["http:", "https:"].includes(parsed.protocol)
        } catch {
          return true
        }
      })
      if (invalid) {
        setError(`Not a valid HTTP/HTTPS URL: ${invalid}`)
        return
      }
    }
    setSubmitting(true)
    setError(null)
    try {
      const scheduleDate = schedule ? new Date(schedule) : null
      const common = {
        quality,
        subtitles,
        rate_limit: rate === "" ? null : kibPerSecondToBytes(Number(rate)),
        priority: Number(priority),
        scheduled_at: scheduleDate ? scheduleDate.toISOString() : null,
      }
      const requests: JobRequest[] = []
      const resolutionErrors: string[] = []
      let expanded = false
      if (collection) {
        const chosen = collection.entries.filter((entry) => selectedEpisodes.has(entry.url))
        if (!chosen.length) {
          setError("Select at least one episode.")
          return
        }
        requests.push(
          ...chosen.map((entry) => ({
            ...common,
            url: entry.url,
            mode: "media" as const,
            playlist: false,
            filename: null,
            collection_id: collection.drama_id,
            collection_title: probeInfo?.title ?? null,
            episode: entry.index,
          }))
        )
      } else {
        for (const url of pasted) {
          if (!SHORTDRAMA_URL.test(url)) {
            requests.push({
              ...common,
              url,
              mode,
              playlist,
              filename: filename.trim() || null,
              collection_id: null,
              collection_title: null,
              episode: null,
            })
            continue
          }
          // The user may have clicked Add before Inspect finished. Expand the
          // short drama here so a raw page URL is never queued.
          expanded = true
          try {
            const info = await probe(url, "media")
            const entries = info.collection?.entries ?? []
            if (!entries.length) {
              throw new Error(info.collection?.message || "No episodes were found for this drama.")
            }
            requests.push(
              ...entries.map((entry) => ({
                ...common,
                url: entry.url,
                mode: "media" as const,
                playlist: false,
                filename: null,
                collection_id: info.collection?.drama_id ?? null,
                collection_title: info.title,
                episode: entry.index,
              }))
            )
          } catch (cause) {
            resolutionErrors.push(
              `${url}\n${cause instanceof Error ? cause.message : "Could not resolve this drama."}`
            )
          }
        }
      }
      if (!requests.length) {
        setError(resolutionErrors.join("\n\n") || "Nothing could be added.")
        return
      }
      const { added, failures } = await createJobs(requests)
      if (added) {
        toast.success(`${added} download${added === 1 ? "" : "s"} added to your queue.`)
      }
      const problems = [
        ...resolutionErrors,
        ...failures.map((failure) => `${failure.url}\n${failure.message}`),
      ]
      if (problems.length) {
        if (!collection && !expanded) setUrls(failures.map((failure) => failure.url).join("\n"))
        setError(problems.join("\n\n"))
      } else {
        onOpenChange(false)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <p className="eyebrow">Save something good</p>
          <DialogTitle className="text-2xl tracking-tight">
            New download<span className="text-primary">.</span>
          </DialogTitle>
          <DialogDescription>
            One link or fifty. Dotrys figures out the source and keeps the queue moving.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-5">
          <FieldGroup className="gap-4">
            <Field>
              <FieldLabel htmlFor="download-urls">
                Download links
                <span className="text-xs font-normal text-muted-foreground">One URL per line · up to {MAX_URLS}</span>
              </FieldLabel>
              <Textarea
                id="download-urls"
                rows={3}
                value={urls}
                onChange={(event) => {
                  setUrls(event.target.value)
                  setProbeInfo(null)
                  setSelectedEpisodes(new Set())
                }}
                placeholder={"https://www.youtube.com/watch?v=…\nhttps://example.com/your-file.zip"}
                spellCheck={false}
                className="min-h-20 resize-y font-mono text-xs"
                autoFocus
              />
            </Field>

            <div className="grid gap-4 sm:grid-cols-2">
              <Field>
                <FieldLabel htmlFor="download-mode">Download type</FieldLabel>
                <Select value={mode} onValueChange={(value) => setMode(value as DownloadMode)}>
                  <SelectTrigger id="download-mode" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {MODE_OPTIONS.map((option) => (
                      <SelectItem key={option.value} value={option.value}>
                        {option.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <FieldDescription>{selectedMode.hint}</FieldDescription>
              </Field>
              <Field>
                <FieldLabel htmlFor="download-quality">Media quality</FieldLabel>
                <Select value={quality} onValueChange={(value) => setQuality(value as Quality)} disabled={mode === "file"}>
                  <SelectTrigger id="download-quality" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {QUALITY_OPTIONS.map((option) => (
                      <SelectItem key={option.value} value={option.value}>
                        {option.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <FieldDescription>Direct files keep their server name and size.</FieldDescription>
              </Field>
            </div>

            <div className="flex flex-wrap gap-x-6 gap-y-3 rounded-xl border bg-muted/35 px-4 py-3">
              <Field orientation="horizontal" className="w-auto">
                <Switch id="download-playlist" checked={playlist} onCheckedChange={setPlaylist} />
                <FieldLabel htmlFor="download-playlist">Include playlist</FieldLabel>
                <FieldDescription>Max 100 items</FieldDescription>
              </Field>
              <Field orientation="horizontal" className="w-auto">
                <Switch id="download-subtitles" checked={subtitles} onCheckedChange={setSubtitles} />
                <FieldLabel htmlFor="download-subtitles">Save subtitles</FieldLabel>
                <FieldDescription>When available</FieldDescription>
              </Field>
            </div>

            {looksLikePlaylist && !playlist && (
              <p className="flex items-start gap-2 rounded-lg border border-brand/40 bg-brand/10 px-3 py-2 text-[0.6875rem] leading-relaxed">
                <ListVideo className="mt-0.5 size-3.5 shrink-0" />
                Playlist link detected. Turn on <strong>Include playlist</strong> to download every item
                (up to 100), then use <strong>Inspect first link</strong> to confirm the count.
              </p>
            )}

            <Collapsible open={advanced} onOpenChange={setAdvanced}>
              <CollapsibleTrigger asChild>
                <Button type="button" variant="ghost" size="sm" className="-ml-2 text-muted-foreground">
                  <ChevronDown className={advanced ? "rotate-180 transition-transform" : "transition-transform"} />
                  More options
                  <span className="text-[0.625rem] font-normal">Filename, speed limit, schedule, priority</span>
                </Button>
              </CollapsibleTrigger>
              <CollapsibleContent className="space-y-4 pt-2">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field>
                    <FieldLabel htmlFor="download-filename">Custom filename</FieldLabel>
                    <Input
                      id="download-filename"
                      value={filename}
                      onChange={(event) => setFilename(event.target.value)}
                      placeholder="Keep the original name"
                      maxLength={180}
                    />
                  </Field>
                  <Field>
                    <FieldLabel htmlFor="download-rate">Speed limit · KiB/s</FieldLabel>
                    <Input
                      id="download-rate"
                      type="number"
                      min={0}
                      max={976562}
                      value={rate}
                      onChange={(event) => setRate(event.target.value)}
                      placeholder="Use global setting"
                    />
                  </Field>
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field>
                    <FieldLabel htmlFor="download-schedule">Start at</FieldLabel>
                    <Input
                      id="download-schedule"
                      type="datetime-local"
                      value={schedule}
                      onChange={(event) => setSchedule(event.target.value)}
                    />
                    <FieldDescription>Your local time. Dotrys must be running.</FieldDescription>
                  </Field>
                  <Field>
                    <FieldLabel htmlFor="download-priority">Queue priority</FieldLabel>
                    <Select value={priority} onValueChange={setPriority}>
                      <SelectTrigger id="download-priority" className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {PRIORITY_OPTIONS.map((option) => (
                          <SelectItem key={option.value} value={option.value}>
                            {option.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </Field>
                </div>
              </CollapsibleContent>
            </Collapsible>

            <div className="flex flex-wrap items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => void inspect()} disabled={probing || !urls.trim()}>
                {probing ? <Spinner /> : <Search />} Inspect first link
              </Button>
              <span className="text-xs text-muted-foreground">See title, formats and size before downloading.</span>
            </div>

            {probeInfo && (
              <Alert className="bg-accent/40">
                <Sparkles />
                <AlertTitle className="truncate">{probeInfo.title}</AlertTitle>
                <AlertDescription>
                  <span className="block">
                    {probeInfo.engine === "media"
                      ? `yt-dlp · ${probeInfo.extractor ?? "Media"}${
                          probeInfo.duration ? ` · ${formatMediaDuration(probeInfo.duration)}` : ""
                        }`
                      : `${probeInfo.content_type ?? "File"} · ${formatBytes(probeInfo.size)} · ${
                          probeInfo.resumable ? "Range resume available" : "Resume not confirmed"
                        }`}
                  </span>
                  {probeInfo.playlist_count ? (
                    <span className="block">Playlist with {probeInfo.playlist_count} entries (download limit 100).</span>
                  ) : null}
                  {probeInfo.formats?.length ? (
                    <span className="block">
                      Formats:{" "}
                      {[...new Set(probeInfo.formats.map((format) => format.height ? `${format.height}p` : format.ext).filter(Boolean))].join(", ")}
                    </span>
                  ) : null}
                </AlertDescription>
              </Alert>
            )}

            {collection && (
              <div className="overflow-hidden rounded-xl border bg-card">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3">
                  <div className="flex items-center gap-2 text-sm font-medium">
                    Episodes
                    <Badge variant="secondary">{collection.entries.length}</Badge>
                  </div>
                  <label className="flex items-center gap-2 text-xs">
                    <Checkbox
                      checked={allEpisodesSelected ? true : selectedEpisodes.size ? "indeterminate" : false}
                      onCheckedChange={(checked) =>
                        setSelectedEpisodes(
                          checked === true ? new Set(collection.entries.map((entry) => entry.url)) : new Set()
                        )
                      }
                      aria-label="Select all episodes"
                    />
                    Select all
                  </label>
                </div>
                {collection.message && (
                  <p className="border-b bg-muted/35 px-4 py-2 text-xs text-muted-foreground">
                    {collection.message}
                  </p>
                )}
                {collection.entries.length > 0 && (
                  <ScrollArea className="h-48">
                    <div className="space-y-0.5 p-2">
                      {collection.entries.map((entry) => (
                        <label
                          key={entry.url}
                          className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs hover:bg-muted/60"
                        >
                          <Checkbox
                            checked={selectedEpisodes.has(entry.url)}
                            onCheckedChange={(checked) =>
                              setSelectedEpisodes((previous) => {
                                const next = new Set(previous)
                                if (checked === true) next.add(entry.url)
                                else next.delete(entry.url)
                                return next
                              })
                            }
                            aria-label={`Episode ${entry.index}`}
                          />
                          <span>{entry.title}</span>
                          <span className="ml-auto text-[0.625rem] text-muted-foreground">short drama</span>
                        </label>
                      ))}
                    </div>
                  </ScrollArea>
                )}
                <div className="flex items-center justify-between border-t px-4 py-2 text-[0.6875rem] text-muted-foreground">
                  <span>
                    {selectedEpisodes.size} of {collection.entries.length} selected
                  </span>
                  <span>Up to 200 episodes</span>
                </div>
              </div>
            )}

            {error && (
              <Alert variant="destructive">
                <AlertTitle>Couldn’t add the download</AlertTitle>
                <AlertDescription className="whitespace-pre-wrap">{error}</AlertDescription>
              </Alert>
            )}

            <p className="flex items-start gap-2 text-[0.6875rem] leading-relaxed text-muted-foreground">
              <span aria-hidden="true" className="mt-0.5">◈</span>
              Only download content you’re authorized to save. DRM-protected streams are not supported.
            </p>
          </FieldGroup>

          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="ghost">
                Cancel
              </Button>
            </DialogClose>
            <Button type="submit" disabled={submitting || !urls.trim() || Boolean(collection && selectedEpisodes.size === 0)}>
              {submitting ? <Spinner /> : <ArrowDownToLine />}
              Add to downloads
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
