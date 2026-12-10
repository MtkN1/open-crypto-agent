import * as React from "react"

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Spinner } from "@/components/ui/spinner"
import { deleteAgent, updateAgent, type Agent } from "@/lib/api"

/** Rename `agent`. Closed when `agent` is `null`. */
export function RenameAgentDialog({
  agent,
  onClose,
  onRenamed,
}: {
  agent: Agent | null
  onClose: () => void
  onRenamed: (agent: Agent) => void
}) {
  return (
    <Dialog open={agent !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        {agent && (
          // A new form for each agent, so it starts with its name.
          <RenameForm
            key={agent.id}
            agent={agent}
            onRenamed={(renamed) => {
              onRenamed(renamed)
              onClose()
            }}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}

function RenameForm({
  agent,
  onRenamed,
}: {
  agent: Agent
  onRenamed: (agent: Agent) => void
}) {
  const [name, setName] = React.useState(agent.name)
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError(null)
    try {
      onRenamed(await updateAgent(agent.id, { name: name.trim() }))
    } catch (e) {
      setError((e as Error).message)
      setSaving(false)
    }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>Rename agent</DialogTitle>
      </DialogHeader>
      <div className="flex flex-col gap-2">
        <Label htmlFor="rename">Name</Label>
        <Input
          id="rename"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={100}
          autoFocus
        />
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      <DialogFooter>
        <DialogClose asChild>
          <Button type="button" variant="outline">
            Cancel
          </Button>
        </DialogClose>
        <Button type="submit" disabled={!name.trim() || saving}>
          {saving && <Spinner />}
          Save
        </Button>
      </DialogFooter>
    </form>
  )
}

/** Ask, then delete `agent`. Closed when `agent` is `null`. */
export function DeleteAgentDialog({
  agent,
  onClose,
  onDeleted,
}: {
  agent: Agent | null
  onClose: () => void
  onDeleted: (agent: Agent) => void
}) {
  const [deleting, setDeleting] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function remove(event: React.MouseEvent) {
    // Keep the dialog open until the delete is done.
    event.preventDefault()
    if (!agent) return
    setDeleting(true)
    setError(null)
    try {
      await deleteAgent(agent.id)
      onDeleted(agent)
      onClose()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <AlertDialog
      open={agent !== null}
      onOpenChange={(open) => {
        if (open) return
        setError(null)
        onClose()
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete “{agent?.name}”?</AlertDialogTitle>
          <AlertDialogDescription>
            This deletes the agent and its whole chat for good. You cannot undo
            it.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {error && <p className="text-sm text-destructive">{error}</p>}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={deleting}>Cancel</AlertDialogCancel>
          <AlertDialogAction
            variant="destructive"
            onClick={remove}
            disabled={deleting}
          >
            {deleting && <Spinner />}
            Delete
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
