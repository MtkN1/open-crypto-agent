// Types and calls for the FastAPI backend. See the "API" part of the
// root README.md.

export type Harness = {
  id: string
  status: "ready" | "needs-auth" | "binary-missing" | "unavailable" | string
  /** The name Omnigent gives the harness, if it gives one. */
  label?: string | null
  /** Reasoning efforts the harness takes, weakest first. Empty if none. */
  efforts: string[]
}

export type Model = {
  id: string
  name: string
  default: boolean
  /** Reasoning efforts this model takes, weakest first. */
  efforts: string[]
}

export type Role = "coordinator" | "research" | "worker"

/**
 * When the app wakes the agent on its own. When `enabled`, the app sends
 * it a message every `every_minutes`, unless it is still busy.
 */
export type Schedule = {
  enabled: boolean
  every_minutes: number
}

export type Agent = {
  id: string
  role: Role
  name: string
  harness: string | null
  /** `null` for the harness default. Always `null` in the list. */
  model: string | null
  /** Reasoning effort. `null` for the harness default. */
  effort: string | null
  status: string
  created_at: number
  schedule: Schedule
}

export type ChatMessage = {
  id: string
  role: "user" | "assistant" | "error"
  text: string
  created_at: number | null
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  })
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`
    try {
      const body = (await response.json()) as { detail?: unknown }
      if (typeof body.detail === "string") message = body.detail
    } catch {
      // Keep the status text.
    }
    throw new ApiError(response.status, message)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export function listHarnesses(): Promise<Harness[]> {
  return request("/api/harnesses")
}

export function listModels(harness: string): Promise<Model[]> {
  return request(`/api/harnesses/${encodeURIComponent(harness)}/models`)
}

function agentPath(id: string, rest = ""): string {
  return `/api/agents/${encodeURIComponent(id)}${rest}`
}

/** All agents of every role, newest first. */
export function listAgents(): Promise<Agent[]> {
  return request("/api/agents")
}

export function getAgent(id: string): Promise<Agent> {
  return request(agentPath(id))
}

export function createAgent(input: {
  role: Role
  harness: string
  model: string | null
  effort: string | null
  name: string
  /** Leave it out for the default of the role. */
  schedule?: Partial<Schedule>
}): Promise<Agent> {
  return request("/api/agents", {
    method: "POST",
    // The browser's language. A new coordinator uses it for onboarding.
    body: JSON.stringify({ ...input, language: navigator.language }),
  })
}

/**
 * Send only what changes. `model: null` and `effort: null` go back to the
 * harness default.
 */
export function updateAgent(
  id: string,
  changes: {
    name?: string
    model?: string | null
    effort?: string | null
    schedule?: Partial<Schedule>
  }
): Promise<Agent> {
  return request(agentPath(id), {
    method: "PATCH",
    body: JSON.stringify(changes),
  })
}

/** Delete an agent and its chat for good. */
export function deleteAgent(id: string): Promise<void> {
  return request(agentPath(id), { method: "DELETE" })
}

export function listMessages(id: string): Promise<ChatMessage[]> {
  return request(agentPath(id, "/messages"))
}

export async function sendMessage(id: string, text: string): Promise<string> {
  const result = await request<{ id: string }>(agentPath(id, "/messages"), {
    method: "POST",
    body: JSON.stringify({ text }),
  })
  return result.id
}

export type StreamHandlers = {
  onOpen: () => void
  onTextDelta: (delta: string) => void
  onMessage: (message: ChatMessage) => void
  onStatus: (status: string, error: string | null) => void
}

/** Follow live chat events. Returns a function that stops it. */
export function followStream(id: string, handlers: StreamHandlers): () => void {
  // EventSource reconnects by itself. The stream does not replay old
  // events, so the caller reloads the history on every open.
  const source = new EventSource(agentPath(id, "/stream"))
  source.onopen = () => handlers.onOpen()
  source.addEventListener("text_delta", (event) => {
    handlers.onTextDelta((JSON.parse(event.data) as { delta: string }).delta)
  })
  source.addEventListener("message", (event) => {
    handlers.onMessage(JSON.parse(event.data) as ChatMessage)
  })
  source.addEventListener("status", (event) => {
    const data = JSON.parse(event.data) as {
      status: string
      error: string | null
    }
    handlers.onStatus(data.status, data.error)
  })
  return () => source.close()
}

/** A field of a secret kind. `secret: false` is a public value, like an address. */
export type SecretField = {
  name: string
  required: boolean
  secret: boolean
}

/** A kind of secret, like `exchange` (API key and secret). */
export type SecretKind = {
  id: string
  label: string
  fields: SecretField[]
}

/** A saved secret. The app never sends its values to the web client. */
export type Secret = {
  name: string
  kind: string
  /** The exchange or chain, like `binance` or `hyperliquid`. */
  venue: string
  note: string
  /** The fields it has, like `["api_key", "api_secret"]`. */
  fields: string[]
  updated_at: number
}

export function listSecretKinds(): Promise<SecretKind[]> {
  return request("/api/secret-kinds")
}

export function listSecrets(): Promise<Secret[]> {
  return request("/api/secrets")
}

/** Save a secret, or replace it. `name` is lowercase letters, digits, and dashes. */
export function saveSecret(
  name: string,
  input: {
    kind: string
    venue: string
    note: string
    values: Record<string, string>
  }
): Promise<Secret> {
  return request(`/api/secrets/${encodeURIComponent(name)}`, {
    method: "PUT",
    body: JSON.stringify(input),
  })
}

export function deleteSecret(name: string): Promise<void> {
  return request(`/api/secrets/${encodeURIComponent(name)}`, {
    method: "DELETE",
  })
}
