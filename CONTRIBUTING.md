# Contributing to Dotrys

Requirements: Python 3.11+, `uv`, Node.js 22+, and FFmpeg for media merging/conversion.

```sh
npm ci
npm run build
uv sync --locked --extra dev
npm run lint
npm run typecheck
uv run ruff check .
uv run pytest
uv run dotrys
```

The Python service serves the built shadcn/ui renderer at `http://127.0.0.1:8765`.
Run the Electron shell from another terminal with `npm run electron`, or use
`npm run dev` plus `npm run electron:dev` for renderer hot reload. Deterministic
Python tests use a local HTTP fixture and generate a one-second video with
FFmpeg; they do not fetch third-party content.

```sh
uv run playwright install chromium
uv run pytest tests/browser_smoke.py -v
# Or use a system browser:
DOTRYS_TEST_BROWSER=/usr/bin/chromium uv run pytest tests/browser_smoke.py -v
```

Browser tests start isolated application servers, data directories and HTTP
fixtures. Screenshots/traces are written under `test-results/` (ignored).

Use test-first changes. New transfer behavior should have fixture-backed
success/failure tests. Do not add raw yt-dlp flags to the API: expose a bounded,
validated option. Follow the focused modules in `dotrys/`; browser assets have
no build step or external JavaScript/font dependencies.

Explain behavior changes, security implications, platform assumptions and exact
verification commands in pull requests. Do not commit generated downloads,
cookie files, queue databases, `.code-review-graph/`, test artifacts or venvs.

Standalone desktop packages are built by `.github/workflows/release.yml`. To
build locally, run `npm run dist:linux`, `npm run dist:win`, or `npm run dist:mac`
after building the renderer; the bundled engine is produced with PyInstaller
from `packaging/dotrys-backend.spec`.
