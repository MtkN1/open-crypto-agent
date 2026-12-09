import * as React from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import {
  createCoordinator,
  listHarnesses,
  listModels,
  type Coordinator,
  type Harness,
  type Model,
} from "@/lib/api"

const DEFAULT_MODEL = "__default__"

const STATUS_TEXT: Record<string, string> = {
  ready: "ready",
  "needs-auth": "needs sign-in",
  "binary-missing": "not installed",
  unavailable: "not available",
}

export function CreateCoordinatorDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated: (coordinator: Coordinator) => void
}) {
  const [harnesses, setHarnesses] = React.useState<Harness[] | null>(null)
  const [harness, setHarness] = React.useState<string>("")
  const [models, setModels] = React.useState<Model[]>([])
  const [model, setModel] = React.useState<string>(DEFAULT_MODEL)
  const [creating, setCreating] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  // Load the harnesses each time the dialog opens, so the status is fresh.
  React.useEffect(() => {
    if (!open) return
    let active = true
    listHarnesses()
      .then((list) => {
        if (!active) return
        setError(null)
        setHarnesses(list)
        // Start with a harness that works, or one that only needs sign-in.
        const first =
          list.find((h) => h.status === "ready") ??
          list.find((h) => h.status === "needs-auth") ??
          list[0]
        setHarness((current) => current || first?.id || "")
      })
      .catch((e: Error) => active && setError(e.message))
    return () => {
      active = false
    }
  }, [open])

  React.useEffect(() => {
    if (!harness) return
    let active = true
    listModels(harness)
      .then((list) => {
        if (!active) return
        setModels(list)
        setModel(DEFAULT_MODEL)
      })
      .catch(() => active && setModels([]))
    return () => {
      active = false
    }
  }, [harness])

  async function create(event: React.FormEvent) {
    event.preventDefault()
    setCreating(true)
    setError(null)
    try {
      onCreated(
        await createCoordinator(harness, model === DEFAULT_MODEL ? null : model)
      )
      onOpenChange(false)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setCreating(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <form onSubmit={create} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Create the coordinator</DialogTitle>
            <DialogDescription>
              Pick the harness the coordinator runs on. You can change the model
              later, but not the harness.
            </DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-2">
            <Label htmlFor="harness">Harness</Label>
            <Select
              value={harness}
              onValueChange={setHarness}
              disabled={!harnesses}
            >
              <SelectTrigger id="harness" className="w-full">
                <SelectValue placeholder="Loading..." />
              </SelectTrigger>
              <SelectContent>
                {harnesses?.map((h) => (
                  <SelectItem key={h.id} value={h.id}>
                    {h.id}
                    <span className="text-muted-foreground">
                      {STATUS_TEXT[h.status] ?? h.status}
                    </span>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="model">Model</Label>
            <Select value={model} onValueChange={setModel} disabled={!harness}>
              <SelectTrigger id="model" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={DEFAULT_MODEL}>Harness default</SelectItem>
                {models.map((m) => (
                  <SelectItem key={m.id} value={m.id}>
                    {m.name}
                    <span className="text-muted-foreground">{m.id}</span>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="submit" disabled={!harness || creating}>
              {creating && <Spinner />}
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
