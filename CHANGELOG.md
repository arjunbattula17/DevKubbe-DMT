# Changelog

All notable changes to DevKubbe are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).
The section of a version becomes its GitHub Release notes (`scripts/release_manifest.py`).

## [0.9.8] - 2026-12-25

### Added
- Apps: a "Downloads per app" table with Android and iOS side by side and the total of both stores. The Android and iOS
  entries of one app share a row (same store ID, or a matching name in the same project); an entry without a clear match
  keeps its own row and says so.

### Changed
- Apps: every download number says which store it comes from. Cards carry an Android or iOS band, the summary lists
  Android, iOS and both together, and the two stores have clearly different colors everywhere, including the charts.
- Apps: the weekly number shows how many days were measured ("2 in 3 days") while a store report is late.
- Apps: in the default order and by name, the Android and iOS cards of one app are next to each other. The search finds
  store names such as "ios" or "Google Play".

## [0.9.7] - 2026-12-24

### Added
- Apps: total downloads on the cards, in the list and on the app page, with the first measured day. The first sync reads
  the history the stores still provide (App Store: about one year; Google Play: every month in the report bucket).
- Apps: a "Needs attention" list (rejected versions, policy issues, crash and ANR rates above Google's limit, low
  ratings without a reply, sync errors), each linking to the matching tab.
- Apps: download trend of all apps per store (30, 90 or 365 days), recent status changes and recent reviews.
- Apps: a 30-day download line and the change against the previous week on every card, the store version and its update
  date, active devices on the Android app page, and sorting by the last 7 days.

### Changed
- Apps: sorting by downloads uses the total; the last 7 days are shown below it.
- Contributing: a ready-made prompt for AI assistants, steps for Linux and macOS, and a separate data folder for
  development.
- A fresh clone builds in development mode without the packaged core.

## [0.9.6] - 2026-12-24

### Added
- First run: a welcome step asks what you will use DevKubbe for and tidies the menu accordingly; the home page shows
  "Your first steps" and the menu shows an entry while the setup is unfinished.
- Setup with an AI assistant (administrators only): chat with an assistant installed on your computer, or copy the
  prompt into any assistant and paste the plan back. Nothing is added until you review the plan and confirm it.
- Pages whose requirements are missing show an introduction with the next step, and open by themselves once the
  requirement is met.
- "What is this page for?" help on every page title, with explanations of the terms used there.
- Settings › Menu layout: hide and reorder pages; "All pages" always lists everything.
- Projects can be added with only a site address; a folder is no longer required.

### Changed
- Values that were never measured are shown as "not measured yet" instead of 0.
- A connection that was never set up is no longer counted as a connection problem.

## [0.9.0] - 2026-12-14

First public open-source release under the MIT License.

### Added
- English user interface next to Turkish; the language follows the system and can be changed in Settings and in the
  welcome dialog.
- Backend messages are translated for English clients (`Accept-Language`); AI assistants answer in the chosen
  language.
- Installation profiles (`profile.yaml`) for installation-specific defaults; example profiles in `profiles/`.
- `docker-compose.quickstart.yml`: one-command server with an automatically generated server key.
- Releases on GitHub with signed in-app updates (`latest.json`); server images on GHCR.
- Experimental-features switch: Chrome-driven Search Console / Play Console automation is off by default.
- First-use notice for Terminals.
- Database baseline (`baseline.sql`) replacing migrations 0001–0064 for new installs.

### Changed
- The clone folder for AI work moved under the data folder; dates and times use the configured/system time zone.
- Documentation rewritten in English (`docs/`); a Turkish README is kept.

### Security
- Secret scanning (gitleaks) and Dependabot in CI.
