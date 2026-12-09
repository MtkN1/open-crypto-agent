import { harnessInfo } from "@/lib/harnesses"
import { cn } from "@/lib/utils"

/** The harness logo, or its first letter when there is no logo. */
export function HarnessIcon({
  id,
  label,
  className,
}: {
  id: string
  label?: string | null
  className?: string
}) {
  const info = harnessInfo(id, label)
  if (!info.icon) {
    return (
      <span
        aria-hidden="true"
        className={cn(
          "flex size-5 shrink-0 items-center justify-center rounded bg-muted text-[10px] font-medium uppercase",
          className
        )}
      >
        {info.label.charAt(0)}
      </span>
    )
  }
  return (
    <img
      src={info.icon}
      alt=""
      aria-hidden="true"
      className={cn("size-5 shrink-0", info.mono && "dark:invert", className)}
    />
  )
}
