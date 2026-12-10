import { TimerIcon, TimerOffIcon } from "lucide-react"

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import type { Schedule } from "@/lib/api"
import {
  intervalLabel,
  intervalOptions,
  OFF,
  scheduleFromValue,
  scheduleValue,
} from "@/lib/schedules"

/** Pick "Off" or how often the app wakes the agent. */
export function ScheduleSelect({
  value,
  onChange,
  id,
  size = "default",
  align,
  className,
  disabled = false,
  compact = false,
}: {
  value: Schedule
  onChange: (schedule: Schedule) => void
  id?: string
  size?: "sm" | "default"
  align?: "start" | "center" | "end"
  className?: string
  disabled?: boolean
  /** Show only the icon on small screens (under 640px). */
  compact?: boolean
}) {
  const on = value.enabled
  return (
    <Select
      value={scheduleValue(value)}
      onValueChange={(v) => onChange(scheduleFromValue(v, value))}
      disabled={disabled}
    >
      <SelectTrigger
        id={id}
        size={size}
        aria-label="Scheduled runs"
        title="Scheduled runs: the app wakes the agent on its own. A run is skipped while the agent is busy."
        className={className}
      >
        {compact ? (
          <SelectValue>
            {on ? <TimerIcon /> : <TimerOffIcon />}
            <span className="hidden sm:inline">
              {on ? intervalLabel(value.every_minutes) : "No scheduled runs"}
            </span>
          </SelectValue>
        ) : (
          <SelectValue />
        )}
      </SelectTrigger>
      <SelectContent align={align}>
        <SelectItem value={OFF}>
          <TimerOffIcon />
          No scheduled runs
        </SelectItem>
        {intervalOptions(value.every_minutes).map((minutes) => (
          <SelectItem key={minutes} value={String(minutes)}>
            <TimerIcon />
            {intervalLabel(minutes)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
