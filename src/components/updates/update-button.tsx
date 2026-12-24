import * as React from "react"
import { ArrowUpCircle, CheckCircle2, RefreshCw } from "lucide-react"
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
import { Spinner } from "@/components/ui/spinner"

interface UpdateButtonProps {
  compact?: boolean
  showCheck?: boolean
}

export function UpdateButton({ compact = false, showCheck = false }: UpdateButtonProps) {
  const { updates, applyUpdates, checkUpdates } = useDotrys()
  const [confirmOpen, setConfirmOpen] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const pending = updates?.updates ?? []
  const checking = Boolean(updates?.checking)

  const check = async () => {
    setBusy(true)
    try {
      const state = await checkUpdates()
      const appVersion = state.app?.available ? state.app.latest : null
      const packages = state.updates.length
      if (appVersion || packages) {
        const parts = []
        if (appVersion) parts.push(`Dotrys v${appVersion}`)
        if (packages) parts.push(`${packages} package${packages === 1 ? "" : "s"}`)
        toast.success(`Update available: ${parts.join(", ")}.`)
      } else {
        toast.info("Dotrys and its packages are up to date.")
      }
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not check for updates.")
    } finally {
      setBusy(false)
    }
  }

  const apply = async () => {
    setBusy(true)
    try {
      await applyUpdates()
      setConfirmOpen(false)
      toast.success("Update installed. Restart Dotrys to use the new version.")
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "The update failed.")
    } finally {
      setBusy(false)
    }
  }

  if (updates?.restart_required) {
    return (
      <Button variant="outline" size={compact ? "xs" : "sm"} disabled>
        <CheckCircle2 /> Restart required
      </Button>
    )
  }

  if (!pending.length) {
    if (!showCheck) return null
    return (
      <Button variant="outline" size="sm" onClick={check} disabled={busy || checking}>
        {busy || checking ? <Spinner /> : <RefreshCw />} Check now
      </Button>
    )
  }

  return (
    <>
      <Button
        variant="outline"
        size={compact ? "xs" : "sm"}
        onClick={() => setConfirmOpen(true)}
        className="border-brand/60 bg-brand/15 text-foreground hover:bg-brand/25"
        aria-label={`Update available: ${pending.map((item) => item.package).join(", ")}`}
      >
        <ArrowUpCircle /> Update
        {compact ? null : <span className="text-muted-foreground">({pending.length})</span>}
      </Button>
      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogMedia className="bg-brand/20 text-foreground">
              <ArrowUpCircle />
            </AlertDialogMedia>
            <AlertDialogTitle>Update Dotrys packages?</AlertDialogTitle>
            <AlertDialogDescription>
              Dotrys will update the active Python environment, then you must restart the app.
              Your download queue and files are not affected.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <div className="space-y-1.5 rounded-lg border bg-muted/35 p-3 text-xs">
            {pending.map((item) => (
              <div key={item.package} className="flex items-center justify-between gap-3">
                <span className="font-medium">{item.package}</span>
                <span className="text-muted-foreground numeric">
                  {item.installed ?? "not installed"} → {item.latest}
                </span>
              </div>
            ))}
          </div>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={busy}>Not now</AlertDialogCancel>
            <AlertDialogAction
              disabled={busy}
              onClick={(event) => {
                event.preventDefault()
                void apply()
              }}
            >
              {busy ? <Spinner /> : <ArrowUpCircle />} Update now
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}
