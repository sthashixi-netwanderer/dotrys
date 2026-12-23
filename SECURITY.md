# Security policy

## Reporting a vulnerability

Do not post credentials, cookie files, private URLs, or exploit details in a
public issue. This new project has no published repository or reporting inbox
yet. Before publishing it, maintainers must configure a private security
reporting channel and document it here. Until then, report privately to the
operator or maintainer who supplied your copy.

Include the affected version/platform, minimal reproduction, impact, required
configuration, and a mitigation if known. Currently only the latest source
version is maintained.

## Security model

Dotrys is a trusted local application. It binds to loopback by default and is
not a multi-user or public download service. Keep it on loopback; `--host
0.0.0.0` is intended only for an isolated container published to loopback.
Host/Origin validation and the required custom API header protect browser
writes; they are not authentication against other programs on your machine.

Initial private destinations are blocked by default. Direct transfers validate
every redirect. URL credentials and arbitrary downloader flags are rejected.
TLS verification is enabled. Completed files are attachments and are never
executed automatically. Data-directory ownership is enforced with an OS lock.

The operator is responsible for URLs and credentials supplied to yt-dlp.
Extractors may make secondary requests chosen by the extractor. DNS can change
between validation and connection. Dotrys is NOT an SSRF or filesystem sandbox.
Do not run as a privileged user or expose it to untrusted users. Local users
with access to download/data directories can modify them; directories and
cookie files must remain private. Download URLs, including signed query strings,
are stored in the local queue database.

Cookies are read into a private in-memory jar per media process. They can come
from `DOTRYS_COOKIE_FILE` (read-only, takes precedence) or from a Netscape export
pasted in Settings, which is written atomically to the data directory with mode
`0600` and is never returned by the API. The short-drama fetcher uses a
domain-scoped cookie jar so cookies cannot leak across redirects. Cookie contents
are secrets equivalent to passwords: never publish them, the queue database, or
proxy credentials. Dotrys does not export browser cookies; obtain an authorized
export with a trusted local tool.

No DRM, paywall or access-control bypass is implemented. Download only content
you are authorized to save. Downloaded files remain untrusted content.
