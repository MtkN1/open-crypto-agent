// Types and calls for the FastAPI backend. See the "API" part of the
// root README.md.

export type Harness = {
  id: string
  status: "ready" | "needs-auth" | "binary-missing" | "unavailable" | string
  /** The name Omnigent gives the harness, if it gives one. */
  label?: string | null
}

export type Model = {
  id: string
  name: string
  default: boolean
}

export type Coordinator = {
  session_id: string
  harness: string | null
  model: string | null
  status: string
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
  return (await response.json()) as T
}

export function listHarnesses(): Promise<Harness[]> {
  return request("/api/harnesses")
}

export function listModels(harness: string): Promise<Model[]> {
  return request(`/api/harnesses/${encodeURIComponent(harness)}/models`)
}

/** Returns `null` when the coordinator does not exist yet. */
export async function getCoordinator(): Promise<Coordinator | null> {
  try {
    return await request<Coordinator>("/api/coordinator")
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

export function createCoordinator(
  harness: string,
  model: string | null
): Promise<Coordinator> {
  return request("/api/coordinator", {
    method: "POST",
    body: JSON.stringify({ harness, model }),
  })
}

export function setModel(model: string | null): Promise<Coordinator> {
  return request("/api/coordinator", {
    method: "PATCH",
    body: JSON.stringify({ model }),
  })
}

export function listMessages(): Promise<ChatMessage[]> {
  return request("/api/coordinator/messages")
}

export async function sendMessage(text: string): Promise<string> {
  const result = await request<{ id: string }>("/api/coordinator/messages", {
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
export function followStream(handlers: StreamHandlers): () => void {
  // EventSource reconnects by itself. The stream does not replay old
  // events, so the caller reloads the history on every open.
  const source = new EventSource("/api/coordinator/stream")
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
