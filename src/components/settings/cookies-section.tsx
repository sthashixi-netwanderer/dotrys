import * as React from "react"
import { ChevronDown, Cookie, KeyRound, ShieldAlert } from "lucide-react"
import { toast } from "sonner"

import { useDotrys } from "@/components/dotrys-provider"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { api } from "@/lib/api"
import { formatDateTime } from "@/lib/format"
import type { CookieStatus } from "@/lib/types"

const COOKIE_FAQ = "https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp"

export function CookiesSection() {
  const { refreshSystem } = useDotrys()
  const [status, setStatus] = React.useState<CookieStatus | null>(null)
  const [content, setContent] = React.useState("")
  const [busy, setBusy] = React.useState(false)
  const [stepsOpen, setStepsOpen] = React.useState(false)

  const load = React.useCallback(async () => {
    try {
      setStatus(await api.cookieStatus())
    } catch {
      setStatus(null)
    }
  }, [])

  React.useEffect(() => {
    // Initial read of a local external resource.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load()
  }, [load])

  const save = async () => {
    setBusy(true)
    try {
      setStatus(await api.saveCookies(content))
      setContent("")
      await refreshSystem()
      toast.success("Cookies saved locally. Retry the download that needed them.")
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not save cookies.")
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    setBusy(true)
    try {
      setStatus(await api.deleteCookies())
      await refreshSystem()
      toast.success("Saved cookies removed.")
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not remove cookies.")
    } finally {
      setBusy(false)
    }
  }

  const environmentManaged = status?.source === "environment"

  return (
    <div className="rounded-xl border bg-muted/35 p-4" data-testid="cookies-section">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-medium">
          <Cookie className="size-4 text-muted-foreground" /> Cookies
        </div>
        <Badge variant={status?.configured ? "outline" : "secondary"} className={status?.configured ? "border-success/40 bg-success/10 text-success" : "text-muted-foreground"}>
          {status?.configured ? (environmentManaged ? "Environment file" : "Saved locally") : "Not configured"}
        </Badge>
      </div>
      <p className="mt-1.5 text-[0.6875rem] leading-relaxed text-muted-foreground">
        Used by yt-dlp media downloads from YouTube, TikTok and every other supported site, and by
        TikTok short-drama lookups when a site requires a signed-in session.
      </p>
      {status?.domains.length ? (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="text-[0.625rem] text-muted-foreground">Configured domains:</span>
          {status.domains.map((domain) => (
            <Badge key={domain} variant="outline" className="text-[0.625rem]">
              {domain}
            </Badge>
          ))}
        </div>
      ) : null}

      {environmentManaged ? (
        <Alert className="mt-3">
          <KeyRound />
          <AlertTitle>Managed by DOTRYS_COOKIE_FILE</AlertTitle>
          <AlertDescription>
            The environment provides the cookie file. Remove that variable and restart Dotrys to
            paste cookies here instead.
          </AlertDescription>
        </Alert>
      ) : (
        <>
          <Field className="mt-3">
            <FieldLabel htmlFor="cookie-content">
              Paste Netscape cookies
              <span className="text-xs font-normal text-muted-foreground">cookies.txt</span>
            </FieldLabel>
            <Textarea
              id="cookie-content"
              rows={4}
              value={content}
              onChange={(event) => setContent(event.target.value)}
              placeholder={"# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t0\tsessionid\t…"}
              spellCheck={false}
              autoComplete="off"
              className="resize-y font-mono text-[0.6875rem]"
            />
            <FieldDescription>
              Paste exports for any site (YouTube, TikTok, …). New entries merge by domain with
              cookies you already saved. Contents are never shown again; the file is stored on this
              machine with owner-only permissions. Use “Remove saved cookies” to start over.
            </FieldDescription>
          </Field>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button type="button" size="sm" onClick={save} disabled={busy || !content.trim()}>
              {busy ? <Spinner /> : <Cookie />} Save cookies
            </Button>
            {status?.source === "saved" && (
              <Button type="button" size="sm" variant="ghost" onClick={remove} disabled={busy}>
                Remove saved cookies
              </Button>
            )}
            {status?.updated_at && (
              <span className="self-center text-[0.625rem] text-muted-foreground">
                Updated {formatDateTime(status.updated_at)}
              </span>
            )}
          </div>
        </>
      )}

      <Collapsible open={stepsOpen} onOpenChange={setStepsOpen} className="mt-3">
        <CollapsibleTrigger asChild>
          <Button type="button" variant="ghost" size="sm" className="-ml-2 text-muted-foreground">
            <ChevronDown className={stepsOpen ? "rotate-180 transition-transform" : "transition-transform"} />
            How to get cookies
          </Button>
        </CollapsibleTrigger>
        <CollapsibleContent>
          <ol className="mt-2 list-decimal space-y-1.5 pl-4 text-[0.6875rem] leading-relaxed text-muted-foreground">
            <li>
              Sign in to <strong>YouTube</strong> or <strong>TikTok</strong> (or the site you need)
              in a browser you control, with an account authorized to view the content.
            </li>
            <li>
              Export cookies in <strong>Netscape cookies.txt</strong> format with a reputable local
              exporter, such as the “Get cookies.txt LOCALLY” browser extension. Export only the
              site’s domain when possible.
            </li>
            <li>
              Paste the file contents above, choose <strong>Save cookies</strong>, then retry the
              download. YouTube and TikTok exports can both be saved; entries merge by domain.
            </li>
            <li>
              If the site asks you to log in again, or YouTube says “confirm you’re not a bot”, the
              cookies expired: sign in again and export a fresh copy. Some content may still be
              unavailable regardless of login.
            </li>
          </ol>
          <p className="mt-2 flex items-start gap-1.5 text-[0.6875rem] leading-relaxed text-warning">
            <ShieldAlert className="mt-0.5 size-3.5 shrink-0" />
            Cookies are equivalent to your password. Never paste them into an untrusted site or
            share the file. Dotrys keeps them only on this machine and does not display them again.
          </p>
          <a
            href={COOKIE_FAQ}
            target="_blank"
            rel="noreferrer"
            className="mt-2 inline-block text-[0.6875rem] underline underline-offset-4 hover:text-foreground"
          >
            More about passing cookies to yt-dlp
          </a>
        </CollapsibleContent>
      </Collapsible>
    </div>
  )
}
