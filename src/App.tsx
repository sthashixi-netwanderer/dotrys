import * as React from "react"
import {
  FolderOpen,
  Globe2,
  LayoutGrid,
  Moon,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  Sun,
} from "lucide-react"
import { toast } from "sonner"

import { useDotrys } from "@/components/dotrys-provider"
import { BrandMark } from "@/components/brand/logo"
import { CommandPalette, type CommandAction } from "@/components/layout/command-palette"
import { AppSidebar } from "@/components/layout/app-sidebar"
import { ThemeToggle } from "@/components/layout/theme-toggle"
import { Titlebar } from "@/components/layout/titlebar"
import { DiscoverDialog } from "@/components/discover/discover-dialog"
import { useTheme } from "@/components/theme-provider"
import { ConfirmDialog, type PendingConfirmation } from "@/components/downloads/confirm-dialog"
import { DownloadsPanel } from "@/components/downloads/downloads-panel"
import { NewDownloadDialog } from "@/components/downloads/new-download-dialog"
import { QuickAdd } from "@/components/downloads/quick-add"
import { StatsGrid } from "@/components/downloads/stats-grid"
import { SettingsDialog } from "@/components/settings/settings-dialog"
import { SitesDialog } from "@/components/sites/sites-dialog"
import { AppUpdatePrompt } from "@/components/updates/app-update-prompt"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb"
import { Kbd } from "@/components/ui/kbd"
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { api } from "@/lib/api"
import { VIEWS, VIEW_BY_ID, YOUTUBE_DISCOVERY_SEEDS, actionsFor, type DiscoverId, type JobAction, type ViewId } from "@/lib/brand"
import type { Job } from "@/lib/types"

export function App() {
  const { jobs, connected, error, refresh, jobAction } = useDotrys()
  const { setTheme } = useTheme()
  const [view, setView] = React.useState<ViewId>("all")
  const [newOpen, setNewOpen] = React.useState(false)
  const [initialUrl, setInitialUrl] = React.useState("")
  const [settingsOpen, setSettingsOpen] = React.useState(false)
  const [sitesOpen, setSitesOpen] = React.useState(false)
  const [commandOpen, setCommandOpen] = React.useState(false)
  const [discover, setDiscover] = React.useState<DiscoverId | null>(null)
  const [youtubeSeed, setYoutubeSeed] = React.useState(YOUTUBE_DISCOVERY_SEEDS[0])
  const [pending, setPending] = React.useState<PendingConfirmation | null>(null)

  const openDiscover = React.useCallback((id: DiscoverId) => {
    setYoutubeSeed(YOUTUBE_DISCOVERY_SEEDS[Math.floor(Math.random() * YOUTUBE_DISCOVERY_SEEDS.length)])
    setDiscover(id)
  }, [])

  const openNew = React.useCallback((url = "") => {
    setInitialUrl(url)
    setNewOpen(true)
  }, [])

  const handleAction = React.useCallback(
    async (job: Job, action: JobAction) => {
      if (action === "files") {
        try {
          await api.revealJob(job.id)
        } catch (cause) {
          toast.error(cause instanceof Error ? cause.message : "Could not open the download folder.")
        }
        return
      }
      if (action === "cancel" || action === "delete") {
        setPending({ job, action })
        return
      }
      const label = actionsFor(job).find((item) => item.action === action)?.label ?? "Action"
      try {
        if (action === "pause" || action === "resume" || action === "retry") {
          await jobAction(job.id, action)
        }
        toast.success(label.replace(" download", "") + " · done")
      } catch (cause) {
        toast.error(cause instanceof Error ? cause.message : "The action could not be completed.")
      }
    },
    [jobAction]
  )

  const confirm = React.useCallback(
    async (entry: PendingConfirmation) => {
      setPending(null)
      try {
        await jobAction(entry.job.id, entry.action)
        toast.success(entry.action === "delete" ? "Removed from history. Files stay on disk." : "Download cancelled.")
      } catch (cause) {
        toast.error(cause instanceof Error ? cause.message : "The action could not be completed.")
      }
    },
    [jobAction]
  )

  React.useEffect(() => {
    return window.dotrys?.window?.onNewDownload?.(() => openNew())
  }, [openNew])

  React.useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault()
        setCommandOpen((open) => !open)
        return
      }
      const target = event.target as HTMLElement | null
      if (
        target?.closest("input, textarea, select, [contenteditable=true]") ||
        document.querySelector("dialog[open], [role=dialog][data-state=open]")
      ) {
        return
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return
      if (event.key.toLowerCase() === "n") {
        event.preventDefault()
        openNew()
      } else if (event.key === ",") {
        event.preventDefault()
        setSettingsOpen(true)
      } else if (event.key === "/") {
        event.preventDefault()
        document.querySelector<HTMLInputElement>('input[aria-label="Search downloads"]')?.focus()
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [openNew])

  const commandActions = React.useMemo<CommandAction[]>(() => {
    const viewActions: CommandAction[] = VIEWS.map((item) => ({
      id: `view-${item.id}`,
      group: "Go to",
      label: item.label,
      icon: item.icon,
      onSelect: () => setView(item.id),
    }))
    return [
      { id: "new", group: "Actions", label: "New download", icon: Plus, shortcut: "N", onSelect: () => openNew() },
      { id: "refresh", group: "Actions", label: "Refresh downloads", icon: RefreshCw, onSelect: () => void refresh() },
      { id: "sites", group: "Actions", label: "Browse supported sites", icon: Globe2, onSelect: () => setSitesOpen(true) },
      { id: "settings", group: "Actions", label: "Open settings", icon: Settings2, shortcut: ",", onSelect: () => setSettingsOpen(true) },
      { id: "location", group: "Actions", label: "Download location", icon: FolderOpen, onSelect: () => setSettingsOpen(true) },
      ...viewActions,
      { id: "theme-light", group: "Appearance", label: "Use light theme", icon: Sun, onSelect: () => setTheme("light") },
      { id: "theme-dark", group: "Appearance", label: "Use dark theme", icon: Moon, onSelect: () => setTheme("dark") },
      { id: "theme-system", group: "Appearance", label: "Follow system theme", icon: LayoutGrid, onSelect: () => setTheme("system") },
    ]
  }, [openNew, refresh, setTheme])

  return (
    <TooltipProvider delayDuration={250}>
      <SidebarProvider defaultOpen className="h-svh overflow-hidden">
        <AppSidebar
          activeView={view}
          onSelectView={setView}
          onOpenSettings={() => setSettingsOpen(true)}
          onOpenSites={() => setSitesOpen(true)}
          onOpenCommand={() => setCommandOpen(true)}
          onDiscover={openDiscover}
        />
        <SidebarInset className="h-svh min-w-0 overflow-hidden bg-background">
          <Titlebar />
          <header className="flex h-14 shrink-0 items-center gap-3 border-b bg-background/80 px-4 backdrop-blur-sm md:px-6">
            <SidebarTrigger className="-ml-1.5" aria-label="Toggle navigation" />
            <Breadcrumb>
              <BreadcrumbList>
                <BreadcrumbItem className="hidden sm:block">
                  <span className="text-muted-foreground">Workspace</span>
                </BreadcrumbItem>
                <BreadcrumbSeparator className="hidden sm:block" />
                <BreadcrumbItem>
                  <BreadcrumbPage>{VIEW_BY_ID[view].label}</BreadcrumbPage>
                </BreadcrumbItem>
              </BreadcrumbList>
            </Breadcrumb>
            <div className="ml-auto flex items-center gap-1.5">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setCommandOpen(true)}
                className="hidden gap-2 text-muted-foreground md:inline-flex"
              >
                <Search />
                Search
                <Kbd className="ml-1">⌘K</Kbd>
              </Button>
              <Badge
                variant="outline"
                className={connected ? "border-success/30 bg-success/10 text-success" : "border-destructive/30 bg-destructive/10 text-destructive"}
              >
                <span className={`size-1.5 rounded-full ${connected ? "bg-success" : "bg-destructive"}`} />
                {connected ? "Local & private" : "Reconnecting"}
              </Badge>
              <ThemeToggle />
              <Button variant="ghost" size="icon" aria-label="Settings" onClick={() => setSettingsOpen(true)}>
                <Settings2 />
              </Button>
            </div>
          </header>

          <div
            id="workspace-scroll"
            className="brand-glow min-h-0 flex-1 overflow-y-auto"
            role="region"
            aria-label="Download workspace"
          >
            <div className="mx-auto w-full max-w-6xl space-y-5 px-4 py-6 md:px-6 md:py-8">
              <section className="flex flex-wrap items-end justify-between gap-4">
                <div className="min-w-0">
                  <p className="eyebrow">A little less waiting. A lot more doing.</p>
                  <h1 className="mt-1.5 text-3xl font-semibold tracking-[-0.045em] md:text-4xl">
                    {view === "all" ? "Your downloads" : VIEW_BY_ID[view].label}
                    <span className="text-primary">.</span>
                  </h1>
                  <p className="mt-1.5 text-sm text-muted-foreground">
                    Everything you save. Right where you left it.
                  </p>
                </div>
                <Button size="lg" onClick={() => openNew()} className="shadow-sm">
                  <Plus /> New download <Kbd className="ml-1 border-primary-foreground/25 bg-primary-foreground/10 text-primary-foreground">N</Kbd>
                </Button>
              </section>

              <StatsGrid />
              <QuickAdd onAdd={openNew} />
              <DownloadsPanel
                jobs={jobs}
                loading={!connected && !jobs.length}
                error={error}
                view={view}
                onAction={handleAction}
                onNew={() => openNew()}
                onRefresh={() => void refresh()}
                onOpenLocation={() => setSettingsOpen(true)}
              />

              <footer className="flex flex-wrap items-center justify-between gap-3 pt-1 pb-2 text-[0.625rem] text-muted-foreground">
                <span className="inline-flex items-center gap-2">
                  <BrandMark className="size-4 rounded" />
                  Less friction. More freedom.
                </span>
                <span>
                  Dotrys <span className="text-primary">✳</span> Thoughtfully local.
                </span>
              </footer>
            </div>
          </div>
        </SidebarInset>
      </SidebarProvider>

      <NewDownloadDialog
        key={`${newOpen ? "open" : "closed"}-${initialUrl}`}
        open={newOpen}
        onOpenChange={setNewOpen}
        initialUrl={initialUrl}
      />
      <SettingsDialog open={settingsOpen} onOpenChange={setSettingsOpen} />
      <SitesDialog open={sitesOpen} onOpenChange={setSitesOpen} />
      <ConfirmDialog pending={pending} onOpenChange={(open) => !open && setPending(null)} onConfirm={confirm} />
      <CommandPalette open={commandOpen} onOpenChange={setCommandOpen} actions={commandActions} />
      <DiscoverDialog
        open={discover !== null}
        tab={discover ?? "tiktok"}
        onTabChange={setDiscover}
        onOpenChange={(open) => !open && setDiscover(null)}
        youtubeInitialQuery={youtubeSeed}
      />
      <AppUpdatePrompt />
      <Toaster position="bottom-right" closeButton richColors />
    </TooltipProvider>
  )
}

export default App
