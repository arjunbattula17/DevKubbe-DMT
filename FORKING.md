# Forking DevKubbe

Forks are welcome (see [TRADEMARKS.md](TRADEMARKS.md) for naming). To ship your own builds you need your own
update signing key, application identity and update source; otherwise your installers cannot update or would try to
update from the official channel.

1. **Name and identity**: change `productName`, `mainBinaryName` and `identifier` in
   `apps/desktop/src-tauri/tauri.conf.json` and the icons in `apps/desktop/src-tauri/icons/`. The identifier decides
   where Windows keeps app state; changing it later breaks updates for existing installs.
2. **Update signing key**: run `scripts/update-key.ps1` once. It creates a private key (keep it secret and backed
   up) and prints the public key; put the public key into `plugins.updater.pubkey` in `tauri.conf.json`.
3. **Update source**: edit `apps/desktop/src/update-source.json`:
   - `"github": "<owner>/<repo>"` to use the GitHub Releases of your fork (recommended), or
   - `"url": "https://updates.example.com"` for a self-hosted [update server](docs/update-server.md).
4. **CI release**: add the repository secrets `TAURI_SIGNING_PRIVATE_KEY` (content of the private key file) and
   `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`, bump the version with `python scripts/bump_version.py <version>`, commit and
   push a tag `v<version>`. `.github/workflows/release.yml` builds the installer, writes `latest.json` and publishes
   images to `ghcr.io/<owner>/devkubbe`.
5. **Docker image names**: `docker-compose.quickstart.yml` points at `ghcr.io/kubilaytinmaz/devkubbe`; change it to
   your registry.
6. **Defaults**: put installation-specific defaults into a `profile.yaml` (see `profiles/`), not into code.
