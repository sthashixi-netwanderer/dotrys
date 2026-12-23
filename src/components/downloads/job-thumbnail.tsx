import * as React from "react"

import { FILE_KIND, fileKind } from "@/lib/brand"
import type { Job } from "@/lib/types"
import { cn } from "cn"

export function JobThumbnail({ job }: { job: Job }) {
  const [broken, setBroken] = React.useState(false)
  const kind = fileKind(job)
  const Icon = FILE_KIND[kind].icon
  const extension = (job.title || job.url).split("?")[0].match(/\.([a-z0-9]{1,6})$/i)?.[1]?.toUpperCase()
  const label = extension ?? (kind === "media" ? "MEDIA" : kind === "audio" ? "AUDIO" : kind.toUpperCase())

  if (job.thumbnail_url && !broken) {
    return (
      <div className="relative size-11 shrink-0 overflow-hidden rounded-xl border bg-muted">
        <img
          data-thumbnail
          src={`/api/jobs/${job.id}/thumbnail`}
          alt=""
          loading="lazy"
          className="size-full object-cover"
          onError={() => setBroken(true)}
        />
        <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/60 to-transparent px-1 pt-2 pb-0.5 text-[0.5rem] font-semibold tracking-wider text-white uppercase">
          {label}
        </span>
      </div>
    )
  }

  return (
    <div
      className={cn(
        "grid size-11 shrink-0 place-items-center rounded-xl border",
        FILE_KIND[kind].className
      )}
      aria-hidden="true"
    >
      <Icon className="size-5" />
      <span className="mt-0.5 max-w-9 truncate text-[0.5rem] font-semibold tracking-wider uppercase">
        {label}
      </span>
    </div>
  )
}
