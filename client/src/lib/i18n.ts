// The language of the app's own text (menus, buttons, dialogs).
// The chat itself is not translated: agents answer in the person's
// language on their own (see agents/coordinator/ONBOARDING.md).
//
// The text lives in client/src/locales/, one file per language. English is
// the source and the fallback.
import i18n from "i18next"
import { initReactI18next } from "react-i18next"

import de from "@/locales/de"
import en, { type Messages } from "@/locales/en"
import es from "@/locales/es"
import fr from "@/locales/fr"
import it from "@/locales/it"
import ja from "@/locales/ja"
import ko from "@/locales/ko"
import zhHans from "@/locales/zh-Hans"

declare module "i18next" {
  interface CustomTypeOptions {
    resources: { translation: Messages }
  }
}

/** The languages of the app, with their names in their own language. */
export const LANGUAGES = [
  { code: "en", name: "English", messages: en },
  { code: "ja", name: "日本語", messages: ja },
  { code: "fr", name: "Français", messages: fr },
  { code: "it", name: "Italiano", messages: it },
  { code: "de", name: "Deutsch", messages: de },
  { code: "es", name: "Español", messages: es },
  { code: "zh-Hans", name: "简体中文", messages: zhHans },
  { code: "ko", name: "한국어", messages: ko },
] as const satisfies readonly {
  code: string
  name: string
  messages: Messages
}[]

export type LanguageCode = (typeof LANGUAGES)[number]["code"]

/** The value for "follow the browser". */
export const AUTO = "auto"

const STORAGE_KEY = "oca.language"

/** Our language for a BCP 47 tag like "ja-JP" or "zh-TW", or `null`. */
export function matchLanguage(tag: string): LanguageCode | null {
  const lower = tag.toLowerCase()
  // All Chinese goes to Simplified Chinese, the only Chinese we have.
  if (lower === "zh" || lower.startsWith("zh-")) return "zh-Hans"
  const base = lower.split("-")[0]
  return LANGUAGES.find((l) => l.code === base)?.code ?? null
}

/** The language the person picked in the app, or `null` for the browser's. */
export function pickedLanguage(): LanguageCode | null {
  try {
    const value = localStorage.getItem(STORAGE_KEY)
    return value ? matchLanguage(value) : null
  } catch {
    return null
  }
}

/** The first browser language we have, or English. */
function browserLanguage(): LanguageCode {
  const tags =
    typeof navigator === "undefined"
      ? []
      : navigator.languages?.length
        ? navigator.languages
        : [navigator.language]
  for (const tag of tags) {
    const code = matchLanguage(tag)
    if (code) return code
  }
  return "en"
}

/** Pick a language, or `AUTO` to follow the browser. Kept across reloads. */
export function setLanguage(value: LanguageCode | typeof AUTO) {
  try {
    if (value === AUTO) localStorage.removeItem(STORAGE_KEY)
    else localStorage.setItem(STORAGE_KEY, value)
  } catch {
    // Private mode or full storage. Use it for this page only.
  }
  void i18n.changeLanguage(value === AUTO ? browserLanguage() : value)
}

/**
 * The language to tell a new agent, for onboarding. The one the person
 * picked in the app, else the browser's own tag (like "pt-BR"), even when
 * the app has no text in that language: the agent can still speak it.
 */
export function agentLanguage(): string {
  return pickedLanguage() ?? navigator.language
}

void i18n.use(initReactI18next).init({
  resources: Object.fromEntries(
    LANGUAGES.map((l) => [l.code, { translation: l.messages }])
  ),
  lng: pickedLanguage() ?? browserLanguage(),
  fallbackLng: "en",
  interpolation: {
    // React escapes the text already.
    escapeValue: false,
  },
  returnNull: false,
})

function setHtmlLang(code: string) {
  document.documentElement.lang = code
}

setHtmlLang(i18n.language)
i18n.on("languageChanged", setHtmlLang)

export default i18n
