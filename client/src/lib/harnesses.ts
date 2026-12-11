// Names, icons, and order for harnesses, so people see "Claude Code"
// instead of "claude-native". The names and order follow the Omnigent web UI.
// The icons come from @lobehub/icons-static-svg (MIT).
import antigravity from "@lobehub/icons-static-svg/icons/antigravity-color.svg"
import claude from "@lobehub/icons-static-svg/icons/claude-color.svg"
import codex from "@lobehub/icons-static-svg/icons/codex-color.svg"
import cursor from "@lobehub/icons-static-svg/icons/cursor.svg"
import devin from "@lobehub/icons-static-svg/icons/devin-color.svg"
import goose from "@lobehub/icons-static-svg/icons/goose.svg"
import grok from "@lobehub/icons-static-svg/icons/grok.svg"
import hermes from "@lobehub/icons-static-svg/icons/hermesagent.svg"
import kimi from "@lobehub/icons-static-svg/icons/kimi-color.svg"
import kiro from "@lobehub/icons-static-svg/icons/kiro-color.svg"
import opencode from "@lobehub/icons-static-svg/icons/opencode.svg"
import pi from "@lobehub/icons-static-svg/icons/pi.svg"
import qwen from "@lobehub/icons-static-svg/icons/qwen-color.svg"

import type { Harness } from "@/lib/api"
import i18n from "@/lib/i18n"

export type HarnessInfo = {
  /** The name people see, for example "Claude Code". */
  label: string
  /** Icon URL. */
  icon?: string
  /** `true` for a one-color icon that must be inverted in dark mode. */
  mono?: boolean
  /** Lower comes first. */
  rank: number
}

const INFO: Record<string, HarnessInfo> = {
  "claude-native": {
    label: "Claude Code",
    icon: claude,
    rank: 10,
  },
  "claude-sdk": {
    label: "Claude SDK",
    icon: claude,
    rank: 15,
  },
  "codex-native": { label: "Codex", icon: codex, rank: 20 },
  "opencode-native": {
    label: "OpenCode",
    icon: opencode,
    mono: true,
    rank: 25,
  },
  "devin-native": { label: "Devin", icon: devin, rank: 28 },
  "cursor-native": { label: "Cursor", icon: cursor, mono: true, rank: 30 },
  "pi-native": { label: "Pi", icon: pi, mono: true, rank: 40 },
  "antigravity-native": { label: "Antigravity", icon: antigravity, rank: 45 },
  "kiro-native": { label: "Kiro", icon: kiro, rank: 50 },
  "goose-native": { label: "Goose", icon: goose, mono: true, rank: 60 },
  "qwen-native": { label: "Qwen Code", icon: qwen, rank: 60 },
  "kimi-native": { label: "Kimi", icon: kimi, rank: 70 },
  "hermes-native": { label: "Hermes", icon: hermes, mono: true, rank: 80 },
  grok: { label: "Grok Build", icon: grok, mono: true, rank: 90 },
  jcode: { label: "Jcode", rank: 95 },
}

/**
 * Name, logo, and order for a harness. A harness this file does not know
 * (for example, a new one in a newer Omnigent) still works: it gets the
 * name Omnigent gives it, or its id, and a letter instead of a logo, and
 * comes after the known ones.
 */
export function harnessInfo(id: string, label?: string | null): HarnessInfo {
  return INFO[id] ?? { label: label || id, rank: 1000 }
}

/** One short line under the name, in the app's language, if there is one. */
export function harnessNote(id: string): string | undefined {
  if (id === "claude-native" || id === "claude-sdk")
    return i18n.t(`harnessNotes.${id}`)
  return undefined
}

/** What a host status means, in words for people. */
export function statusText(status: string): string {
  switch (status) {
    case "ready":
    case "needs-auth":
    case "binary-missing":
    case "unavailable":
      return i18n.t(`harnessStatus.${status}`)
    default:
      return status
  }
}

/** Harnesses that work now. */
export function isReady(harness: Harness): boolean {
  return harness.status === "ready"
}

/**
 * A harness the person can still pick. A harness that only needs sign-in
 * can be created now and signed in to later on the host.
 */
export function isSelectable(harness: Harness): boolean {
  return harness.status === "ready" || harness.status === "needs-auth"
}

const STATUS_RANK: Record<string, number> = { ready: 0, "needs-auth": 1 }

/** Ready first, then needs sign-in, then the rest. Same order as Omnigent. */
export function sortHarnesses(list: Harness[]): Harness[] {
  return [...list].sort(
    (a, b) =>
      (STATUS_RANK[a.status] ?? 2) - (STATUS_RANK[b.status] ?? 2) ||
      harnessInfo(a.id, a.label).rank - harnessInfo(b.id, b.label).rank ||
      a.id.localeCompare(b.id)
  )
}
