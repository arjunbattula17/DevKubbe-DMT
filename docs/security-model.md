# Security model

This page summarises what DevKubbe protects, against whom, and how. To report a vulnerability, follow
[SECURITY.md](../SECURITY.md) rather than opening a public issue.

## Assets and threats

| Asset | Main threats |
|---|---|
| Third-party credentials (Google OAuth, Bing/Yandex, Coolify, GitHub, app stores, hosting panels, inbox tokens) | Theft from disk, database copy, logs or API responses |
| Your sites and repositories | Unintended changes by automation (Claude, Chrome), noisy crawling |
| Team server | Account takeover, CSRF, SSRF into the server's network, privilege escalation between roles |
| Your Google accounts | Policy violations from UI automation |
| Update channel | Malicious installer |

Out of scope: a fully compromised Windows account (it can read DPAPI secrets and drive the app like you), and a
compromised server host or Docker daemon.

## Secrets

- Stored only through `pcc.credentials`. The API never returns a stored secret; only non-secret metadata (labels,
  e-mails, key ids).
- **Desktop:** Windows DPAPI, bound to the current Windows user. A database copied to another user/PC is useless for
  secrets.
- **Server:** AES-256-GCM with the master key `PCC_SECRET_KEY` (or `_FILE`), which is never stored in the database.
  Each ciphertext carries a key id and is bound to its context (e.g. `credential:<label>`, `totp:<user id>`) as
  associated data, so a ciphertext copied to another row will not decrypt. One-time codes (recovery codes) are stored
  as keyed hashes.
- Logs and audit records are redacted (`pcc.logsetup.redact`): registered secrets, private keys, tokens embedded in
  URLs and known token formats.
- Desktop session tokens for a remote server live in Windows Credential Manager, not in files.

## Server access control

- **Authentication:** password (≥8 chars) + mandatory TOTP. Lockout after 5 failures per account in 15 minutes or 20
  per IP; TOTP failures are counted separately and are not reset by a correct password. Admins can reset 2FA and
  passwords from the CLI; the last active admin cannot be disabled.
- **Sessions:** browser sessions only in an `HttpOnly`, `Secure`, `SameSite=Strict` cookie; the desktop app uses a
  Bearer token. Browser access is **off by default** (`PCC_WEB_DIR` empty): cookies are then ignored entirely.
- **CSRF:** state-changing cookie requests must carry `X-PCC-Request: 1`.
- **Host/Origin:** only the configured `PCC_PUBLIC_URL` host (plus `PCC_ALLOWED_HOSTS`) and allowed origins (the
  desktop app, `PCC_ALLOWED_ORIGINS`). Rejections (401/403) still carry CORS headers for allowed origins so the
  desktop app can show the real reason.
- **Roles** (`pcc/server_guard.py`): viewers read; editors may only call an explicit allowlist of write endpoints
  (default deny); admins do everything. Some paths are admin-only even for reading: users, agents, transfer, backups,
  credentials, app store accounts, hosting panels, terminal. Project membership filters every project-scoped list and
  `?project_id=` parameter.
- **Request limits:** 64 KB for auth endpoints, 4 MB by default, 24 MB for agent results.
- **Headers:** strict CSP on UI pages, `X-Robots-Tag: noindex` everywhere, deny-all `robots.txt`.
- **Proxy trust:** `PCC_FORWARDED_ALLOW_IPS` must list only your proxy networks, never `*`.

## Local core (desktop)

Listens on `127.0.0.1` on a random port with a token regenerated at every launch; Host and Origin are checked. Child
processes never inherit stdin. Terminals strip `PCC_*` variables from child environments
([terminals.md](terminals.md)).

## SSRF egress guard

In server mode every outbound TCP connection is checked at connect time (Python audit hook on `socket.connect`): if
the resolved IP is not globally routable (loopback, private, link-local such as cloud metadata `169.254.169.254`,
etc.) the connection is refused. This covers redirects, DNS rebinding and every HTTP library. Exceptions only via
`PCC_EGRESS_ALLOW` (CIDR list). Not active on the desktop (local Ollama and LAN sites are legitimate there).

## Container hardening

Read-only root filesystem, `/tmp` as small tmpfs, `cap_drop: ALL`, `no-new-privileges`, non-root user (uid 10001),
`tini` as PID 1 (reaps orphaned Git processes), memory/CPU/PID limits, size-capped logs.

## Audit log

Every user and system action that changes something is recorded with `AuditLog.record` (actor resolved to the real
user, agent owner or job starter). Terminal keystrokes and output are deliberately **not** recorded.

## Crawler politeness

**The page crawler** sends GET requests only, honours robots.txt (`projectcontrolcenter` and `*` groups, also after
redirects to a new host), names itself in the User-Agent and sends no cookies or credentials. Per host at most 2 requests
run at the same time and at least 1000 ms lie between two request starts. Raising this is the maintainer's decision.

**When it runs.** Scheduled full crawls run in the night window. The first crawl of a new project and every crawl you start
run right away. During the day DevKubbe checks the home page and SSL, re-checks pages after a push or deploy, and every few
hours downloads new images.

**Other visits to your sites** use the same per-host limits but differ in one point each:

- *Security check* (weekly): asks for about 15 addresses that should not be public, such as `/.env` or `/.git/HEAD`,
  regardless of robots.txt. Only status, size and SHA-256 are kept, never the content.
- *AI crawler access* (weekly): requests the home page with the names of known AI crawlers to see which ones your site
  blocks. The User-Agent also says that DevKubbe is simulating them.
- *Home page, SSL, images and re-checks* are requested directly, without reading robots.txt first: the addresses come from
  your project or from a page that was crawled.
- *Rule Lab* may send HEAD requests to the address you enter.

## Google UI automation (experimental)

Reading Search Console/Play Console pages and pressing **Request indexing** / **Validate fix** in Chrome is off by
default (`experimental.chrome_automation`) and requires confirmation, because automating Google's UI may violate
Google's terms and could get an account restricted. When on: a dedicated Chrome profile over the DevTools protocol;
navigation limited to the relevant consoles; no form filling or typing; the only clicks are those two buttons after
your action. On a server only an admin can grant the `chrome-gsc` capability.

The same switch covers check calendar items in `panel` mode: there a Claude session works in web panels (Search Console,
Bing, Coolify…) through a browser MCP server **you** configured, in a browser where **you** are signed in, and it may click.
Without the switch these items are not started.

## Claude Code guardrails

- Claude runs only when you start it (or a schedule you enabled), on your PC, with your subscription. A kill switch
  stops all of it.
- `--tools` limits built-in tools per profile; `--allowedTools` pre-approves only read-only Git and build/lint/test
  commands (not even those in web-reading profiles, where content is untrusted); `--disallowedTools` hard-denies
  commit, push, reset, checkout, switch, restore, stash, branch, rebase, merge, clean, tag and deletions.
- `--dangerously-skip-permissions` / `bypassPermissions` are never used; unlisted actions are asked in Claude's window
  (calendar sessions use Claude's `auto` permission mode with the same deny list).
- HEAD and `git status` are compared before and after; commits or branch changes are flagged. Reverts only touch files
  that were clean before, after saving the full patch.
- News text and web pages are passed as data, not instructions; the daily news evaluation runs with no tools and no
  MCP servers.
- Neither Claude nor any automation commits or pushes. Commits and pushes happen only when you press the buttons in
  **Commit & Push & Deploy**, which refuses to commit likely secret files (`.env`, private keys, databases).

See [integrations/ai-assistants.md](integrations/ai-assistants.md) for the exact lists.

## Writes to your project repositories

Apart from Claude sessions you start, DevKubbe writes to a project's working copy only after a confirmation dialog,
and only these narrow changes: in **Blog Center**, a post's draft→published flag and publish date, and a post's cover
image file (old file backed up); in **News Radar › Article strategies**, `MAKALE-STRATEJISI.md` (previous version backed
up); reverting a growth experiment by applying its recorded diff in reverse (nothing is written unless it matches
exactly). Blog Center writes are atomic, preserve encoding/BOM/line endings, and are re-read and verified. None of
these commit or push.

## Updates

Installers are signed with a Tauri updater key; the public key is compiled into the app and every update is verified
before installation. Session tokens are never sent to a public update source. The optional update server only accepts
signed packages with a version not older than the current one ([update-server.md](update-server.md)). There is no
commercial Authenticode certificate yet, so SmartScreen may warn on first install.

## Network connections

DevKubbe has no telemetry, no analytics and no account. This is everything it connects to:

| To | When | Why |
|---|---|---|
| Your own sites | See [Crawler politeness](#crawler-politeness) | Checks |
| `1.1.1.1:443`, then `8.8.8.8:53` | Every 30 seconds, opens and closes a TCP connection, sends nothing | Tells "the site is down" from "this computer is offline" (setting `network.probe_hosts`; an empty list means offline) |
| `github.com` (release file `latest.json`) | At start-up and every 30 minutes, desktop app | New version? No token or identifier is sent. A fork or a custom build uses its own address |
| Services you connected (Google, Bing, Yandex, GitHub, Coolify, app stores, hosting panels, your site inboxes) | On their schedules and when you ask | Their data |
| News sources you switched on | On schedule | News Radar |
| `127.0.0.1:11434` | Only if local AI is on | Ollama |

AI command-line tools (Claude Code, Codex…) are separate programs with their own connections and terms.

## Data handling rules

- Data is archived, not deleted (projects, removed findings, calendar items, radar topics, inbox records).
- Integrations that are not measured are shown as "not checked", never as healthy.
- A legacy GSC widget database, if configured, is only ever copied read-only.
