import * as React from "react"
import type { LucideIcon } from "lucide-react"

import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandShortcut,
} from "@/components/ui/command"

export interface CommandAction {
  id: string
  group: string
  label: string
  icon: LucideIcon
  shortcut?: string
  onSelect: () => void
}

interface CommandPaletteProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  actions: CommandAction[]
}

export function CommandPalette({ open, onOpenChange, actions }: CommandPaletteProps) {
  const groups = React.useMemo(() => {
    const map = new Map<string, CommandAction[]>()
    for (const action of actions) {
      map.set(action.group, [...(map.get(action.group) ?? []), action])
    }
    return [...map.entries()]
  }, [actions])

  const run = (action: CommandAction) => {
    onOpenChange(false)
    action.onSelect()
  }

  return (
    <CommandDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Quick actions"
      description="Jump around Dotrys without leaving the keyboard."
    >
      <Command>
        <CommandInput placeholder="Search actions, views and settings…" />
        <CommandList>
          <CommandEmpty>Nothing matches that search.</CommandEmpty>
          {groups.map(([group, items]) => (
            <CommandGroup key={group} heading={group}>
              {items.map((action) => (
                <CommandItem key={action.id} value={`${group} ${action.label}`} onSelect={() => run(action)}>
                  <action.icon />
                  {action.label}
                  {action.shortcut ? <CommandShortcut>{action.shortcut}</CommandShortcut> : null}
                </CommandItem>
              ))}
            </CommandGroup>
          ))}
        </CommandList>
      </Command>
    </CommandDialog>
  )
}
