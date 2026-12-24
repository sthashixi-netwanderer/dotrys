import * as React from "react"
import { ArrowUpCircle } from "lucide-react"

import { useDotrys } from "@/components/dotrys-provider"
import { AppUpdateDialog } from "@/components/updates/app-update-dialog"
import { Button } from "@/components/ui/button"

export function AppUpdateButton({ compact = false }: { compact?: boolean }) {
  const { updates } = useDotrys()
  const [open, setOpen] = React.useState(false)
  const update = updates?.app

  if (!update?.available || !update.latest) return null

  return (
    <>
      <Button
        variant="outline"
        size={compact ? "xs" : "sm"}
        onClick={() => setOpen(true)}
        className="border-brand/60 bg-brand/15 text-foreground hover:bg-brand/25"
        aria-label={`Update available: Dotrys v${update.latest}`}
      >
        <ArrowUpCircle /> {compact ? `Update v${update.latest}` : `Update to v${update.latest}`}
      </Button>
      <AppUpdateDialog update={update} open={open} onOpenChange={setOpen} />
    </>
  )
}
