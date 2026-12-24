import { ChevronRight, ListVideo } from "lucide-react"

import { JobThumbnail } from "@/components/downloads/job-thumbnail"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Item,
  ItemActions,
  ItemContent,
  ItemDescription,
  ItemHeader,
  ItemMedia,
  ItemTitle,
} from "@/components/ui/item"
import { Progress } from "@/components/ui/progress"
import { COLLECTION_COPY, STATUS } from "@/lib/brand"
import { formatBytes, formatPercent, formatSpeed } from "@/lib/format"
import { summarizeGroup, type CollectionGroup } from "@/lib/groups"

export function CollectionRow({ group, onOpen }: { group: CollectionGroup; onOpen: () => void }) {
  const summary = summarizeGroup(group)
  const copy = COLLECTION_COPY[group.collectionKind]
  const status = STATUS[summary.status]
  const StatusIcon = status.icon
  const thumbnailJob = group.jobs.find((job) => job.thumbnail_url) ?? group.jobs[0]
  const percent = Math.min(100, (summary.completed / Math.max(1, summary.total)) * 100)
  const bytePercent = formatPercent(summary.downloaded, summary.totalBytes)

  return (
    <Item
      className="items-start gap-3.5 rounded-none border-x-0 border-t-0 px-4 py-4 last:border-b-0 hover:bg-muted/35 sm:px-5"
      data-group-id={group.id}
    >
      <ItemMedia className="mt-0.5 shrink-0">
        <JobThumbnail job={thumbnailJob} />
      </ItemMedia>
      <ItemContent className="min-w-0 gap-1.5">
        <ItemHeader className="items-start gap-2">
          <ItemTitle className="min-w-0 flex-1">
            <button type="button" onClick={onOpen} className="block w-full truncate text-left hover:underline">
              {group.title}
            </button>
          </ItemTitle>
          <Badge variant={status.badge} className={status.className}>
            <StatusIcon />
            {status.label}
          </Badge>
        </ItemHeader>
        <ItemDescription className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <span>{copy.label}</span>
          <span className="size-0.5 rounded-full bg-muted-foreground/50" />
          <span>
            {summary.total} {summary.total === 1 ? copy.item : copy.items}
          </span>
          <span className="size-0.5 rounded-full bg-muted-foreground/50" />
          <span className="numeric">{group.id}</span>
        </ItemDescription>
        <div className="mt-0.5 space-y-1.5">
          <Progress value={percent} className="h-1.5 [&_[data-slot=progress-indicator]]:bg-success" />
          <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 text-[0.6875rem] text-muted-foreground numeric">
            <span>
              {summary.completed} of {summary.total} {copy.items} complete
              {summary.active ? ` · ${summary.active} active` : ""}
            </span>
            <span>
              {formatBytes(summary.downloaded)}
              {summary.totalBytes ? ` of ${formatBytes(summary.totalBytes)}` : ""}
              {bytePercent != null ? ` · ${bytePercent.toFixed(0)}%` : ""}
              {summary.speed ? ` · ${formatSpeed(summary.speed)}` : ""}
            </span>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5 pt-0.5">
          {summary.completed > 0 && (
            <Badge variant="outline" className="border-success/30 bg-success/10 text-[0.625rem] text-success">
              {summary.completed} done
            </Badge>
          )}
          {summary.active > 0 && (
            <Badge variant="outline" className="border-brand/50 bg-brand/15 text-[0.625rem]">
              {summary.active} active
            </Badge>
          )}
          {summary.paused > 0 && (
            <Badge variant="outline" className="border-warning/30 bg-warning/10 text-[0.625rem] text-warning">
              {summary.paused} paused
            </Badge>
          )}
          {summary.queued > 0 && (
            <Badge variant="secondary" className="text-[0.625rem]">
              {summary.queued} queued
            </Badge>
          )}
          {summary.failed > 0 && (
            <Badge variant="destructive" className="text-[0.625rem]">
              {summary.failed} failed
            </Badge>
          )}
        </div>
      </ItemContent>
      <ItemActions className="self-center">
        <Button variant="outline" size="sm" onClick={onOpen}>
          <ListVideo /> Details <ChevronRight />
        </Button>
      </ItemActions>
    </Item>
  )
}
