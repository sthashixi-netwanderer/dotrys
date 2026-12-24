import * as React from "react"
import { CalendarClock, Cookie, Download, MoreHorizontal, Music2, Play, Video, X } from "lucide-react"

import { useDotrys } from "@/components/dotrys-provider"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { JobThumbnail } from "@/components/downloads/job-thumbnail"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Item, ItemActions, ItemContent, ItemDescription, ItemHeader, ItemMedia, ItemTitle } from "@/components/ui/item"
import { Progress } from "@/components/ui/progress"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { QUALITY_LABEL, STATUS, actionsFor, collectionItemLabel, primaryFile, type JobAction } from "@/lib/brand"
import { bytesToKibPerSecond, formatBytes, formatDate, formatDateTime, formatDuration, formatPercent, hostname } from "@/lib/format"
import type { Job } from "@/lib/types"
import { cn } from "cn"

interface DownloadRowProps {
  job: Job
  onAction: (job: Job, action: JobAction) => void
  onOpenSettings?: () => void
}

export function DownloadRow({ job, onAction, onOpenSettings }: DownloadRowProps) {
  const { filesByJob } = useDotrys()
  const [playing, setPlaying] = React.useState(false)
  const status = STATUS[job.status]
  const StatusIcon = status.icon
  const actions = actionsFor(job)
  const primary = actions[0]
  const overflow = actions.slice(1)
  const file = job.status === "completed" ? primaryFile(filesByJob[job.id] ?? []) : null
  const percent = formatPercent(job.downloaded, job.total)
  const running = ["probing", "downloading", "processing"].includes(job.status)
  const showProgress =
    !["completed", "cancelled"].includes(job.status) &&
    !(job.status === "queued" && !job.downloaded)
  const scheduled = job.status === "queued" && job.scheduled_at

  return (
    <Item
      className="items-start gap-3.5 rounded-none border-x-0 border-t-0 px-4 py-4 last:border-b-0 hover:bg-muted/35 sm:px-5"
      data-job-id={job.id}
      data-status={job.status}
    >
      <ItemMedia className="mt-0.5 shrink-0">
        <JobThumbnail key={job.thumbnail_url || job.id} job={job} />
      </ItemMedia>
      <ItemContent className="min-w-0 gap-1.5">
        <ItemHeader className="items-start gap-2">
          <ItemTitle className="min-w-0 flex-1" title={job.title || job.url}>
            {job.title || job.url}
          </ItemTitle>
          <Badge variant={status.badge} className={cn("shrink-0 gap-1 text-[0.6875rem] font-medium", status.className)}>
            <StatusIcon className="size-3" />
            {status.label}
          </Badge>
        </ItemHeader>
        <ItemDescription className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-[0.6875rem]">
          <span className="max-w-52 truncate">{hostname(job.url)}</span>
          <span className="size-0.5 rounded-full bg-muted-foreground/50" />
          <span>{job.engine === "media" ? "Media" : job.engine === "file" ? "Direct file" : "Detecting"}</span>
          {job.episode ? (
            <>
              <span className="size-0.5 rounded-full bg-muted-foreground/50" />
              <span>{collectionItemLabel(job, job.episode)}</span>
            </>
          ) : null}
          {job.engine === "media" && (
            <>
              <span className="size-0.5 rounded-full bg-muted-foreground/50" />
              <span>{QUALITY_LABEL[job.quality]}</span>
            </>
          )}
          {job.playlist && (
            <>
              <span className="size-0.5 rounded-full bg-muted-foreground/50" />
              <span>Playlist</span>
            </>
          )}
          {job.rate_limit ? (
            <>
              <span className="size-0.5 rounded-full bg-muted-foreground/50" />
              <span>{bytesToKibPerSecond(job.rate_limit)} KiB/s limit</span>
            </>
          ) : null}
        </ItemDescription>

        {scheduled && (
          <p className="inline-flex items-center gap-1.5 text-[0.6875rem] text-muted-foreground">
            <CalendarClock className="size-3" />
            Starts {formatDateTime(job.scheduled_at)}
          </p>
        )}

        {showProgress && (
          <div className="mt-0.5 space-y-1.5">
            <Progress
              value={percent ?? 0}
              className={cn(
                "h-1.5 [&_[data-slot=progress-indicator]]:bg-success",
                job.status === "failed" && "[&_[data-slot=progress-indicator]]:bg-destructive",
                job.status === "paused" && "[&_[data-slot=progress-indicator]]:bg-warning"
              )}
            />
            <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 text-[0.6875rem] text-muted-foreground numeric">
              <span>
                {job.status === "processing"
                  ? "Merging / processing media…"
                  : `${formatBytes(job.downloaded)}${job.total ? ` of ${formatBytes(job.total)}` : " downloaded"}`}
                {running && job.speed ? ` · ${formatBytes(job.speed)}/s` : ""}
              </span>
              <span>
                {percent != null ? `${percent.toFixed(0)}%` : "Size unknown"}
                {running && job.eta != null ? ` · ${formatDuration(job.eta)}` : ""}
              </span>
            </div>
          </div>
        )}

        {job.current_item && (
          <p className="text-[0.6875rem] text-muted-foreground">{job.current_item}</p>
        )}

        {job.status === "completed" && (
          <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[0.6875rem] text-muted-foreground numeric">
            <span className="text-success">✓ Saved locally</span>
            <span>·</span>
            <span>{formatBytes(job.total || job.downloaded)}</span>
            <span>·</span>
            <span>{formatDate(job.completed_at || job.updated_at)}</span>
          </p>
        )}

        {playing && file && (
          <div className="mt-1 w-full min-w-0 rounded-xl border bg-muted/30 p-3">
            <div className="flex items-center gap-2">
              {file.media_type?.startsWith("video/") ? (
                <Video className="size-4 shrink-0" />
              ) : (
                <Music2 className="size-4 shrink-0" />
              )}
              <span className="min-w-0 flex-1 truncate text-xs font-medium">{file.name}</span>
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                aria-label="Close media player"
                onClick={() => setPlaying(false)}
              >
                <X />
              </Button>
            </div>
            {file.media_type?.startsWith("video/") ? (
              <video
                key={file.url}
                controls
                autoPlay
                playsInline
                className="mt-2 max-h-64 w-full rounded-lg bg-black"
                src={file.preview_url ?? undefined}
              />
            ) : (
              <audio
                key={file.url}
                controls
                autoPlay
                className="mt-2 w-full"
                src={file.preview_url ?? undefined}
              />
            )}
          </div>
        )}

        {job.error && (
          <div className="max-w-full">
            <p className="text-[0.6875rem] leading-relaxed break-words text-destructive/90">
              {job.error}
            </p>
            {onOpenSettings && /not a bot|sign in to confirm|--cookies|login required/i.test(job.error) && (
              <Button variant="outline" size="xs" className="mt-1.5" onClick={onOpenSettings}>
                <Cookie /> Add site cookies
              </Button>
            )}
          </div>
        )}
      </ItemContent>

      <ItemActions className="gap-1 self-center">
        {file?.preview_url && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={`Play ${file.name}`}
                aria-pressed={playing}
                onClick={() => setPlaying((open) => !open)}
              >
                <Play />
              </Button>
            </TooltipTrigger>
            <TooltipContent>Play in Dotrys</TooltipContent>
          </Tooltip>
        )}
        {file && (
          <Button asChild variant="outline" size="sm">
            <a href={file.url} download={file.name} aria-label={`Save ${file.name}`}>
              <Download /> Save
            </a>
          </Button>
        )}
        {primary && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={primary.label}
                onClick={() => onAction(job, primary.action)}
              >
                <primary.icon />
              </Button>
            </TooltipTrigger>
            <TooltipContent>{primary.label}</TooltipContent>
          </Tooltip>
        )}
        {overflow.length > 0 && (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label="More download actions">
                <MoreHorizontal />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-56">
              <DropdownMenuLabel className="truncate text-xs font-normal text-muted-foreground">
                {job.title || job.url}
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              {overflow.map((item) => (
                <DropdownMenuItem
                  key={item.action}
                  variant={item.destructive ? "destructive" : "default"}
                  onSelect={() => onAction(job, item.action)}
                >
                  <item.icon />
                  {item.label}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        )}
      </ItemActions>
    </Item>
  )
}
