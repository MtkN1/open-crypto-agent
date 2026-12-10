import * as React from "react"
import {
  BotIcon,
  EllipsisIcon,
  KeyRoundIcon,
  MonitorIcon,
  MoonIcon,
  PanelLeftCloseIcon,
  PencilIcon,
  PlusIcon,
  SunIcon,
  SunMoonIcon,
  TimerIcon,
  Trash2Icon,
} from "lucide-react"

import { AgentStatusIcon } from "@/components/agent-status-icon"
import { HarnessIcon } from "@/components/harness-icon"
import { useTheme, type Theme } from "@/components/theme-provider"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet"
import { Spinner } from "@/components/ui/spinner"
import type { Agent, Role } from "@/lib/api"
import { harnessInfo } from "@/lib/harnesses"
import { hotkeyLabel } from "@/lib/hotkeys"
import { ROLE_INFO, ROLES } from "@/lib/roles"
import { intervalLabel } from "@/lib/schedules"
import { cn } from "@/lib/utils"

type SidebarProps = {
  agents: Agent[] | undefined
  selectedId: string | null
  failed?: boolean
  onSelect: (agent: Agent) => void
  onCreate: (role: Role) => void
  onRename: (agent: Agent) => void
  onDelete: (agent: Agent) => void
  onSecrets: () => void
  onBots: () => void
  /** How many bots run now. `undefined` until the app knows. */
  runningBots?: number
}

/**
 * The left pane: one section for each role. `agents` is `undefined` while
 * it loads. On wide screens it is a column that can be hidden. On narrow
 * screens (under 768px) it opens from the left as a sheet.
 */
export function AppSidebar({
  collapsed,
  onCollapse,
  mobileOpen,
  onMobileOpenChange,
  ...props
}: SidebarProps & {
  /** Hidden on wide screens. */
  collapsed: boolean
  onCollapse: () => void
  /** Open as a sheet on narrow screens. */
  mobileOpen: boolean
  onMobileOpenChange: (open: boolean) => void
}) {
  // Close the sheet when the window gets wide, where the column shows.
  React.useEffect(() => {
    const wide = window.matchMedia("(min-width: 768px)")
    const onWide = () => wide.matches && onMobileOpenChange(false)
    wide.addEventListener("change", onWide)
    return () => wide.removeEventListener("change", onWide)
  }, [onMobileOpenChange])

  // In the sheet, every action closes the sheet first.
  function closing<A extends unknown[]>(action: (...args: A) => void) {
    return (...args: A) => {
      onMobileOpenChange(false)
      action(...args)
    }
  }

  return (
    <>
      <aside
        className={cn(
          "hidden w-64 shrink-0 flex-col border-r bg-sidebar text-sidebar-foreground",
          !collapsed && "md:flex"
        )}
      >
        <SidebarBody
          {...props}
          title={
            <>
              <span className="flex-1">Open Crypto Agent</span>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label="Hide the sidebar"
                title={`Hide the sidebar (${hotkeyLabel("toggleSidebar")})`}
                onClick={onCollapse}
              >
                <PanelLeftCloseIcon />
              </Button>
            </>
          }
        />
      </aside>
      <Sheet open={mobileOpen} onOpenChange={onMobileOpenChange}>
        <SheetContent
          side="left"
          className="w-72 gap-0 bg-sidebar p-0 text-sidebar-foreground md:hidden"
          aria-describedby={undefined}
          onCloseAutoFocus={(event) => {
            // The menu button is not a sheet trigger, so put the focus
            // back on it here. Skip if a dialog took the focus.
            event.preventDefault()
            const active = document.activeElement
            if (active === null || active === document.body)
              document
                .querySelector<HTMLElement>("[data-sidebar-trigger]")
                ?.focus()
          }}
        >
          <SidebarBody
            {...props}
            title={<SheetTitle>Open Crypto Agent</SheetTitle>}
            onSelect={closing(props.onSelect)}
            onCreate={closing(props.onCreate)}
            onRename={closing(props.onRename)}
            onDelete={closing(props.onDelete)}
            onSecrets={closing(props.onSecrets)}
            onBots={closing(props.onBots)}
          />
        </SheetContent>
      </Sheet>
    </>
  )
}

function SidebarBody({
  title,
  agents,
  selectedId,
  failed = false,
  onSelect,
  onCreate,
  onRename,
  onDelete,
  onSecrets,
  onBots,
  runningBots,
}: SidebarProps & { title: React.ReactNode }) {
  // Without a coordinator, "New agent" starts with one, because the
  // coordinator is where a person starts.
  const hasCoordinator = agents?.some((a) => a.role === "coordinator")
  return (
    <>
      <div className="flex h-12 shrink-0 items-center gap-2 pr-2 pl-4 font-semibold">
        {title}
      </div>
      <div className="px-2">
        <Button
          variant="ghost"
          className="w-full justify-start"
          onClick={() => onCreate(hasCoordinator ? "research" : "coordinator")}
          disabled={failed}
          title={`New agent (${hotkeyLabel("newAgent")})`}
        >
          <PlusIcon />
          New agent
        </Button>
      </div>
      <nav className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-2 pt-3 pb-2">
        {agents === undefined && !failed && (
          <div className="flex justify-center py-2">
            <Spinner />
          </div>
        )}
        {agents !== undefined &&
          ROLES.map((role) => (
            <SidebarSection
              key={role}
              role={role}
              agents={agents.filter((a) => a.role === role)}
              selectedId={selectedId}
              onSelect={onSelect}
              onCreate={onCreate}
              onRename={onRename}
              onDelete={onDelete}
            />
          ))}
      </nav>
      <div className="flex flex-col gap-0.5 border-t px-2 py-2">
        <Button
          variant="ghost"
          className="w-full justify-start"
          onClick={onBots}
          disabled={failed}
        >
          <BotIcon />
          Bots
          {runningBots !== undefined && runningBots > 0 && (
            <span
              className="ml-auto flex items-center gap-1.5 text-xs text-muted-foreground"
              title={`${runningBots} running`}
            >
              <span className="size-2 rounded-full bg-emerald-500" />
              {runningBots} running
            </span>
          )}
        </Button>
        <Button
          variant="ghost"
          className="w-full justify-start"
          onClick={onSecrets}
          disabled={failed}
        >
          <KeyRoundIcon />
          Secrets
        </Button>
        <ThemeMenu />
      </div>
    </>
  )
}

const THEMES: { value: Theme; label: string; icon: React.ReactNode }[] = [
  { value: "light", label: "Light", icon: <SunIcon /> },
  { value: "dark", label: "Dark", icon: <MoonIcon /> },
  { value: "system", label: "System", icon: <MonitorIcon /> },
]

/** Pick light, dark, or the system theme. */
function ThemeMenu() {
  const { theme, setTheme } = useTheme()
  const current = THEMES.find((t) => t.value === theme)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" className="w-full justify-start">
          <SunMoonIcon />
          Theme
          <span className="ml-auto text-xs text-muted-foreground">
            {current?.label}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" side="top" className="w-48">
        <DropdownMenuRadioGroup
          value={theme}
          onValueChange={(value) => setTheme(value as Theme)}
        >
          {THEMES.map((t) => (
            <DropdownMenuRadioItem key={t.value} value={t.value}>
              {t.icon}
              {t.label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function SidebarSection({
  role,
  agents,
  selectedId,
  onSelect,
  onCreate,
  onRename,
  onDelete,
}: {
  role: Role
  agents: Agent[]
  selectedId: string | null
  onSelect: (agent: Agent) => void
  onCreate: (role: Role) => void
  onRename: (agent: Agent) => void
  onDelete: (agent: Agent) => void
}) {
  const info = ROLE_INFO[role]
  return (
    <section className="flex flex-col gap-0.5" aria-label={info.plural}>
      <div className="group/section flex items-center">
        <p
          className="flex-1 px-2 py-1 text-xs font-medium text-muted-foreground"
          title={info.note}
        >
          {info.plural}
        </p>
        <Button
          variant="ghost"
          size="icon-sm"
          className="mr-0.5 opacity-0 group-hover/section:opacity-100 focus-visible:opacity-100 pointer-coarse:opacity-100"
          aria-label={`New ${info.label.toLowerCase()}`}
          title={`New ${info.label.toLowerCase()}`}
          onClick={() => onCreate(role)}
        >
          <PlusIcon />
        </Button>
      </div>
      {agents.length === 0 && (
        <p className="px-2 py-1 text-sm text-muted-foreground">None yet</p>
      )}
      {agents.map((agent) => (
        <SidebarItem
          key={agent.id}
          agent={agent}
          selected={agent.id === selectedId}
          onSelect={onSelect}
          onRename={onRename}
          onDelete={onDelete}
        />
      ))}
    </section>
  )
}

function SidebarItem({
  agent,
  selected,
  onSelect,
  onRename,
  onDelete,
}: {
  agent: Agent
  selected: boolean
  onSelect: (agent: Agent) => void
  onRename: (agent: Agent) => void
  onDelete: (agent: Agent) => void
}) {
  const harness = agent.harness
  return (
    <div
      className={cn(
        "group/item flex items-center rounded-md text-sm hover:bg-sidebar-accent",
        selected && "bg-sidebar-accent text-sidebar-accent-foreground"
      )}
    >
      <a
        href={`/c/${encodeURIComponent(agent.id)}`}
        aria-current={selected ? "page" : undefined}
        title={
          harness ? `${agent.name} · ${harnessInfo(harness).label}` : agent.name
        }
        className="flex min-w-0 flex-1 items-center gap-2 py-1.5 pl-2"
        onClick={(event) => {
          // Let the browser open a new tab on Ctrl/Cmd+click.
          if (event.metaKey || event.ctrlKey || event.shiftKey) return
          event.preventDefault()
          onSelect(agent)
        }}
      >
        {harness ? (
          <HarnessIcon id={harness} className="size-4" />
        ) : (
          <span className="size-4 shrink-0" />
        )}
        <span className="truncate">{agent.name}</span>
        <AgentStatusIcon status={agent.status} />
        {agent.schedule.enabled && (
          <TimerIcon
            className="size-3.5 shrink-0 text-muted-foreground"
            aria-label={intervalLabel(agent.schedule.every_minutes)}
          >
            <title>
              Scheduled runs: {intervalLabel(agent.schedule.every_minutes)}
            </title>
          </TimerIcon>
        )}
      </a>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            variant="ghost"
            size="icon-sm"
            className="mr-0.5 shrink-0 opacity-0 group-hover/item:opacity-100 focus-visible:opacity-100 data-[state=open]:opacity-100 pointer-coarse:opacity-100"
            aria-label={`Actions for ${agent.name}`}
            title="Rename or delete"
          >
            <EllipsisIcon />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start">
          <DropdownMenuItem onSelect={() => onRename(agent)}>
            <PencilIcon />
            Rename
          </DropdownMenuItem>
          <DropdownMenuItem
            variant="destructive"
            onSelect={() => onDelete(agent)}
          >
            <Trash2Icon />
            Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}
