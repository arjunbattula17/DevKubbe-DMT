# Getting started

DevKubbe is a Windows desktop operations console for people who run several websites. It crawls your sites against
rule sets ("strategies"), turns gaps into findings and tasks, reads Google Search Console / Bing / Yandex data, and can
hand well-scoped fixes to Claude Code, then **verifies** the result instead of trusting it.

It runs fully on one PC. A self-hosted team server is optional ([self-hosting.md](self-hosting.md)).

## 1. Install the desktop app

1. Open the [GitHub Releases](https://github.com/kubilaytinmaz/DevKubbe-DMT/releases) page and download
   `DevKubbe-Setup-<version>.exe` from the latest release. A `.sha256` file is published next to it if you want to
   check the download:

   ```powershell
   Get-FileHash .\DevKubbe-Setup-<version>.exe -Algorithm SHA256
   ```

2. Run the installer. It is a per-user install (no administrator rights needed) into `%LOCALAPPDATA%\DevKubbe\`.
3. **SmartScreen:** the installer is not code-signed with a commercial certificate, so Windows may show
   "Windows protected your PC". Click **More info → Run anyway** if the file came from the official release page and
   the checksum matches.

Requirements: Windows 10/11 x64 with Microsoft Edge WebView2 (preinstalled on Windows 11).

Later versions arrive inside the app (see [desktop.md](desktop.md#in-app-updates)); you do not need to download the
installer again.

## 2. First run

- **Language.** The UI is available in English and Turkish. On first start the language follows your system
  language (Turkish system → Turkish, anything else → English). Change it in the welcome dialog or in
  **Settings › General**; the app reloads to apply it.
- **Welcome dialog.** A fresh install asks once what you want to use DevKubbe for (my site, blog, mobile app,
  development) and keeps the matching pages in the menu; the rest stay under "All pages". **I'll do it myself** opens
  Setup, **Later** closes the dialog. The home page then shows "Your first steps".
- **Set up with AI (optional).** In Setup, an assistant such as Claude Code can ask you a few questions and write a setup
  plan. It has no access to DevKubbe: you see the plan first, and nothing is added until you confirm it. You can also copy
  the prompt into any other assistant and paste its answer back.
- **Only looking around?** `scripts/demo_data.py` fills an empty data folder with invented sites
  ([README](../README.md#try-it)).
- **Tray.** Closing the window keeps DevKubbe running in the system tray so scheduled jobs (night crawl, uptime
  checks, GSC sync) continue. Quit from the tray menu.

## 3. The Setup page

**System › Setup** lists sections. Each one works on its own; the status of a section is computed only from
measured data, so you will see "Could not measure" rather than a guessed "Done".

| Section | What you do | Required |
|---|---|---|
| Projects | Type the address of your site, or choose its code folder. Adding a project writes nothing to the folder; DevKubbe reads it, finds the domain and starts the first crawl. A folder that is not a Git repository still works for crawling; publishing and content features stay off. | Yes |
| Rules | Activates the built-in strategies for your projects ("quick setup"). Activation is always your click. | Recommended |
| Google Search Console | Connect with **your own** Google OAuth client. See [integrations/search-console.md](integrations/search-console.md). | Optional |
| Hosting | Connect Coolify servers ([integrations/coolify.md](integrations/coolify.md)) and/or cPanel, WHM, Plesk, DirectAdmin panels ([integrations/hosting-panels.md](integrations/hosting-panels.md)). | Optional |
| DevKubbe server | Connect this app to a team server, or keep running standalone. See [self-hosting.md](self-hosting.md). | Optional |
| Tools | Shows which external tools were found on this PC (Claude Code, Git, Ollama, AI CLIs). DevKubbe never installs anything; it only shows install hints. | Optional |
| Updates | Shows the configured update source and whether a newer version exists. | Optional |

After the first crawl finishes, findings and dashboards fill in. Nightly full crawls run between 02:00 and 06:00 local
time; during the day only the home page (every 5 minutes), SSL (daily) and on-demand page checks run.

## 4. Where your data lives

| What | Where |
|---|---|
| Program files | `%LOCALAPPDATA%\DevKubbe\` |
| User data | `%LOCALAPPDATA%\ProjectControlCenter\` |
| Database | `...\ProjectControlCenter\data\pcc.db` (SQLite) |
| Logs, backups, exports | `...\ProjectControlCenter\logs\`, `backups\`, `exports\` |
| Installation profile (optional) | `...\ProjectControlCenter\profile.yaml` |

The data folder keeps its historical name (the project was called "Project Control Center" before 0.7.2). Changing it
would break existing installs, so it stays.

Secrets (API keys, OAuth tokens) are stored encrypted with Windows DPAPI: they can only be decrypted by the same
Windows user on the same machine. Uninstalling the app does **not** delete the data folder.

### Installation profile (`profile.yaml`)

A profile keeps installation-specific defaults out of the code: repository search folders, time zone, crawl window,
experimental switches and Gündem Radarı presets. Copy [`profiles/example.yaml`](../profiles/example.yaml) to
`%LOCALAPPDATA%\ProjectControlCenter\profile.yaml` (or point the `PCC_PROFILE` environment variable at a file) and
edit it:

```yaml
settings:
  discovery.roots: ["D:/projects"]
  app.timezone: "Europe/Berlin"
  crawl.window_start: "02:00"
  crawl.window_end: "06:00"
  experimental.chrome_automation: false
radar:
  presets:
    example-blog:
      focus: "Travel guides for independent travellers"
      keywords: ["visa rules", "airport transfer"]
```

Only the sections `settings` and `radar` are accepted, and every key under `settings` must be a known setting (same
validation as the Settings screen). Precedence: a value saved in Settings › profile › built-in default. A broken
profile never stops the app; it is ignored and the error is shown in **System status**.

## Next steps

- [desktop.md](desktop.md): modes, tray and widget, updates, uninstall.
- [integrations/README.md](integrations/README.md): Search Console, Bing/Yandex, Claude Code, Coolify and more.
- [calendar-files.md](calendar-files.md): the `.claude/*.json` files your project repos can carry.
- [security-model.md](security-model.md): what DevKubbe protects and how.
