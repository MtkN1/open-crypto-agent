import * as React from "react"

import { AppSidebar } from "@/components/app-sidebar"
import { ChatScreen } from "@/components/chat-screen"
import { CreateCoordinatorDialog } from "@/components/create-coordinator-dialog"
import { Spinner } from "@/components/ui/spinner"
import { getCoordinator, type Coordinator } from "@/lib/api"

export function App() {
  // `undefined` while loading, `null` when there is no coordinator yet.
  const [coordinator, setCoordinator] = React.useState<
    Coordinator | null | undefined
  >(undefined)
  const [loadError, setLoadError] = React.useState<string | null>(null)
  const [creating, setCreating] = React.useState(false)

  React.useEffect(() => {
    getCoordinator()
      .then(setCoordinator)
      .catch((e: Error) => setLoadError(e.message))
  }, [])

  const openCreate = () => setCreating(true)

  let main: React.ReactNode
  if (loadError) {
    main = (
      <div className="flex flex-1 items-center justify-center p-6 text-sm text-destructive">
        Could not reach the app server: {loadError}
      </div>
    )
  } else if (coordinator === undefined) {
    main = (
      <div className="flex flex-1 items-center justify-center">
        <Spinner />
      </div>
    )
  } else {
    main = (
      <ChatScreen
        // Start a new chat screen (and stream) when the coordinator is created.
        key={coordinator?.session_id ?? "none"}
        coordinator={coordinator}
        onChange={setCoordinator}
        onCreate={openCreate}
      />
    )
  }

  return (
    <div className="flex h-svh">
      <AppSidebar
        coordinator={coordinator}
        failed={loadError !== null}
        onCreate={openCreate}
      />
      <main className="flex min-w-0 flex-1 flex-col">{main}</main>
      <CreateCoordinatorDialog
        open={creating}
        onOpenChange={setCreating}
        onCreated={setCoordinator}
      />
    </div>
  )
}

export default App
