import { EllipsisIcon, PencilIcon, PlusIcon, Trash2Icon } from "lucide-react"

import { HarnessIcon } from "@/components/harness-icon"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Spinner } from "@/components/ui/spinner"
import type { Coordinator } from "@/lib/api"
import { harnessInfo } from "@/lib/harnesses"
import { cn } from "@/lib/utils"

/** The left pane. `coordinators` is `undefined` while it loads. */
export function AppSidebar({
  coordinators,
  selectedId,
  failed = false,
  onSelect,
  onCreate,
  onRename,
  onDelete,
}: {
  coordinators: Coordinator[] | undefined
  selectedId: string | null
  failed?: boolean
  onSelect: (coordinator: Coordinator) => void
  onCreate: () => void
  onRename: (coordinator: Coordinator) => void
  onDelete: (coordinator: Coordinator) => void
}) {
  return (
    <aside className="hidden w-64 shrink-0 flex-col border-r bg-sidebar text-sidebar-foreground md:flex">
      <div className="px-4 py-3 font-semibold">Open Crypto Agent</div>
      <div className="px-2">
        <Button
          variant="ghost"
          className="w-full justify-start"
          onClick={onCreate}
          disabled={failed}
        >
          <PlusIcon />
          New coordinator
        </Button>
      </div>
      <nav className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto px-2 pt-3 pb-2">
        <p className="px-2 py-1 text-xs font-medium text-muted-foreground">
          Coordinators
        </p>
        {coordinators === undefined && !failed && (
          <div className="flex justify-center py-2">
            <Spinner />
          </div>
        )}
        {coordinators?.length === 0 && (
          <p className="px-2 py-1 text-sm text-muted-foreground">None yet</p>
        )}
        {coordinators?.map((coordinator) => (
          <SidebarItem
            key={coordinator.id}
            coordinator={coordinator}
            selected={coordinator.id === selectedId}
            onSelect={onSelect}
            onRename={onRename}
            onDelete={onDelete}
          />
        ))}
      </nav>
    </aside>
  )
}

function SidebarItem({
  coordinator,
  selected,
  onSelect,
  onRename,
  onDelete,
}: {
  coordinator: Coordinator
  selected: boolean
  onSelect: (coordinator: Coordinator) => void
  onRename: (coordinator: Coordinator) => void
  onDelete: (coordinator: Coordinator) => void
}) {
  const harness = coordinator.harness
  return (
    <div
      className={cn(
        "group/item flex items-center rounded-md text-sm hover:bg-sidebar-accent",
        selected && "bg-sidebar-accent text-sidebar-accent-foreground"
      )}
    >
      <a
        href={`/c/${encodeURIComponent(coordinator.id)}`}
        aria-current={selected ? "page" : undefined}
        title={harness ? harnessInfo(harness).label : undefined}
        className="flex min-w-0 flex-1 items-center gap-2 py-1.5 pl-2"
        onClick={(event) => {
          // Let the browser open a new tab on Ctrl/Cmd+click.
          if (event.metaKey || event.ctrlKey || event.shiftKey) return
          event.preventDefault()
          onSelect(coordinator)
        }}
      >
        {harness ? (
          <HarnessIcon id={harness} className="size-4" />
        ) : (
          <span className="size-4 shrink-0" />
        )}
        <span className="truncate">{coordinator.name}</span>
      </a>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            variant="ghost"
            size="icon-sm"
            className="mr-0.5 shrink-0 opacity-0 group-hover/item:opacity-100 focus-visible:opacity-100 data-[state=open]:opacity-100"
            aria-label={`Actions for ${coordinator.name}`}
          >
            <EllipsisIcon />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start">
          <DropdownMenuItem onSelect={() => onRename(coordinator)}>
            <PencilIcon />
            Rename
          </DropdownMenuItem>
          <DropdownMenuItem
            variant="destructive"
            onSelect={() => onDelete(coordinator)}
          >
            <Trash2Icon />
            Delete
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}
