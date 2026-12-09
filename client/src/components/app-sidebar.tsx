import { MessageSquareIcon, PlusIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import type { Coordinator } from "@/lib/api"

/** The left pane. `coordinator` is `undefined` while it loads. */
export function AppSidebar({
  coordinator,
  failed = false,
  onCreate,
}: {
  coordinator: Coordinator | null | undefined
  failed?: boolean
  onCreate: () => void
}) {
  return (
    <aside className="hidden w-64 shrink-0 flex-col border-r bg-sidebar text-sidebar-foreground md:flex">
      <div className="px-4 py-3 font-semibold">Open Crypto Agent</div>
      <nav className="flex flex-col gap-1 px-2">
        <p className="px-2 py-1 text-xs font-medium text-muted-foreground">
          Chats
        </p>
        {coordinator === undefined && !failed && (
          <div className="flex justify-center py-2">
            <Spinner />
          </div>
        )}
        {coordinator === null && (
          <Button variant="ghost" className="justify-start" onClick={onCreate}>
            <PlusIcon />
            Create coordinator
          </Button>
        )}
        {coordinator && (
          <div
            className="flex items-center gap-2 rounded-md bg-sidebar-accent px-2 py-1.5 text-sm text-sidebar-accent-foreground"
            aria-current="page"
          >
            <MessageSquareIcon className="size-4 shrink-0" />
            <span className="truncate">Coordinator</span>
            <span className="ml-auto truncate text-xs text-muted-foreground">
              {coordinator.harness}
            </span>
          </div>
        )}
      </nav>
    </aside>
  )
}
