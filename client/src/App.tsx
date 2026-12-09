import * as React from "react"

import { AppSidebar } from "@/components/app-sidebar"
import { ChatScreen } from "@/components/chat-screen"
import { CreateCoordinatorDialog } from "@/components/create-coordinator-dialog"
import {
  DeleteCoordinatorDialog,
  RenameCoordinatorDialog,
} from "@/components/coordinator-dialogs"
import { Spinner } from "@/components/ui/spinner"
import { getCoordinator, listCoordinators, type Coordinator } from "@/lib/api"

/** The coordinator id in the URL (`/c/<id>`), or `null`. */
function idFromPath(): string | null {
  const match = /^\/c\/([^/]+)/.exec(window.location.pathname)
  return match ? decodeURIComponent(match[1]) : null
}

function useSelectedId(): [string | null, (id: string | null) => void] {
  const [id, setId] = React.useState(idFromPath)
  React.useEffect(() => {
    const onPop = () => setId(idFromPath())
    window.addEventListener("popstate", onPop)
    return () => window.removeEventListener("popstate", onPop)
  }, [])
  const select = React.useCallback((next: string | null) => {
    const path = next ? `/c/${encodeURIComponent(next)}` : "/"
    if (window.location.pathname !== path)
      window.history.pushState({}, "", path)
    setId(next)
  }, [])
  return [id, select]
}

/** Put `coordinator` in the list, in place of the one with the same id. */
function replaceIn(list: Coordinator[], coordinator: Coordinator) {
  return list.map((c) => (c.id === coordinator.id ? coordinator : c))
}

export function App() {
  // `undefined` while loading.
  const [coordinators, setCoordinators] = React.useState<Coordinator[]>()
  const [loadError, setLoadError] = React.useState<string | null>(null)
  const [urlId, select] = useSelectedId()
  // The selected coordinator with its model. The list does not have it.
  const [current, setCurrent] = React.useState<Coordinator | null>(null)
  const [creating, setCreating] = React.useState(false)
  const [renaming, setRenaming] = React.useState<Coordinator | null>(null)
  const [deleting, setDeleting] = React.useState<Coordinator | null>(null)

  React.useEffect(() => {
    listCoordinators()
      .then(setCoordinators)
      .catch((e: Error) => setLoadError(e.message))
  }, [])

  // Show the coordinator in the URL. Without one, or when it is gone,
  // show the newest one.
  const selectedId =
    coordinators?.find((c) => c.id === urlId)?.id ??
    coordinators?.[0]?.id ??
    null

  React.useEffect(() => {
    if (selectedId === null) return
    let active = true
    getCoordinator(selectedId)
      .then((coordinator) => active && setCurrent(coordinator))
      .catch((e: Error) => active && setLoadError(e.message))
    return () => {
      active = false
    }
  }, [selectedId])

  function onCreated(coordinator: Coordinator) {
    setCoordinators((list) => [coordinator, ...(list ?? [])])
    setCurrent(coordinator)
    select(coordinator.id)
  }

  function onChanged(coordinator: Coordinator) {
    setCoordinators((list) => list && replaceIn(list, coordinator))
    setCurrent((c) => (c?.id === coordinator.id ? coordinator : c))
  }

  function onDeleted(coordinator: Coordinator) {
    setCoordinators((list) => list?.filter((c) => c.id !== coordinator.id))
    if (coordinator.id === selectedId) select(null)
  }

  const openCreate = () => setCreating(true)

  let main: React.ReactNode
  if (loadError) {
    main = (
      <div className="flex flex-1 items-center justify-center p-6 text-sm text-destructive">
        Could not reach the app server: {loadError}
      </div>
    )
  } else if (
    coordinators === undefined ||
    (selectedId !== null && current?.id !== selectedId)
  ) {
    main = (
      <div className="flex flex-1 items-center justify-center">
        <Spinner />
      </div>
    )
  } else {
    main = (
      <ChatScreen
        // A new chat screen (and stream) for each coordinator.
        key={selectedId ?? "none"}
        coordinator={selectedId === null ? null : current}
        onChange={onChanged}
        onCreate={openCreate}
      />
    )
  }

  return (
    <div className="flex h-svh">
      <AppSidebar
        coordinators={coordinators}
        selectedId={selectedId}
        failed={loadError !== null}
        onSelect={(coordinator) => select(coordinator.id)}
        onCreate={openCreate}
        onRename={setRenaming}
        onDelete={setDeleting}
      />
      <main className="flex min-w-0 flex-1 flex-col">{main}</main>
      <CreateCoordinatorDialog
        open={creating}
        onOpenChange={setCreating}
        onCreated={onCreated}
        takenNames={coordinators?.map((c) => c.name) ?? []}
      />
      <RenameCoordinatorDialog
        coordinator={renaming}
        onClose={() => setRenaming(null)}
        onRenamed={onChanged}
      />
      <DeleteCoordinatorDialog
        coordinator={deleting}
        onClose={() => setDeleting(null)}
        onDeleted={onDeleted}
      />
    </div>
  )
}

export default App
