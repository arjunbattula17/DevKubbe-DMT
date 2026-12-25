# Self-hosting a DevKubbe server

The desktop app works on its own. Run a server when a team should share the same projects, findings, tasks and
Search Console data. The server is the same Python core in **server mode**, packaged as a Docker image, with
multi-user login, mandatory TOTP 2FA and roles.

```
DevKubbe desktop (remote mode) ──HTTPS──► reverse proxy (TLS) ──► devkubbe container :8080
DevKubbe desktop (local agent)  ──HTTPS (outbound only)──────────────────┘
```

By default the server has **no browser UI**: only the desktop app can sign in. See `PCC_WEB_DIR` below.

## Requirements

- Docker 24+ with Compose (plain Docker, Coolify, Portainer, …).
- A domain name and TLS terminated by a reverse proxy, for production.
- Resources: the production compose file caps the container at 1 GB RAM, 1 CPU and 256 processes. The image is
  about 100 MB to download and about 340 MB unpacked; the data volume starts at a few MB.
- The published image is **linux/amd64 only**. On ARM (Apple silicon, Raspberry Pi, ARM cloud servers) build it from
  source: clone the repository and add `--build` to the `up` commands below.

## Quick start (single machine, testing)

**1. Get the file.** You need only this one, not the whole repository. Put it in an empty folder and stay in that
folder for the commands that follow (Compose names the data volume after the folder).

Linux, macOS:

```bash
mkdir devkubbe && cd devkubbe
curl -fsSLO https://raw.githubusercontent.com/kubilaytinmaz/DevKubbe-DMT/main/docker-compose.quickstart.yml
```

Windows (PowerShell):

```powershell
mkdir devkubbe; cd devkubbe
Invoke-WebRequest -UseBasicParsing -OutFile docker-compose.quickstart.yml https://raw.githubusercontent.com/kubilaytinmaz/DevKubbe-DMT/main/docker-compose.quickstart.yml
```

**2. Start the server and create the first admin.** `--wait` returns when the server is ready; the second command asks
for a password.

```bash
docker compose -f docker-compose.quickstart.yml up -d --wait
docker compose -f docker-compose.quickstart.yml exec devkubbe pcc-core user add admin --role admin
```

**3. Connect the desktop app** to `http://localhost:8080` (see [Connect the desktop app](#connect-the-desktop-app);
plain `http://` is accepted only for `localhost`).

- Listens on `127.0.0.1:8080` only. `DEVKUBBE_PORT` changes the port, and the server address with it.
- Uses `ghcr.io/kubilaytinmaz/devkubbe:${DEVKUBBE_VERSION:-latest}`.
- On first start the server key is generated into the data volume as `/srv/pcc/secret.key`
  (`PCC_SECRET_KEY_FILE` + `PCC_SECRET_KEY_AUTO=1`).

> **Back up `secret.key` separately from the data volume.** Without it, stored secrets (API keys, OAuth tokens,
> 2FA seeds) cannot be decrypted. Because the key sits next to the data here, whoever gets the volume gets the
> secrets too, so use the production setup below for anything real.

```bash
docker compose -f docker-compose.quickstart.yml cp devkubbe:/srv/pcc/secret.key ./devkubbe-secret.key
```

## Commands on this page

From here on, commands are written for the production setup, where the service is called `pcc`. The quick start uses
another file and another service name:

| | Production | Quick start |
|---|---|---|
| Compose file | `docker compose …` | `docker compose -f docker-compose.quickstart.yml …` |
| Service | `pcc` | `devkubbe` |
| Example | `docker compose exec pcc pcc-core user list` | `docker compose -f docker-compose.quickstart.yml exec devkubbe pcc-core user list` |

`pcc-core` is the program inside the container and has the same name in both.

## Production (behind an HTTPS reverse proxy)

Use [`docker-compose.yml`](../docker-compose.yml). The container publishes no port; the proxy reaches it on the
internal Docker network at port 8080. The image comes from one of two places:

- **From source** (default): clone the repository; Compose builds the image.
- **Published image:** in `docker-compose.yml` delete the whole `build:` block and change the existing `image:` line
  (do not add a second one):

  ```yaml
  services:
    pcc:
      image: ghcr.io/kubilaytinmaz/devkubbe:<version>
  ```

  `<version>` is a [release](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases) without the `v`. The rest of the
  repository is not needed on the server.

1. Generate a key and store it in your password manager **and** a separate backup:

   ```bash
   docker run --rm ghcr.io/kubilaytinmaz/devkubbe:latest secret-key
   ```

   The key is the 43-character line. `openssl rand -base64 32` gives a valid key too (e.g. on ARM).

2. Set the environment, for example in a `.env` file next to `docker-compose.yml` (never commit a filled-in one):

   ```bash
   PCC_PUBLIC_URL=https://devkubbe.example.com
   PCC_SECRET_KEY=<the key>
   TZ=Europe/Berlin
   ```

3. `docker compose up -d --wait` returns when the health check (`/api/health/live`) is green. Then create the first
   admin (see [Users and 2FA](#users-and-2fa)).

### Coolify / Traefik

Create a Docker Compose resource from the repository (root `docker-compose.yml`), put
`https://devkubbe.example.com:8080` in the `pcc` service's **Domains** field (Traefik routes to container port 8080),
set `PCC_PUBLIC_URL` and `PCC_SECRET_KEY`, deploy. Do not use `docker-compose.yerel.yml` in production; it is for local
testing only.

### Caddy example

```caddyfile
devkubbe.example.com {
    reverse_proxy pcc:8080
}
```

Put Caddy on the same Docker network as the `pcc` service. The default `PCC_FORWARDED_ALLOW_IPS` already trusts
Docker's private ranges.

### Behind Cloudflare

Use SSL mode **Full (strict)**. The agent long-poll lasts at most 25 s and result uploads stay well under the free
plan's 100 MB request limit. `/api/*` already returns `Cache-Control: no-store`; a cache-bypass rule is still advised.

## Environment variables

An empty value means "not set". `docker-compose.yml` passes on every variable below except `PCC_SECRET_KEY_AUTO` and the
preset ones. The quick start file passes on `PCC_PUBLIC_URL`, `PCC_ALLOWED_HOSTS`, `PCC_ALLOWED_ORIGINS`, `PCC_LANG` and
`TZ`; edit the file for anything else.

| Variable | Required | Meaning |
|---|---|---|
| `PCC_PUBLIC_URL` | **Yes** | Public origin, `https://` and host only (no path). Drives the `Secure` cookie flag and Host/Origin checks. |
| `PCC_SECRET_KEY` | **Yes**, or `_FILE` | 32-byte base64 master key (`pcc-core secret-key`). Encrypts secrets with AES-256-GCM. |
| `PCC_SECRET_KEY_FILE` | Alternative | Read the key from a file (e.g. a Docker secret). Mount the file into the container as well; it must be readable by user id 10001. |
| `PCC_SECRET_KEY_AUTO` | No | `1` = generate the key file on first start if it does not exist (quick start only). |
| `PCC_ALLOWED_ORIGINS` | No | Extra comma-separated origins allowed to call the API. The desktop app is always allowed. |
| `PCC_ALLOWED_HOSTS` | No | Extra Host names (e.g. an internal name). |
| `PCC_FORWARDED_ALLOW_IPS` | No | Proxies trusted for `X-Forwarded-*`. Default `172.16.0.0/12,10.0.0.0/8,192.168.0.0/16`. **Never `*`**: the left-most, client-forgeable address would then be used and the per-IP login limit bypassed. |
| `PCC_WEB_DIR` | No | Empty (default) = browser access off: no web UI, browser logins and cookie sessions are rejected. `/app/web` enables the bundled browser UI. |
| `PCC_EGRESS_ALLOW` | No | CIDR exceptions for the SSRF guard (see [security-model.md](security-model.md)). |
| `PCC_UPDATES_DIR` | No | Folder for desktop packages served to signed-in users (default `/srv/pcc/updates`). |
| `PCC_LANG` | No | Language of the command line (`pcc-core …`) and of the start-up messages in the container log: `en` or `tr`. If it is not set, `LC_ALL`/`LANG` decides: a value starting with `tr` means Turkish, anything else English. The app has its own language setting. |
| `TZ` | No | Fallback time zone; the app setting **Settings › General › Region and calendar** wins. |
| `PCC_MODE`, `PCC_DATA_DIR`, `PCC_PORT` | Preset | `server`, `/srv/pcc`, `8080` in the image. |

The server sends `X-Robots-Tag: noindex` on every response and a deny-all `/robots.txt`.

## Users and 2FA

```bash
docker compose exec pcc pcc-core user add <name> --role admin|editor|viewer [--display-name "Full Name"]
docker compose exec pcc pcc-core user list
docker compose exec pcc pcc-core user reset-2fa <name>        # lost phone: 2FA is set up again at next login
docker compose exec pcc pcc-core user reset-password <name>   # temporary password, must be changed at first login
docker compose exec pcc pcc-core user disable <name>          # closes all sessions
docker compose exec pcc pcc-core user enable <name>
```

Quick start: `docker compose -f docker-compose.quickstart.yml exec devkubbe pcc-core user …`.

The password is prompted (minimum 8 characters, at least 6 different ones) or taken from `PCC_NEW_PASSWORD`. A script
without a terminal sets the variable and passes it on by name, so the password is not part of the command line:

```bash
export PCC_NEW_PASSWORD='<password>'
docker compose exec -T -e PCC_NEW_PASSWORD pcc pcc-core user add <name> --role editor
```

Quick start:

```bash
docker compose -f docker-compose.quickstart.yml exec -T -e PCC_NEW_PASSWORD devkubbe pcc-core user add <name> --role editor
```

Roles:

- **admin:** everything (users, agents, credentials, backups, transfer, hosting panels).
- **editor:** projects, crawls, findings and tasks, Claude fixes on their own agent; only an explicit allowlist of
  write endpoints.
- **viewer:** read-only.

Every user must enrol a TOTP app (Google/Microsoft Authenticator, Aegis, 1Password) at first login and store the 10
recovery codes. Login is locked temporarily after 5 failures per account in 15 minutes or 20 per IP. The last active
admin cannot be disabled. Admins can also manage users in **Settings › Users and agents**.

## Connect the desktop app

**Settings › Server and agent › Server URL** → `https://devkubbe.example.com` (quick start: `http://localhost:8080`) →
**Connect to server**, sign in, enrol 2FA. The session token is kept in Windows Credential Manager. If the app is older
than the server's minimum client version you get an "app too old" screen instead of the login.

Secrets stored on a desktop (DPAPI) cannot be decrypted on the server: re-enter Coolify, Bing, Yandex, Google OAuth
client and GitHub tokens on the server. To move existing data, create a package in **Settings › Backups and transfer**
and import it into an **empty** server before adding users:

```bash
docker compose cp devkubbe-transfer.zip pcc:/srv/pcc/package.zip
docker compose exec pcc pcc-core transfer import /srv/pcc/package.zip
docker compose restart pcc      # the package is applied at start-up
```

Quick start: add `-f docker-compose.quickstart.yml` after `docker compose` and write `devkubbe` instead of `pcc` (the
service, not `pcc-core`).

The package contains no secrets; a non-empty target is never overwritten. What to do next depends on the source:

- **From a desktop:** there are no user accounts in it. Create the first admin with `user add`.
- **From another server:** the accounts are in it, but passwords and 2FA are never exported. After the restart run
  `user reset-password <name>` for **every** user, starting with an admin. It prints a temporary password; the user
  changes it and sets up 2FA again at first sign-in.

## Local agents

Some work can only happen on a specific PC: Git operations in a working copy, running Claude Code, real-browser UI
tests, Chrome-based Search Console reading. A desktop connected to the server can register as a **local agent**
(**Settings › Server and agent › Connect this computer as a local agent**). The agent only makes outbound HTTPS
long-poll requests; no port is opened on the PC. While an agent is connected, that desktop's own scheduler pauses.

| Capability | Meaning | Who grants it |
|---|---|---|
| `repo:<slug>` / `repo:*` | The project's working copy is on this PC (path mapped per PC, never sent to the server) | Self |
| `claude` | Claude Code CLI installed and signed in | Self |
| `uitest` | UI tests with Edge/Chrome | Self |
| `chrome-gsc` | Signed-in Chrome profile for Search Console / Play Console | Admin only |
| `legacy-gsc` | Legacy GSC widget database import | Admin only |
| `ollama` | Local Ollama for translations | Implicit (reporting is enough) |

Effective capabilities = reported by the agent ∩ granted in **Settings › Users and agents**. Personal work (a Claude
fix, a publish) goes to the agent of the person who started it. If no suitable agent is online the job waits as
"Waiting for the agent" instead of failing.

## Backups and restore

- All data lives in the volume mounted at `/srv/pcc` (database, automatic backups, logs, Git mirrors).
- A database backup is taken every 24 h (`backup.interval_hours`) and the last 7 are kept (`backup.retention`);
  backups are verified weekly in a temporary copy. Every migration is preceded by an automatic backup.
- These backups sit on the **same disk**. Back up the whole volume off-server (Coolify volume backup, restic, S3, …)
  and keep the secret key elsewhere.
- Restore from **Settings › Backups and transfer** (admin). The restore is staged; the container exits with code 75
  and `restart: unless-stopped` brings it back, applying the restore at start-up.
- Lost the secret key? The database still opens, but stored secrets must be re-entered and every user's 2FA must be
  reset with `user reset-2fa`.

## Upgrading

**Quick start:**

```bash
docker compose -f docker-compose.quickstart.yml pull
docker compose -f docker-compose.quickstart.yml up -d --wait
```

**Production, built from source:**

```bash
git pull
docker compose up -d --wait --build
```

**Production, published image:** put the new version in the `image:` line of `docker-compose.yml`, then

```bash
docker compose pull
docker compose up -d --wait
```

Migrations run automatically at start-up (after a backup). Applied migrations are never edited, so downgrades are not
supported; restore a backup instead. When an API change breaks old clients, the server raises its minimum client
version and old desktops/agents are asked to update.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `required variable PCC_PUBLIC_URL is missing a value` (Compose) | Set `PCC_PUBLIC_URL` in the environment or in `.env`. |
| "PCC_SECRET_KEY (or PCC_SECRET_KEY_FILE) is required in server mode", container restarts | Set one of the two. |
| "Server address must start with https://" | `PCC_PUBLIC_URL` uses `http://` for something other than `localhost`. |
| "Server address must be a domain only" | `PCC_PUBLIC_URL` contains a path. |
| "User accounts are only used in server mode" | `pcc-core user` was run outside the container. Run it with `docker compose exec`. |
| "Could not enter password: no interactive terminal" | Drop `-T`, or pass the password with `-e PCC_NEW_PASSWORD` (see [Users and 2FA](#users-and-2fa)). |
| "Another DevKubbe process is preparing the data folder" | Another command or the server is creating or upgrading the database. Try again when it has finished. |
| "The target already has data" on `transfer import` | The server already has users or projects. Import into a new, empty data volume, before `user add`. |
| 421 "Invalid Host header" | Requests arrive with another host name: fix `PCC_PUBLIC_URL` or add it to `PCC_ALLOWED_HOSTS`. |
| 403 "Origin not allowed" | Add the origin to `PCC_ALLOWED_ORIGINS`. |
| Agent 426 | The desktop app is older than the server requires; update it. |
| Job says "Waiting for the agent" | No online agent has that capability. It runs when one connects. |
| Messages are in the wrong language | Set `PCC_LANG` to `en` or `tr`. For one command: `docker compose exec -e PCC_LANG=en pcc pcc-core user list` (quick start: `docker compose -f docker-compose.quickstart.yml exec -e PCC_LANG=en devkubbe pcc-core user list`). |
