import * as React from "react"
import {
  BotIcon,
  EllipsisIcon,
  KeyRoundIcon,
  LanguagesIcon,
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
import { useTranslation } from "react-i18next"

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
import {
  AUTO,
  LANGUAGES,
  pickedLanguage,
  setLanguage,
  type LanguageCode,
} from "@/lib/i18n"
import { ROLE_INFO, roleNote, ROLES } from "@/lib/roles"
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
  const { t } = useTranslation()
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
                aria-label={t("sidebar.hide")}
                title={t("sidebar.hideWithKey", {
                  key: hotkeyLabel("toggleSidebar"),
                })}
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
  const { t } = useTranslation()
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
          title={t("sidebar.newAgentWithKey", { key: hotkeyLabel("newAgent") })}
        >
          <PlusIcon />
          {t("sidebar.newAgent")}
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
          {t("sidebar.bots")}
          {runningBots !== undefined && runningBots > 0 && (
            <span
              className="ml-auto flex items-center gap-1.5 text-xs text-muted-foreground"
              title={t("sidebar.botsRunning", { count: runningBots })}
            >
              <span className="size-2 rounded-full bg-emerald-500" />
              {t("sidebar.botsRunning", { count: runningBots })}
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
          {t("sidebar.secrets")}
        </Button>
        <LanguageMenu />
        <ThemeMenu />
      </div>
    </>
  )
}

const THEMES = [
  { value: "light", label: "sidebar.themeLight", icon: <SunIcon /> },
  { value: "dark", label: "sidebar.themeDark", icon: <MoonIcon /> },
  { value: "system", label: "sidebar.themeSystem", icon: <MonitorIcon /> },
] as const satisfies { value: Theme; label: string; icon: React.ReactNode }[]

/**
 * Pick the language of the app's text, or follow the browser. The names
 * are in their own language, so people find theirs in any language.
 */
function LanguageMenu() {
  const { t, i18n } = useTranslation()
  // Kept here too: picking the browser's own language changes nothing in
  // i18next, so nothing else would draw the menu again.
  const [value, setValue] = React.useState<LanguageCode | typeof AUTO>(
    () => pickedLanguage() ?? AUTO
  )
  const current = LANGUAGES.find((l) => l.code === i18n.language)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" className="w-full justify-start">
          <LanguagesIcon />
          {t("sidebar.language")}
          <span className="ml-auto text-xs text-muted-foreground">
            {current?.name}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" side="top" className="w-48">
        <DropdownMenuRadioGroup
          value={value}
          onValueChange={(next) => {
            const code = next as LanguageCode | typeof AUTO
            setValue(code)
            setLanguage(code)
          }}
        >
          <DropdownMenuRadioItem value={AUTO}>
            {t("sidebar.languageAuto")}
          </DropdownMenuRadioItem>
          {LANGUAGES.map((l) => (
            <DropdownMenuRadioItem key={l.code} value={l.code} lang={l.code}>
              {l.name}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** Pick light, dark, or the system theme. */
function ThemeMenu() {
  const { t } = useTranslation()
  const { theme, setTheme } = useTheme()
  const current = THEMES.find((th) => th.value === theme)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" className="w-full justify-start">
          <SunMoonIcon />
          {t("sidebar.theme")}
          <span className="ml-auto text-xs text-muted-foreground">
            {current && t(current.label)}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" side="top" className="w-48">
        <DropdownMenuRadioGroup
          value={theme}
          onValueChange={(value) => setTheme(value as Theme)}
        >
          {THEMES.map((th) => (
            <DropdownMenuRadioItem key={th.value} value={th.value}>
              {th.icon}
              {t(th.label)}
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
  const { t } = useTranslation()
  const info = ROLE_INFO[role]
  return (
    <section className="flex flex-col gap-0.5" aria-label={info.plural}>
      <div className="group/section flex items-center">
        <p
          className="flex-1 px-2 py-1 text-xs font-medium text-muted-foreground"
          title={roleNote(role)}
        >
          {info.plural}
        </p>
        <Button
          variant="ghost"
          size="icon-sm"
          className="mr-0.5 opacity-0 group-hover/section:opacity-100 focus-visible:opacity-100 pointer-coarse:opacity-100"
          aria-label={t("sidebar.newRole", { role: info.label })}
          title={t("sidebar.newRole", { role: info.label })}
          onClick={() => onCreate(role)}
        >
          <PlusIcon />
        </Button>
      </div>
      {agents.length === 0 && (
        <p className="px-2 py-1 text-sm text-muted-foreground">
          {t("common.noneYet")}
        </p>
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
  const { t } = useTranslation()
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
              {t("sidebar.scheduledRuns", {
                interval: intervalLabel(agent.schedule.every_minutes),
              })}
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
            aria-label={t("sidebar.actionsFor", { name: agent.name })}
            title={t("sidebar.renameOrDelete")}
          >
            <EllipsisIcon />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start">
          <DropdownMenuItem onSelect={() => onRename(agent)}>
            <PencilIcon />
            {t("common.rename")}
          </DropdownMenuItem>
          <DropdownMenuItem
            variant="destructive"
            onSelect={() => onDelete(agent)}
          >
            <Trash2Icon />
            {t("common.delete")}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}
