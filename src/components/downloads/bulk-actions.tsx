import * as React from "react"
import { MoreHorizontal, Pause, Play, Square, Trash2 } from "lucide-react"
import { toast } from "sonner"

import { useDotrys } from "@/components/dotrys-provider"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogMedia,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { ACTIVE_STATUSES } from "@/lib/brand"
import type { BulkResult } from "@/lib/types"

type BulkAction = BulkResult["action"]

const CONFIRM: Partial<Record<BulkAction, { title: string; description: string; confirm: string }>> = {
  cancel: {
    title: "Stop all downloads?",
    description: "Active transfers stop. Partial files stay on disk so you can retry them later.",
    confirm: "Stop all",
  },
  delete: {
    title: "Delete download history?",
    description: "Only stopped entries are removed. Downloaded and partial files stay on disk.",
    confirm: "Delete history",
  },
}

export function BulkActions() {
  const { jobs, bulkAction } = useDotrys()
  const [busy, setBusy] = React.useState(false)
  const [confirm, setConfirm] = React.useState<BulkAction | null>(null)

  const active = jobs.filter((job) => ACTIVE_STATUSES.includes(job.status)).length
  const paused = jobs.filter((job) => job.status === "paused").length
  const queued = jobs.filter((job) => job.status === "queued").length
  const canPause = active + queued > 0
  const canResume = paused > 0
  const canStop = canPause || canResume
  const canDelete = jobs.some((job) => ["completed", "failed", "cancelled", "paused"].includes(job.status))

  const run = async (action: BulkAction) => {
    setBusy(true)
    setConfirm(null)
    try {
      const result = await bulkAction(action)
      const verbs: Record<BulkAction, string> = {
        pause: "Paused",
        resume: "Resumed",
        cancel: "Stopped",
        delete: "Removed from history",
      }
      const message =
        action === "delete"
          ? `${verbs[action]} ${result.changed} download${result.changed === 1 ? "" : "s"}. Files stay on disk.`
          : `${verbs[action]} ${result.changed} download${result.changed === 1 ? "" : "s"}.`
      toast.success(message + (result.skipped ? ` ${result.skipped} left unchanged.` : ""))
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "The bulk action failed.")
    } finally {
      setBusy(false)
    }
  }

  const quick: BulkAction = canPause ? "pause" : "resume"

  return (
    <div className="flex items-center gap-1.5">
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            variant="outline"
            size="xs"
            disabled={busy || (!canPause && !canResume)}
            onClick={() => void run(quick)}
            aria-label={canPause ? "Pause all downloads" : "Resume all downloads"}
          >
            {canPause ? <Pause /> : <Play />}
            <span className="hidden lg:inline">{canPause ? "Pause all" : "Resume all"}</span>
          </Button>
        </TooltipTrigger>
        <TooltipContent>{canPause ? "Pause every active or queued download" : "Resume every paused download"}</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            variant="outline"
            size="icon-xs"
            disabled={busy || !canStop}
            onClick={() => setConfirm("cancel")}
            aria-label="Stop all downloads"
          >
            <Square />
          </Button>
        </TooltipTrigger>
        <TooltipContent>Stop all downloads</TooltipContent>
      </Tooltip>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="icon-xs" aria-label="More bulk actions" disabled={busy}>
            <MoreHorizontal />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-52">
          <DropdownMenuItem disabled={!canPause} onSelect={() => void run("pause")}>
            <Pause /> Pause all
          </DropdownMenuItem>
          <DropdownMenuItem disabled={!canResume} onSelect={() => void run("resume")}>
            <Play /> Resume all
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" disabled={!canStop} onSelect={() => setConfirm("cancel")}>
            <Square /> Stop all
          </DropdownMenuItem>
          <DropdownMenuItem variant="destructive" disabled={!canDelete} onSelect={() => setConfirm("delete")}>
            <Trash2 /> Delete all history
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <AlertDialog open={confirm !== null} onOpenChange={(open) => !open && setConfirm(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogMedia className="bg-destructive/10 text-destructive">
              {confirm === "delete" ? <Trash2 /> : <Square />}
            </AlertDialogMedia>
            <AlertDialogTitle>{confirm ? CONFIRM[confirm]?.title : ""}</AlertDialogTitle>
            <AlertDialogDescription>{confirm ? CONFIRM[confirm]?.description : ""}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep them</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => {
                if (confirm) void run(confirm)
              }}
            >
              {confirm ? CONFIRM[confirm]?.confirm : "Continue"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
