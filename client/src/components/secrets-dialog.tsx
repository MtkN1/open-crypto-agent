import { Trash2Icon } from "lucide-react"
import * as React from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Spinner } from "@/components/ui/spinner"
import { deleteSecret, listSecrets, saveSecret, type Secret } from "@/lib/api"

const NAME_PATTERN = /^[a-z0-9][a-z0-9-]{0,62}$/

/**
 * Save the secrets that agents and bots use, like exchange API keys.
 * The values are never shown again. To change one, save it with the same name.
 */
export function SecretsDialog({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Secrets</DialogTitle>
          <DialogDescription>
            API keys and wallet keys for agents and bots. Agents use them by
            name. Values are never shown again. To change one, save it again
            with the same name.
          </DialogDescription>
        </DialogHeader>
        {open && <SecretsBody />}
      </DialogContent>
    </Dialog>
  )
}

function SecretsBody() {
  // `undefined` while loading.
  const [secrets, setSecrets] = React.useState<Secret[]>()
  const [error, setError] = React.useState<string | null>(null)
  const [deleting, setDeleting] = React.useState<string | null>(null)

  React.useEffect(() => {
    listSecrets()
      .then(setSecrets)
      .catch((e: Error) => setError(e.message))
  }, [])

  function onSaved(saved: Secret) {
    setSecrets((list) =>
      [...(list ?? []).filter((s) => s.name !== saved.name), saved].sort(
        (a, b) => a.name.localeCompare(b.name)
      )
    )
  }

  async function remove(name: string) {
    setDeleting(name)
    setError(null)
    try {
      await deleteSecret(name)
      setSecrets((list) => list?.filter((s) => s.name !== name))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setDeleting(null)
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex max-h-60 flex-col gap-1 overflow-y-auto">
        {secrets === undefined && !error && (
          <div className="flex justify-center py-2">
            <Spinner />
          </div>
        )}
        {secrets?.length === 0 && (
          <p className="text-sm text-muted-foreground">No secrets yet.</p>
        )}
        {secrets?.map((secret) => (
          <div
            key={secret.name}
            className="flex items-center gap-2 rounded-md border px-3 py-2 text-sm"
          >
            <div className="flex min-w-0 flex-1 flex-col">
              <span className="truncate font-mono">{secret.name}</span>
              {secret.note && (
                <span className="truncate text-xs text-muted-foreground">
                  {secret.note}
                </span>
              )}
            </div>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={`Delete ${secret.name}`}
              disabled={deleting === secret.name}
              onClick={() => remove(secret.name)}
            >
              {deleting === secret.name ? <Spinner /> : <Trash2Icon />}
            </Button>
          </div>
        ))}
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <SecretForm onSaved={onSaved} />
    </div>
  )
}

function SecretForm({ onSaved }: { onSaved: (secret: Secret) => void }) {
  const [name, setName] = React.useState("")
  const [value, setValue] = React.useState("")
  const [note, setNote] = React.useState("")
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const trimmed = name.trim()
  const nameOk = NAME_PATTERN.test(trimmed)

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError(null)
    try {
      onSaved(await saveSecret(trimmed, value, note.trim()))
      setName("")
      setValue("")
      setNote("")
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-3 border-t pt-4">
      <div className="flex flex-col gap-2">
        <Label htmlFor="secret-name">Name</Label>
        <Input
          id="secret-name"
          placeholder="binance-main"
          autoComplete="off"
          value={name}
          onChange={(e) => setName(e.target.value)}
          aria-invalid={trimmed !== "" && !nameOk}
        />
        {trimmed !== "" && !nameOk && (
          <p className="text-xs text-destructive">
            Use lowercase letters, digits, and dashes.
          </p>
        )}
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="secret-value">Value</Label>
        <Input
          id="secret-value"
          type="password"
          autoComplete="new-password"
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="secret-note">Note (optional)</Label>
        <Input
          id="secret-note"
          placeholder="Binance API key, trade only, no withdrawals"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <Button type="submit" disabled={saving || !nameOk || value === ""}>
        {saving && <Spinner />}
        Save secret
      </Button>
    </form>
  )
}
