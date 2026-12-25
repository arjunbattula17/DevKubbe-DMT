# Installation profiles

A profile keeps installation-specific defaults (folders, time zone, optional feature packs, Gündem Radarı presets)
out of the code. DevKubbe reads it from `profile.yaml` in the data folder
(`%LOCALAPPDATA%\ProjectControlCenter\profile.yaml` on Windows) or from the path in the `PCC_PROFILE` environment
variable. Precedence: a value saved in Settings > profile > built-in defaults.

- `example.yaml` — annotated template with every supported section.
- `example-umrah-tr.yaml` — a Turkish Hajj/Umrah travel portfolio: Islamic calendar, the `tr-hac-umre` news source
  pack and Gündem Radarı presets.

Copy one, rename it to `profile.yaml` and edit. A broken profile never stops the app: it is ignored and the error is
written to the log (`logs\core.jsonl` in the data folder; on a server also `docker compose logs`).
