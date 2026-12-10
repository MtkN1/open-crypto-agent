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
  /** Also the key of its label: `shortcuts.<id>` in client/src/locales/. */
  id: HotkeyId
  group: "general" | "chat"
  /** The keys to show, one string per key. */
  keys: string[]
}

export const HOTKEYS: Hotkey[] = [
  {
    id: "newAgent",
    group: "general",
    keys: [MOD, "Shift", "O"],
  },
  {
    id: "shortcuts",
    group: "general",
    keys: [MOD, "/"],
  },
  {
    id: "focusInput",
    group: "general",
    keys: [MOD, "Shift", "L"],
  },
  {
    id: "goToAgent",
    group: "general",
    keys: [MOD, ALT, "1–9"],
  },
  {
    id: "toggleSidebar",
    group: "general",
    keys: [MOD, ALT, "["],
  },
  { id: "send", group: "chat", keys: ["Enter"] },
  {
    id: "newLine",
    group: "chat",
    keys: ["Shift", "Enter"],
  },
  { id: "stop", group: "chat", keys: ["Esc"] },
  {
    id: "lastMessage",
    group: "chat",
    keys: ["↑"],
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
