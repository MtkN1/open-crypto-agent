import * as React from "react"
import { useTranslation } from "react-i18next"

import { AppSidebar } from "@/components/app-sidebar"
import { BotsDialog, isBotRunning } from "@/components/bots-dialog"
import { ChatScreen } from "@/components/chat-screen"
import {
  DeleteAgentDialog,
  RenameAgentDialog,
} from "@/components/agent-dialogs"
import { CreateAgentDialog } from "@/components/create-agent-dialog"
import { SecretsDialog } from "@/components/secrets-dialog"
import { ShortcutsDialog } from "@/components/shortcuts-dialog"
import { Spinner } from "@/components/ui/spinner"
import {
  getAgent,
  listAgents,
  listBots,
  type Agent,
  type Bot,
  type Role,
} from "@/lib/api"
import { matchHotkey } from "@/lib/hotkeys"
import { ROLES } from "@/lib/roles"
import { isWorking } from "@/lib/status"

const APP_NAME = "Open Crypto Agent"

/** How often to load the list again, in ms. Agents can create agents. */
const REFRESH_MS = 10_000

/** The same, while an agent works, so its spinner stops soon after it ends. */
const BUSY_REFRESH_MS = 3_000

/** The agent id in the URL (`/c/<id>`), or `null`. */
function idFromPath(): string | null {
  const match = /^\/c\/([^/]+)/.exec(window.location.pathname)
  return match ? decodeURIComponent(match[1]) : null
}

function useSelectedId(): [string | null, (id: string | null) => void] {
  const [id, setId] = React.useState(idFromPath)
  React.useEffect(() => {
    const onPop = () => setId(idFromPath())
    window.addEventListener("popstate", onPop)
    return () => window.removeEventListener("popstate", onPop)
  }, [])
  const select = React.useCallback((next: string | null) => {
    const path = next ? `/c/${encodeURIComponent(next)}` : "/"
    if (window.location.pathname !== path)
      window.history.pushState({}, "", path)
    setId(next)
  }, [])
  return [id, select]
}

const SIDEBAR_KEY = "oca.sidebar"

/** Whether the sidebar is hidden on wide screens. Kept across reloads. */
function useCollapsed(): [boolean, (collapsed: boolean) => void] {
  const [collapsed, setCollapsed] = React.useState(() => {
    try {
      return localStorage.getItem(SIDEBAR_KEY) === "collapsed"
    } catch {
      return false
    }
  })
  const change = React.useCallback((next: boolean) => {
    setCollapsed(next)
    try {
      localStorage.setItem(SIDEBAR_KEY, next ? "collapsed" : "open")
    } catch {
      // Private mode or full storage. Keep it for this page only.
    }
  }, [])
  return [collapsed, change]
}

/** Put `agent` in the list, in place of the one with the same id. */
function replaceIn(list: Agent[], agent: Agent) {
  return list.map((a) => (a.id === agent.id ? agent : a))
}

export function App() {
  const { t } = useTranslation()
  // `undefined` while loading.
  const [agents, setAgents] = React.useState<Agent[]>()
  const [loadError, setLoadError] = React.useState<string | null>(null)
  const [urlId, select] = useSelectedId()
  // The selected agent with its model. The list does not have it.
  const [current, setCurrent] = React.useState<Agent | null>(null)
  const [creating, setCreating] = React.useState(false)
  const [createRole, setCreateRole] = React.useState<Role>("coordinator")
  const [renaming, setRenaming] = React.useState<Agent | null>(null)
  const [deleting, setDeleting] = React.useState<Agent | null>(null)
  const [secretsOpen, setSecretsOpen] = React.useState(false)
  const [botsOpen, setBotsOpen] = React.useState(false)
  const [collapsed, setCollapsed] = useCollapsed()
  // The sidebar sheet on narrow screens.
  const [sheetOpen, setSheetOpen] = React.useState(false)
  const [shortcutsOpen, setShortcutsOpen] = React.useState(false)
  // How many bots run now, for the sidebar. `undefined` until loaded.
  const [runningBots, setRunningBots] = React.useState<number>()

  // True while any agent works. Then the list loads more often.
  const busy = agents?.some((a) => isWorking(a.status)) ?? false

  React.useEffect(() => {
    let active = true
    function load(first: boolean) {
      listAgents()
        .then((list) => active && setAgents(list))
        .catch((e: Error) => {
          // Keep the last list if a later load fails.
          if (active && first) setLoadError(e.message)
        })
    }
    load(true)
    return () => {
      active = false
    }
  }, [])

  React.useEffect(() => {
    let active = true
    // Agents like the coordinator can create agents and send them work,
    // so load the list again from time to time. It has their status too.
    const timer = window.setInterval(
      () => {
        listAgents()
          .then((list) => active && setAgents(list))
          .catch(() => {
            // Keep the last list.
          })
      },
      busy ? BUSY_REFRESH_MS : REFRESH_MS
    )
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [busy])

  React.useEffect(() => {
    let active = true
    // Agents start and stop bots, so check them from time to time.
    function load() {
      listBots()
        .then((list) => active && onBots(list))
        .catch(() => {
          // Keep the last count.
        })
    }
    load()
    const timer = window.setInterval(load, REFRESH_MS)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [])

  function onBots(list: Bot[]) {
    setRunningBots(list.filter((b) => isBotRunning(b.status)).length)
  }

  // Show the agent in the URL. Without one, or when it is gone, show the
  // newest coordinator, or else the newest agent.
  const selectedId =
    agents?.find((a) => a.id === urlId)?.id ??
    agents?.find((a) => a.role === "coordinator")?.id ??
    agents?.[0]?.id ??
    null

  React.useEffect(() => {
    if (selectedId === null) return
    let active = true
    getAgent(selectedId)
      .then((agent) => active && setCurrent(agent))
      .catch((e: Error) => active && setLoadError(e.message))
    return () => {
      active = false
    }
  }, [selectedId])

  // The tab title: the agent name, with a mark while it works ("● ") or
  // waits for an answer ("(!) "), so other tabs can see it.
  const selected = agents?.find((a) => a.id === selectedId)
  React.useEffect(() => {
    if (!selected) {
      document.title = APP_NAME
      return
    }
    const mark = isWorking(selected.status)
      ? "● "
      : selected.status === "waiting"
        ? "(!) "
        : ""
    document.title = `${mark}${selected.name} · ${APP_NAME}`
  }, [selected])

  const onHotkey = React.useEffectEvent((event: KeyboardEvent) => {
    const hit = matchHotkey(event)
    // The chat screen handles "focusInput", because it has the box.
    if (!hit || hit.id === "focusInput") return
    if (hit.id === "shortcuts") {
      event.preventDefault()
      setShortcutsOpen((open) => !open)
      return
    }
    // An open dialog or sheet owns the keys.
    if (document.querySelector("[role=dialog], [role=alertdialog]")) return
    if (hit.id === "newAgent") {
      event.preventDefault()
      if (loadError) return
      const hasCoordinator = agents?.some((a) => a.role === "coordinator")
      openCreate(hasCoordinator ? "research" : "coordinator")
    } else if (hit.id === "goToAgent") {
      // The same order as the sidebar.
      const ordered = ROLES.flatMap(
        (role) => agents?.filter((a) => a.role === role) ?? []
      )
      const agent = ordered[hit.index ?? 0]
      if (!agent) return
      event.preventDefault()
      select(agent.id)
    } else if (hit.id === "toggleSidebar") {
      event.preventDefault()
      if (window.matchMedia("(min-width: 768px)").matches)
        setCollapsed(!collapsed)
      else setSheetOpen(true)
    }
  })

  React.useEffect(() => {
    const listener = (event: KeyboardEvent) => onHotkey(event)
    document.addEventListener("keydown", listener)
    return () => document.removeEventListener("keydown", listener)
  }, [])

  function onCreated(agent: Agent) {
    setAgents((list) => [
      agent,
      ...(list ?? []).filter((a) => a.id !== agent.id),
    ])
    setCurrent(agent)
    select(agent.id)
  }

  function onChanged(agent: Agent) {
    setAgents((list) => list && replaceIn(list, agent))
    setCurrent((a) => (a?.id === agent.id ? agent : a))
  }

  // The chat stream has the live status of the open agent. Show it in the
  // list right away, without waiting for the next load.
  function onStatus(id: string, status: string) {
    setAgents((list) =>
      list?.map((a) =>
        a.id === id && a.status !== status ? { ...a, status } : a
      )
    )
  }

  function onDeleted(agent: Agent) {
    setAgents((list) => list?.filter((a) => a.id !== agent.id))
    if (agent.id === selectedId) select(null)
  }

  function openCreate(role: Role) {
    setCreateRole(role)
    setCreating(true)
  }

  let main: React.ReactNode
  if (loadError) {
    main = (
      <div className="flex flex-1 items-center justify-center p-6 text-sm text-destructive">
        {t("app.serverDown", { error: loadError })}
      </div>
    )
  } else if (
    agents === undefined ||
    (selectedId !== null && current?.id !== selectedId)
  ) {
    main = (
      <div className="flex flex-1 items-center justify-center">
        <Spinner />
      </div>
    )
  } else {
    main = (
      <ChatScreen
        // A new chat screen (and stream) for each agent.
        key={selectedId ?? "none"}
        agent={selectedId === null ? null : current}
        onChange={onChanged}
        onStatus={onStatus}
        onCreate={() => openCreate("coordinator")}
        sidebarCollapsed={collapsed}
        onOpenSidebar={(wide) =>
          wide ? setCollapsed(false) : setSheetOpen(true)
        }
      />
    )
  }

  return (
    <div className="flex h-svh">
      <AppSidebar
        agents={agents}
        selectedId={selectedId}
        failed={loadError !== null}
        onSelect={(agent) => select(agent.id)}
        onCreate={openCreate}
        onRename={setRenaming}
        onDelete={setDeleting}
        onSecrets={() => setSecretsOpen(true)}
        onBots={() => setBotsOpen(true)}
        runningBots={runningBots}
        collapsed={collapsed}
        onCollapse={() => setCollapsed(true)}
        mobileOpen={sheetOpen}
        onMobileOpenChange={setSheetOpen}
      />
      <main className="flex min-w-0 flex-1 flex-col">{main}</main>
      <CreateAgentDialog
        open={creating}
        initialRole={createRole}
        onOpenChange={setCreating}
        onCreated={onCreated}
        takenNames={agents?.map((a) => a.name) ?? []}
      />
      <RenameAgentDialog
        agent={renaming}
        onClose={() => setRenaming(null)}
        onRenamed={onChanged}
      />
      <SecretsDialog open={secretsOpen} onOpenChange={setSecretsOpen} />
      <ShortcutsDialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
      <BotsDialog
        open={botsOpen}
        onOpenChange={setBotsOpen}
        onChange={onBots}
      />
      <DeleteAgentDialog
        agent={deleting}
        onClose={() => setDeleting(null)}
        onDeleted={onDeleted}
      />
    </div>
  )
}

export default App
