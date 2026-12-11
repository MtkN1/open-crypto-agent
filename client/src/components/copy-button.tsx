import * as React from "react"
import { CheckIcon, CopyIcon } from "lucide-react"
import { useTranslation } from "react-i18next"

import { Button } from "@/components/ui/button"

/** Copy `text`. A check mark shows for a moment after it worked. */
export function CopyButton({
  text,
  label,
}: {
  text: string
  /** What the button copies, for its name. For example "Copy the output". */
  label?: string
}) {
  const { t } = useTranslation()
  const [copied, setCopied] = React.useState(false)
  React.useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(false), 1500)
    return () => window.clearTimeout(timer)
  }, [copied])
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <Button
      variant="ghost"
      size="icon-xs"
      aria-label={copied ? t("common.copied") : (label ?? t("common.copy"))}
      title={copied ? t("common.copied") : (label ?? t("common.copy"))}
      onClick={() => void copy()}
    >
      {copied ? <CheckIcon /> : <CopyIcon />}
    </Button>
  )
}
