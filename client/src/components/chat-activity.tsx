// What the agent does between two messages: its thinking and its tool
// calls. Like the Omnigent web UI, a finished turn folds them into one
// "Used 3 tools" line, and the turn that is going on shows them live.
import * as React from "react"
import {
  BrainIcon,
  CheckIcon,
  ChevronRightIcon,
  FileTextIcon,
  GlobeIcon,
  PencilIcon,
  SearchIcon,
  SquareTerminalIcon,
  UsersIcon,
  WrenchIcon,
} from "lucide-react"
import { useTranslation } from "react-i18next"

import { CopyButton } from "@/components/copy-button"
import { Spinner } from "@/components/ui/spinner"
import type { ChatMessage, ToolCall } from "@/lib/api"
import i18n from "@/lib/i18n"
import { cn } from "@/lib/utils"

/** True for the chat items this file shows: thinking and tool calls. */
export function isActivity(message: ChatMessage): boolean {
  return message.role === "tool" || message.role === "reasoning"
}

/** `mcp__server__list_agents` becomes `list_agents`. */
export function toolLabel(name: string): string {
  const parts = name.split("__")
  return parts.length >= 3 && parts[0] === "mcp"
    ? parts.slice(2).join("__")
    : name
}

/** An icon that fits the tool, from its name. */
function ToolIcon({ name }: { name: string }) {
  const n = toolLabel(name).toLowerCase()
  if (/shell|bash|exec|command|terminal/.test(n)) return <SquareTerminalIcon />
  if (/write|edit|patch|create_file/.test(n)) return <PencilIcon />
  if (/read|cat|view|open/.test(n)) return <FileTextIcon />
  if (/web|fetch|url|browse/.test(n)) return <GlobeIcon />
  if (/search|grep|glob|find|list/.test(n)) return <SearchIcon />
  if (/agent|message|send/.test(n)) return <UsersIcon />
  return <WrenchIcon />
}

/** The fields that best say what a tool call does, in this order. */
const PREVIEW_KEYS = [
  "command",
  "cmd",
  "file_path",
  "path",
  "pattern",
  "query",
  "url",
  "description",
  "name",
  "text",
]

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text) as unknown
  } catch {
    return undefined
  }
}

/** A short line that says what the call does, like the shell command. */
export function toolPreview(tool: ToolCall): string {
  const args = parseJson(tool.input)
  if (args && typeof args === "object" && !Array.isArray(args)) {
    const record = args as Record<string, unknown>
    for (const key of PREVIEW_KEYS) {
      const value = record[key]
      if (typeof value === "string" && value) return oneLine(value)
    }
    const first = Object.values(record).find((v) => typeof v === "string")
    if (typeof first === "string") return oneLine(first)
    return ""
  }
  return oneLine(tool.input)
}

function oneLine(text: string): string {
  return text.replace(/\s+/g, " ").trim()
}

/** Show JSON with indents, and other text as it is. */
function pretty(text: string): string {
  const value = parseJson(text)
  if (value === undefined || typeof value !== "object") return text
  // Shell tools return {"stdout": ..., "stderr": ...}. Show the text.
  if (value && !Array.isArray(value)) {
    const record = value as Record<string, unknown>
    if (typeof record.stdout === "string") {
      const stderr = typeof record.stderr === "string" ? record.stderr : ""
      const code = record.exit_code
      return [
        record.stdout.trimEnd(),
        stderr.trimEnd(),
        typeof code === "number" && code !== 0
          ? i18n.t("activity.exitCode", { code })
          : "",
      ]
        .filter(Boolean)
        .join("\n")
    }
  }
  return JSON.stringify(value, null, 2)
}

/** A summary like "Thought, used 3 tools". */
export function activitySummary(items: ChatMessage[]): string {
  const tools = items.filter((m) => m.role === "tool").length
  const thought = items.some((m) => m.role === "reasoning")
  if (thought && tools > 0)
    return i18n.t("activity.thoughtUsedTools", { count: tools })
  if (thought) return i18n.t("activity.thought")
  return i18n.t("activity.usedTools", { count: tools })
}

function Row({
  icon,
  title,
  detail,
  open,
  children,
}: {
  icon: React.ReactNode
  title: React.ReactNode
  detail?: string
  open?: boolean
  children?: React.ReactNode
}) {
  return (
    <details className="group/row" open={open}>
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-md py-0.5 text-sm text-muted-foreground select-none hover:text-foreground [&::-webkit-details-marker]:hidden">
        <span className="flex size-4 shrink-0 items-center justify-center [&_svg]:size-3.5">
          {icon}
        </span>
        <span className="shrink-0 font-medium">{title}</span>
        {detail && (
          <span className="min-w-0 truncate font-mono text-xs">{detail}</span>
        )}
        <ChevronRightIcon className="size-3.5 shrink-0 transition-transform group-open/row:rotate-90" />
      </summary>
      <div className="mt-1 mb-2 ml-6 flex flex-col gap-2">{children}</div>
    </details>
  )
}

function Block({
  label,
  copyLabel,
  text,
}: {
  label: string
  copyLabel: string
  text: string
}) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between">
        <span className="text-xs text-muted-foreground">{label}</span>
        {text && <CopyButton text={text} label={copyLabel} />}
      </div>
      <pre className="max-h-64 overflow-auto rounded-md bg-muted px-3 py-2 font-mono text-xs break-all whitespace-pre-wrap">
        {text || t("activity.empty")}
      </pre>
    </div>
  )
}

/** One tool call. While it runs (no output yet), it shows a spinner. */
export function ToolCallRow({
  message,
  live = false,
}: {
  message: ChatMessage
  live?: boolean
}) {
  const { t } = useTranslation()
  const tool = message.tool
  if (!tool) return null
  const running = live && tool.output === null
  return (
    <Row
      icon={running ? <Spinner /> : <ToolIcon name={tool.name} />}
      title={toolLabel(tool.name)}
      detail={toolPreview(tool)}
    >
      <Block
        label={t("activity.input")}
        copyLabel={t("activity.copyInput")}
        text={pretty(tool.input)}
      />
      {tool.output !== null ? (
        <Block
          label={t("activity.output")}
          copyLabel={t("activity.copyOutput")}
          text={pretty(tool.output)}
        />
      ) : (
        <span className="text-xs text-muted-foreground">
          {running ? t("activity.running") : t("activity.noOutput")}
        </span>
      )}
    </Row>
  )
}

/** The agent's thinking. Open while it is being written. */
export function ReasoningRow({
  text,
  live = false,
}: {
  text: string
  live?: boolean
}) {
  const { t } = useTranslation()
  return (
    <Row
      icon={live ? <Spinner /> : <BrainIcon />}
      title={live ? t("activity.thinking") : t("activity.thought")}
      open={live || undefined}
    >
      <p className="text-sm whitespace-pre-wrap text-muted-foreground">
        {text}
      </p>
    </Row>
  )
}

function ActivityRow({
  message,
  live,
}: {
  message: ChatMessage
  live: boolean
}) {
  if (message.role === "reasoning") return <ReasoningRow text={message.text} />
  return <ToolCallRow message={message} live={live} />
}

/**
 * Thinking and tool calls in a row. `live` is for the turn that is going
 * on: then all rows show. Otherwise they fold into one line.
 */
export function ActivityGroup({
  items,
  live = false,
}: {
  items: ChatMessage[]
  live?: boolean
}) {
  // Draw again when the language changes.
  useTranslation()
  const rows = items.map((message) => (
    <ActivityRow key={message.id} message={message} live={live} />
  ))
  if (live) {
    return (
      <div className="flex flex-col gap-0.5" data-testid="activity-live">
        {rows}
      </div>
    )
  }
  return (
    <details className="group/activity" data-testid="activity">
      <summary className="flex cursor-pointer list-none items-center gap-2 py-0.5 text-sm text-muted-foreground select-none hover:text-foreground [&::-webkit-details-marker]:hidden">
        <CheckIcon className="size-3.5 shrink-0" />
        <span>{activitySummary(items)}</span>
        <ChevronRightIcon
          className={cn(
            "size-3.5 shrink-0 transition-transform",
            "group-open/activity:rotate-90"
          )}
        />
      </summary>
      <div className="mt-1 ml-1.5 flex flex-col gap-0.5 border-l pl-3">
        {rows}
      </div>
    </details>
  )
}
