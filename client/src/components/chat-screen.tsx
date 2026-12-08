import * as React from "react"
import { ArrowUpIcon, CircleAlertIcon } from "lucide-react"
import { Streamdown } from "streamdown"

import { Bubble, BubbleContent } from "@/components/ui/bubble"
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
  listMessages,
  listModels,
  sendMessage,
  setModel,
  type ChatMessage,
  type Coordinator,
  type Model,
} from "@/lib/api"

const DEFAULT_MODEL = "__default__"

/** Add a message, or replace the one with the same id. */
function upsert(messages: ChatMessage[], message: ChatMessage): ChatMessage[] {
  const index = messages.findIndex((m) => m.id === message.id)
  if (index === -1) return [...messages, message]
  const next = [...messages]
  next[index] = message
  return next
}

export function ChatScreen({
  coordinator,
  onChange,
}: {
  coordinator: Coordinator
  onChange: (coordinator: Coordinator) => void
}) {
  const [messages, setMessages] = React.useState<ChatMessage[]>([])
  const [draft, setDraft] = React.useState("")
  const [status, setStatus] = React.useState(coordinator.status)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    return followStream({
      onOpen: () => {
        listMessages()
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
        if (next !== "running") setDraft("")
      },
    })
  }, [])

  async function send(text: string) {
    setError(null)
    try {
      const id = await sendMessage(text)
      const message: ChatMessage = { id, role: "user", text, created_at: null }
      setMessages((list) => upsert(list, message))
    } catch (e) {
      setError((e as Error).message)
      throw e
    }
  }

  const running = status === "running"

  return (
    <div className="flex h-svh flex-col">
      <Header coordinator={coordinator} status={status} onChange={onChange} />
      <MessageScrollerProvider autoScroll>
        <MessageScroller className="flex-1">
          <MessageScrollerViewport>
            <MessageScrollerContent className="mx-auto w-full max-w-3xl px-4 py-6">
              {messages.length === 0 && !draft && (
                <p className="m-auto text-sm text-muted-foreground">
                  Say hello to the coordinator.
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
        <PromptInput onSend={send} />
      </div>
    </div>
  )
}

function Header({
  coordinator,
  status,
  onChange,
}: {
  coordinator: Coordinator
  status: string
  onChange: (coordinator: Coordinator) => void
}) {
  const [models, setModels] = React.useState<Model[]>([])

  React.useEffect(() => {
    if (!coordinator.harness) return
    listModels(coordinator.harness)
      .then(setModels)
      .catch(() => setModels([]))
  }, [coordinator.harness])

  const current = coordinator.model ?? DEFAULT_MODEL
  // Keep the current model in the list even if the host does not list it.
  const options =
    current === DEFAULT_MODEL || models.some((m) => m.id === current)
      ? models
      : [{ id: current, name: current, default: false }, ...models]

  async function change(value: string) {
    onChange(await setModel(value === DEFAULT_MODEL ? null : value))
  }

  return (
    <header className="flex items-center gap-3 border-b px-4 py-2">
      <h1 className="font-medium">Coordinator</h1>
      <span className="text-sm text-muted-foreground">
        {coordinator.harness}
      </span>
      <span className="text-xs text-muted-foreground">{status}</span>
      <div className="ml-auto">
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

function PromptInput({ onSend }: { onSend: (text: string) => Promise<void> }) {
  const [text, setText] = React.useState("")
  const [sending, setSending] = React.useState(false)
  const formRef = React.useRef<HTMLFormElement>(null)
  const canSend = text.trim().length > 0 && !sending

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
      <InputGroup>
        <InputGroupTextarea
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
          placeholder="Message the coordinator..."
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
