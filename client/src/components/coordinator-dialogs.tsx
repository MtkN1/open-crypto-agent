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
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Spinner } from "@/components/ui/spinner"
import {
  deleteCoordinator,
  updateCoordinator,
  type Coordinator,
} from "@/lib/api"

/** Rename `coordinator`. Closed when `coordinator` is `null`. */
export function RenameCoordinatorDialog({
  coordinator,
  onClose,
  onRenamed,
}: {
  coordinator: Coordinator | null
  onClose: () => void
  onRenamed: (coordinator: Coordinator) => void
}) {
  return (
    <Dialog open={coordinator !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        {coordinator && (
          // A new form for each coordinator, so it starts with its name.
          <RenameForm
            key={coordinator.id}
            coordinator={coordinator}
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
  coordinator,
  onRenamed,
}: {
  coordinator: Coordinator
  onRenamed: (coordinator: Coordinator) => void
}) {
  const [name, setName] = React.useState(coordinator.name)
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError(null)
    try {
      onRenamed(await updateCoordinator(coordinator.id, { name: name.trim() }))
    } catch (e) {
      setError((e as Error).message)
      setSaving(false)
    }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>Rename coordinator</DialogTitle>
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
        <Button type="submit" disabled={!name.trim() || saving}>
          {saving && <Spinner />}
          Save
        </Button>
      </DialogFooter>
    </form>
  )
}

/** Ask, then delete `coordinator`. Closed when `coordinator` is `null`. */
export function DeleteCoordinatorDialog({
  coordinator,
  onClose,
  onDeleted,
}: {
  coordinator: Coordinator | null
  onClose: () => void
  onDeleted: (coordinator: Coordinator) => void
}) {
  const [deleting, setDeleting] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function remove(event: React.MouseEvent) {
    // Keep the dialog open until the delete is done.
    event.preventDefault()
    if (!coordinator) return
    setDeleting(true)
    setError(null)
    try {
      await deleteCoordinator(coordinator.id)
      onDeleted(coordinator)
      onClose()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <AlertDialog
      open={coordinator !== null}
      onOpenChange={(open) => {
        if (open) return
        setError(null)
        onClose()
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete “{coordinator?.name}”?</AlertDialogTitle>
          <AlertDialogDescription>
            This deletes the coordinator and its whole chat for good. You cannot
            undo it.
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
