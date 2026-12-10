// Scheduled runs reach the chat as user messages that start with this
// text. The server has the same text (SCHEDULED_PREFIX in
// server/src/open_crypto_agent/agents.py).
import type { ChatMessage } from "@/lib/api"

export const SCHEDULED_PREFIX = "[Scheduled run]"

/** True for a message the app sent on a schedule, not a person. */
export function isScheduled(message: ChatMessage): boolean {
  return message.role === "user" && message.text.startsWith(SCHEDULED_PREFIX)
}
