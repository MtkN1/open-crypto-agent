import * as React from "react"

import { ChatScreen } from "@/components/chat-screen"
import { SetupScreen } from "@/components/setup-screen"
import { Spinner } from "@/components/ui/spinner"
import { getCoordinator, type Coordinator } from "@/lib/api"

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "setup" }
  | { kind: "chat"; coordinator: Coordinator }

export function App() {
  const [state, setState] = React.useState<State>({ kind: "loading" })

  React.useEffect(() => {
    getCoordinator()
      .then((coordinator) =>
        setState(
          coordinator ? { kind: "chat", coordinator } : { kind: "setup" }
        )
      )
      .catch((e: Error) => setState({ kind: "error", message: e.message }))
  }, [])

  const showChat = (coordinator: Coordinator) =>
    setState({ kind: "chat", coordinator })

  switch (state.kind) {
    case "loading":
      return (
        <div className="flex min-h-svh items-center justify-center">
          <Spinner />
        </div>
      )
    case "error":
      return (
        <div className="flex min-h-svh items-center justify-center p-6 text-sm text-destructive">
          Could not reach the app server: {state.message}
        </div>
      )
    case "setup":
      return <SetupScreen onCreated={showChat} />
    case "chat":
      return <ChatScreen coordinator={state.coordinator} onChange={showChat} />
  }
}

export default App
