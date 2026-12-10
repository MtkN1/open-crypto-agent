import { useTranslation } from "react-i18next"

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { HOTKEYS, type Hotkey } from "@/lib/hotkeys"

const GROUPS: Hotkey["group"][] = ["general", "chat"]

/** The list of keyboard shortcuts. Opens with Ctrl+/. */
export function ShortcutsDialog({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const { t } = useTranslation()
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{t("shortcuts.title")}</DialogTitle>
          <DialogDescription>{t("shortcuts.description")}</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-4">
          {GROUPS.map((group) => (
            <section key={group} className="flex flex-col gap-1.5">
              <h3 className="text-xs font-medium text-muted-foreground">
                {group === "general"
                  ? t("shortcuts.groupGeneral")
                  : t("shortcuts.groupChat")}
              </h3>
              <dl className="flex flex-col gap-1.5">
                {HOTKEYS.filter((h) => h.group === group).map((hotkey) => (
                  <div
                    key={hotkey.id}
                    className="flex items-center justify-between gap-4 text-sm"
                  >
                    <dt>{t(`shortcuts.${hotkey.id}`)}</dt>
                    <dd className="flex shrink-0 gap-1">
                      {hotkey.keys.map((key) => (
                        <kbd
                          key={key}
                          className="min-w-6 rounded border bg-muted px-1.5 py-0.5 text-center font-sans text-xs text-muted-foreground"
                        >
                          {key}
                        </kbd>
                      ))}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  )
}
