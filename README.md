<div align="center">

<img src="devkubbe.png" width="120" alt="DevKubbe logo">

### Founders and developers: [Kubilay Tınmaz](https://github.com/kubilaytinmaz) · [Ömer Aktaş](https://github.com/OmerAktas1)

# DevKubbe

**One calm control room for all your websites and apps — on your own computer or your own server.**

[![License: MIT](https://img.shields.io/github/license/kubilaytinmaz/DevKubbe-DMT)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/kubilaytinmaz/DevKubbe-DMT?include_prereleases&sort=semver)](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/kubilaytinmaz/DevKubbe-DMT/ci.yml?branch=main&label=CI)](https://github.com/kubilaytinmaz/DevKubbe-DMT/actions/workflows/ci.yml)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-2dd4bf)](#contribute)

<a href="https://github.com/kubilaytinmaz/DevKubbe-DMT/releases/download/v0.9.8/DevKubbe-Setup-0.9.8.exe"><img src="docs/assets/download-windows.svg" height="56" alt="Download for Windows"></a>
<a href="https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/34"><img src="docs/assets/download-macos.svg" height="56" alt="macOS: in development"></a>

[Screenshots](#screenshots) · [Try it](#try-it) · [Features](#features) · [Contribute](#contribute) · [Docs](docs/getting-started.md) · [Türkçe](README.tr.md)

<img src="docs/assets/en/map.webp" width="900" alt="DevKubbe home page: visitor map with countries, click share per site and live status panels">

<sub>All names and numbers in the screenshots are invented demo data.</sub>

</div>

## 👋 What is it?

If you look after more than one website or app, you know the routine: Search Console in one tab, the store console in
another, deploys in a third, and a note somewhere saying "check this again in two weeks".

DevKubbe brings all of that together and tells you **what needs you today**. It visits your own sites, checks them
against rules you choose, turns problems into tasks, can ask an AI assistant to prepare the fix, and then **looks again
to see whether the fix really arrived**.

```
CRAWL → FINDING → TASK → FIX → YOU APPROVE → RE-CHECK → DID IT HELP?
```

It is free, open source (MIT) and runs on **your** machine. There is no DevKubbe account and no telemetry.

> **Status:** beta (0.9.x). Windows desktop app and Linux Docker server today; macOS and Linux desktop builds are open
> for contributors.

<a id="screenshots"></a>

## 📸 Screenshots

| | |
|---|---|
| <img src="docs/assets/en/home.webp" alt="Daily briefing with your tasks, alerts, repositories waiting for a push and the traffic change"><br>**Daily briefing.** Open it in the morning: your tasks, what is broken, what waits for a push. | <img src="docs/assets/en/traffic.webp" alt="Traffic page with clicks, impressions, CTR, position and a flow diagram from search engines to sites"><br>**Traffic.** Clicks from Google and Bing for all sites, compared with the previous period. |
| <img src="docs/assets/en/findings.webp" alt="Findings page listing problem clusters such as titles that are too short"><br>**Findings.** Problems grouped by cause, so you fix forty pages with one change. | <img src="docs/assets/en/calendar.webp" alt="Check calendar with overdue and today's tasks, split into your tasks, Claude's tasks and measurements"><br>**Check calendar.** "Look at this again on the 15th" — split into your tasks, the assistant's tasks and measurements. |
| <img src="docs/assets/en/apps.webp" alt="Apps page with store status, items needing attention and download trend"><br>**Apps.** Google Play and App Store side by side: reviews, rejected versions, downloads. | <img src="docs/assets/en/release.webp" alt="Commit and push and deploy page with recent deploys and a release line from local folder to live site"><br>**Commit & Push & Deploy.** Where is my change stuck: on my computer, on GitHub or on the server? |
| <img src="docs/assets/en/blog.webp" alt="Blog center with publishing line, sites and a list of posts"><br>**Blog center.** Drafts and published posts of every site, with a publishing checklist. | <img src="docs/assets/en/indexing.webp" alt="Indexing page with a funnel from sitemap pages to indexed pages"><br>**Indexing.** Which pages Google knows, which it left out, and why. |

<a id="try-it"></a>

## 🚀 Try it

### 1. Install it (Windows 10/11)

Download the installer from [**Releases**](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases/latest) and run it. No
administrator rights needed. The first start asks what you want to use it for and guides you from there.

> The installer is not code-signed yet, so Windows SmartScreen shows a warning ("More info" → "Run anyway"). Updates
> arrive inside the app; they are signed and the app refuses a package whose signature does not match.

### 2. Just look around with demo data (no sites, no Rust needed)

You need [uv](https://docs.astral.sh/uv/), Node.js 24 and pnpm 10. This fills an empty folder with the invented sites you
see above and opens DevKubbe in your browser at <http://127.0.0.1:1420>:

```powershell
git clone https://github.com/kubilaytinmaz/DevKubbe-DMT.git C:\src\devkubbe
cd C:\src\devkubbe
pnpm install
uv run --project core python scripts/demo_data.py C:\src\devkubbe-demo
scripts\dev-web.ps1 -DataDir C:\src\devkubbe-demo
```

### 3. Run a team server (Docker)

```bash
curl -fsSLO https://raw.githubusercontent.com/kubilaytinmaz/DevKubbe-DMT/main/docker-compose.quickstart.yml
docker compose -f docker-compose.quickstart.yml up -d --wait
docker compose -f docker-compose.quickstart.yml exec devkubbe pcc-core user add admin --role admin
```

Then connect the desktop app to `http://localhost:8080` in **Settings › Server and agent**. The server key is created on
first start inside the data volume (`secret.key`): back it up **separately** from your data, because stored secrets cannot
be decrypted without it. For a real server behind HTTPS follow [docs/self-hosting.md](docs/self-hosting.md).

<a id="features"></a>

## ✨ Features

| Area | What you get |
|---|---|
| 🧭 **Every day** | Daily briefing, check calendar, notifications, inbox for messages from your sites, visitor map |
| 🔎 **Site health** | Crawler with your own rules (YAML), findings and tasks, change detection, uptime and SSL alerts, security and AI-crawler checks, image audit |
| 📈 **Search** | Google Search Console, Bing and Yandex: traffic, index status, sitemaps, growth experiments measured against a control group |
| 📝 **Content** | Blog center, publishing checklist, cover images, news radar that suggests topics from feeds you choose |
| 🚀 **Release** | Pending changes in your repositories. When *you* press the button it commits and pushes them; Coolify deploys are followed and can be redeployed after a confirmation |
| 📱 **Apps** | Google Play and App Store Connect: versions, reviews, downloads, crash rates |
| 🖥️ **Terminals** | Tabs and split view for Claude Code, Codex, Gemini, OpenCode, Qwen Code, Copilot, Amp, Aider, PowerShell, Git Bash and WSL. Keystrokes and output are never logged |
| 👥 **Team** | Optional server with users, roles (admin, editor, viewer), project membership and mandatory 2FA |
| 🛟 **Safety net** | Automatic backups that are test-restored every week, full audit log |

Planned and switched off in this version: sending IndexNow pings and PageSpeed measurements.

## 🤝 What you can rely on

- **It does not guess.** A value that was not measured is shown as "not measured", never as 0 or "all good".
- **You stay in charge.** AI sessions run with restricted tools and are not allowed to commit or push. Adding a project
  never writes to its folder. Commits and pushes happen only when you press the button.
- **It is a polite visitor.** It only visits sites you add: at most **2 requests at a time** per server and at least
  **1 second** between them, the crawler respects `robots.txt` and says who it is. Scheduled full crawls run at night; the
  first crawl of a new site and the crawls you start run right away. The exceptions (a small weekly security check and a
  simulated AI-crawler visit) are listed in the [security model](docs/security-model.md#crawler-politeness).
- **Your data stays with you.** Secrets are encrypted (Windows DPAPI or AES-256-GCM). What DevKubbe connects to by itself is
  listed in [Network connections](docs/security-model.md#network-connections).

<a id="contribute"></a>

## 💚 Build it with us

DevKubbe started as the tool of one small team. We opened it because we want it to become better than what one team can
make. **You do not need to be an expert, and you do not need to write code.** A typo, an unclear sentence or a good
question helps too. English and Turkish are both welcome.

| I want to… | Start here |
|---|---|
| 🌱 make a first small change | [Good first issues](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) |
| 🐞 report something broken | [Bug report](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/new?template=bug_report.yml) |
| 💡 suggest an idea | [Feature request](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/new?template=feature_request.yml) or [Discussions](https://github.com/kubilaytinmaz/DevKubbe-DMT/discussions) |
| 🌍 improve the translation or the docs | [Translations](CONTRIBUTING.md#translations) |
| 🍎 🐧 bring the desktop app to macOS or Linux | [macOS build](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/34) · [Linux build](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/35) |
| 🧩 add a rule, a hosting panel, a blog format | [Extending DevKubbe](docs/extending.md) — short recipes for each |
| 🤖 contribute with an AI assistant | [Ready-made prompt](CONTRIBUTING.md#ai-prompt) to paste into Claude Code, Codex or Gemini |

**The short way to your first pull request**

1. Open the demo ([Try it, step 2](#try-it)) and find something you would like to be better.
2. Say hello in the issue, or open one, so that nobody does the same work twice.
3. Fork, create a branch, change it, run `scripts\check.ps1`. The same checks run on GitHub.
4. Sign off your commit (`git commit -s`) and open the pull request. We review it, and we answer questions gladly.

Details: [CONTRIBUTING.md](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Governance](GOVERNANCE.md)

## 🧱 How it is built

| Path | What it is |
|---|---|
| `core/` | Python 3.13: API (FastAPI), crawler, rules engine, jobs, SQLite database |
| `apps/desktop/` | React + TypeScript interface and the Tauri (Rust) desktop shell |
| `update-server/` | Optional small server for your own update channel |
| `scripts/` | Build, check and maintenance scripts, demo data |
| `docs/` | Documentation and architecture decisions |
| `profiles/` | Installation profile templates |

[Architecture](docs/architecture.md) explains how the parts work together. The rules for people and AI agents working on
the code are in [AGENTS.md](AGENTS.md).

## 📚 Documentation

[Getting started](docs/getting-started.md) · [Desktop app](docs/desktop.md) · [Self-hosting](docs/self-hosting.md) ·
[Integrations](docs/integrations/README.md) · [AI assistants](docs/integrations/ai-assistants.md) ·
[Terminals](docs/terminals.md) · [Calendar files](docs/calendar-files.md) · [Architecture](docs/architecture.md) ·
[Extending](docs/extending.md) · [Security model](docs/security-model.md) · [Update server](docs/update-server.md) ·
[Changelog](CHANGELOG.md)

## 🤖 AI and experimental parts

- DevKubbe ships no AI model and holds no AI key. It starts tools you installed and signed in to yourself, such as
  [Claude Code](https://docs.claude.com/en/docs/claude-code); a local [Ollama](https://ollama.com/) model is optional. AI
  work starts when you press a button or switch on an automation.
- Google offers no API for a few Search Console and Play Console actions. DevKubbe can do them through a Chrome window, but
  that may be against Google's terms. It is **off by default** (**Settings › General › Experimental features**) and at your
  own risk.

## 🗺️ Roadmap

- [x] Windows desktop app with signed in-app updates
- [x] Linux Docker server, images on GHCR
- [x] English and Turkish interface
- [ ] Code-signed Windows installer
- [ ] macOS desktop build — [help wanted](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/34)
- [ ] Linux desktop build — [help wanted](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues/35)

## 💬 Questions and security

Questions and ideas: [Discussions](https://github.com/kubilaytinmaz/DevKubbe-DMT/discussions). Bugs:
[Issues](https://github.com/kubilaytinmaz/DevKubbe-DMT/issues). Please report security problems **privately** as described
in [SECURITY.md](SECURITY.md).

## 📄 License and name

[MIT](LICENSE) — Copyright © DMT — Dijitalde Müslümanlar Topluluğu (Digital Muslims Community) and contributors. Use it,
change it and share it, as long as the copyright and license notice stay in every copy. DevKubbe is developed by DMT and
maintained by Kubilay Tınmaz ([@kubilaytinmaz](https://github.com/kubilaytinmaz)).

The name "DevKubbe" and the logo are not part of the MIT License: forks and modified builds need their own name and logo
([TRADEMARKS.md](TRADEMARKS.md), [FORKING.md](FORKING.md)). DevKubbe stands on the shoulders of many open-source projects,
listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Thank you!

<div align="center">

**If DevKubbe is useful to you, a ⭐ helps others find it.**

</div>
