# GitHub (Git tracking on a server)

On the desktop, DevKubbe reads Git history from your local working copies. A team server has no working copies, so it
mirrors your repositories from GitHub **read-only**.

## What it does

- Keeps a blobless bare mirror per project under `/srv/pcc/data/git/` and fetches every `crawl.git_minutes`
  (default 10). It never pushes or writes to any repository.
- Attributes pushes to people: first by GitHub's verified pusher (repository activity) matched to the user's
  **GitHub login**, then by commit e-mail; otherwise "unknown author". Only admins edit a user's Git identity
  (**Settings › Users and agents**).
- Task linking: a commit message containing `PCC-123` advances task 123 of the same project (in progress/done →
  live), then waits for the deploy and starts live verification. (The `PCC-` prefix is historical and kept.)
- Snapshot of the default branch (`/srv/pcc/data/git-snapshot/`) is used to read project files on the server: the
  [calendar and radar files](../calendar-files.md), blog sources, `MAKALE-STRATEJISI.md` and project logos. Images
  are not downloaded (empty placeholders), symlinks and `..` paths are skipped, and nothing is written to the
  snapshot. Unpushed changes are not visible to the server.
- After a push to `main`, crawling of that project pauses for `crawl.deploy_quiet_minutes` (default 20) while the
  deploy runs.

## Create a token

Use a **fine-grained personal access token**:

- **Repository access:** only the repositories DevKubbe should track.
- **Permissions:** `Contents: Read-only` and `Metadata: Read-only`. Nothing else.
- Set an expiry and put the renewal date in your calendar.

Enter it in **Settings › Keys and services › GitHub read token** (admin). The token is validated against GitHub
before it is saved, stored with AES-256-GCM, and cannot be read back.

## How the token is used

- Passed to `git` through environment variables (`GIT_CONFIG_*`) scoped to `https://github.com/` only, never on the
  command line, in logs or API responses.
- A token that has never been used successfully is not shown as healthy.

## Desktop

The desktop app does not need a token: it reads your local clones and keeps its own blobless bare copies under the
data folder. It never writes to your repositories; commits and pushes happen only when you press the buttons in
**Commit & Push & Deploy**.
