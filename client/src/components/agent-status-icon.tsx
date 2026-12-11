import { CircleAlertIcon } from "lucide-react"
import { useTranslation } from "react-i18next"

import { Spinner } from "@/components/ui/spinner"
import { isWorking, statusLabel } from "@/lib/status"
import { cn } from "@/lib/utils"

/**
 * A small icon for the agent status, like the Omnigent web UI: a spinning
 * circle while the agent works, a dot while it waits for an answer, and an
 * alert icon when it failed. Nothing when it is idle.
 */
export function AgentStatusIcon({
  status,
  className,
}: {
  status: string
  className?: string
}) {
  // Draw again when the language changes.
  useTranslation()
  const label = statusLabel(status)
  if (isWorking(status)) {
    return (
      <Spinner
        className={cn("size-3 shrink-0 text-muted-foreground", className)}
        aria-label={label}
        data-status={status}
      >
        <title>{label}</title>
      </Spinner>
    )
  }
  if (status === "waiting") {
    return (
      <span
        role="img"
        aria-label={label}
        title={label}
        data-status={status}
        className={cn("size-2 shrink-0 rounded-full bg-amber-500", className)}
      />
    )
  }
  if (status === "failed") {
    return (
      <CircleAlertIcon
        role="img"
        aria-label={label}
        data-status={status}
        className={cn("size-3.5 shrink-0 text-destructive", className)}
      >
        <title>{label}</title>
      </CircleAlertIcon>
    )
  }
  return null
}
