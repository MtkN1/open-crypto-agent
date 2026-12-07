import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import Agents from './Agents.tsx'
import LivePanel from './LivePanel.tsx'
import Overview from './Overview.tsx'
import {
  useChat,
  type ChatState,
  type ClientMessage,
  type ConfigOption,
  type Item,
} from './chat.ts'

type View = 'overview' | 'chat' | 'agents'

export default function App() {
  const { state, send } = useChat()
  const [view, setView] = useState<View>('overview')
  return (
    <div className="app">
      <Header state={state} send={send} view={view} setView={setView} />
      {view === 'overview' && <Overview state={state} />}
      {view === 'chat' && (
        <div className="chat-layout">
          <div className="chat-main">
            <Messages items={state.items} busy={state.busy} send={send} />
            <Composer state={state} send={send} />
          </div>
          <LivePanel />
        </div>
      )}
      {view === 'agents' && <Agents state={state} />}
    </div>
  )
}

type HeaderProps = {
  state: ChatState
  send: (message: ClientMessage) => void
  view: View
  setView: (view: View) => void
}

function Header({ state, send, view, setView }: HeaderProps) {
  // Agents can ask for permission while you look at another view. Show it on the tab.
  const waiting = state.items.filter((item) => item.kind === 'permission' && !item.closed).length
  const running = Object.values(state.runs).filter((run) => run.status === 'running').length
  const label = {
    connecting: 'Connecting...',
    open: state.agent ? `Coordinator: ${state.agent}` : 'Connected',
    closed: 'Disconnected. Trying again...',
  }[state.connection]
  return (
    <header className="header">
      <h1>Open Crypto Agent</h1>
      <nav className="tabs">
        <button
          type="button"
          className={view === 'overview' ? 'active' : ''}
          onClick={() => setView('overview')}
        >
          Overview
        </button>
        <button type="button" className={view === 'chat' ? 'active' : ''} onClick={() => setView('chat')}>
          Chat{waiting > 0 && <span className="badge">{waiting}</span>}
        </button>
        <button
          type="button"
          className={view === 'agents' ? 'active' : ''}
          onClick={() => setView('agents')}
        >
          Agents{running > 0 && <span className="badge quiet">{running}</span>}
        </button>
      </nav>
      <span className={`status status-${state.connection}`}>{label}</span>
      <Settings options={state.config} send={send} />
    </header>
  )
}

// The coordinator's settings that have choices, like the model and the effort.
function Settings({ options, send }: { options: ConfigOption[]; send: (message: ClientMessage) => void }) {
  const selects = options.filter((option) => option.type === 'select' && option.options.length > 0)
  if (selects.length === 0) return null
  return (
    <div className="settings">
      {selects.map((option) => (
        <label key={option.id} title={option.name}>
          <span>{option.name}</span>
          <select
            value={String(option.value)}
            onChange={(event) => send({ type: 'config', id: option.id, value: event.target.value })}
          >
            {option.options.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.name}
              </option>
            ))}
          </select>
        </label>
      ))}
    </div>
  )
}

type MessagesProps = { items: Item[]; busy: boolean; send: (message: ClientMessage) => void }

function Messages({ items, busy, send }: MessagesProps) {
  const scroller = useRef<HTMLDivElement>(null)
  const atBottom = useRef(true)

  // Keep the newest message in view, unless the user scrolled up to read.
  useEffect(() => {
    const element = scroller.current
    if (element && atBottom.current) element.scrollTop = element.scrollHeight
  }, [items, busy])

  function onScroll() {
    const element = scroller.current
    if (!element) return
    atBottom.current = element.scrollHeight - element.scrollTop - element.clientHeight < 40
  }

  return (
    <main className="messages" ref={scroller} onScroll={onScroll}>
      <div className="column">
        {items.length === 0 && (
          <div className="empty">
            <h2>Talk to the coordinator</h2>
            <p>Tell it your trading idea. It plans the work and asks other agents to help.</p>
          </div>
        )}
        {items.map((item, index) => (
          <ItemView key={index} item={item} send={send} />
        ))}
        {busy && <div className="working">Working...</div>}
      </div>
    </main>
  )
}

function ItemView({ item, send }: { item: Item; send: (message: ClientMessage) => void }) {
  switch (item.kind) {
    case 'user':
      return <div className="bubble user">{item.text}</div>
    case 'agent':
      return (
        <div className="bubble agent markdown">
          <Markdown remarkPlugins={[remarkGfm]}>{item.text}</Markdown>
        </div>
      )
    case 'thought':
      return (
        <details className="thought">
          <summary>Thinking</summary>
          <div className="markdown">
            <Markdown remarkPlugins={[remarkGfm]}>{item.text}</Markdown>
          </div>
        </details>
      )
    case 'tool':
      return (
        <div className={`tool tool-${item.status}`}>
          <span className="tool-dot" />
          <span className="tool-title">{item.title}</span>
          <span className="tool-status">{item.status.replace('_', ' ')}</span>
        </div>
      )
    case 'permission':
      return (
        <div className={`permission${item.closed ? ' closed' : ''}`}>
          <div className="permission-label">Permission needed</div>
          <div className="permission-title">{item.title}</div>
          <div className="permission-options">
            {item.options.map((option) => (
              <button
                key={option.id}
                type="button"
                disabled={item.closed}
                className={[
                  option.kind.startsWith('allow') ? 'allow' : 'reject',
                  item.chosen === option.id ? 'chosen' : '',
                ].join(' ')}
                onClick={() => send({ type: 'permission', id: item.id, optionId: option.id })}
              >
                {option.name}
              </button>
            ))}
          </div>
        </div>
      )
    case 'notice':
      return <div className={`notice notice-${item.level}`}>{item.text}</div>
  }
}

function Composer({ state, send }: { state: ChatState; send: (message: ClientMessage) => void }) {
  const [text, setText] = useState('')
  const canSend = state.connection === 'open' && !state.busy && text.trim() !== ''

  function submit() {
    if (!canSend) return
    send({ type: 'prompt', text: text.trim() })
    setText('')
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter sends. Shift+Enter makes a new line. Do not send while the IME is open.
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      submit()
    }
  }

  return (
    <footer className="composer">
      <form
        className="column composer-box"
        onSubmit={(event) => {
          event.preventDefault()
          submit()
        }}
      >
        <textarea
          value={text}
          rows={1}
          placeholder="Message the coordinator (Enter to send, Shift+Enter for a new line)"
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
        />
        {state.busy ? (
          <button type="button" className="stop" onClick={() => send({ type: 'cancel' })}>
            Stop
          </button>
        ) : (
          <button type="submit" className="send" disabled={!canSend}>
            Send
          </button>
        )}
      </form>
    </footer>
  )
}
