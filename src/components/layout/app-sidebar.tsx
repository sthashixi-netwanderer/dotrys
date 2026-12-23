import {
  ArrowDownToLine,
  Command,
  Gauge,
  Globe2,
  Settings2,
  Zap,
} from "lucide-react"

import { BrandLockup } from "@/components/brand/logo"
import { useDotrys } from "@/components/dotrys-provider"
import { Kbd } from "@/components/ui/kbd"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  SidebarSeparator,
} from "@/components/ui/sidebar"
import { BRAND, DISCOVER, VIEWS, matchesView, type DiscoverId, type ViewId } from "@/lib/brand"
import { formatSpeed } from "@/lib/format"

interface SidebarProps extends React.ComponentProps<typeof Sidebar> {
  activeView: ViewId
  onSelectView: (view: ViewId) => void
  onOpenSettings: () => void
  onOpenSites: () => void
  onOpenCommand: () => void
  onDiscover: (id: DiscoverId) => void
}

export function AppSidebar({
  activeView,
  onSelectView,
  onOpenSettings,
  onOpenSites,
  onOpenCommand,
  onDiscover,
  ...props
}: SidebarProps) {
  const { jobs, connected, system } = useDotrys()
  const speed = jobs
    .filter((job) => ["probing", "downloading", "processing"].includes(job.status))
    .reduce((sum, job) => sum + (job.speed || 0), 0)
  const active = jobs.filter((job) => matchesView(job, "active")).length

  return (
    <Sidebar collapsible="offcanvas" className="border-r-0" {...props}>
      <SidebarHeader className="titlebar-drag gap-0 px-4 pt-5 pb-0">
        <div className="flex items-center justify-between">
          <BrandLockup />
          <span className="rounded-full border border-sidebar-border px-2 py-0.5 text-[0.625rem] font-semibold tracking-[0.12em] text-sidebar-foreground/75 uppercase">
            Desktop
          </span>
        </div>
        <button
          type="button"
          onClick={onOpenCommand}
          className="no-drag mt-5 flex w-full items-center gap-2 rounded-lg border border-sidebar-border bg-sidebar-accent/40 px-3 py-2 text-left text-xs text-sidebar-foreground/80 transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground"
        >
          <Command className="size-3.5" />
          <span>Search anything</span>
          <Kbd className="ml-auto border-sidebar-border bg-sidebar/80 text-[0.625rem] text-sidebar-foreground/75">
            ⌘K
          </Kbd>
        </button>
      </SidebarHeader>

      <SidebarContent className="px-2 pt-3">
        {(["workspace", "library"] as const).map((group) => (
          <SidebarGroup key={group} className="py-1">
            <SidebarGroupLabel className="text-[0.625rem] font-semibold tracking-[0.16em] text-sidebar-foreground/60 uppercase">
              {group === "workspace" ? "Workspace" : "Library"}
            </SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu className="gap-0.5">
                {VIEWS.filter((view) => view.group === group).map((view) => {
                  const count = jobs.filter((job) => matchesView(job, view.id)).length
                  const Icon = view.icon
                  return (
                    <SidebarMenuItem key={view.id}>
                      <SidebarMenuButton
                        isActive={activeView === view.id}
                        tooltip={view.label}
                        onClick={() => onSelectView(view.id)}
                        className="h-9 rounded-lg px-2.5 text-[0.8125rem] data-[active=true]:bg-brand data-[active=true]:font-semibold data-[active=true]:text-brand-ink hover:bg-sidebar-accent"
                      >
                        <Icon />
                        <span>{view.label}</span>
                      </SidebarMenuButton>
                      {view.countInSidebar && count > 0 && (
                        <SidebarMenuBadge className="text-[0.625rem] text-sidebar-foreground/65 group-data-[active=true]/menu-button:text-brand-ink/70">
                          {count}
                        </SidebarMenuBadge>
                      )}
                    </SidebarMenuItem>
                  )
                })}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}

        <SidebarGroup className="py-1">
          <SidebarGroupLabel className="text-[0.625rem] font-semibold tracking-[0.16em] text-sidebar-foreground/60 uppercase">
            Discover
          </SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu className="gap-0.5">
              {DISCOVER.map((entry) => (
                <SidebarMenuItem key={entry.id}>
                  <SidebarMenuButton
                    tooltip={entry.hint}
                    onClick={() => onDiscover(entry.id)}
                    className="h-9 rounded-lg px-2.5 text-[0.8125rem] text-sidebar-foreground/80 hover:bg-sidebar-accent"
                  >
                    <entry.icon />
                    <span>{entry.label}</span>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <div className="mx-2 mt-4 overflow-hidden rounded-xl border border-sidebar-border bg-[radial-gradient(120%_100%_at_100%_0%,color-mix(in_srgb,var(--brand)_9%,transparent),transparent_65%)] p-3.5">
          <div className="mb-2.5 flex items-center gap-1.5 text-[0.625rem] font-semibold tracking-[0.12em] text-sidebar-foreground/65 uppercase">
            <span className="size-1.5 rounded-full bg-brand" />
            Built for the open web
          </div>
          <p className="text-[0.8125rem] font-medium text-sidebar-foreground">One link. Any source.</p>
          <p className="mt-1 text-[0.75rem] leading-relaxed text-sidebar-foreground/70">
            Videos, playlists, and files. All in one little place.
          </p>
          <div className="mt-3 flex items-center justify-between text-[0.75rem] text-sidebar-foreground/65">
            <span className="inline-flex items-center gap-1.5">
              <ArrowDownToLine className="size-3" />
              {active ? `${active} active` : "Ready"}
            </span>
            <span className="numeric">{formatSpeed(speed)}</span>
          </div>
        </div>
      </SidebarContent>

      <SidebarFooter className="gap-2 px-2 pb-3">
        <SidebarSeparator className="bg-sidebar-border" />
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton tooltip="Supported sites" onClick={onOpenSites} className="text-sidebar-foreground/80 hover:bg-sidebar-accent">
              <Globe2 />
              <span>Supported sites</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton tooltip="Settings" onClick={onOpenSettings} className="text-sidebar-foreground/80 hover:bg-sidebar-accent">
              <Settings2 />
              <span>Settings</span>
              <Kbd className="ml-auto border-sidebar-border bg-sidebar/80 text-[0.625rem] text-sidebar-foreground/65">,</Kbd>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
        <div className="flex items-center gap-2 px-2 pt-1 text-[0.625rem] text-sidebar-foreground/60">
          <span className={`size-1.5 rounded-full ${connected ? "bg-brand" : "bg-destructive"}`} />
          <span>{connected ? "Local engine connected" : "Engine offline"}</span>
          <span className="ml-auto">v{system?.version ?? "0.1.0"}</span>
        </div>
        <div className="flex items-center justify-between px-2 text-[0.625rem] text-sidebar-foreground/45">
          <span className="inline-flex items-center gap-1">
            <Zap className="size-2.5" /> yt-dlp powered
          </span>
          <span className="inline-flex items-center gap-1">
            <Gauge className="size-2.5" /> {BRAND.name}
          </span>
        </div>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
