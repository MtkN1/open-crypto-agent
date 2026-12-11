// Scheduled runs: the app wakes an agent on its own every few minutes.
// The server has the same defaults (Schedule in
// server/src/open_crypto_agent/agents.py).
import type { Role, Schedule } from "@/lib/api"
import i18n from "@/lib/i18n"

/** The Select value for "no scheduled runs". */
export const OFF = "off"

/** Minutes between two runs, when nobody picks a number. */
export const DEFAULT_EVERY = 30

/** The intervals to pick from, in minutes. */
export const INTERVALS = [5, 10, 15, 30, 45, 60, 120, 180, 360, 720, 1440]

/** The schedule a new agent of `role` starts with. */
export function defaultSchedule(role: Role): Schedule {
  return {
    enabled: role !== "coordinator",
    every_minutes: DEFAULT_EVERY,
  }
}

/** For example "Every 30 min", "Every hour", or "Every 2 hours". */
export function intervalLabel(minutes: number): string {
  if (minutes >= 60 && minutes % 60 === 0)
    return i18n.t("schedule.everyHours", { count: minutes / 60 })
  return i18n.t("schedule.everyMinutes", { count: minutes })
}

/** The intervals to offer, with `current` in the list even if it is not one of ours. */
export function intervalOptions(current: number): number[] {
  if (INTERVALS.includes(current)) return INTERVALS
  return [...INTERVALS, current].sort((a, b) => a - b)
}

/** The Select value for `schedule`: `OFF` or the minutes. */
export function scheduleValue(schedule: Schedule): string {
  return schedule.enabled ? String(schedule.every_minutes) : OFF
}

/**
 * The schedule for a Select value. `OFF` keeps the minutes, so turning it
 * on again comes back to the same interval.
 */
export function scheduleFromValue(value: string, current: Schedule): Schedule {
  if (value === OFF) return { ...current, enabled: false }
  return { enabled: true, every_minutes: Number(value) }
}
