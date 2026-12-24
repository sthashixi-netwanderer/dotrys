import { DownloadRow } from "@/components/downloads/download-row"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { ScrollArea } from "@/components/ui/scroll-area"
import { COLLECTION_COPY, type JobAction } from "@/lib/brand"
import { summarizeGroup, type CollectionGroup } from "@/lib/groups"
import type { Job } from "@/lib/types"

interface CollectionDialogProps {
  group: CollectionGroup | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onAction: (job: Job, action: JobAction) => void
  onOpenSettings?: () => void
}

export function CollectionDialog({ group, open, onOpenChange, onAction, onOpenSettings }: CollectionDialogProps) {
  const summary = group ? summarizeGroup(group) : null
  const copy = COLLECTION_COPY[group?.collectionKind ?? "tiktok-shortdrama"]
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="grid-cols-[minmax(0,1fr)] gap-0 overflow-hidden p-0 sm:max-w-4xl">
        <DialogHeader className="border-b px-5 py-5">
          <p className="eyebrow">{copy.eyebrow}</p>
          <DialogTitle className="truncate pr-8 text-2xl tracking-tight">
            {group?.title ?? copy.fallbackTitle}
            <span className="text-primary">.</span>
          </DialogTitle>
          <DialogDescription className="flex flex-wrap items-center gap-2">
            <span>
              {summary?.total ?? 0} {copy.items}
            </span>
            <span>·</span>
            <span>{copy.folder}</span>
            <span>·</span>
            <span className="numeric">{group?.id}</span>
          </DialogDescription>
        </DialogHeader>
        <ScrollArea className="max-h-[64vh]">
          <div>
            {group?.jobs.map((job) => (
              <DownloadRow key={job.id} job={job} onAction={onAction} onOpenSettings={onOpenSettings} />
            ))}
          </div>
        </ScrollArea>
      </DialogContent>
    </Dialog>
  )
}
