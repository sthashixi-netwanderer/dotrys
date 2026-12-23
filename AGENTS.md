# Dotrys project conventions

## UI

- Build screens from the shadcn/ui primitives in `src/components/ui/`. Do not
  hand-roll a primitive that the registry already provides (button, dialog,
  menu, field, progress, sidebar, command, empty state, toast, …).
- Install or inspect registry items through the shadcn MCP. All 61 `@shadcn`
  `ui` items are installed; new ones should come from the registry, not from
  copied ad-hoc markup. The audit checklist is in the shadcn MCP.
- Keep design values in CSS variables/theme tokens (`src/index.css`) and shared
  behavior in `src/lib/brand.ts`. Never duplicate status labels, colors, view
  lists or per-job actions across components, and never add demo queue data.
- The only branding source is the VectorCraft mark in `public/brand/` (source
  exports in `docs/assets/`). Reuse it rather than drawing another logo.
- Renderer code is `src/`; Electron main/preload is `electron/`. The Python
  engine is `dotrys/`. The renderer talks to the API through `src/lib/api.ts`.

## Verification

Before claiming a UI change is complete, run:

```sh
npm run lint
npm run typecheck
npm run build
uv run --extra dev pytest
uv run --extra dev pytest tests/browser_smoke.py -v
npm run electron:smoke
```

Inspect the generated screenshots in `test-results/` for layout regressions.
The browser suite must pass at both desktop and mobile widths.

## Download engine

- Preserve the local-only security model: loopback bind, Host/Origin checks,
  `X-Dotrys-Client` on writes, public-destination validation by default.
- Every transfer/resume/lifecycle fix needs a regression test that was watched
  failing before the fix.
- Do not add raw yt-dlp flags, shell commands, or arbitrary filesystem paths to
  the API. Expose bounded, validated product options instead.
