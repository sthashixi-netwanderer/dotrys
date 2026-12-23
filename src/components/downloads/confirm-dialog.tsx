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
import { CONFIRM_ACTIONS } from "@/lib/brand"
import type { Job } from "@/lib/types"

export interface PendingConfirmation {
  job: Job
  action: "cancel" | "delete"
}

interface ConfirmDialogProps {
  pending: PendingConfirmation | null
  onOpenChange: (open: boolean) => void
  onConfirm: (pending: PendingConfirmation) => void
}

export function ConfirmDialog({ pending, onOpenChange, onConfirm }: ConfirmDialogProps) {
  const config = pending ? CONFIRM_ACTIONS[pending.action] : undefined
  return (
    <AlertDialog open={Boolean(pending)} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogMedia className="bg-destructive/10 text-destructive">
            <span aria-hidden="true">!</span>
          </AlertDialogMedia>
          <AlertDialogTitle>{config?.title ?? "Are you sure?"}</AlertDialogTitle>
          <AlertDialogDescription>
            {config?.description ?? "This action cannot be undone."}
            {pending?.job.title ? (
              <span className="mt-2 block truncate font-medium text-foreground">{pending.job.title}</span>
            ) : null}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Keep it</AlertDialogCancel>
          <AlertDialogAction
            variant="destructive"
            onClick={() => {
              if (pending) onConfirm(pending)
            }}
          >
            {config?.confirm ?? "Continue"}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
