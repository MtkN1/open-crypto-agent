import * as React from "react"
import {
  ArrowUpIcon,
  CheckIcon,
  CircleAlertIcon,
  CopyIcon,
  PlusIcon,
  SquareIcon,
} from "lucide-react"
import { Streamdown } from "streamdown"

import { AgentStatusIcon } from "@/components/agent-status-icon"
import {
  ActivityGroup,
  isActivity,
  ReasoningRow,
} from "@/components/chat-activity"
import { HarnessIcon } from "@/components/harness-icon"
import { ScheduleSelect } from "@/components/schedule-select"
import { Bubble, BubbleContent } from "@/components/ui/bubble"
import { Button } from "@/components/ui/button"
import {
  InputGroup,
  InputGroupAddon,
  InputGroupButton,
  InputGroupTextarea,
} from "@/components/ui/input-group"
import { Marker, MarkerContent, MarkerIcon } from "@/components/ui/marker"
import { Message, MessageContent } from "@/components/ui/message"
import {
  MessageScroller,
  MessageScrollerButton,
  MessageScrollerContent,
  MessageScrollerItem,
  MessageScrollerProvider,
  MessageScrollerViewport,
} from "@/components/ui/message-scroller"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import {
  followStream,
  interruptAgent,
  listHarnesses,
  listMessages,
  listModels,
  sendMessage,
  updateAgent,
  type AgentChanges,
  type ChatMessage,
  type Agent,
  type Harness,
  type Model,
  type Usage,
} from "@/lib/api"
import { DEFAULT_EFFORT, effortLabel, effortOptions } from "@/lib/efforts"
import { harnessInfo } from "@/lib/harnesses"
import { ROLE_INFO } from "@/lib/roles"
import { isWorking, statusLabel } from "@/lib/status"
import { cn } from "@/lib/utils"

const DEFAULT_MODEL = "__default__"

/** Add a message, or replace the one with the same id. */
function upsert(messages: ChatMessage[], message: ChatMessage): ChatMessage[] {
  const index = messages.findIndex((m) => m.id === message.id)
  if (index === -1) return [...messages, message]
  const next = [...messages]
  next[index] = message
  return next
}

/** A chat item, or a run of thinking and tool calls between two messages. */
type Entry =
  | { kind: "message"; message: ChatMessage }
  | { kind: "activity"; id: string; items: ChatMessage[] }

function toEntries(messages: ChatMessage[]): Entry[] {
  const entries: Entry[] = []
  for (const message of messages) {
    const last = entries.at(-1)
    if (isActivity(message)) {
      if (last?.kind === "activity") last.items.push(message)
      else entries.push({ kind: "activity", id: message.id, items: [message] })
    } else {
      entries.push({ kind: "message", message })
    }
  }
  return entries
}

/** Put the output of a tool call in the call. */
function withOutput(
  messages: ChatMessage[],
  callId: string,
  output: string
): ChatMessage[] {
  return messages.map((m) =>
    m.id === callId && m.tool ? { ...m, tool: { ...m.tool, output } } : m
  )
}

/** Seconds since `since`, updated every second. `null` gives `0`. */
function useElapsed(since: number | null): number {
  const [now, setNow] = React.useState(() => Date.now())
  React.useEffect(() => {
    if (since === null) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [since])
  return since === null ? 0 : Math.max(0, Math.floor((now - since) / 1000))
}

/** For example "8s" or "2m 05s". */
export function durationLabel(seconds: number): string {
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.floor(seconds / 60)
  return `${minutes}m ${String(seconds % 60).padStart(2, "0")}s`
}

/**
 * The chat pane. With no agent yet (`null`), it shows the same layout
 * with the input turned off, and asks the user to create a coordinator.
 */
export function ChatScreen({
  agent,
  onChange,
  onStatus,
  onCreate,
}: {
  agent: Agent | null
  onChange: (agent: Agent) => void
  /** The live status of the agent changed. */
  onStatus?: (id: string, status: string) => void
  onCreate: () => void
}) {
  const [messages, setMessages] = React.useState<ChatMessage[]>([])
  const [draft, setDraft] = React.useState("")
  const [thinking, setThinking] = React.useState("")
  const [status, setStatus] = React.useState(agent?.status ?? "")
  const [usage, setUsage] = React.useState<Usage | null>(agent?.usage ?? null)
  const [error, setError] = React.useState<string | null>(null)
  // Ids of the messages the user sent from this screen. Only these are
  // scroll anchors. See the note at `scrollAnchor` below.
  const [sentIds, setSentIds] = React.useState<ReadonlySet<string>>(
    () => new Set()
  )
  // When the turn started, in ms. The status does not say, so it is when
  // this screen first saw the agent working.
  const [workingSince, setWorkingSince] = React.useState<number | null>(() =>
    agent && isWorking(agent.status) ? Date.now() : null
  )
  const id = agent?.id ?? null
  const ready = id !== null
  // Keep the latest callback without opening the stream again.
  const onStatusRef = React.useRef(onStatus)
  React.useEffect(() => {
    onStatusRef.current = onStatus
  })

  React.useEffect(() => {
    if (id === null) return
    return followStream(id, {
      onOpen: () => {
        listMessages(id)
          .then(setMessages)
          .catch((e: Error) => setError(e.message))
      },
      onTextDelta: (delta) => {
        setThinking("")
        setDraft((text) => text + delta)
      },
      onReasoningDelta: (delta) => setThinking((text) => text + delta),
      onMessage: (message) => {
        setMessages((list) => upsert(list, message))
        if (message.role === "reasoning") setThinking("")
        if (message.role === "assistant" || message.role === "error")
          setDraft("")
      },
      onToolOutput: (callId, output) =>
        setMessages((list) => withOutput(list, callId, output)),
      onUsage: setUsage,
      onStatus: (next) => {
        setStatus(next)
        onStatusRef.current?.(id, next)
        setWorkingSince((since) =>
          isWorking(next) ? (since ?? Date.now()) : null
        )
        if (next === "running") return
        setDraft("")
        setThinking("")
        // Some items, like a harness error, only reach the stream as a
        // status. Load the history again so they show up.
        listMessages(id)
          .then(setMessages)
          .catch((e: Error) => setError(e.message))
      },
    })
  }, [id])

  async function send(text: string) {
    setError(null)
    try {
      if (id === null) return
      const itemId = await sendMessage(id, text)
      const message: ChatMessage = {
        // Native terminal harnesses (like claude-native) return no id.
        // Show the message with a local id until the history is loaded
        // again when the turn ends.
        id: itemId || `local-${crypto.randomUUID()}`,
        role: "user",
        text,
        created_at: Math.floor(Date.now() / 1000),
      }
      setSentIds((ids) => new Set(ids).add(message.id))
      setMessages((list) => upsert(list, message))
    } catch (e) {
      setError((e as Error).message)
      throw e
    }
  }

  async function stop() {
    if (id === null) return
    setError(null)
    try {
      await interruptAgent(id)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const working = isWorking(status)
  const elapsed = useElapsed(working ? workingSince : null)
  const entries = toEntries(messages)
  // The tool calls after the last message belong to the turn that is
  // going on, so they show live.
  const liveActivity = working && entries.at(-1)?.kind === "activity"

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header
        agent={agent}
        status={status}
        onChange={onChange}
        onError={setError}
      />
      <MessageScrollerProvider autoScroll>
        <MessageScroller className="flex-1">
          <MessageScrollerViewport>
            <MessageScrollerContent className="mx-auto w-full max-w-3xl px-4 py-6">
              {!ready && <NoCoordinator onCreate={onCreate} />}
              {ready && messages.length === 0 && !draft && !working && (
                <p className="m-auto text-sm text-muted-foreground">
                  Say hello to the agent.
                </p>
              )}
              {entries.map((entry, index) =>
                entry.kind === "message" ? (
                  <MessageScrollerItem
                    key={entry.message.id}
                    messageId={entry.message.id}
                    // A new anchor scrolls to the top of the view. The
                    // scroller also scrolls to any anchor it has not
                    // scrolled to before when the item count stays the
                    // same, like when a turn ends. So if old messages
                    // were anchors, the view jumped to the first message
                    // at the end of every turn.
                    scrollAnchor={
                      entry.message.role === "user" &&
                      sentIds.has(entry.message.id)
                    }
                  >
                    <ChatItem message={entry.message} />
                  </MessageScrollerItem>
                ) : (
                  <MessageScrollerItem
                    key={`activity-${entry.id}`}
                    messageId={`activity-${entry.id}`}
                  >
                    <ActivityGroup
                      items={entry.items}
                      live={liveActivity && index === entries.length - 1}
                    />
                  </MessageScrollerItem>
                )
              )}
              {thinking && (
                <MessageScrollerItem messageId="thinking">
                  <ReasoningRow text={thinking} live />
                </MessageScrollerItem>
              )}
              {draft && (
                <MessageScrollerItem messageId="draft">
                  <ChatItem
                    message={{
                      id: "draft",
                      role: "assistant",
                      text: draft,
                      created_at: null,
                    }}
                    streaming
                  />
                </MessageScrollerItem>
              )}
              {working && (
                <MessageScrollerItem messageId="working">
                  <Marker data-testid="working">
                    <MarkerIcon>
                      <Spinner />
                    </MarkerIcon>
                    <MarkerContent>
                      {status === "launching" ? "Starting" : "Working"}...{" "}
                      <span className="tabular-nums">
                        {durationLabel(elapsed)}
                      </span>
                    </MarkerContent>
                  </Marker>
                </MessageScrollerItem>
              )}
            </MessageScrollerContent>
          </MessageScrollerViewport>
          <MessageScrollerButton />
        </MessageScroller>
      </MessageScrollerProvider>
      <div className="mx-auto w-full max-w-3xl px-4 pb-4">
        {error && <p className="mb-2 text-sm text-destructive">{error}</p>}
        <PromptInput
          onSend={send}
          onStop={working ? stop : undefined}
          disabled={!ready}
          placeholder={
            agent
              ? `Message the ${ROLE_INFO[agent.role].label.toLowerCase()}...`
              : "Create a coordinator to start chatting"
          }
          footer={usage && <UsageLabel usage={usage} />}
        />
      </div>
    </div>
  )
}

function NoCoordinator({ onCreate }: { onCreate: () => void }) {
  return (
    <div className="m-auto flex max-w-sm flex-col items-center gap-3 text-center">
      <h2 className="text-lg font-medium">No coordinators yet</h2>
      <p className="text-sm text-muted-foreground">
        A coordinator is the main agent you chat with. Create one to start
        chatting. You can have many, each on its own harness.
      </p>
      <Button onClick={onCreate}>
        <PlusIcon />
        New coordinator
      </Button>
    </div>
  )
}

function Header({
  agent,
  status,
  onChange,
  onError,
}: {
  agent: Agent | null
  status: string
  onChange: (agent: Agent) => void
  onError: (message: string | null) => void
}) {
  if (!agent) {
    return (
      <header className="flex h-12 items-center gap-3 border-b px-4">
        <h1 className="font-medium">Coordinator</h1>
        <span className="text-sm text-muted-foreground">None yet</span>
      </header>
    )
  }
  return (
    <AgentHeader
      agent={agent}
      status={status}
      onChange={onChange}
      onError={onError}
    />
  )
}

/** What a header setting changes. The name is for error messages. */
type Setting = "model" | "effort" | "schedule"

function AgentHeader({
  agent,
  status,
  onChange,
  onError,
}: {
  agent: Agent
  status: string
  onChange: (agent: Agent) => void
  onError: (message: string | null) => void
}) {
  const [models, setModels] = React.useState<Model[]>([])
  const [harness, setHarness] = React.useState<Harness>()

  React.useEffect(() => {
    if (!agent.harness) return
    listModels(agent.harness)
      .then(setModels)
      .catch(() => setModels([]))
    // The harness list has the efforts for harnesses that list no models.
    listHarnesses()
      .then((list) => setHarness(list.find((h) => h.id === agent.harness)))
      .catch(() => setHarness(undefined))
  }, [agent.harness])

  const current = agent.model ?? DEFAULT_MODEL
  // Keep the current model in the list even if the host does not list it.
  const options =
    current === DEFAULT_MODEL || models.some((m) => m.id === current)
      ? models
      : [{ id: current, name: current, default: false, efforts: [] }, ...models]

  const currentEffort = agent.effort ?? DEFAULT_EFFORT
  const listed = effortOptions(harness, models, agent.model)
  // The same for the effort.
  const efforts =
    currentEffort === DEFAULT_EFFORT || listed.includes(currentEffort)
      ? listed
      : [currentEffort, ...listed]

  // The setting that is saving now. Its select is turned off until then.
  const [saving, setSaving] = React.useState<Setting | null>(null)

  async function save(changes: AgentChanges, what: Setting) {
    setSaving(what)
    onError(null)
    try {
      onChange(await updateAgent(agent.id, changes))
    } catch (e) {
      onError(`Could not change the ${what}: ${(e as Error).message}`)
    } finally {
      setSaving(null)
    }
  }

  return (
    <header className="flex h-12 items-center gap-3 border-b px-4">
      <h1 className="truncate font-medium">{agent.name}</h1>
      <span className="text-sm text-muted-foreground">
        {ROLE_INFO[agent.role].label}
      </span>
      {agent.harness && (
        <span className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <HarnessIcon id={agent.harness} className="size-4" />
          {harnessInfo(agent.harness).label}
        </span>
      )}
      <span
        className="flex items-center gap-1.5 text-xs text-muted-foreground"
        data-testid="agent-status"
      >
        <AgentStatusIcon status={status} />
        {statusLabel(status)}
      </span>
      <div className="ml-auto flex items-center gap-2">
        <ScheduleSelect
          value={agent.schedule}
          onChange={(schedule) => void save({ schedule }, "schedule")}
          disabled={saving === "schedule"}
          size="sm"
          align="end"
        />
        <Select
          value={current}
          onValueChange={(value) =>
            void save(
              { model: value === DEFAULT_MODEL ? null : value },
              "model"
            )
          }
          disabled={saving === "model"}
        >
          <SelectTrigger size="sm" aria-label="Model">
            <SelectValue />
          </SelectTrigger>
          <SelectContent align="end">
            <SelectItem value={DEFAULT_MODEL}>Harness default</SelectItem>
            {options.map((m) => (
              <SelectItem key={m.id} value={m.id}>
                {m.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {efforts.length > 0 && (
          <Select
            value={currentEffort}
            onValueChange={(value) =>
              void save(
                { effort: value === DEFAULT_EFFORT ? null : value },
                "effort"
              )
            }
            disabled={saving === "effort"}
          >
            <SelectTrigger size="sm" aria-label="Reasoning effort">
              <SelectValue />
            </SelectTrigger>
            <SelectContent align="end">
              <SelectItem value={DEFAULT_EFFORT}>Default effort</SelectItem>
              {efforts.map((e) => (
                <SelectItem key={e} value={e}>
                  {effortLabel(e)} effort
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </div>
    </header>
  )
}

/** For example "9:35 AM", or "Dec 8, 9:35 AM" for another day. */
function timeLabel(seconds: number): string {
  const date = new Date(seconds * 1000)
  const today = new Date().toDateString() === date.toDateString()
  return date.toLocaleString(undefined, {
    ...(today ? {} : { month: "short", day: "numeric" }),
    hour: "numeric",
    minute: "2-digit",
  })
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = React.useState(false)
  React.useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(false), 1500)
    return () => window.clearTimeout(timer)
  }, [copied])
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <Button
      variant="ghost"
      size="icon-xs"
      aria-label={copied ? "Copied" : "Copy"}
      title={copied ? "Copied" : "Copy"}
      onClick={() => void copy()}
    >
      {copied ? <CheckIcon /> : <CopyIcon />}
    </Button>
  )
}

/** Copy and time under a message. They show when the pointer is on it. */
function MessageActions({
  message,
  align = "start",
}: {
  message: ChatMessage
  align?: "start" | "end"
}) {
  return (
    <div
      className={cn(
        "flex items-center gap-1 text-xs text-muted-foreground opacity-0 transition-opacity group-hover/item:opacity-100 focus-within:opacity-100",
        align === "end" && "justify-end"
      )}
    >
      <CopyButton text={message.text} />
      {message.created_at !== null && (
        <time dateTime={new Date(message.created_at * 1000).toISOString()}>
          {timeLabel(message.created_at)}
        </time>
      )}
    </div>
  )
}

function ChatItem({
  message,
  streaming = false,
}: {
  message: ChatMessage
  streaming?: boolean
}) {
  if (message.role === "error") {
    return (
      <Message>
        <MessageContent>
          <Bubble variant="destructive">
            <BubbleContent className="flex items-start gap-2">
              <CircleAlertIcon className="mt-0.5 size-4 shrink-0" />
              {message.text}
            </BubbleContent>
          </Bubble>
        </MessageContent>
      </Message>
    )
  }
  if (message.role === "user") {
    return (
      <div className="group/item flex flex-col gap-1">
        <Message align="end">
          <MessageContent>
            <Bubble align="end" variant="muted">
              <BubbleContent className="whitespace-pre-wrap">
                {message.text}
              </BubbleContent>
            </Bubble>
          </MessageContent>
        </Message>
        <MessageActions message={message} align="end" />
      </div>
    )
  }
  return (
    <div className="group/item flex flex-col gap-1">
      <Message>
        <MessageContent className="min-w-0">
          <Streamdown isAnimating={streaming}>{message.text}</Streamdown>
        </MessageContent>
      </Message>
      {!streaming && <MessageActions message={message} />}
    </div>
  )
}

/** For example 12.8k or 1M. */
function tokens(count: number): string {
  if (count >= 1_000_000) return `${+(count / 1_000_000).toFixed(1)}M`
  if (count >= 1_000) return `${+(count / 1_000).toFixed(1)}k`
  return String(count)
}

/** How full the context window is, and the cost so far. */
function UsageLabel({ usage }: { usage: Usage }) {
  const parts: string[] = []
  const { context_tokens: used, context_window: size, cost_usd: cost } = usage
  if (used !== null && size) {
    const percent = Math.round((used / size) * 100)
    parts.push(`Context ${tokens(used)} / ${tokens(size)} (${percent}%)`)
  } else if (used !== null) {
    parts.push(`Context ${tokens(used)}`)
  }
  if (cost !== null) parts.push(`$${cost.toFixed(2)}`)
  if (parts.length === 0) return null
  return (
    <span
      className="text-xs text-muted-foreground tabular-nums"
      data-testid="usage"
      title="Context window used by the last turn, and the cost of this chat"
    >
      {parts.join(" · ")}
    </span>
  )
}

function PromptInput({
  onSend,
  onStop,
  disabled = false,
  placeholder,
  footer,
}: {
  onSend: (text: string) => Promise<void>
  /** Set while the agent works. Shows a Stop button. */
  onStop?: () => Promise<void>
  disabled?: boolean
  placeholder: string
  /** Shown at the bottom left, like the context use. */
  footer?: React.ReactNode
}) {
  const [stopping, setStopping] = React.useState(false)
  const [text, setText] = React.useState("")
  const [sending, setSending] = React.useState(false)
  const formRef = React.useRef<HTMLFormElement>(null)
  const canSend = text.trim().length > 0 && !sending && !disabled

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!canSend) return
    setSending(true)
    try {
      await onSend(text.trim())
      setText("")
    } catch {
      // The chat screen shows the error. Keep the text so it can be sent again.
    } finally {
      setSending(false)
    }
  }

  return (
    <form ref={formRef} onSubmit={submit}>
      <InputGroup data-disabled={disabled}>
        <InputGroupTextarea
          disabled={disabled}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            // Enter sends. Shift+Enter adds a new line. Skip while an IME
            // (for example Japanese input) is still composing.
            if (
              event.key === "Enter" &&
              !event.shiftKey &&
              !event.nativeEvent.isComposing
            ) {
              event.preventDefault()
              formRef.current?.requestSubmit()
            }
          }}
          placeholder={placeholder}
          aria-label="Message"
        />
        <InputGroupAddon align="block-end">
          {footer}
          {onStop && (
            <InputGroupButton
              type="button"
              variant="outline"
              size="icon-sm"
              className="ml-auto rounded-full"
              disabled={stopping}
              aria-label="Stop"
              title="Stop the agent"
              onClick={() => {
                setStopping(true)
                void onStop().finally(() => setStopping(false))
              }}
            >
              {stopping ? <Spinner /> : <SquareIcon className="fill-current" />}
            </InputGroupButton>
          )}
          <InputGroupButton
            type="submit"
            variant="default"
            size="icon-sm"
            className={cn("rounded-full", !onStop && "ml-auto")}
            disabled={!canSend}
            aria-label="Send"
          >
            {sending ? <Spinner /> : <ArrowUpIcon />}
          </InputGroupButton>
        </InputGroupAddon>
      </InputGroup>
    </form>
  )
}
