import { ArrowDownToLine, CheckCircle2, Clock3, HardDrive } from "lucide-react"

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { useDotrys } from "@/components/dotrys-provider"
import { ACTIVE_STATUSES, matchesView } from "@/lib/brand"
import { formatBytes, formatSpeed, formatPercent } from "@/lib/format"

export function StatsGrid() {
  const { jobs, system } = useDotrys()
  const active = jobs.filter((job) => matchesView(job, "active"))
  const speed = active.reduce((sum, job) => sum + (job.speed || 0), 0)
  const queued = jobs.filter((job) => matchesView(job, "queued")).length
  const completed = jobs.filter((job) => job.status === "completed")
  const saved = completed.reduce((sum, job) => sum + (job.total || job.downloaded || 0), 0)
  const diskPercent = system ? formatPercent(system.disk_used, system.disk_total) : null

  const cards = [
    {
      label: "Downloading",
      value: active.length,
      unit: "active",
      icon: ArrowDownToLine,
      detail: (
        <span className="inline-flex items-center gap-2">
          <span className="inline-flex h-3 items-end gap-0.5" aria-hidden="true">
            {[5, 9, 6, 11, 8].map((height, index) => (
              <span key={index} className="w-0.5 rounded-full bg-brand" style={{ height: `${height}px` }} />
            ))}
          </span>
          <span className="numeric">{formatSpeed(speed)}</span>
          <span className="text-muted-foreground">combined</span>
        </span>
      ),
      className: "",
    },
    {
      label: "In the queue",
      value: queued,
      unit: "waiting",
      icon: Clock3,
      detail: <span>{active.length ? "Slots are busy" : "Ready when you are"}</span>,
      className: "",
    },
    {
      label: "Completed",
      value: completed.length,
      unit: "downloads",
      icon: CheckCircle2,
      detail: (
        <span className="inline-flex items-center gap-2">
          <span className="numeric text-success">{formatBytes(saved)}</span>
          <span className="text-muted-foreground">saved locally</span>
        </span>
      ),
      className: "",
    },
    {
      label: "Download space",
      value: system ? formatBytes(system.disk_free, 0) : "—",
      unit: "free",
      icon: HardDrive,
      detail: (
        <div className="w-full space-y-1.5">
          <Progress value={diskPercent ?? 0} className="h-1" />
          <span className="flex justify-between text-[0.6875rem] text-muted-foreground numeric">
            <span>{diskPercent != null ? `${diskPercent.toFixed(0)}% used` : "Checking disk…"}</span>
            <span>{system ? formatBytes(system.disk_total, 0) : ""}</span>
          </span>
        </div>
      ),
      className: "",
    },
  ]

  return (
    <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
      {cards.map((card) => (
        <Card key={card.label} className={`gap-0 py-4 shadow-none ${card.className}`}>
          <CardHeader className="flex flex-row items-center justify-between gap-2 px-4 pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">{card.label}</CardTitle>
            <span className="grid size-7 place-items-center rounded-lg bg-muted text-muted-foreground">
              <card.icon className="size-3.5" />
            </span>
          </CardHeader>
          <CardContent className="px-4">
            <p className="truncate text-2xl font-medium tracking-tight numeric">
              {card.value} <span className="text-[0.6875rem] font-normal tracking-normal text-muted-foreground">{card.unit}</span>
            </p>
            <CardDescription className="mt-1.5 flex min-h-4 items-center text-[0.6875rem]">{card.detail}</CardDescription>
          </CardContent>
        </Card>
      ))}
    </div>
  )
}

export function ActiveSummary() {
  const { jobs } = useDotrys()
  const active = jobs.filter((job) => ACTIVE_STATUSES.includes(job.status))
  if (!active.length) return null
  return (
    <p className="text-xs text-muted-foreground">
      {active.length} transfer{active.length === 1 ? "" : "s"} in progress ·{" "}
      {formatSpeed(active.reduce((sum, job) => sum + (job.speed || 0), 0))}
    </p>
  )
}
