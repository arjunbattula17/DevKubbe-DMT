# Changelog

All notable changes to DevKubbe are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).
The section of a version becomes its GitHub Release notes (`scripts/release_manifest.py`).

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
