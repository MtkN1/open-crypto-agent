import { useCallback, useEffect, useReducer, useRef } from 'react'

// Events that oca-server sends on the WebSocket.
export type ServerEvent =
  | { type: 'ready'; agent: string }
  | { type: 'auth'; state: string }
  | { type: 'user'; text: string }
  | { type: 'text'; text: string }
  | { type: 'thought'; text: string }
  | { type: 'tool'; id: string; title: string | null; status: string | null }
  | { type: 'permission'; id: string; title: string; options: PermissionOption[] }
  | { type: 'permission_closed'; id: string; optionId: string | null }
  | { type: 'done'; stopReason: string }
  | { type: 'error'; message: string }
  | { type: 'config'; options: ConfigOption[] }
  | { type: 'run'; run: Run }

// One agent doing one task.
export type Run = {
  id: string
  name: string
  task: string
  status: 'running' | 'done' | 'failed'
  answer: string
  steps: { title: string; status: string }[]
  started: string
  ended: string | null
}

// A setting of the coordinator's session, like the model.
export type ConfigOption = {
  id: string
  name: string
  category: string | null
  type: 'select' | 'boolean'
  value: string | boolean
  options: { value: string; name: string }[]
}

// Messages that the page sends to oca-server.
export type ClientMessage =
  | { type: 'prompt'; text: string }
  | { type: 'permission'; id: string; optionId: string }
  | { type: 'config'; id: string; value: string | boolean }
  | { type: 'cancel' }

export type PermissionOption = { id: string; name: string; kind: string }

export type Item =
  | { kind: 'user'; text: string }
  | { kind: 'agent'; text: string }
  | { kind: 'thought'; text: string }
  | { kind: 'tool'; id: string; title: string; status: string }
  | {
      kind: 'permission'
      id: string
      title: string
      options: PermissionOption[]
      closed: boolean
      chosen: string | null
    }
  | { kind: 'notice'; level: 'info' | 'error'; text: string }

export type Connection = 'connecting' | 'open' | 'closed'

export type ChatState = {
  connection: Connection
  agent: string
  busy: boolean
  items: Item[]
  config: ConfigOption[]
  runs: Record<string, Run>
}

type Action = { type: 'connection'; connection: Connection } | { type: 'event'; event: ServerEvent }

const initialState: ChatState = {
  connection: 'connecting',
  agent: '',
  busy: false,
  items: [],
  config: [],
  runs: {},
}

// Add text to the last item if it is the same kind. Otherwise start a new item.
function appendText(items: Item[], kind: 'agent' | 'thought', text: string): Item[] {
  const last = items.at(-1)
  if (last?.kind === kind) {
    return [...items.slice(0, -1), { ...last, text: last.text + text }]
  }
  return [...items, { kind, text }]
}

function applyEvent(state: ChatState, event: ServerEvent): ChatState {
  switch (event.type) {
    case 'ready':
      // The server sends the whole chat again after this, so we start from empty.
      return { ...state, agent: event.agent, busy: false, items: [], runs: {} }
    case 'auth':
      if (event.state !== 'unauthenticated') return state
      return {
        ...state,
        items: [
          ...state.items,
          { kind: 'notice', level: 'error', text: 'The agent is not logged in. Please log in to it first.' },
        ],
      }
    case 'user':
      return { ...state, busy: true, items: [...state.items, { kind: 'user', text: event.text }] }
    case 'text':
      return { ...state, items: appendText(state.items, 'agent', event.text) }
    case 'thought':
      return { ...state, items: appendText(state.items, 'thought', event.text) }
    case 'tool': {
      const index = state.items.findIndex((item) => item.kind === 'tool' && item.id === event.id)
      if (index === -1) {
        const tool: Item = {
          kind: 'tool',
          id: event.id,
          title: event.title ?? 'Tool',
          status: event.status ?? 'pending',
        }
        return { ...state, items: [...state.items, tool] }
      }
      const items = state.items.map((item, i) =>
        i === index && item.kind === 'tool'
          ? { ...item, title: event.title ?? item.title, status: event.status ?? item.status }
          : item,
      )
      return { ...state, items }
    }
    case 'permission':
      return {
        ...state,
        items: [
          ...state.items,
          {
            kind: 'permission',
            id: event.id,
            title: event.title,
            options: event.options,
            closed: false,
            chosen: null,
          },
        ],
      }
    case 'permission_closed': {
      const items = state.items.map((item) =>
        item.kind === 'permission' && item.id === event.id
          ? { ...item, closed: true, chosen: event.optionId }
          : item,
      )
      return { ...state, items }
    }
    case 'done': {
      const next = { ...state, busy: false }
      if (event.stopReason === 'end_turn' || event.stopReason === 'error') return next
      const notice: Item = { kind: 'notice', level: 'info', text: `Stopped: ${event.stopReason}` }
      return { ...next, items: [...state.items, notice] }
    }
    case 'config':
      return { ...state, config: event.options }
    case 'run':
      return { ...state, runs: { ...state.runs, [event.run.id]: event.run } }
    case 'error':
      return {
        ...state,
        items: [...state.items, { kind: 'notice', level: 'error', text: event.message }],
      }
  }
}

function reducer(state: ChatState, action: Action): ChatState {
  if (action.type === 'connection') return { ...state, connection: action.connection }
  return applyEvent(state, action.event)
}

// Connect to oca-server and keep the chat state. If the connection drops, try again.
export function useChat() {
  const [state, dispatch] = useReducer(reducer, initialState)
  const socket = useRef<WebSocket | null>(null)

  useEffect(() => {
    let stopped = false
    let retry: number | undefined

    function connect() {
      dispatch({ type: 'connection', connection: 'connecting' })
      const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${scheme}://${location.host}/ws`)
      socket.current = ws
      ws.onopen = () => dispatch({ type: 'connection', connection: 'open' })
      ws.onmessage = (message) => {
        dispatch({ type: 'event', event: JSON.parse(message.data) as ServerEvent })
      }
      ws.onclose = () => {
        socket.current = null
        if (stopped) return
        dispatch({ type: 'connection', connection: 'closed' })
        retry = window.setTimeout(connect, 2000)
      }
    }

    connect()
    return () => {
      stopped = true
      window.clearTimeout(retry)
      socket.current?.close()
    }
  }, [])

  const send = useCallback((message: ClientMessage) => {
    socket.current?.send(JSON.stringify(message))
  }, [])

  return { state, send }
}
