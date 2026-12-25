# AGENTS.md

Rules for AI coding agents and humans working in this repository. They exist because each one was learned the hard
way. When in doubt, ask in the issue or PR instead of guessing.

## Before you finish

- Run `scripts\check.ps1` (PowerShell). It must pass: version sync, ruff + pytest (core), migration and baseline
  checks, update-server tests, tsc + eslint + vitest (UI), cargo check + test (shell). CI runs the same checks.
- Do **not** run `prettier` — the repo has no Prettier config and it would reformat every file.
- Do not commit or push unless the maintainer asks. Sign off every commit (`git commit -s`, see CONTRIBUTING.md).
- Every source file starts with the SPDX header (`SPDX-License-Identifier: MIT` + copyright line); run
  `python scripts/license_headers.py` for new files. CI checks it.

## Data safety

1. **Migrations are never edited.** A schema change is a new, numbered file in `core/src/pcc/db/migrations/`.
   Older migrations are folded into `core/src/pcc/db/baseline.sql` (its first line names the last one); use the
   next free number after both the baseline and the existing files. Regenerate the baseline with
   `scripts/make_baseline.py` only when you are deliberately moving the baseline. CI rejects duplicate numbers and
   changes to applied migrations (`scripts/check_migrations.py`).
2. **User data is not deleted.** Projects are archived, removed items are flagged (e.g. `removed_at`), manual backups
   are never pruned automatically.
3. **Secrets** are stored only through `pcc.credentials` (desktop: Windows DPAPI; server: AES-256-GCM with
   `PCC_SECRET_KEY`). APIs never return a secret; logs are redacted by `pcc.logsetup`. Never write keys or tokens to
   the repo, logs or audit entries.
4. **Every user or system action is recorded** with `AuditLog.record`.
5. **Never show an unmeasured value as healthy, `0` or "OK".** If an engine has not run or a source could not be read,
   say so ("not measured", "could not be read"). A network failure is SKIPPED, never PASSED.

## Core (Python, `core/`)

- Start every subprocess (git, claude, …) with `stdin=subprocess.DEVNULL`. On desktop the core's stdin is the shell's
  control channel; inheriting it hangs Git for Windows. `tests/test_subprocess_stdin.py` enforces this.
- User-supplied YAML/JSON is parsed only through `pcc.strategy.schema.load_text` (size/depth limits), never
  `yaml.load` directly.
- Validation errors shown to users go through `pcc.i18n.error_message`; pydantic's raw `msg` never reaches the UI.
- User-facing core messages stay **Turkish in the code** and are translated through
  `core/src/pcc/locales/en.json`. After adding or changing a message run
  `uv run --project core python scripts/extract_core_messages.py` and fill in the English text; CI fails on
  untranslated entries (`--check`).
- New data files bundled with the core (SQL, YAML, …) must also be added to `core/pcc-core.spec` (`datas`) and to the
  package check in `scripts/build-core.ps1`.
- Rules engine: a new detector needs a catalogue entry, a params schema and at least 3 examples in
  `rules/suite/<name>.yaml`. If detector behaviour changes, bump `ENGINE_VERSION` in `rules/model.py`.

## Crawler politeness (do not raise without maintainer approval)

- The page crawler: GET only, `robots.txt` respected, honest User-Agent.
- At most 2 concurrent requests per host, at least 1000 ms between request starts to the same host. This holds for every
  module that visits user sites (crawler, verification, images, security check, AI crawler check): use the crawler's budget.
- Scheduled full crawls only in the night window. The exceptions are listed in `docs/security-model.md`; a new kind of
  visit is added to that list in the same change.
- Outbound connections to internal networks are blocked by `pcc.egress` (SSRF protection).

## Server mode and permissions

- When you add an API endpoint, review the role table in `core/src/pcc/server_guard.py`. Default: GET for everyone,
  changes **admin only**. Open a write to editors only deliberately (`EDITOR_WRITE`); endpoints whose read is
  sensitive go to `ADMIN_ONLY`.
- Endpoints returning project data must be filtered with `pcc.team.access` (project membership).
- Anything that needs a local resource (repository, Claude CLI, Chrome) runs on a desktop agent, not on the server.
- Coolify integration is read-only plus an explicit, confirmed "redeploy". Do not add calls that change settings,
  environment variables, or stop/delete applications.

## Experimental Chrome automation

Driving Search Console / Play Console through Chrome is behind the `experimental.chrome_automation` setting (off by
default; Settings > General > Experimental features). Any new code path that automates a Google UI must check this
flag. In tests always use the fake requester; never connect to a real Chrome.

## AI automation

- DevKubbe never commits, pushes, deletes files or switches branches through Claude sessions. Tool restrictions live in
  `core/src/pcc/claude/runner.py`; `--dangerously-skip-permissions` is never used.
- Automations start only on a user click or after the user switched them on.

## UI (React + TypeScript, `apps/desktop/`)

- All UI strings live in `apps/desktop/src/i18n/locales/` — `tr.ts` and `en/*.ts`. Update **both** languages; the
  `Messages` type enforces the same shape, so a missing key is a compile error.
- No literal strings in JSX (ESLint `react/jsx-no-literals`). Read text from `tr` (`@/i18n/tr`, the dictionary of the
  selected language).
- The UI is always the dark HUD theme; do not add light-theme colours.
- New continuous animations must stop under reduced motion (`data-hareket="azaltilmis"`) and in the "off" quality mode.
- Lazy-loaded pages must not be imported statically from another page (it defeats code splitting).

## Versions

- Bump the version in every file at once with `python scripts/bump_version.py X.Y.Z`; `--check` verifies they match.
  Bump it for every package that changes the UI or shell, otherwise installed apps will not see the update.
- Version pins are intentional: TypeScript `~6.0`, ESLint `^9`, Python 3.13. Check compatibility before upgrading.
- If the API changes in a way that breaks older clients, raise `pcc.compat.MIN_CLIENT_VERSION`.

## Trying your change

`scripts/demo_data.py <empty folder>` creates an invented portfolio (sites, findings, traffic, apps, repositories); open it
with `scripts\dev-web.ps1 -DataDir <folder>`. Screenshots for the README come only from this data
(`apps/desktop/tests/e2e/readme-shots.mjs`). Never use a real data folder for screenshots, tests or examples.

## Tests

- Tests must not hit the network, real sites, GitHub, Google APIs, Chrome or Ollama. Use mocks / fake transports.
- New behaviour comes with tests; changed decision rules update their tests in the same change.

## Files and encoding

- No invisible characters in source (BOM, soft hyphen, direction marks). If you need one, use a `\uXXXX` escape and
  scan the file afterwards.
- Do not write or edit files containing Windows paths (especially `.ps1`) through Python string literals: escapes such
  as `\b` or `\0` end up as control characters. Use an editor or the edit tool.
- Do not build complex files through long shell heredocs (quoting breaks); write a script file and run it.
- In Git Bash, arguments like `/S` can be rewritten as paths; run installer tests from PowerShell. For
  `docker exec ... /srv/...` set `MSYS_NO_PATHCONV=1`.
- The repository is kept at a short path on Windows (long paths are disabled).

## Never commit

Databases (`*.db`), `.env` files, keys and certificates (`*.p8`, `*.pem`, `*.key`, …), logs, build output, or any
customer/personal data. CI runs gitleaks.
