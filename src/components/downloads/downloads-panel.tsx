import * as React from "react"
import { Inbox, RefreshCw, Search, SlidersHorizontal } from "lucide-react"

import { BulkActions } from "@/components/downloads/bulk-actions"
import { CollectionDialog } from "@/components/downloads/collection-dialog"
import { CollectionRow } from "@/components/downloads/collection-row"
import { DownloadRow } from "@/components/downloads/download-row"
import { Button } from "@/components/ui/button"
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import {
  ACTIVE_STATUSES,
  SORT_OPTIONS,
  VIEW_BY_ID,
  matchesView,
  type JobAction,
  type SortValue,
  type TabId,
  type ViewId,
} from "@/lib/brand"
import type { Job } from "@/lib/types"
import { entryMatches, groupDownloads } from "@/lib/groups"

interface DownloadsPanelProps {
  jobs: Job[]
  loading: boolean
  error: string | null
  view: ViewId
  onAction: (job: Job, action: JobAction) => void
  onNew: () => void
  onRefresh: () => void
  onOpenLocation: () => void
}

const TABS: { id: TabId; label: string; filter: (job: Job) => boolean }[] = [
  { id: "all", label: "All downloads", filter: () => true },
  { id: "active", label: "Active", filter: (job) => ACTIVE_STATUSES.includes(job.status) },
  { id: "completed", label: "Completed", filter: (job) => job.status === "completed" },
]

export function DownloadsPanel({
  jobs,
  loading,
  error,
  view,
  onAction,
  onNew,
  onRefresh,
  onOpenLocation,
}: DownloadsPanelProps) {
  const [tab, setTab] = React.useState<TabId>("all")
  const [query, setQuery] = React.useState("")
  const [sort, setSort] = React.useState<SortValue>("newest")
  const [openGroupId, setOpenGroupId] = React.useState<string | null>(null)
  const tabConfig = TABS.find((item) => item.id === tab) ?? TABS[0]

  const allEntries = React.useMemo(() => groupDownloads(jobs), [jobs])
  const openGroup = allEntries.find((entry) => entry.kind === "collection" && entry.id === openGroupId) ?? null

  const visible = React.useMemo(() => {
    const predicate = (job: Job) => matchesView(job, view) && tabConfig.filter(job)
    return allEntries
      .filter((entry) => entryMatches(entry, predicate, query))
      .sort((a, b) => {
        const left = a.kind === "collection" ? a.latest : a.job
        const right = b.kind === "collection" ? b.latest : b.job
        if (sort === "name") {
          const leftName = a.kind === "collection" ? a.title : a.job.title
          const rightName = b.kind === "collection" ? b.title : b.job.title
          return leftName.localeCompare(rightName)
        }
        if (sort === "size") {
          const size = (entry: typeof a) =>
            entry.kind === "collection"
              ? entry.jobs.reduce((sum, job) => sum + (job.total ?? 0), 0)
              : entry.job.total ?? 0
          return size(b) - size(a)
        }
        if (sort === "oldest") return left.created_at.localeCompare(right.created_at)
        return right.created_at.localeCompare(left.created_at)
      })
  }, [allEntries, view, tabConfig, query, sort])

  const visibleJobs = visible.reduce((count, entry) => count + (entry.kind === "collection" ? entry.jobs.length : 1), 0)
  const visibleGroups = visible.filter((entry) => entry.kind === "collection").length

  const tabCounts = React.useMemo(
    () =>
      Object.fromEntries(
        TABS.map((item) => [item.id, jobs.filter((job) => matchesView(job, view)).filter(item.filter).length])
      ) as Record<TabId, number>,
    [jobs, view]
  )

  const emptyTitle = query
    ? "No matches. A fresh search?"
    : jobs.length
      ? "Nothing here. All clear."
      : "Good things are worth keeping."
  const emptyDescription = query
    ? "Try a different name or source to find your download."
    : jobs.length
      ? "Downloads in this view will show up here."
      : "A video you love. A file you need. Paste a link and make it yours."

  return (
    <section className="overflow-hidden rounded-xl border bg-card shadow-[0_1px_2px_rgba(20,30,16,0.03)]" aria-label="Downloads">
      <div className="flex flex-col gap-3 border-b px-4 py-3 md:flex-row md:items-center md:justify-between md:px-5">
        <Tabs value={tab} onValueChange={(value) => setTab(value as TabId)}>
          <TabsList className="h-8 bg-muted/60 p-0.5">
            {TABS.map((item) => (
              <TabsTrigger
                key={item.id}
                value={item.id}
                className="h-7 gap-1.5 px-2 text-xs"
              >
                {item.label}
                <span className="rounded bg-background/70 px-1.5 text-[0.6875rem] text-muted-foreground numeric">
                  {tabCounts[item.id]}
                </span>
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <div className="flex items-center gap-2">
          <InputGroup className="h-8 max-w-56 bg-background">
            <InputGroupAddon>
              <Search />
            </InputGroupAddon>
            <InputGroupInput
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search downloads"
              aria-label="Search downloads"
            />
          </InputGroup>
          <Select value={sort} onValueChange={(value) => setSort(value as SortValue)}>
            <SelectTrigger className="h-8 w-auto gap-1.5 border-0 bg-transparent px-2 text-xs text-muted-foreground shadow-none" aria-label="Sort downloads">
              <SlidersHorizontal className="size-3.5" />
              <SelectValue />
            </SelectTrigger>
            <SelectContent align="end">
              {SORT_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button variant="outline" size="icon-sm" onClick={onRefresh} aria-label="Refresh downloads">
                <RefreshCw />
              </Button>
            </TooltipTrigger>
            <TooltipContent>Refresh</TooltipContent>
          </Tooltip>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-xs text-muted-foreground md:px-5">
        <span>
          {VIEW_BY_ID[view].label}
          {query ? ` · “${query}”` : ""}
        </span>
        <div className="flex items-center gap-3">
          <BulkActions />
          <span className="hidden items-center gap-1.5 text-[0.6875rem] sm:inline-flex">
            <span className="size-1.5 rounded-full bg-success" />
            Auto-updates every second
          </span>
        </div>
      </div>

      <div className="border-t">
        {loading && jobs.length === 0 ? (
          <div className="space-y-3 p-5">
            {[0, 1, 2].map((index) => (
              <div key={index} className="flex items-center gap-3">
                <Skeleton className="size-11 rounded-xl" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3 w-2/5" />
                  <Skeleton className="h-2.5 w-3/5" />
                  <Skeleton className="h-1.5 w-full" />
                </div>
              </div>
            ))}
          </div>
        ) : error && jobs.length === 0 ? (
          <Empty className="py-14">
            <EmptyHeader>
              <EmptyMedia variant="icon" className="bg-destructive/10 text-destructive">
                <Inbox />
              </EmptyMedia>
              <EmptyTitle>Can’t reach the download engine</EmptyTitle>
              <EmptyDescription>{error}</EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <Button variant="outline" onClick={onRefresh}>
                <RefreshCw /> Try again
              </Button>
            </EmptyContent>
          </Empty>
        ) : visible.length === 0 ? (
          <Empty className="py-14">
            <EmptyHeader>
              <EmptyMedia variant="icon" className="size-14 rounded-2xl border bg-accent text-accent-foreground">
                <Inbox className="size-6" />
              </EmptyMedia>
              <EmptyTitle>{emptyTitle}</EmptyTitle>
              <EmptyDescription>{emptyDescription}</EmptyDescription>
            </EmptyHeader>
            {!query && !jobs.length && (
              <EmptyContent>
                <Button variant="outline" onClick={onNew}>
                  Add your first link
                </Button>
              </EmptyContent>
            )}
          </Empty>
        ) : (
          visible.map((entry) =>
            entry.kind === "collection" ? (
              <CollectionRow key={`group-${entry.id}`} group={entry} onOpen={() => setOpenGroupId(entry.id)} />
            ) : (
              <DownloadRow key={entry.job.id} job={entry.job} onAction={onAction} onOpenSettings={onOpenLocation} />
            )
          )
        )}
      </div>

      <div className="flex items-center justify-between gap-3 border-t px-4 py-3 text-[0.6875rem] text-muted-foreground md:px-5">
        <span className="numeric">
          {visibleJobs} download{visibleJobs === 1 ? "" : "s"}
          {visibleGroups ? ` · ${visibleGroups} group${visibleGroups === 1 ? "" : "s"}` : ""}
        </span>
        <Button variant="ghost" size="xs" onClick={onOpenLocation}>
          Download location
        </Button>
      </div>
      <CollectionDialog
        group={openGroup?.kind === "collection" ? openGroup : null}
        open={Boolean(openGroup)}
        onOpenChange={(open) => !open && setOpenGroupId(null)}
        onAction={onAction}
        onOpenSettings={onOpenLocation}
      />
    </section>
  )
}
