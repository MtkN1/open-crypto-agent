// Names and text for the agent roles. The server has the same list
// (ROLES in server/src/open_crypto_agent/agents.py).
import type { Role } from "@/lib/api"

export type RoleInfo = {
  /** One agent, for example "Worker". */
  label: string
  /** The sidebar section, for example "Workers". */
  plural: string
  /** One short line on what it does. */
  note: string
}

export const ROLES: Role[] = ["coordinator", "research", "worker"]

export const ROLE_INFO: Record<Role, RoleInfo> = {
  coordinator: {
    label: "Coordinator",
    plural: "Coordinators",
    note: "Talks with you and keeps your policy",
  },
  research: {
    label: "Research agent",
    plural: "Research",
    note: "Finds trading ideas and writes them to knowledge/",
  },
  worker: {
    label: "Worker",
    plural: "Workers",
    note: "Owns one idea and builds, tests, and runs its strategy",
  },
}
