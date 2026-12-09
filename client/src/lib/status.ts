// Agent status words. They come from the Omnigent session status:
// "idle", "launching", "running", "waiting", or "failed".
// The Omnigent web UI shows a spinning icon for "running" and "launching".

/** True while the agent works: it is starting or a turn is going on. */
export function isWorking(status: string): boolean {
  return status === "running" || status === "launching"
}

/** A short label for the status, for tooltips and the chat header. */
export function statusLabel(status: string): string {
  switch (status) {
    case "running":
      return "Working"
    case "launching":
      return "Starting"
    case "waiting":
      return "Waiting for an answer"
    case "failed":
      return "Failed"
    case "idle":
      return "Idle"
    default:
      return status
  }
}
