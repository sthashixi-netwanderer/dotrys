import { ArrowUpCircle, Download } from "lucide-react"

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
import { openAppRelease, safeReleaseUrl } from "@/lib/app-update"
import type { AppUpdateInfo } from "@/lib/types"

interface AppUpdateDialogProps {
  update: AppUpdateInfo | null | undefined
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function AppUpdateDialog({ update, open, onOpenChange }: AppUpdateDialogProps) {
  if (!update?.latest) return null
  const url = safeReleaseUrl(update)

  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogMedia className="bg-brand/20 text-foreground">
            <ArrowUpCircle />
          </AlertDialogMedia>
          <AlertDialogTitle>Dotrys v{update.latest} is available</AlertDialogTitle>
          <AlertDialogDescription>
            You’re running v{update.current}. Download the new release to get the latest fixes and improvements. Your
            download queue, files, and settings are not affected.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div className="flex items-center justify-between gap-3 rounded-lg border bg-muted/35 p-3 text-xs">
          <span className="font-medium">Dotrys</span>
          <span className="text-muted-foreground numeric">
            v{update.current} → v{update.latest}
          </span>
        </div>
        <AlertDialogFooter>
          <AlertDialogCancel>Not now</AlertDialogCancel>
          <AlertDialogAction disabled={!url} onClick={() => openAppRelease(update)}>
            <Download /> Download update
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
