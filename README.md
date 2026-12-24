# Dotrys

**Your downloads, under control.** A local-first, open-source video downloader
and resumable HTTP/HTTPS download manager. Powered by [yt-dlp](https://github.com/yt-dlp/yt-dlp).

Dotrys is an Electron desktop app with a shadcn/ui renderer, backed by a local
Python service. It also runs as a plain browser dashboard when you don't need the
desktop shell. No hosted account, tracking scripts, external fonts, or cloud
database.

![Dotrys desktop interface](docs/screenshots/app.png)

## Standalone builds

GitHub Releases include standalone desktop apps with the Python engine bundled
inside them, so Python does not need to be installed on the destination machine:

- **Arch Linux:** `.pacman` package (`sudo pacman -U Dotrys-*.pacman`) and `.AppImage`
- **Debian / Ubuntu:** `.deb` package (`sudo apt install ./Dotrys-*.deb`)
- **Fedora / RHEL:** `.rpm` package (`sudo dnf install ./Dotrys-*.rpm`)
- **Windows:** NSIS installer (`.exe`); a desktop shortcut is created during
  install and is also ensured on the app's first run
- **macOS:** `.dmg` and `.zip` for Intel (x64) and Apple Silicon (arm64)

Release notes list the locked Python engine and desktop/renderer packages that
are bundled or used to build each release, including `yt-dlp`, `yt-dlp-ejs`,
FastAPI, uvicorn, Electron, React and the remaining project dependencies. FFmpeg
and a Node.js/Deno runtime remain optional external tools for merging, MP3
extraction and some yt-dlp extractors; Settings → Engine health reports whether
they are available.

## Quick start

Install **Python 3.11+**, [uv](https://docs.astral.sh/uv/), **Node.js 22+**, **FFmpeg**
and a recent **Node.js** or **Deno** runtime (needed by some yt-dlp extractors).

```sh
npm ci                  # once; installs the Electron desktop runtime too
npm run build            # build the shadcn/ui renderer into dotrys/webui
uv sync --locked
uv run dotrys            # terminal 1: the local engine + browser dashboard
npm run electron         # terminal 2: the desktop shell
```

Open **http://127.0.0.1:8765** if you prefer the browser dashboard. Electron
connects to an existing healthy engine or starts one itself, so `npm run electron`
alone works after the renderer is built. Leave the engine running; active
transfers are paused on shutdown and can be resumed after restart.

Alternatively, install the Python service with pip and run it without Electron:

```sh
python -m venv .venv
# Linux / macOS:
. .venv/bin/activate
# Windows PowerShell instead: .venv\Scripts\Activate.ps1
python -m pip install .
dotrys
```

FFmpeg setup examples (choose your operating system):

```sh
# Debian / Ubuntu
sudo apt install ffmpeg nodejs
# macOS with Homebrew
brew install ffmpeg node
# Windows with winget
winget install Gyan.FFmpeg
winget install OpenJS.NodeJS.LTS
```

Restart the terminal after installing tools on Windows. **Settings → Engine
health** shows detected FFmpeg, runtime, yt-dlp version and extractor count.
Without FFmpeg, Dotrys can download combined formats; MP3 extraction and merging
separate streams require FFmpeg. The app does not download executable tools automatically. Prebuilt standalone
packages are produced by the `Build desktop apps` GitHub Actions workflow for
Arch Linux, Debian/Ubuntu, Fedora/RHEL, AppImage, Windows and macOS.

## Desktop app

- **Electron shell:** frameless window with native minimize/maximize/close IPC,
  single-instance lock, system tray with close-to-tray by default (configurable),
  external-link isolation, `contextIsolation` + `sandbox`, and lifecycle
  management of the Python engine it starts.
- **shadcn/ui renderer:** registry-installed primitives (buttons, dialogs,
  sidebar, command palette, tabs, progress, fields, tooltips, toasts, and more),
  composed into Dotrys screens. Brand colors, status labels, navigation, job
  actions, and file-type behavior live in shared configuration and theme tokens
  rather than duplicated markup.
- **Dashboard layout:** a persistent workspace sidebar, live queue statistics,
  quick add, searchable/filterable download rows with per-job actions, and
  dialogs for new downloads, settings, supported sites and saved files.
- **Brand mark:** designed in VectorCraft; the tile-and-arrow “d” appears in the
  app sidebar, titlebar, empty states, favicon, Electron icon and documentation.

### Development

```sh
npm run dev:all   # Python engine + Vite + Electron in one command
npm run dev:web   # Python engine + Vite only (open http://127.0.0.1:5173)
```

One Ctrl+C stops everything the command started. If an engine is already running
it is reused (and left running when you stop the dev stack), so it must have been
started with `DOTRYS_DEV_ORIGIN` matching the Vite origin. For manual control:

```sh
# Terminal 1: backend with the Vite dev origin explicitly allowed
DOTRYS_DEV_ORIGIN=http://127.0.0.1:5173 uv run dotrys
# Terminal 2: renderer with hot reload (proxies /api to 8765)
npm run dev
# Terminal 3: desktop shell pointing at the Vite server
npm run electron:dev
```

`npm run build` produces the renderer inside the Python package at
`dotrys/webui/`; the FastAPI service serves it on `/`. `npm run lint`,
`npm run typecheck` and the browser suite below check the renderer.

## What it does

- Downloads videos/Shorts, supported TikTok videos, and other URLs supported by
  the installed yt-dlp version. No artificial list of permitted media sites.
- Handles ordinary HTTP/HTTPS files separately: validated redirect following,
  streaming writes, bounded retries, partial-file persistence and range resume.
- Supports best quality, up-to 4K/1080p/720p/480p, MP3, available subtitles,
  playlists and albums from YouTube Music, YouTube and every yt-dlp-supported
  site (up to 100 items), and up to 50 submitted URLs at once. Playlist and
  album links are detected automatically and include every item by default;
  turn off **Include playlist** to save only the first item, and inspection
  reports the playlist count.
- YouTube Music and YouTube playlist/album links sync their full track list
  automatically (up to 200 tracks) into a selectable picker, then queue each
  selected track as its own download sharing one playlist collection and folder.
- Stores a durable queue in SQLite with pause, resume, cancel, retry, priority,
  scheduled starts, 1–8 concurrent jobs and optional per-job/global speed limits.
- Automatically retries transient network errors and YouTube bot-check failures
  with bounded backoff; permanent errors such as 404 fail immediately.
- Bulk queue controls: pause all, resume all, stop all, and delete all stopped
  history, with confirmation before destructive actions.
- Provides search, filters, sorting, per-stream progress, file attachments,
  disk-space diagnostics and searchable installed extractor names.
- Shows media artwork thumbnails in the queue (fetched and cached by the local
  service), with a file-type, extension and audio/video fallback when a source
  provides no artwork.
- Completed audio and video files have an in-app player and Save control right
  on the download row. The folder control opens your file manager with the
  completed file highlighted.
- Detects TikTok short-drama links and offers an episode picker (select all or
  individual episodes). With authorized TikTok cookies it reads the drama's
  episode API and maps each episode to the standard TikTok video URL that
  yt-dlp can download.
- Discover windows in the sidebar for TikTok dramas and YouTube. TikTok browses
  the free short-drama catalog in a local headless browser session (optional
  Playwright extra) or fetches a drama by link/ID; YouTube performs a real free
  search. Both hide items already in your queue or history and hand new results
  to the download dialog.
- Groups downloads that belong to the same short-drama or playlist collection
  into one row with aggregate progress; **Details** opens every episode or
  track with its own controls.
- Keeps ordinary jobs in their own readable output directory (title plus short
  id), while short-drama episodes and playlist tracks share a collection folder
  and are labelled `Episode 001`, `Episode 002`, … or `Track 001`, `Track 002`,
  …. Removing history **keeps downloaded and partial files on disk**.
- In the Electron desktop app, closing the window keeps Dotrys in the system
  tray by default; this can be turned off in Settings.

### Discovery

YouTube search works out of the box through yt-dlp. Browsing the TikTok
short-drama catalog needs a browser automation extra:

```sh
uv sync --extra discover
uv run playwright install chromium
# or point at a Chromium already on the machine:
export DOTRYS_DISCOVERY_BROWSER=/usr/bin/chromium
```

The TikTok window uses your saved TikTok cookies in a temporary headless
browser session, reads only the drama catalog responses, and closes the browser.
It lists free dramas, hides titles TikTok marks as paid, and never shows entries
already in your queue or history. Pasting a drama link or numeric ID still works
without the extra through TikTok's episode API.

Both windows load results automatically when opened, show source thumbnails
through the local service, and append more results in chunks as you scroll.
Every result has an in-place **Download** button: YouTube items queue directly,
and a TikTok drama queues all of its not-yet-downloaded episodes. The discovery
window stays open while jobs are added.

### Choosing a download type

**Auto-detect** routes recognized media sites to yt-dlp and other URLs to the
file downloader. It does not inspect every unknown HTML page for video.
For an arbitrary video page or non-DRM HLS/DASH manifest, choose **Video / audio
(yt-dlp)** explicitly. Choose **Direct file** to save the URL's actual HTTP body.
Use **Inspect first link** to check the selected engine and metadata.

**New download → More options** exposes custom filename, KiB/s limit, start
time (your local timezone), and priority. Empty speed inherits the global
setting; 0 means unlimited. Settings apply when a worker next starts, including
after resume. Schedules require Dotrys to remain running; overdue queued jobs
start on launch. Scheduled jobs retain their start time after pause/resume.

Keyboard: **N** new download, **,** settings, **/** search, **Esc** close dialog.

### Progress and resume semantics

Direct downloads only append to a partial file when a strong ETag or
Last-Modified validator confirms a compatible `206` range. If the server ignores
the range, changes the resource, or offers no validator, Dotrys restarts safely.
Final files are renamed atomically after the transfer completes. A server with
no Content-Length cannot provide a reliable percentage or truncation detection.

yt-dlp handles media fragment resume. Progress describes the **current stream
or playlist item**, not an invented whole-playlist total; merging can take time
without a known ETA. Playlist retries use a per-job archive to avoid downloading
completed entries again. Best video may merge to **MKV** to preserve codecs
without an implicit lossy conversion. A resolution cap allows unknown-height
formats because generic pages often omit that metadata.

## Configuration

Environment variables are read at startup, not set by API requests:

| Variable | Default | Purpose |
|---|---|---|
| `DOTRYS_DATA_DIR` | `~/.local/share/dotrys` | SQLite queue, settings and service lock |
| `DOTRYS_DOWNLOAD_DIR` | `~/Downloads/Dotrys` | Job-specific download folders |
| `DOTRYS_COOKIE_FILE` | unset | Existing Netscape cookies file for yt-dlp |
| `DOTRYS_PROXY` | unset | Explicit HTTP/HTTPS proxy URL for transfers/probes |
| `DOTRYS_ALLOW_PRIVATE_NETWORK` | `0` | Set to `1` to permit local/private source URLs |
| `DOTRYS_DISABLE_UPDATE_CHECK` | `0` | Set to `1` to disable automatic app-release and yt-dlp update checks |
| `DOTRYS_UPDATE_INTERVAL` | `21600` | Seconds between automatic update checks (minimum 60) |
| `DOTRYS_DISCOVERY_BROWSER` | Playwright Chromium | Chromium executable used for TikTok catalog browsing |
| `DOTRYS_DEV_ORIGIN` | unset | Explicit loopback Vite origin, e.g. `http://127.0.0.1:5173` |
| `DOTRYS_PYTHON` / `DOTRYS_BACKEND_URL` | unset | Electron: Python to spawn / existing backend to reuse |

```sh
DOTRYS_DOWNLOAD_DIR="$HOME/Videos/Dotrys" uv run dotrys --port 8765
```

PowerShell: `$env:DOTRYS_DOWNLOAD_DIR = "$HOME\Videos\Dotrys"` then `uv run dotrys`.
Only one service may own a data directory. Do not run multiple Uvicorn workers.
Use private directories with adequate disk space. Back up data and download
roots together if you need history and downloaded content.

Cookies are used by **media** jobs and TikTok short-drama lookups. You can paste
authorized Netscape cookie exports for **YouTube, TikTok or any other site** in
**Settings → Cookies**, or point `DOTRYS_COOKIE_FILE` at one. Saved exports merge
by domain, so YouTube and TikTok cookies coexist; the environment file takes
precedence. UI-saved cookies live in the data directory as mode `0600`, are never
shown again, and can be removed in Settings. A failed YouTube bot-check row has
an **Add site cookies** shortcut to that section. Each worker reads a private
in-memory cookie jar, and every attempt re-reads the saved file so updates take
effect without a restart; the source file is not modified. Dotrys neither extracts
browser cookies nor accepts passwords in URLs. Do not commit or share cookie
files. Authentication may expire and some sites still need configuration not
exposed by this application. Direct jobs do not currently expose custom auth
headers/cookies. Generic system proxy variables are not used by the direct
engine; use `DOTRYS_PROXY` explicitly.

## Docker

```sh
docker compose up --build -d
```

Open the same loopback URL. The container includes FFmpeg and Node.js and runs
as UID 10001. Compose publishes **127.0.0.1 only** and uses named volumes for
data and downloads. To use host bind mounts instead, give UID 10001 write access.
Copy saved files out with `docker compose cp dotrys:/downloads ./saved-downloads`.
Do not use `docker compose down -v` unless you intend to delete the volumes.

Container startup uses the same application lock and queue recovery. The
provided Docker files must be built and tested on a host with a running Docker
daemon.

## App updates

Dotrys checks GitHub Releases for a newer app release at startup and every six
hours (`DOTRYS_DISABLE_UPDATE_CHECK=1` opts out; `DOTRYS_UPDATE_INTERVAL` changes
the period). When a newer `vX.Y.Z` release is published, a prompt offers
**Download update** (opens the GitHub release page in your browser) or **Not
now**; dismissing hides that prompt for that version while the titlebar
**Update vX.Y.Z** button and **Settings → Updates** keep the release available.
The same check can be triggered manually with **Check now** in Settings.

## Updating yt-dlp

Sites change frequently. Dotrys checks PyPI for newer `yt-dlp` and `yt-dlp-ejs`
releases on startup and every six hours (`DOTRYS_DISABLE_UPDATE_CHECK=1` opts
out; `DOTRYS_UPDATE_INTERVAL` changes the period). When an update exists, an
**Update** button appears in the titlebar and in **Settings → Updates**; both
open the same confirmation. The update uses the fixed `uv`/`pip` command for the
active environment, then asks you to restart. In a uv project it upgrades the
lockfile too, so `uv run` cannot silently downgrade on the next launch. In
Docker, rebuild the image instead of relying on an in-container update.

Manual update:

```sh
uv lock --upgrade-package yt-dlp --upgrade-package yt-dlp-ejs
uv sync --locked
uv run pytest
```

For a recent extractor fix not released to stable, an operator may choose
`uv lock --upgrade-package yt-dlp --prerelease allow`, then sync and retest.
For pip installs: `python -m pip install --upgrade 'yt-dlp[default]'`.
Restart Dotrys after updates. Runtime-downloaded code/components are not enabled
by Dotrys; the installed dependency package supplies EJS support.

## Development and tests

```sh
npm ci --ignore-scripts
npm run lint
npm run typecheck
npm run build
uv sync --locked --extra dev
uv run ruff check .
uv run pytest --cov=dotrys --cov-report=term-missing
uv run playwright install chromium
uv run pytest tests/browser_smoke.py -v
npm run electron:smoke     # headless Electron + real backend under xvfb
uv build
```

Tests use real local HTTP fixtures and yt-dlp against generated media, not
unstable social-media URLs. They cover byte-exact output, retries, range
validation, errors, queue recovery, schedules, cancellation, MP3/playlist jobs,
origin protections, the shadcn renderer's desktop/mobile journeys, and an
Electron smoke run that captures a real desktop screenshot. The browser suite
writes screenshots/traces under `test-results/`. Use
`DOTRYS_TEST_BROWSER=/path/to/chromium` to test a system browser. See
[contribution guidance](CONTRIBUTING.md).

## Local API

Read endpoints: `GET /api/jobs`, `/api/jobs/{id}`, `/api/jobs/{id}/files`,
`/api/settings`, `/api/system`, `/api/sites?q=...`.

Writes require `X-Dotrys-Client: dotrys` and, when present, a matching Origin:

```sh
curl http://127.0.0.1:8765/api/jobs \
  -H 'Content-Type: application/json' -H 'X-Dotrys-Client: dotrys' \
  -d '{"url":"https://example.com/file.zip","mode":"file"}'
```

- `POST /api/jobs`: validated job fields in `dotrys/models.py`.
- `POST /api/jobs/{id}/{pause|resume|cancel|retry}`: state-checked action.
- `DELETE /api/jobs/{id}`: remove inactive history only, never files.
- `POST /api/probe`: `{"url":"https://...","mode":"auto|media|file"}`.
- `PUT /api/settings`: `{"max_concurrent":3,"rate_limit":0}` (bytes/second).
- Completed-file attachment URLs are returned by the job's `/files` endpoint.

No CORS is enabled in production. A loopback Vite dev origin can be explicitly
allowed with `DOTRYS_DEV_ORIGIN=http://127.0.0.1:5173`. Custom headers are
browser-origin protection, **not** authentication against local programs.

## Architecture

`electron/main.cjs` owns the desktop window, starts or reuses the Python engine,
and shuts it down; `electron/preload.cjs` exposes only window controls through
`contextBridge`. The renderer is React + TypeScript + Tailwind + shadcn/ui in
`src/`, built by Vite into `dotrys/webui/`.

On the engine side, `app.py` / `__main__.py` serve the loopback API and bundled
renderer. `store.py` owns SQLite persistence; `manager.py` bounds workers and
serializes lifecycle changes. `direct.py` streams ordinary HTTP files. `media.py`
configures yt-dlp and manages isolated processes; `media_worker.py` emits an
NDJSON progress protocol. `security.py`, `models.py`, `config.py`, and
`ownership.py` enforce local input, configuration and single-instance rules.

Source is available at
[github.com/sthashixi-netwanderer/dotrys](https://github.com/sthashixi-netwanderer/dotrys).

## Honest limits / troubleshooting

- **Not every server/site is downloadable.** DRM, authentication, geo rules,
  expiring URLs, server-side throttling and extractor breakages still apply.
  Download only content you have permission to save. No restrictions are bypassed.
- TikTok short-drama episode lists come from TikTok's private web API and
  require valid, authorized cookies. The API can change or start requiring
  request signatures without notice. Dotrys never invents missing episodes and
  shows a clear message when TikTok returns nothing. yt-dlp downloads the mapped
  standard video URLs; DRM or region restrictions still apply.
- TikTok catalog browsing needs the optional Playwright extra and a Chromium
  install; without it, link/ID fetching still works. Catalog coverage is whatever
  TikTok renders for your region and cookies in that session.
- Thumbnails appear when the source supplies artwork; the local service caches
  JPEG/PNG/WebP/GIF artwork up to 5 MiB. Files, archives and documents use the
  designed fallback tile instead.
- Close-to-tray requires a desktop environment with a system tray/AppIndicator.
  If no tray is available, closing the window quits normally. The preference is
  saved by the Electron shell and defaults to on.
- This is not a complete IDM/FDM replacement: no segmented direct-file
  acceleration, browser extension/interception, torrent/FTP support, tray app,
  native installer, bandwidth calendar or automatic link discovery is included.
- **Connection refused:** start Dotrys and check the port. **Already running:**
  stop the existing service or choose a different data directory. Deleting a
  lock file is not a substitute for stopping a running process.
- **FFmpeg not installed:** install it on PATH and restart. **Format unavailable:**
  inspect the source, try Best quality, check runtime/FFmpeg, update yt-dlp.
- **Private destination rejected:** this is the default safeguard. An operator
  can explicitly enable private downloads for trusted LAN/fixture URLs.
- **Failed media download:** check the shown error, URL expiry, required cookies,
  available space and yt-dlp release. Error text can contain the source URL.
- **Slow shutdown/pause:** direct network reads have bounded timeouts (up to
  30 seconds); media process groups are terminated. Partial files are retained.
- Finished media playlists may contain multiple files; use the folder control.
  History removal does not reclaim disk space. Delete unwanted job directories
  manually after stopping their jobs. No automatic disk quota/cleanup exists.
- Large histories are returned in full and polled; pagination is not implemented.
  Disk space is diagnostic, not a guarantee that a future download will fit.

Read [SECURITY.md](SECURITY.md) before changing bind addresses or using secrets.

## License

Dotrys source is **MIT licensed**. yt-dlp and bundled dependencies retain their
own licenses; FFmpeg and Node.js are separately licensed dependencies. See
`LICENSE` and upstream license notices before redistributing a combined image.
