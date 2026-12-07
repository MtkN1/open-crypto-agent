import { useEffect, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { ChatState, Run } from './chat.ts'

// An agent file in app/agents/ of the repository.
type Agent = { name: string; agent: string; model: string | null; prompt: string }

type Draft = Agent & { isNew: boolean }

async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const data = (await response.json().catch(() => ({}))) as { detail?: unknown }
    throw new Error(typeof data.detail === 'string' ? data.detail : `Error ${response.status}`)
  }
  return (await response.json()) as T
}

// The agents view: a list on the left, and the chosen agent on the right.
export default function Agents({ state }: { state: ChatState }) {
  const [agents, setAgents] = useState<Agent[]>([])
  const [runtimes, setRuntimes] = useState<string[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [error, setError] = useState('')

  // Change this to read the list again.
  const [version, setVersion] = useState(0)
  const reload = () => setVersion((v) => v + 1)

  // The coordinator can also make agents, so we read the list again when a run starts.
  const runCount = Object.keys(state.runs).length
  useEffect(() => {
    let stopped = false
    api<{ agents: Agent[]; runtimes: string[] }>('GET', '/api/agents')
      .then((data) => {
        if (stopped) return
        setAgents(data.agents)
        setRuntimes(data.runtimes)
      })
      .catch((e: unknown) => {
        if (!stopped) setError(String(e))
      })
    return () => {
      stopped = true
    }
  }, [version, runCount])

  const runs = Object.values(state.runs).sort((a, b) => b.started.localeCompare(a.started))
  const current = agents.find((agent) => agent.name === selected) ?? null

  function startNew() {
    setSelected(null)
    setDraft({ name: '', agent: runtimes[0] ?? 'claude', model: null, prompt: '', isNew: true })
  }

  function choose(agent: Agent) {
    setSelected(agent.name)
    setDraft({ ...agent, isNew: false })
  }

  async function save() {
    if (!draft) return
    try {
      const body = { agent: draft.agent, model: draft.model || null, prompt: draft.prompt }
      await api('PUT', `/api/agents/${encodeURIComponent(draft.name)}`, body)
      reload()
      setError('')
      setSelected(draft.name)
      setDraft({ ...draft, isNew: false })
    } catch (e) {
      setError(String(e))
    }
  }

  async function remove() {
    if (!current || !window.confirm(`Delete the agent "${current.name}"?`)) return
    try {
      await api('DELETE', `/api/agents/${encodeURIComponent(current.name)}`)
      setSelected(null)
      setDraft(null)
      reload()
    } catch (e) {
      setError(String(e))
    }
  }

  async function run(task: string) {
    if (!current) return
    try {
      await api('POST', `/api/agents/${encodeURIComponent(current.name)}/runs`, { task })
    } catch (e) {
      setError(String(e))
    }
  }

  // Model names the coordinator knows. You can also type another one.
  const models = state.config.find((option) => option.category === 'model')?.options ?? []

  return (
    <main className="agents">
      <aside className="agent-list">
        <button type="button" className="new-agent" onClick={startNew}>
          + New agent
        </button>
        {agents.length === 0 && <p className="hint">No agents yet. Make one here, or ask the coordinator.</p>}
        {agents.map((agent) => {
          const last = runs.find((r) => r.name === agent.name)
          return (
            <button
              key={agent.name}
              type="button"
              className={`agent-item${agent.name === selected ? ' active' : ''}`}
              onClick={() => choose(agent)}
            >
              <span className="agent-name">{agent.name}</span>
              <span className="agent-meta">
                {agent.agent} · {agent.model ?? 'default model'}
                {last && <span className={`run-status run-${last.status}`}>{last.status}</span>}
              </span>
            </button>
          )
        })}
      </aside>
      <section className="agent-detail">
        {error && <div className="notice notice-error">{error}</div>}
        {draft ? (
          <>
            <AgentForm
              draft={draft}
              setDraft={setDraft}
              runtimes={runtimes}
              models={models}
              onSave={save}
              onDelete={draft.isNew ? null : remove}
            />
            {!draft.isNew && (
              <RunPanel runs={runs.filter((r) => r.name === draft.name)} onRun={run} />
            )}
          </>
        ) : (
          <div className="empty">
            <h2>Agents</h2>
            <p>Each agent has a role and works on tasks you give it. Choose one, or make a new one.</p>
          </div>
        )}
      </section>
    </main>
  )
}

type AgentFormProps = {
  draft: Draft
  setDraft: (draft: Draft) => void
  runtimes: string[]
  models: { value: string; name: string }[]
  onSave: () => void
  onDelete: (() => void) | null
}

function AgentForm({ draft, setDraft, runtimes, models, onSave, onDelete }: AgentFormProps) {
  return (
    <form
      className="agent-form"
      onSubmit={(event) => {
        event.preventDefault()
        onSave()
      }}
    >
      <div className="form-row">
        <label>
          Name
          <input
            value={draft.name}
            disabled={!draft.isNew}
            placeholder="scout"
            onChange={(event) => setDraft({ ...draft, name: event.target.value })}
          />
        </label>
        <label>
          Runs on
          <select value={draft.agent} onChange={(event) => setDraft({ ...draft, agent: event.target.value })}>
            {runtimes.map((runtime) => (
              <option key={runtime} value={runtime}>
                {runtime}
              </option>
            ))}
          </select>
        </label>
        <label>
          Model
          <input
            list="model-names"
            value={draft.model ?? ''}
            placeholder="default"
            onChange={(event) => setDraft({ ...draft, model: event.target.value })}
          />
          <datalist id="model-names">
            {models.map((model) => (
              <option key={model.value} value={model.value}>
                {model.name}
              </option>
            ))}
          </datalist>
        </label>
      </div>
      <label>
        Role
        <textarea
          rows={8}
          value={draft.prompt}
          placeholder="You look for trading ideas in ..."
          onChange={(event) => setDraft({ ...draft, prompt: event.target.value })}
        />
      </label>
      <div className="form-actions">
        <button type="submit" className="send" disabled={!draft.name.trim() || !draft.prompt.trim()}>
          Save
        </button>
        {onDelete && (
          <button type="button" className="danger" onClick={onDelete}>
            Delete
          </button>
        )}
      </div>
    </form>
  )
}

function RunPanel({ runs, onRun }: { runs: Run[]; onRun: (task: string) => void }) {
  const [task, setTask] = useState('')
  return (
    <div className="run-panel">
      <h3>Run</h3>
      <form
        className="run-form"
        onSubmit={(event) => {
          event.preventDefault()
          if (!task.trim()) return
          onRun(task.trim())
          setTask('')
        }}
      >
        <textarea
          rows={3}
          value={task}
          placeholder="What should this agent do?"
          onChange={(event) => setTask(event.target.value)}
        />
        <button type="submit" className="send" disabled={!task.trim()}>
          Run
        </button>
      </form>
      {runs.map((run) => (
        <article key={run.id} className="run">
          <header>
            <span className={`run-status run-${run.status}`}>{run.status}</span>
            <time>{new Date(run.started).toLocaleString()}</time>
          </header>
          <p className="run-task">{run.task}</p>
          {run.steps.length > 0 && (
            <details>
              <summary>{run.steps.length} steps</summary>
              {run.steps.map((step, index) => (
                <div key={index} className={`tool tool-${step.status}`}>
                  <span className="tool-dot" />
                  <span className="tool-title">{step.title}</span>
                  <span className="tool-status">{step.status.replace('_', ' ')}</span>
                </div>
              ))}
            </details>
          )}
          {run.answer && (
            <div className="markdown run-answer">
              <Markdown remarkPlugins={[remarkGfm]}>{run.answer}</Markdown>
            </div>
          )}
        </article>
      ))}
    </div>
  )
}
