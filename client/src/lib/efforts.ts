// Reasoning effort: how hard the model thinks before it answers.
// The server lists the efforts each harness and model takes.

import type { Harness, Model } from "@/lib/api"

/** The Select value for "use the harness default". */
export const DEFAULT_EFFORT = "__default__"

const LABELS: Record<string, string> = {
  none: "None",
  minimal: "Minimal",
  low: "Low",
  medium: "Medium",
  high: "High",
  xhigh: "Extra high",
  max: "Max",
  ultra: "Ultra",
}

/** The name people see, for example "Extra high" for `xhigh`. */
export function effortLabel(effort: string): string {
  return LABELS[effort] ?? effort
}

/**
 * The efforts to offer for a model. `model` is `null` for the harness
 * default; then the harness's default model decides, if the list has one.
 */
export function effortOptions(
  harness: Pick<Harness, "efforts"> | undefined,
  models: Model[],
  model: string | null
): string[] {
  const found =
    model === null
      ? models.find((m) => m.default)
      : models.find((m) => m.id === model)
  return found?.efforts ?? harness?.efforts ?? []
}
