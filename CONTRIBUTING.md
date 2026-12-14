# Contributing to DevKubbe

Thank you for your interest in DevKubbe! Bug reports, ideas, translations, documentation and code are all welcome.

The maintainer reads **Turkish** primarily, but issues and pull requests in **English or Turkish** are equally welcome.
Write in whichever language you are comfortable with.

Please also read the [Code of Conduct](CODE_OF_CONDUCT.md) and the engineering rules in [AGENTS.md](AGENTS.md) —
they apply to humans and AI coding agents alike.

## Reporting bugs and requesting features

- Search the existing issues first.
- Open a new issue using the matching issue template (bug report or feature request).
- For bugs, include: DevKubbe version (Settings > Updates), desktop or server mode, Windows version, steps to
  reproduce, what you expected and what happened. Remove any secrets, domains or personal data from logs and
  screenshots.
- **Security vulnerabilities must not be reported in public issues.** Follow [SECURITY.md](SECURITY.md).

## Finding something to work on

- Issues labelled **`good first issue`** are small and well-scoped — a good place to start.
- Issues labelled **`help wanted`** are where outside help is especially valuable (for example macOS and Linux desktop
  builds).
- For larger changes, please open an issue (or comment on an existing one) before you start, so we can agree on the
  approach.

## Development setup

You need:

- Python 3.13 via [uv](https://docs.astral.sh/uv/)
- Node.js 24 and pnpm 10
- Rust (stable)
- Windows for the desktop app (the server and core tests also run on Linux/Docker)

```powershell
git clone https://github.com/kubilaytinmaz/DevKubbe-DMT.git
cd devkubbe
pnpm install
cd core; uv sync; cd ..
```

Useful commands (from the repository root):

| Command | What it does |
|---|---|
| `pnpm dev` | Runs the desktop app (Tauri) in development mode |
| `pnpm web` | Runs only the UI dev server |
| `scripts\check.ps1` (or `pnpm check`) | Runs every quality check |

Keep the clone at a short path on Windows (for example `C:\src\devkubbe`); long paths are not enabled.

## Running the checks

Before opening a pull request, run:

```powershell
scripts\check.ps1
```

It runs, in order:

- version sync across all files (`scripts/bump_version.py --check`)
- **ruff** and **pytest** for the core
- migration and baseline checks
- ruff and pytest for `update-server/`
- **tsc**, **eslint** (`--max-warnings 0`) and **vitest** for the UI
- `cargo check` and `cargo test` for the Tauri shell

CI runs the same checks (plus a gitleaks secret scan) on every pull request. Please do not run `prettier`; the
repository has no Prettier configuration.

## Code style

- Every source file (`.py`, `.ts`, `.tsx`, `.rs`, `.mjs`) starts with the license header
  `SPDX-License-Identifier: MIT` and the copyright line. `python scripts/license_headers.py` adds it to new files;
  CI rejects files without it.

- **Python:** ruff (configured in `core/pyproject.toml`). Python 3.13.
- **TypeScript/React:** eslint + `tsc --noEmit`. No literal strings in JSX — all text comes from the i18n dictionaries.
- **Rust:** standard `cargo` formatting conventions.
- Tests must not access the network, real websites, Google APIs, GitHub or Chrome. Use mocks.
- Never edit an existing migration; add a new numbered one.
- See [AGENTS.md](AGENTS.md) for the full list of rules.

## Translations

The interface is available in Turkish and English.

- UI strings: `apps/desktop/src/i18n/locales/tr.ts` (Turkish, the reference shape) and
  `apps/desktop/src/i18n/locales/en/*.ts` (English). Every key must exist in both; the `Messages` type turns a
  missing or extra key into a compile error.
- Core (server-side) messages are written in Turkish in the code and translated in
  `core/src/pcc/locales/en.json`. Run `uv run --project core python scripts/extract_core_messages.py` to add new
  entries, then fill in the English text. CI fails if an entry is left untranslated.
- Improvements to existing English wording are very welcome. If you would like to add a new language, please open an
  issue first.

## Branches and pull requests

1. Fork the repository and create a branch from `main` (for example `fix/crawl-timeout` or `feat/macos-build`).
2. Keep each pull request focused on one change. Add or update tests.
3. Make sure `scripts\check.ps1` passes.
4. Open a pull request against `main` and describe what changed and why. Link the related issue.
5. A maintainer will review it. `main` is protected; changes are merged only after CI passes.

## Commit messages

- Write a short, descriptive summary line (about 72 characters or less), in English or Turkish, for example
  `Crawler: skip /cdn-cgi/ paths in broken-link check`.
- Add a body if the reason for the change is not obvious.
- Sign off every commit (see below).

## Developer Certificate of Origin (DCO)

DevKubbe uses the [Developer Certificate of Origin](https://developercertificate.org/) instead of a contributor licence
agreement. By signing off a commit you certify that you wrote the change, or otherwise have the right to submit it
under the project's open-source licence (MIT).

Sign off by adding the `-s` flag:

```bash
git commit -s -m "Describe your change"
```

This appends a line like the following to the commit message, using your Git name and e-mail:

```
Signed-off-by: Your Name <you@example.com>
```

Every commit in a pull request must be signed off. If you forgot, you can fix the last commit with
`git commit --amend -s --no-edit`, or several commits with `git rebase --signoff main`, then force-push your branch.

## What not to commit

- Databases and data folders (`*.db`, `veri/`, anything from `%LOCALAPPDATA%\ProjectControlCenter`).
- Secrets: `.env` files, API keys, tokens, signing keys and certificates (`*.p8`, `*.pem`, `*.key`, `*.pfx`, …).
- Logs, build output (`dist/`, `target/`, `node_modules/`), installers and large binaries.
- Personal or customer data (domains, Search Console exports, screenshots containing private information).

The `.gitignore` covers the common cases and CI runs a secret scan, but please double-check your diff.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
