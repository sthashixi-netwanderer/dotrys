import { Minus, Square, X } from "lucide-react"

import { Button } from "@/components/ui/button"
import { useDotrys } from "@/components/dotrys-provider"
import { AppUpdateButton } from "@/components/updates/app-update-button"
import { UpdateButton } from "@/components/updates/update-button"
import { cn } from "cn"

export function Titlebar({ className }: { className?: string }) {
  const { connected } = useDotrys()
  const controls = window.dotrys?.window

  return (
    <div
      className={cn(
        "titlebar-drag flex h-9 shrink-0 items-center justify-between gap-2 overflow-hidden border-b border-border/70 bg-background/80 pr-1.5 pl-3 backdrop-blur-sm",
        className
      )}
    >
      <div className="flex min-w-0 items-center gap-2">
        <span
          className={cn(
            "size-1.5 shrink-0 rounded-full",
            connected ? "bg-success" : "bg-destructive"
          )}
          aria-hidden="true"
        />
        <span className="truncate text-[0.6875rem] font-medium tracking-wide text-muted-foreground">
          {connected ? "Local engine connected" : "Connecting to the local engine…"}
        </span>
      </div>
      <div className="no-drag flex shrink-0 items-center gap-1">
        <AppUpdateButton compact />
        <UpdateButton compact />
        {controls ? (
          <>
            <Button variant="ghost" size="icon-xs" aria-label="Minimize window" onClick={() => controls.minimize()}>
              <Minus />
            </Button>
            <Button variant="ghost" size="icon-xs" aria-label="Maximize window" onClick={() => controls.maximize()}>
              <Square />
            </Button>
            <Button
              variant="ghost"
              size="icon-xs"
              aria-label="Close window"
              className="hover:bg-destructive hover:text-white"
              onClick={() => controls.close()}
            >
              <X />
            </Button>
          </>
        ) : (
          <span className="pr-2 text-[0.625rem] font-medium tracking-[0.16em] text-muted-foreground uppercase">
            Browser preview
          </span>
        )}
      </div>
    </div>
  )
}
