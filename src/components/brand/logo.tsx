import { BRAND } from "@/lib/brand"
import { cn } from "cn"

export function BrandMark({ className }: { className?: string }) {
  return (
    <img
      src={BRAND.mark}
      alt=""
      aria-hidden="true"
      className={cn("size-8 rounded-lg object-contain", className)}
    />
  )
}

export function BrandLockup({ className, compact = false }: { className?: string; compact?: boolean }) {
  return (
    <span className={cn("inline-flex min-w-0 items-center gap-2.5", className)}>
      <BrandMark className="size-8 shrink-0" />
      {!compact && (
        <span className="truncate text-[1.375rem] font-semibold tracking-[-0.055em] text-sidebar-foreground">
          {BRAND.wordmark}
          <span className="text-brand">.</span>
        </span>
      )}
    </span>
  )
}
