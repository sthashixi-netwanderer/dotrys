import * as React from "react"
import { Link2 } from "lucide-react"

import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from "@/components/ui/input-group"
import { Kbd } from "@/components/ui/kbd"

export function QuickAdd({ onAdd }: { onAdd: (url: string) => void }) {
  const [value, setValue] = React.useState("")
  return (
    <form
      className="flex items-center"
      onSubmit={(event) => {
        event.preventDefault()
        if (!value.trim()) return
        onAdd(value.trim())
        setValue("")
      }}
    >
      <InputGroup className="h-12 rounded-xl border-border bg-card pr-1.5 pl-1 shadow-[0_1px_2px_rgba(20,30,16,0.03)]">
        <InputGroupAddon className="pl-3 text-muted-foreground">
          <Link2 />
        </InputGroupAddon>
        <InputGroupInput
          value={value}
          onChange={(event) => setValue(event.target.value)}
          placeholder="Paste a link from anywhere. We’ll take it from here."
          aria-label="Paste a download URL"
          spellCheck={false}
          autoComplete="off"
          inputMode="url"
        />
        <InputGroupAddon align="inline-end" className="hidden gap-2 sm:flex">
          <span className="text-[0.5625rem] font-semibold tracking-[0.14em] text-muted-foreground/70 uppercase">
            Video · playlist · file
          </span>
          <Kbd>↵</Kbd>
        </InputGroupAddon>
        <InputGroupButton type="submit" variant="secondary" size="sm" className="mr-1 h-8">
          Add link
        </InputGroupButton>
      </InputGroup>
    </form>
  )
}
