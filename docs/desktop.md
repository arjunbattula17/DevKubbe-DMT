# The desktop app

The desktop app is a Tauri 2 shell (Rust) around a React UI. It always starts its own **local core**: the Python
FastAPI process `pcc-core.exe`, which owns the SQLite database, the scheduler, the crawler and every integration.

## Modes

| Mode | The UI talks to | Data lives | When to use |
|---|---|---|---|
| **Local** (default) | The local core on this PC | `%LOCALAPPDATA%\ProjectControlCenter\` | Single user, no server |
| **Remote** | A DevKubbe server over HTTPS ([self-hosting.md](self-hosting.md)) | On the server | Teams |

Switch in **Settings › Server and agent**. The connection profile is stored in the app's config folder
(`baglanti.json`, no secrets); the remote session token is kept in Windows Credential Manager. Switching back to local
remembers the last server address for convenience.

Even in remote mode the local core keeps running: it serves the **local agent** (Git, Claude Code, Chrome, UI tests
for the server) and desktop-only features such as [Terminals](terminals.md), folder pickers and the update outbox.

### Local core security

- Listens on `127.0.0.1` only, on a random port chosen at every launch.
- Every request needs a token regenerated at every launch; Host and Origin headers are checked.
- Child processes are started with `stdin` detached so the shell's control channel cannot leak into them.

## Window, tray and widget

- **Tray.** Closing the main window hides it; DevKubbe keeps running in the system tray so scheduled jobs continue.
  Quit from the tray menu. **Settings › General › Startup** can start the app directly in the tray.
- **Global shortcuts.** `Ctrl+Alt+P` shows/hides the main window, `Ctrl+Alt+G` toggles the widget. If another program
  already owns a shortcut, DevKubbe still starts; only that shortcut does nothing.
- **Widget.** A small frameless window on the primary screen's top-right that shows traffic at a glance. It can sit
  "on the desktop" (behind other windows, visible on `Win+D`), as a normal window, or always on top. Size and placement
  are remembered.
- **Single instance.** Starting DevKubbe again focuses the running instance.
- **In-app shortcuts.** `Ctrl+K` command center, `Ctrl+B` narrow menu, `Ctrl+,` Settings, `?` shortcut list,
  "G then letter" to jump to pages. Single-letter shortcuts can be turned off in **Settings › General**.

## Start with Windows

On its first release-build start DevKubbe enables "start with Windows" once (registry `HKCU\...\Run`, started with
the `--tepside` argument, i.e. into the tray). A marker file makes this a one-time action: if you turn it off in
**Settings › General › Startup** or Windows' Startup apps, it stays off.

## In-app updates

Updates are signed. The updater verifies each package against the public key embedded in the app
(`tauri.conf.json` → `plugins.updater.pubkey`) and refuses anything that does not verify.

Update sources, in order:

1. **Public source**, configured at build time in
   [`apps/desktop/src/update-source.json`](../apps/desktop/src/update-source.json):
   - `"github": "owner/repo"` → the app reads
     `https://github.com/<owner>/<repo>/releases/latest/download/latest.json` (Tauri manifest produced by the release
     workflow). Official builds point to `kubilaytinmaz/DevKubbe-DMT`.
   - otherwise `"url": "https://updates.example.com"` → a self-hosted [update server](update-server.md).
   - both empty → no public updates (the build script warns).
   No session token is ever sent to a public source.
2. **Your DevKubbe server**, only in remote mode, with your session (packages an admin placed on the server).

When a newer version exists, a panel appears at the bottom-right ("New version"); one click downloads, verifies and
installs it. The check runs at start-up and periodically while the app is open.

**Forks** (see [FORKING.md](../FORKING.md)) must generate their own signing key pair (`scripts\update-key.ps1`), put the public key in
`tauri.conf.json`, and set `update-source.json` to their own repository. Installs signed with another key cannot
update to your builds (and vice versa) without a manual reinstall.

### Building an installer yourself

```powershell
scripts\update-key.ps1                       # once: creates %USERPROFILE%\.pcc-imza\ (key + DPAPI-protected password)
scripts\build-app.ps1 -Notes "What changed"  # core (PyInstaller) + UI (Vite) + shell (Tauri) -> NSIS installer
```

Output: `dist\DevKubbe-Setup-<version>.exe`, `.sha256` and `.sig`. Development prerequisites: Visual Studio (MSVC) +
Windows SDK, Rust (rustup), Node.js 24 with pnpm 10, uv (fetches Python 3.13). In CI the signing key comes from the
`TAURI_SIGNING_PRIVATE_KEY` / `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` secrets
([`.github/workflows/release.yml`](../.github/workflows/release.yml)); pushing a `v*` tag builds the installer,
publishes a GitHub Release with `latest.json`, and pushes the server images to GHCR.

## Backups

The local core takes a database backup every 24 h and keeps 7 (`backup.interval_hours`, `backup.retention`, under
`...\ProjectControlCenter\backups\`). Backups are verified weekly in a temporary copy. Manual backups, restore and the
transfer package (to move to a server) are in **Settings › Backups and transfer**. Restores are staged and applied at
the next start, never under a running core. Manual backups are never deleted automatically.

## Uninstall

Use **Windows Settings › Apps › Installed apps › DevKubbe › Uninstall**. This removes the program from
`%LOCALAPPDATA%\DevKubbe\` but keeps your data. To remove everything, also delete:

- `%LOCALAPPDATA%\ProjectControlCenter\` (database, backups, logs, profile)
- `%USERPROFILE%\.pcc-imza\` (only if you built installers on this PC; **this is your signing key**)
- Saved server sessions: Windows Credential Manager entries for DevKubbe/PCC.

## Data folder

| Path under `%LOCALAPPDATA%\ProjectControlCenter\` | Content |
|---|---|
| `data\pcc.db` | SQLite database (WAL) |
| `backups\` | Automatic and manual backups |
| `logs\` | Core logs (secrets are redacted) |
| `exports\` | Reports and exports |
| `legacy\` | Read-only copies of a legacy GSC widget database, if configured |
| `profile.yaml` | Optional installation profile ([getting-started.md](getting-started.md#installation-profile-profileyaml)) |
| `guncelleme-giden\` | Update outbox (only on a PC that builds installers) |

Several names (`ProjectControlCenter`, app id `com.kubilaytinmaz.pcc`, `PCC_*` variables) predate the DevKubbe name and
are kept on purpose: renaming them would orphan existing data and saved sessions.
