// Keyboard shortcuts. They follow the Omnigent web UI, which mostly
// matches ChatGPT and Claude.ai. The key handlers and the shortcuts
// dialog both use this list, so they always agree.

/** True on Apple devices, where Cmd takes the place of Ctrl. */
export const IS_MAC =
  typeof navigator !== "undefined" &&
  /Mac|iPhone|iPad|iPod/.test(navigator.userAgent)

/** "Ctrl", or "⌘" on a Mac. */
export const MOD = IS_MAC ? "⌘" : "Ctrl"

/** "Alt", or "⌥" on a Mac. */
const ALT = IS_MAC ? "⌥" : "Alt"

/** Ctrl (Cmd on a Mac) is down, and no other modifier unless asked. */
function mod(event: KeyboardEvent, { shift = false, alt = false } = {}) {
  const ctrl = IS_MAC ? event.metaKey && !event.ctrlKey : event.ctrlKey
  return (
    ctrl &&
    (IS_MAC || !event.metaKey) &&
    event.shiftKey === shift &&
    event.altKey === alt
  )
}

export type HotkeyId =
  | "newAgent"
  | "shortcuts"
  | "focusInput"
  | "goToAgent"
  | "toggleSidebar"
  | "send"
  | "newLine"
  | "stop"
  | "lastMessage"

export type Hotkey = {
  id: HotkeyId
  group: "General" | "In chat"
  /** The keys to show, one string per key. */
  keys: string[]
  label: string
}

export const HOTKEYS: Hotkey[] = [
  {
    id: "newAgent",
    group: "General",
    keys: [MOD, "Shift", "O"],
    label: "New agent",
  },
  {
    id: "shortcuts",
    group: "General",
    keys: [MOD, "/"],
    label: "Keyboard shortcuts",
  },
  {
    id: "focusInput",
    group: "General",
    keys: [MOD, "Shift", "L"],
    label: "Go to the message box",
  },
  {
    id: "goToAgent",
    group: "General",
    keys: [MOD, ALT, "1–9"],
    label: "Open the agent at that place in the sidebar",
  },
  {
    id: "toggleSidebar",
    group: "General",
    keys: [MOD, ALT, "["],
    label: "Hide or show the sidebar",
  },
  { id: "send", group: "In chat", keys: ["Enter"], label: "Send" },
  {
    id: "newLine",
    group: "In chat",
    keys: ["Shift", "Enter"],
    label: "New line",
  },
  { id: "stop", group: "In chat", keys: ["Esc"], label: "Stop the agent" },
  {
    id: "lastMessage",
    group: "In chat",
    keys: ["↑"],
    label: "Bring back your last message (empty box)",
  },
]

/** For a title, like "Ctrl+Shift+O". */
export function hotkeyLabel(id: HotkeyId): string {
  const hotkey = HOTKEYS.find((h) => h.id === id)
  return hotkey ? hotkey.keys.join("+") : ""
}

/**
 * The shortcut that `event` presses, or `null`. For "goToAgent", `index`
 * is the place in the sidebar, from 0. Only the shortcuts that work
 * anywhere are here. The chat input handles the "In chat" keys itself.
 */
export function matchHotkey(
  event: KeyboardEvent
): { id: HotkeyId; index?: number } | null {
  if (event.isComposing || event.repeat) return null
  // Use `code` with Alt, because Alt changes `key` on a Mac.
  if (mod(event, { shift: true }) && event.code === "KeyO")
    return { id: "newAgent" }
  if (mod(event) && (event.key === "/" || event.code === "Slash"))
    return { id: "shortcuts" }
  if (mod(event, { shift: true }) && event.code === "KeyL")
    return { id: "focusInput" }
  if (mod(event, { alt: true })) {
    const digit = /^Digit([1-9])$/.exec(event.code)
    if (digit) return { id: "goToAgent", index: Number(digit[1]) - 1 }
    if (event.code === "BracketLeft") return { id: "toggleSidebar" }
  }
  return null
}
