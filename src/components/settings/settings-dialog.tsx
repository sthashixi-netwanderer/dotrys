import * as React from "react"
import { Check, ExternalLink, FolderOpen, Gauge, Monitor, ServerCog, ShieldCheck, TriangleAlert } from "lucide-react"
import { toast } from "sonner"

import { useDotrys } from "@/components/dotrys-provider"
import { CookiesSection } from "@/components/settings/cookies-section"
import { AppUpdateButton } from "@/components/updates/app-update-button"
import { UpdateButton } from "@/components/updates/update-button"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Slider } from "@/components/ui/slider"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import { BRAND } from "@/lib/brand"
import { bytesToKibPerSecond, formatDateTime, kibPerSecondToBytes } from "@/lib/format"

interface SettingsDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function SettingsDialog({ open, onOpenChange }: SettingsDialogProps) {
  const { settings, system, updates, saveSettings, refreshSystem } = useDotrys()
  const [concurrency, setConcurrency] = React.useState(3)
  const [rate, setRate] = React.useState("0")
  const [saving, setSaving] = React.useState(false)
  const syncedForOpen = React.useRef(false)
  const desktop = React.useMemo(() => window.dotrys?.window, [])
  const [trayEnabled, setTrayEnabled] = React.useState(true)
  const [trayAvailable, setTrayAvailable] = React.useState(false)

  React.useEffect(() => {
    if (!open || !desktop?.tray) return
    let cancelled = false
    desktop.tray
      .get()
      .then((value) => {
        if (cancelled) return
        setTrayEnabled(value.closeToTray)
        setTrayAvailable(value.available)
      })
      .catch(() => setTrayAvailable(false))
    return () => {
      cancelled = true
    }
  }, [open, desktop])

  React.useEffect(() => {
    if (!open) {
      syncedForOpen.current = false
      return
    }
    if (!settings || syncedForOpen.current) return
    syncedForOpen.current = true
    setConcurrency(settings.max_concurrent)
    setRate(String(bytesToKibPerSecond(settings.rate_limit)))
    void refreshSystem()
  }, [open, settings, refreshSystem])

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setSaving(true)
    try {
      await saveSettings({
        max_concurrent: concurrency,
        rate_limit: kibPerSecondToBytes(Number(rate || 0)),
      })
      toast.success("Settings saved. Limits apply when jobs next start.")
      onOpenChange(false)
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not save settings.")
    } finally {
      setSaving(false)
    }
  }

  const healthy = system
    ? [
        { label: "yt-dlp", value: system.yt_dlp_version, ok: true },
        { label: "FFmpeg", value: system.ffmpeg ? "Available" : "Not installed", ok: system.ffmpeg },
        { label: "JavaScript runtime", value: system.js_runtime ?? "Not installed", ok: Boolean(system.js_runtime) },
        { label: "Extractors", value: system.extractor_count.toLocaleString(), ok: true },
        { label: "Cookies", value: system.cookies_configured ? "Configured" : "Not configured", ok: true },
        { label: "Proxy", value: system.proxy_configured ? "Configured" : "Direct connection", ok: true },
        { label: "Private network", value: system.private_network_enabled ? "Operator enabled" : "Blocked", ok: !system.private_network_enabled },
        { label: "Python", value: system.python, ok: true },
      ]
    : []
  const appUpdate = updates?.app
  const appLatest = appUpdate?.latest ?? null
  const appAvailable = Boolean(appUpdate?.available && appLatest)
  const currentAppVersion = appUpdate?.current ?? system?.version ?? "0.1.0"

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <p className="eyebrow">Make yourself at home</p>
          <DialogTitle className="text-2xl tracking-tight">
            Settings<span className="text-primary">.</span>
          </DialogTitle>
          <DialogDescription>Queue limits, storage, and the health of your local engine.</DialogDescription>
        </DialogHeader>
        <form onSubmit={save}>
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="settings-concurrency" className="justify-between">
                Concurrent downloads
                <span className="text-xs font-normal text-muted-foreground numeric">{concurrency} of 8</span>
              </FieldLabel>
              <Slider
                id="settings-concurrency"
                min={1}
                max={8}
                step={1}
                value={[concurrency]}
                onValueChange={([value]) => setConcurrency(value)}
                aria-label="Concurrent downloads"
              />
              <FieldDescription>How many transfers run at once. Higher uses more bandwidth and CPU.</FieldDescription>
            </Field>
            <Field>
              <FieldLabel htmlFor="settings-rate">Per-download speed limit · KiB/s</FieldLabel>
              <Input
                id="settings-rate"
                type="number"
                min={0}
                max={976562}
                value={rate}
                onChange={(event) => setRate(event.target.value)}
              />
              <FieldDescription>0 means unlimited. Used by jobs that don’t set their own limit.</FieldDescription>
            </Field>
            <div className="rounded-xl border bg-muted/35 p-4">
              <div className="flex items-center gap-2 text-xs font-medium">
                <FolderOpen className="size-4 text-muted-foreground" /> Download location
              </div>
              <code className="mt-2 block break-all text-[0.6875rem] text-muted-foreground">
                {system?.download_dir ?? "Loading…"}
              </code>
              <p className="mt-1.5 text-[0.6875rem] leading-relaxed text-muted-foreground">
                Set <code>DOTRYS_DOWNLOAD_DIR</code> before starting Dotrys to change it.
              </p>
            </div>
            <CookiesSection />
            {desktop && (
              <div className="rounded-xl border bg-muted/35 p-4">                <div className="flex items-center justify-between gap-4">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 text-xs font-medium">
                      <Monitor className="size-4 text-muted-foreground" /> Close to the system tray
                    </div>
                    <p className="mt-1.5 text-[0.6875rem] leading-relaxed text-muted-foreground">
                      On by default. The close button hides Dotrys and the tray icon keeps it running. Turn this off
                      to make the close button quit. The tray menu can always show, open a new download, or quit.
                    </p>
                  </div>
                  <Switch
                    checked={trayEnabled}
                    disabled={!trayAvailable}
                    onCheckedChange={(enabled) => {
                      setTrayEnabled(enabled)
                      desktop.tray.set(enabled)
                    }}
                    aria-label="Keep running in the system tray"
                  />
                </div>
                {!trayAvailable && (
                  <p className="mt-2 text-[0.6875rem] text-warning">
                    The system tray is not available in this desktop session.
                  </p>
                )}
              </div>
            )}
            <div>
              <div className="mb-2 flex items-center justify-between gap-2">
                <p className="eyebrow">Updates</p>
                <UpdateButton showCheck />
              </div>
              <div className="space-y-3">
                <div className="rounded-xl border bg-card p-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-xs font-medium">Dotrys app</p>
                      <p className="mt-1 text-[0.6875rem] text-muted-foreground numeric">
                        Installed v{currentAppVersion}
                        {appLatest ? ` · latest v${appLatest}` : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge
                        variant={appAvailable ? "outline" : "secondary"}
                        className={appAvailable ? "border-brand/60 bg-brand/15 text-foreground" : "text-muted-foreground"}
                      >
                        {appAvailable ? "update" : appLatest ? "up to date" : "unknown"}
                      </Badge>
                      <AppUpdateButton />
                    </div>
                  </div>
                  {appUpdate?.error ? (
                    <p className="mt-2 break-words text-[0.625rem] text-destructive">{appUpdate.error}</p>
                  ) : null}
                </div>
                <div className="rounded-xl border bg-card p-3">
                  <div className="space-y-1.5 text-xs">
                    {["yt-dlp", "yt-dlp-ejs"].map((packageName) => {
                      const installed = updates?.installed[packageName]
                      const latest = updates?.latest[packageName]
                      const pending = updates?.updates.find((entry) => entry.package === packageName)
                      return (
                        <div key={packageName} className="flex items-center justify-between gap-3">
                          <span className="font-medium">{packageName}</span>
                          <span className="flex items-center gap-1.5 text-muted-foreground numeric">
                            {installed ?? "not installed"}
                            {latest ? <span>· latest {latest}</span> : null}
                            <Badge
                              variant={pending ? "outline" : "secondary"}
                              className={pending ? "border-brand/60 bg-brand/15 text-foreground" : "text-muted-foreground"}
                            >
                              {pending ? "update" : latest ? "current" : "unknown"}
                            </Badge>
                          </span>
                        </div>
                      )
                    })}
                  </div>
                  <div className="mt-2 border-t pt-2 text-[0.625rem] leading-relaxed text-muted-foreground">
                    {updates?.checked_at ? `Last checked ${formatDateTime(updates.checked_at)}.` : "Not checked yet."}{" "}
                    {system?.update_check_enabled
                      ? `Automatic app and package checks run every ${Math.round((system.update_interval ?? 21600) / 3600)} hour(s).`
                      : "Automatic checks are disabled (DOTRYS_DISABLE_UPDATE_CHECK=1 or a test configuration)."}
                  </div>
                  {updates?.error ? (
                    <p className="mt-2 break-words text-[0.625rem] text-destructive">{updates.error}</p>
                  ) : null}
                  {updates?.restart_required ? (
                    <p className="mt-2 text-[0.625rem] font-medium text-success">
                      Update installed. Restart Dotrys to load it. Container users should rebuild the image instead.
                    </p>
                  ) : null}
                </div>
              </div>
            </div>
            <div>
              <div className="mb-2 flex items-center justify-between">
                <p className="eyebrow">Engine health</p>
                <Button asChild variant="ghost" size="xs">
                  <a href={BRAND.repository} target="_blank" rel="noreferrer">
                    yt-dlp <ExternalLink />
                  </a>
                </Button>
              </div>
              <div className="grid gap-1.5 sm:grid-cols-2">
                {healthy.map((entry) => (
                  <div key={entry.label} className="flex items-center justify-between gap-2 rounded-lg border bg-card px-3 py-2 text-xs">
                    <span className="text-muted-foreground">{entry.label}</span>
                    <Badge variant={entry.ok ? "outline" : "destructive"} className={entry.ok ? "border-success/30 bg-success/10 text-success" : ""}>
                      {entry.ok ? <Check /> : <TriangleAlert />}
                      <span className="max-w-32 truncate">{entry.value}</span>
                    </Badge>
                  </div>
                ))}
              </div>
            </div>
            <div className="flex items-start gap-2 rounded-xl border border-brand/40 bg-brand/10 p-3 text-[0.6875rem] leading-relaxed">
              <ShieldCheck className="mt-0.5 size-4 shrink-0" />
              <span>
                Dotrys is a trusted local app, not a public download server. It binds to loopback, rejects foreign
                browser origins, and blocks private destinations by default. Keep one Dotrys instance per data
                directory.
              </span>
            </div>
            <div className="flex items-center gap-2 text-[0.625rem] text-muted-foreground">
              <ServerCog className="size-3.5" />
              Dotrys v{system?.version ?? "0.1.0"} · {system?.platform ?? "Local"} · yt-dlp {system?.yt_dlp_version ?? "…"}
              <Gauge className="ml-auto size-3.5" />
            </div>
          </FieldGroup>
          <DialogFooter className="mt-5">
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
              Close
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? <Spinner /> : null}
              Save settings
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
