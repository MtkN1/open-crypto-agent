// Agent status words. They come from the Omnigent session status:
// "idle", "launching", "running", "waiting", or "failed".
// The Omnigent web UI shows a spinning icon for "running" and "launching".
import i18n from "@/lib/i18n"

/** True while the agent works: it is starting or a turn is going on. */
export function isWorking(status: string): boolean {
  return status === "running" || status === "launching"
}

const KNOWN = ["running", "launching", "waiting", "failed", "idle"] as const

/** A short label for the status, for tooltips and the chat header. */
export function statusLabel(status: string): string {
  const known = KNOWN.find((s) => s === status)
  return known ? i18n.t(`status.${known}`) : status
}
