import * as React from "react"
import { ArrowUpIcon, CircleAlertIcon, PlusIcon } from "lucide-react"
import { Streamdown } from "streamdown"

import { AgentStatusIcon } from "@/components/agent-status-icon"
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
  listHarnesses,
  listMessages,
  listModels,
  sendMessage,
  updateAgent,
  type ChatMessage,
  type Agent,
  type Harness,
  type Model,
  type Schedule,
} from "@/lib/api"
import { DEFAULT_EFFORT, effortLabel, effortOptions } from "@/lib/efforts"
import { harnessInfo } from "@/lib/harnesses"
import { ROLE_INFO } from "@/lib/roles"
import { statusLabel } from "@/lib/status"

const DEFAULT_MODEL = "__default__"

/** Add a message, or replace the one with the same id. */
function upsert(messages: ChatMessage[], message: ChatMessage): ChatMessage[] {
  const index = messages.findIndex((m) => m.id === message.id)
  if (index === -1) return [...messages, message]
  const next = [...messages]
  next[index] = message
  return next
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
  const [status, setStatus] = React.useState(agent?.status ?? "")
  const [error, setError] = React.useState<string | null>(null)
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
      onTextDelta: (delta) => setDraft((text) => text + delta),
      onMessage: (message) => {
        setMessages((list) => upsert(list, message))
        if (message.role !== "user") setDraft("")
      },
      onStatus: (next) => {
        setStatus(next)
        onStatusRef.current?.(id, next)
        if (next === "running") return
        setDraft("")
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
        created_at: null,
      }
      setMessages((list) => upsert(list, message))
    } catch (e) {
      setError((e as Error).message)
      throw e
    }
  }

  const running = status === "running"

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Header agent={agent} status={status} onChange={onChange} />
      <MessageScrollerProvider autoScroll>
        <MessageScroller className="flex-1">
          <MessageScrollerViewport>
            <MessageScrollerContent className="mx-auto w-full max-w-3xl px-4 py-6">
              {!ready && <NoCoordinator onCreate={onCreate} />}
              {ready && messages.length === 0 && !draft && (
                <p className="m-auto text-sm text-muted-foreground">
                  Say hello to the agent.
                </p>
              )}
              {messages.map((message) => (
                <MessageScrollerItem
                  key={message.id}
                  messageId={message.id}
                  scrollAnchor={message.role === "user"}
                >
                  <ChatItem message={message} />
                </MessageScrollerItem>
              ))}
              {(draft || running) && (
                <MessageScrollerItem messageId="draft">
                  {draft ? (
                    <ChatItem
                      message={{
                        id: "draft",
                        role: "assistant",
                        text: draft,
                        created_at: null,
                      }}
                      streaming
                    />
                  ) : (
                    <Marker>
                      <MarkerIcon>
                        <Spinner />
                      </MarkerIcon>
                      <MarkerContent>Thinking...</MarkerContent>
                    </Marker>
                  )}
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
          disabled={!ready}
          placeholder={
            agent
              ? `Message the ${ROLE_INFO[agent.role].label.toLowerCase()}...`
              : "Create a coordinator to start chatting"
          }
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
        A agent is a main agent you chat with. Create one to start chatting. You
        can have many, each on its own harness.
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
}: {
  agent: Agent | null
  status: string
  onChange: (agent: Agent) => void
}) {
  if (!agent) {
    return (
      <header className="flex h-12 items-center gap-3 border-b px-4">
        <h1 className="font-medium">Coordinator</h1>
        <span className="text-sm text-muted-foreground">None yet</span>
      </header>
    )
  }
  return <AgentHeader agent={agent} status={status} onChange={onChange} />
}

function AgentHeader({
  agent,
  status,
  onChange,
}: {
  agent: Agent
  status: string
  onChange: (agent: Agent) => void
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

  async function change(value: string) {
    onChange(
      await updateAgent(agent.id, {
        model: value === DEFAULT_MODEL ? null : value,
      })
    )
  }

  async function changeSchedule(schedule: Schedule) {
    onChange(await updateAgent(agent.id, { schedule }))
  }

  async function changeEffort(value: string) {
    onChange(
      await updateAgent(agent.id, {
        effort: value === DEFAULT_EFFORT ? null : value,
      })
    )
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
          onChange={changeSchedule}
          size="sm"
          align="end"
        />
        <Select value={current} onValueChange={change}>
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
          <Select value={currentEffort} onValueChange={changeEffort}>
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
      <Message align="end">
        <MessageContent>
          <Bubble align="end" variant="muted">
            <BubbleContent className="whitespace-pre-wrap">
              {message.text}
            </BubbleContent>
          </Bubble>
        </MessageContent>
      </Message>
    )
  }
  return (
    <Message>
      <MessageContent className="min-w-0">
        <Streamdown isAnimating={streaming}>{message.text}</Streamdown>
      </MessageContent>
    </Message>
  )
}

function PromptInput({
  onSend,
  disabled = false,
  placeholder,
}: {
  onSend: (text: string) => Promise<void>
  disabled?: boolean
  placeholder: string
}) {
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
          <InputGroupButton
            type="submit"
            variant="default"
            size="icon-sm"
            className="ml-auto rounded-full"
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
