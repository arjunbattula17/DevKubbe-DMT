# Forking DevKubbe

Forks are welcome (see [TRADEMARKS.md](TRADEMARKS.md) for naming). To ship your own builds you need your own
update signing key, application identity and update source; otherwise your installers cannot update or would try to
update from the official channel.

1. **Name and identity**: change `productName`, `mainBinaryName` and `identifier` in
   `apps/desktop/src-tauri/tauri.conf.json` and the icons in `apps/desktop/src-tauri/icons/`. The identifier decides
   where Windows keeps app state; changing it later breaks updates for existing installs.
2. **Update signing key**: run `scripts\update-key.ps1` once. It creates a private key in `%USERPROFILE%\.pcc-imza\`
   and prints the public key; put the public key into `plugins.updater.pubkey` in `tauri.conf.json`. Keep the private
   key secret and back it up together with its password: the stored password file opens only under your Windows
   account, so copy the password itself into a password manager (`scripts\update-key.ps1 -CopyPassword`). If
   either is lost, installed apps cannot be updated any more.
3. **Update source**: edit `apps/desktop/src/update-source.json`:
   - `"github": "<owner>/<repo>"` to use the GitHub Releases of your fork (recommended), or
   - `"url": "https://updates.example.com"` for a self-hosted [update server](docs/update-server.md).
4. **CI release**: `.github/workflows/release.yml` builds the installer in a job without secrets and signs it in a
   second job that runs in the GitHub environment `release`. Set it up once:
   - Create the environment `release` (*Settings > Environments*). Limit it to tags matching `v*`; add yourself as a
     required reviewer if you want to approve every release by hand.
   - Add both secrets **to that environment**, not to the repository. Every workflow can read repository secrets,
     including one that a collaborator pushes to a branch.
     - `TAURI_SIGNING_PRIVATE_KEY`: the content of `%USERPROFILE%\.pcc-imza\pcc-guncelleme.key`
       (`Get-Content "$env:USERPROFILE\.pcc-imza\pcc-guncelleme.key" -Raw | Set-Clipboard`).
     - `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`: run `scripts\update-key.ps1 -CopyPassword`. It decrypts the stored
       password (`parola.dpapi` in the same folder) to the clipboard without printing it.

   To release, bump the version with `python scripts/bump_version.py <version>`, commit and push a tag `v<version>`.
   To rebuild an existing tag, start the workflow by hand and pick that tag under *Use workflow from* as well.
   Nothing else needs editing: the download address in `latest.json` and the image name `ghcr.io/<owner>/devkubbe`
   follow the repository the workflow runs in. The image tag `latest` moves only with the highest final version.
5. **Docker image names**: `docker-compose.quickstart.yml` points at `ghcr.io/kubilaytinmaz/devkubbe`; change it to
   your registry.
6. **Defaults**: put installation-specific defaults into a `profile.yaml` (see `profiles/`), not into code.
