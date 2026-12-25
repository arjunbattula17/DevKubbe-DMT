<div align="center">

<img src="devkubbe.png" width="120" alt="DevKubbe logo">

# DevKubbe

**Mission control for your portfolio of sites and apps — self-hosted, AI-maintained.**

[![License: MIT](https://img.shields.io/github/license/kubilaytinmaz/DevKubbe-DMT)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/kubilaytinmaz/DevKubbe-DMT?include_prereleases&sort=semver)](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/kubilaytinmaz/DevKubbe-DMT/ci.yml?branch=main&label=CI)](https://github.com/kubilaytinmaz/DevKubbe-DMT/actions/workflows/ci.yml)
[![GitHub stars](https://img.shields.io/github/stars/kubilaytinmaz/DevKubbe-DMT?style=flat)](https://github.com/kubilaytinmaz/DevKubbe-DMT/stargazers)

[Docs](docs/getting-started.md) · [Quick start](#quick-start) · [Roadmap](#roadmap) · [Contributing](CONTRIBUTING.md) · [Türkçe](README.tr.md)

</div>

<!-- screenshot: docs/assets/screenshot-dashboard.png (to be added) -->

> **Status:** **beta** (0.9.x). Windows desktop app + Linux Docker server today; macOS and Linux
> desktop builds are planned.

## 💡 Why DevKubbe

Running many websites and apps means many dashboards, many repositories and many small things that quietly break.
DevKubbe watches all of them from one place: it crawls your sites against the strategies and rules you define, turns
gaps into findings and tasks, lets an AI assistant (Claude Code) prepare fixes on request — and then **re-checks** that
the fix actually landed.

```
STRATEGY → RULE → CRAWL → FINDING → TASK → ACTION → RE-CHECK → VERIFICATION → IMPACT → HISTORY
```

**It is** a Windows desktop app with an optional self-hosted team server (Linux, Docker). Your data stays on your
machine or your own server. **It is not** a SaaS and not a crawler-for-hire — it only crawls the sites you add, and it
is deliberately polite:

- only `GET` requests, with a clear User-Agent; `robots.txt` is respected;
- at most **2 concurrent requests per host**, at least **1 second** between requests to the same host (projects on the
  same host share one budget);
- full crawls run in a night window; during the day only home-page availability, SSL and pages you ask for are checked.

## ✨ Features

### 🧭 Daily operations
- **Daily briefing** — the default home view: due tasks, alerts, items waiting for approval, repositories waiting for a
  push, 7-day click change, unread notifications. Unmeasured sources show "could not be read", never "all good".
- **Check calendar** — dated follow-ups (measurements, post-deploy checks, reminders) read from each project's
  `.claude/takvim.json`, split into "your tasks", "Claude's tasks" and measurements.
- **Notifications** and **Inbox** (messages collected from your sites).

### 📝 Blog & content
- **Blog center** — drafts and published posts across your repositories, publishing checklist, cover images, live
  broken-link checks.
- **News radar** — reads feeds you choose (GET only, `robots.txt` respected) and suggests evergreen guides or updates
  to existing posts, guided by each site's article strategy.
- **Images** — image audit across your sites.

### 🚀 Release & indexing
- **Release center** — local Git repositories, pending pushes and Coolify deploys (read-only, plus an explicit
  "redeploy" for admins).
- **Indexing** — Google Search Console, Bing and Yandex indexing status, sitemaps and IndexNow.
- **App store monitoring** — Google Play and App Store Connect apps, states and reviews.

### 📈 Traffic & SEO
- **Traffic** — Search Console performance per site and page.
- **Growth experiments** — one-variable tests (title + meta, or body) measured against a site-wide control. Expected
  gains are labelled as estimates.
- **SEO work**, **changes** (detection on meaningful page fields, not raw HTML) and **reports**.
- **Checks** — security, performance, GEO and UI tests on one page.

### ✅ Findings & review
- **Findings and tasks** — produced by the rules engine from strategies (YAML), with a self-testing detector catalogue.
- **Review queue** — pages to look at in dark/light × mobile/tablet/desktop; nothing is marked "done" on its own.

### 🖥️ Terminals
- Built-in tabbed, split-view terminal for AI CLIs (Claude Code, Codex, Gemini, OpenCode, Qwen Code, GitHub Copilot,
  Amp, Aider) and shells (PowerShell, Command Prompt, Git Bash, WSL). Sessions belong to DevKubbe and end with it;
  keystrokes and output are never logged. Desktop only.

### 👥 Team
- On the team server: users, roles (admin / editor / viewer), project membership, 2FA.

### ⚙️ System
- **Setup** — step-by-step onboarding: add a project from a folder (DevKubbe never writes to it), quick rules, Search
  Console, hosting (Coolify, cPanel/WHM, Plesk, DirectAdmin — read-only), team server, tools, updates.
- **System health**, **jobs**, **settings**, **backups** (weekly restore tests on a temporary copy) and a full
  **audit log** of every user and system action.

<a id="quick-start"></a>

## 🚀 Quick start

### Desktop (Windows)

Download the installer from [GitHub Releases](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases). It installs per
user and does not need administrator rights.

> The installer is not code-signed yet, so Windows SmartScreen shows a warning ("More info" → "Run anyway"). This goes
> away once code signing is in place.

New versions then arrive inside the app via GitHub Releases. Update packages are signed; the app refuses a package
whose signature does not match.

### Team server (Docker)

```bash
docker compose -f docker-compose.quickstart.yml up -d
docker compose -f docker-compose.quickstart.yml exec devkubbe pcc-core user add admin --role admin
```

Connect the desktop app to `http://localhost:8080` (**Settings > DevKubbe server**). The server key is generated on first
start inside the data volume (`secret.key`) — back it up **separately** from your data; without it stored secrets cannot
be decrypted. For a real server behind HTTPS, use `docker-compose.yml` and follow
[docs/self-hosting.md](docs/self-hosting.md). Server images are published on GHCR.

## 📚 Documentation

| Topic | Link |
|---|---|
| Getting started | [docs/getting-started.md](docs/getting-started.md) |
| Self-hosting the team server | [docs/self-hosting.md](docs/self-hosting.md) |
| Desktop app | [docs/desktop.md](docs/desktop.md) |
| Integrations (Search Console, Bing/Yandex, Coolify, GitHub, hosting panels, app stores) | [docs/integrations/README.md](docs/integrations/README.md) |
| AI assistants | [docs/integrations/ai-assistants.md](docs/integrations/ai-assistants.md) |
| Terminals | [docs/terminals.md](docs/terminals.md) |
| Calendar files | [docs/calendar-files.md](docs/calendar-files.md) |
| Architecture | [docs/architecture.md](docs/architecture.md) |
| Extending DevKubbe | [docs/extending.md](docs/extending.md) |
| Security model | [docs/security-model.md](docs/security-model.md) |
| Update server | [docs/update-server.md](docs/update-server.md) |
| Installation profiles | [profiles/README.md](profiles/README.md) |
| Changelog | [CHANGELOG.md](CHANGELOG.md) |

## 🧪 Experimental features

Google offers no API for some Search Console and Play Console actions ("Request indexing", "Validate fix", reading some
Play Console pages). DevKubbe can drive a Chrome profile to do these, but this kind of UI automation may violate
Google's terms. It is therefore **off by default**. You can turn it on under
**Settings > General > Experimental features** — at your own risk.

## 🤖 AI assistants

- DevKubbe does not ship an AI model. You install and log in to the
  [Claude Code](https://docs.claude.com/en/docs/claude-code) CLI yourself; optionally a local
  [Ollama](https://ollama.com/) model is used for small jobs such as translating headlines.
- Automations run only when you click a button, or when you enable them per project.
- Claude sessions run with restricted tools. **DevKubbe never commits or pushes on your behalf** — you review the diff
  and push yourself (from the Release center or your own Git client).

## 🌍 Languages

The interface is available in **English** and **Turkish**. It follows your system language on first start; you can
switch in Settings. Backend messages and AI answers follow the chosen language.

<a id="roadmap"></a>

## 🗺️ Platforms & roadmap

- [x] Windows desktop app (per-user installer, signed in-app updates)
- [x] Linux Docker team server (images on GHCR)
- [x] English and Turkish interface
- [x] Chrome automation behind an experimental switch (off by default)
- [ ] Code-signed Windows installer
- [ ] macOS desktop build — help wanted
- [ ] Linux desktop build — help wanted

See [CHANGELOG.md](CHANGELOG.md) for what changed in each release.

## 🛠️ Development

Prerequisites: Python 3.13 via [uv](https://docs.astral.sh/uv/), Node.js 24 and pnpm 10, Rust (stable).

Run every check (ruff + pytest, tsc + eslint + vitest, cargo check + test, version and migration checks):

```powershell
scripts\check.ps1
```

| Path | What it is |
|---|---|
| `core/` | Python core (`pcc`): API, crawler, rules engine, jobs, database |
| `apps/desktop/` | React + TypeScript UI and the Tauri (Rust) desktop shell |
| `update-server/` | Small, separate public update server |
| `scripts/` | Build, check and maintenance scripts |
| `docs/` | Documentation and architecture decisions |
| `profiles/` | Installation profile templates |

Rules for humans and AI coding agents working in this repository are in [AGENTS.md](AGENTS.md).

## 🤝 Contributing

Contributions are welcome — start with [CONTRIBUTING.md](CONTRIBUTING.md) and the
[good first issues](https://github.com/kubilaytinmaz/DevKubbe-DMT/labels/good%20first%20issue). Every commit needs a
DCO sign-off (`git commit -s`). Working with an AI assistant? There is a [ready-made prompt](CONTRIBUTING.md#ai-prompt).
Please follow the [Code of Conduct](CODE_OF_CONDUCT.md); project roles are described in
[GOVERNANCE.md](GOVERNANCE.md). Planning a fork? Read [FORKING.md](FORKING.md).

## 💬 Community & support

- **Questions and ideas:** [GitHub Discussions](https://github.com/kubilaytinmaz/DevKubbe-DMT/discussions)
- **Bugs and feature requests:** [GitHub Issues](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues)
- **Security vulnerabilities:** report privately as described in [SECURITY.md](SECURITY.md) — please do not open a
  public issue.

## 🏛️ About

DevKubbe is developed by **DMT — Dijitalde Müslümanlar Topluluğu** (Digital Muslims Community) and maintained by
Kubilay Tınmaz ([@kubilaytinmaz](https://github.com/kubilaytinmaz)).

## 📄 License

DevKubbe is licensed under the [MIT License](LICENSE) — Copyright © DMT — Dijitalde Müslümanlar Topluluğu. You may use,
change and share it freely as long as the copyright and license notice stay in every copy. See [NOTICE](NOTICE).

**Trademark:** the "DevKubbe" name and logo are **not** covered by the MIT License. Forks and modified builds must use a
different name and logo. See [TRADEMARKS.md](TRADEMARKS.md).

## 🙏 Acknowledgements

DevKubbe stands on the shoulders of many open-source projects and design works. The full list with licenses is in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## ⭐ Star history

<a href="https://star-history.com/#kubilaytinmaz/DevKubbe-DMT&Date">
  <img src="https://api.star-history.com/svg?repos=kubilaytinmaz/DevKubbe-DMT&type=Date" alt="Star history chart" width="600">
</a>
