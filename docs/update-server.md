# Self-hosted update server (optional)

Official DevKubbe builds get updates from **GitHub Releases** (see [desktop.md](desktop.md#in-app-updates)). You only
need this server if you distribute your own fork ([FORKING.md](../FORKING.md)) and do not want to use GitHub Releases, or need an internal mirror.

The update server lives in [`update-server/`](../update-server/). It is a small, separate FastAPI service with its own
`pyproject.toml`/`uv.lock`. It has **no connection to a DevKubbe server** and stores **no user data**: only signed
installers and `latest.json`. Request logging is off, client addresses are not stored, no cookies are used.

```
New user          ─► https://<update domain>/            download page, no login
Installed app     ─► /api/updates/tauri/windows/x86_64/<current version>   no login, no token sent
Publisher         ─► PUT /api/publish/upload/<file> + POST /api/publish     Bearer UPDATE_PUBLISH_TOKEN only
```

Packages are verified by the app against the public key compiled into it, so even a compromised update server cannot
get an unsigned or wrongly signed installer installed.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Download page ("no version published yet" when empty) |
| GET | `/indir` | Downloads the current installer (404 if nothing published) |
| GET | `/latest.json`, `/api/updates/latest` | Current release metadata |
| GET | `/api/updates/tauri/{target}/{arch}/{current}` | Tauri updater endpoint |
| GET | `/files/{name}` | Installer download |
| GET | `/saglik` | Health check |
| PUT | `/api/publish/upload/{name}` | Upload an installer (publish token) |
| POST | `/api/publish` | Publish the uploaded version (publish token) |

Read endpoints are GET/HEAD only with CORS `*` (no cookies).

## Deploy

[`update-server/docker-compose.yml`](../update-server/docker-compose.yml) runs the service with a read-only root
filesystem, all capabilities dropped, 256 MB RAM, 0.5 CPU and a `guncelleme-veri` volume at `/srv/updates`. No
prebuilt image is published for it; build it from `update-server/` (`docker compose up -d --build`).

| Variable | Required | Meaning |
|---|---|---|
| `UPDATE_PUBLISH_TOKEN` | Yes, to publish | Long random publish key (48+ characters). Empty = publishing disabled, downloads still work. |
| `UPDATE_PUBLIC_URL` | Recommended | `https://<domain>` (no path). Download URLs in the manifest are built from it. |
| `UPDATE_FORWARDED_ALLOW_IPS` | No | Trusted proxies; default Docker private ranges. Never `*`. |
| `TZ` | No | Time zone. |

```bash
openssl rand -base64 48            # a publish token
cd update-server
UPDATE_PUBLISH_TOKEN=... UPDATE_PUBLIC_URL=https://updates.example.com docker compose up -d
```

**Coolify:** add a separate application from the same repository, Base Directory `/update-server`, build pack
Docker Compose, Watch Paths `update-server/**` (so changes to the main app do not rebuild it), and put
`https://<domain>:8080` in the service's **Domains** field. After deploy, `/saglik` must be healthy.

Backing up the volume is optional: the installers also remain in `dist\` on the build machine.

### Local test

```bash
cd update-server
uv run pytest -q
UPDATE_PUBLISH_TOKEN=test UPDATE_HOST=127.0.0.1 UPDATE_PORT=18081 uv run python -m devkubbe_updates
```

## Point your build at it (once)

Set the root address in [`apps/desktop/src/update-source.json`](../apps/desktop/src/update-source.json) and leave
`github` empty (a non-empty `github` takes precedence):

```json
{ "url": "https://updates.example.com", "github": "" }
```

Both the UI and the shell (`src-tauri/src/update.rs`) read this file at build time. Changing the address requires a
new build; already installed versions keep the old address.

## Publish a version

1. Build a signed installer: `scripts\build-app.ps1 -Notes "Short release note"`. The installer and its metadata are
   copied to the outbox `%LOCALAPPDATA%\ProjectControlCenter\guncelleme-giden\`.
2. Install that build on the same PC and open DevKubbe with it. Only the version actually installed and running on
   this PC can be published (no untested packages).
3. **Settings › Updates › Public release:** the first time, enter the server's `UPDATE_PUBLISH_TOKEN` and use **Connect
   and verify**. The address is only saved if it really is a DevKubbe update server. The token is encrypted with your
   Windows account (DPAPI) and never shown again.
4. **Publish to everyone** → confirmation dialog → the installer is uploaded, its checksum verified and `latest.json`
   written atomically. This cannot be undone. Re-publishing the same version is allowed; **publishing an older version
   is rejected**. Public publishing is never automatic.
5. Running apps show the "New version" panel at their next check (start-up or periodic).

Publishing prunes old files: the published installer and the newest 3 `.exe` files are kept.

## Security notes

- 10 wrong publish tokens from one address → 15 minutes lockout (in memory).
- Only `.exe` uploads, names limited to `[A-Za-z0-9._-]`, no `..`, sub-folders or symlinks, max 400 MB.
- No publish token configured → 503; wrong token → 401.
- Without a commercial code-signing certificate, Windows SmartScreen may warn on manual installs; in-app updates are
  still verified by the updater signature.
- The verification rules exist twice (here and in the core's `pcc/updates.py`); a change to one must be mirrored in
  the other, with tests in `update-server/tests/test_server.py` and `core/tests/test_updates.py`.
