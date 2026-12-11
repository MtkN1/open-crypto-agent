// Names and text for the agent roles. The server has the same list
// (ROLES in server/src/open_crypto_agent/agents.py).
// The names stay in English in every language. Only the note is
// translated (`roles.<role>` in client/src/locales/).
import type { Role } from "@/lib/api"
import i18n from "@/lib/i18n"

export type RoleInfo = {
  /** One agent, for example "Worker". */
  label: string
  /** The sidebar section, for example "Workers". */
  plural: string
}

/** One short line on what the role does, in the app's language. */
export function roleNote(role: Role): string {
  return i18n.t(`roles.${role}`)
}

export const ROLES: Role[] = ["coordinator", "research", "worker"]

export const ROLE_INFO: Record<Role, RoleInfo> = {
  coordinator: {
    label: "Coordinator",
    plural: "Coordinators",
  },
  research: {
    label: "Research agent",
    plural: "Research",
  },
  worker: {
    label: "Worker",
    plural: "Workers",
  },
}
