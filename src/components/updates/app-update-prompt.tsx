import * as React from "react"

import { useDotrys } from "@/components/dotrys-provider"
import { AppUpdateDialog } from "@/components/updates/app-update-dialog"
import { dismissAppVersion, readDismissedAppVersion } from "@/lib/app-update"

export function AppUpdatePrompt() {
  const { updates } = useDotrys()
  const update = updates?.app
  const latest = update?.latest ?? null
  const [dismissed, setDismissed] = React.useState<string | null>(() => readDismissedAppVersion())
  const open = Boolean(update?.available && latest && latest !== dismissed)

  return (
    <AppUpdateDialog
      update={update}
      open={open}
      onOpenChange={(next) => {
        if (next || !latest) return
        dismissAppVersion(latest)
        setDismissed(latest)
      }}
    />
  )
}
