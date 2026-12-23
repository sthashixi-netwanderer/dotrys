import * as React from "react"
import { Globe2 } from "lucide-react"

import { api } from "@/lib/api"
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Spinner } from "@/components/ui/spinner"

interface SitesDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function SitesDialog({ open, onOpenChange }: SitesDialogProps) {
  const [query, setQuery] = React.useState("")
  const [sites, setSites] = React.useState<string[]>([])
  const [total, setTotal] = React.useState(0)
  const [loading, setLoading] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      setLoading(true)
      setError(null)
      try {
        const result = await api.sites(query, controller.signal)
        setSites(result.sites)
        setTotal(result.total)
      } catch (cause) {
        if (!controller.signal.aborted) {
          setError(cause instanceof Error ? cause.message : "Could not load extractors.")
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }, 180)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [open, query])

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <p className="eyebrow">Built on yt-dlp</p>
          <DialogTitle className="text-2xl tracking-tight">
            A world of sources<span className="text-primary">.</span>
          </DialogTitle>
          <DialogDescription>
            Search installed extractors. Availability depends on yt-dlp, your region, and any required
            authentication. Direct HTTP files work separately.
          </DialogDescription>
        </DialogHeader>
        <Command shouldFilter={false} className="rounded-xl border">
          <CommandInput value={query} onValueChange={setQuery} placeholder="Try YouTube, TikTok, Vimeo…" />
          <CommandList className="max-h-[46vh]">
            <CommandEmpty>
              {loading ? (
                <span className="inline-flex items-center gap-2 text-muted-foreground">
                  <Spinner /> Searching extractors…
                </span>
              ) : error ? (
                error
              ) : (
                "No extractor matches that search."
              )}
            </CommandEmpty>
            {(sites.length > 0 || query) && (
              <CommandGroup heading={`${total.toLocaleString()} extractor${total === 1 ? "" : "s"} match${total === 1 ? "" : ""}${sites.length < total ? ` · showing ${sites.length}` : ""}`}>
                {sites.map((site) => (
                  <CommandItem key={site} value={site} onSelect={() => setQuery(site)}>
                    <Globe2 />
                    <span className="truncate">{site}</span>
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
          </CommandList>
        </Command>
        <p className="text-xs leading-relaxed text-muted-foreground">
          For generic video pages and HLS/DASH links, choose “Video / audio” in the download dialog. DRM-protected
          streams are not supported.
        </p>
      </DialogContent>
    </Dialog>
  )
}
