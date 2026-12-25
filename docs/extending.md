# Extending DevKubbe

Recipes for the most common extension points. Read [architecture.md](architecture.md) first and
[CONTRIBUTING.md](../CONTRIBUTING.md) for the workflow. Every change must pass `scripts\check.ps1` (PowerShell).

General rules that apply everywhere:

- User-facing text never lives in JSX or is hard-coded in English in the core; see [UI strings](#ui-strings) and
  [core messages](#core-message-catalog).
- Tests never call real external services (Google, GitHub, Ollama, real sites). Use the existing mocks
  (`MockTransport`, `FakeRequester`, the rules engine's `mocks`).
- Subprocesses are always started with `stdin=subprocess.DEVNULL` (a test enforces this).
- User/system actions are recorded with `AuditLog.record`; secrets go through `pcc.credentials` only.
- A value that was not measured is shown as unknown, never as healthy or zero.

## Rule detector

A detector is a pure function `(page, params, context) → Outcome`. It reads time, network and AI only from the
`Context`; it never writes files.

1. **Catalog:** add the type with a description and phase to `DETECTORS` in `core/src/pcc/strategy/schema.py`.
2. **Parameters:** add a pydantic model in `core/src/pcc/rules/params.py` and register it in `PARAM_MODELS`.
3. **Implementation:** add the function in the fitting module under `core/src/pcc/rules/detectors/` with the
   `@detector("<type>", needs_network=...)` decorator.
4. **Suite:** create `core/src/pcc/rules/suite/<type>.yaml` with at least 3 cases, including Turkish text and an
   Arabic / BOM / HTML-entity case:

   ```yaml
   detector: word_count
   cases:
     - name: Short content fails
       tags: [tr]
       html: <article><p>Kısa bir not.</p></article>
       params: {slot: main_content, min: 50}
       expect: FAIL
       reason: too_short
       measured: {words: 3}
   ```

5. If an **existing** detector's behaviour changes, bump `ENGINE_VERSION` in `core/src/pcc/rules/model.py`; active
   rules are re-tested at start-up and their reliability re-graded.
6. Run `uv run --project core pytest -q core/tests/test_rules.py` and, for packaged builds, `pcc-core.exe
   --rules-selftest` (run by `scripts\build-core.ps1`).

Without network the result must be SKIPPED, never PASSED. Unreliable or unverifiable rules are excluded from automation;
`ai_judgement` rules stay informational until calibrated.

## Blog source adapter

Blog Center reads posts from repositories through adapters in `core/src/pcc/blog/sources.py`: `ts_metadata`,
`frontmatter_md`, `ts_post_files`, `ts_array`, `crawl_only` (database-backed sites, drafts invisible).

1. Subclass `Adapter` and implement listing, draft detection and (if publishing is supported) the minimal edit of the
   draft flag and publish date. Never touch other lines; keep encoding, BOM and line endings; write atomically.
2. Register it in `detect()` / `build()`.
3. Add a sample repository fixture and tests in `core/tests/test_blog_sources.py`. Real repositories are only read in
   tests; publishing is tested on a temporary copy.
4. If cover images live in a folder rather than in metadata, use `Adapter.default_cover`.

## News Radar source type

Source kinds are listed in `SOURCE_KINDS` (`rss`, `sitemap`, `page`) in `core/src/pcc/radar/model.py`; parsing is in
`core/src/pcc/radar/feeds.py` (`parse()` dispatches by kind).

1. Add the kind and its label, then a parser returning `Entry` objects.
2. Fetching stays GET-only, robots.txt-aware and conditional (ETag/Last-Modified); redirects into private networks are
   refused.
3. Add parser examples to `core/tests/test_radar.py`.
4. The first read of a new source is a baseline and must not open topics.

Built-in source packs are selected with `radar.source_pack`; per-project presets come from `profile.yaml`.

## Hosting panel kind

1. Add an entry to `KINDS` in `core/src/pcc/hosting.py`: `"kind": ("Display name", default_port, user_required)`.
2. Extend `fetch_domains()` with a GET-only call that returns `{"version": ..., "domains": [{"domain", "owner"}]}`.
   No writes to the panel, HTTPS with certificate verification, no redirects.
3. Map the vendor's auth errors to clear messages in `_error_text()`.
4. Add tests with `MockTransport` in `core/tests/test_hosting.py`, and the label in both UI dictionaries.

## Terminal AI tool

1. Add a `ToolSpec` to `AI_TOOLS` in `core/src/pcc/terminal/catalog.py` (id, display name, `"ai"`, executable names,
   install hint, description).
2. Add its badge/colour in `apps/desktop/src/features/terminal/toolStyle.ts`.
3. If the tool needs environment variables removed, review `default_env()` in `core/src/pcc/terminal/conpty.py`.

Users can already add any CLI without code via **Connect AI** (`terminal.agents` setting).

## Database migration

1. Create the next numbered file in `core/src/pcc/db/migrations/`, e.g. `0067_my_change.sql`. The first line of
   `baseline.sql` names the last folded migration; your number must follow both it and the newest file.
2. **Never edit an applied migration**; fix mistakes with a new one. `scripts/check_migrations.py` (local and CI)
   rejects duplicate numbers, gaps and modified migrations; renumber on merge conflicts.
3. Migrations run at start-up after an automatic backup. New installs load `core/src/pcc/db/baseline.sql` and then the
   migrations after it; the baseline is regenerated deliberately with `scripts/make_baseline.py`, and
   `make_baseline.py --check` verifies it.
4. If you add a new data file to the core (SQL, YAML, JSON), add it to `core/pcc-core.spec` `datas` and to the package
   content check in `scripts/build-core.ps1`.

## UI strings

- Turkish: `apps/desktop/src/i18n/locales/tr.ts`. English: `apps/desktop/src/i18n/locales/en/g1.ts … g8.ts`.
- Components read text through `tr.<section>.<key>` (`import { tr } from "@/i18n/tr"`; the name is historical, it
  holds the selected language).
- Add the key to **both** dictionaries. The `Messages` type requires identical keys, function signatures and list
  lengths, so a missing English key is a compile error. ESLint `react/jsx-no-literals` rejects literal text in JSX.
- Turkish grammar helpers (`bulunmaEki`, `ilgiEki`) exist for suffixes; English entries simply use functions with
  their own wording.
- Do not write invisible characters (BOM, soft hyphen, direction marks) into source files; use `\uXXXX` escapes.

## Core message catalog

The core writes user-facing messages in Turkish. English responses are produced by translating them through
`core/src/pcc/locales/en.json` (Turkish pattern → English pattern; f-string expressions become `{}` and are filled in
the same order).

```powershell
uv run --project core python scripts/extract_core_messages.py           # adds new patterns with empty values
uv run --project core python scripts/extract_core_messages.py --check   # CI: fails on untranslated patterns
```

Fill in the English value for each new entry. Validation errors shown to users go through `pcc.i18n.error_message`
(never pydantic's raw English `msg`). Docstrings, comments, log messages and test strings are not extracted.

## API endpoints (server mode)

When you add an endpoint, review the role table in `core/src/pcc/server_guard.py`: GET is open to all signed-in users;
writes are **admin-only** unless deliberately added to `EDITOR_WRITE`; endpoints whose reads are sensitive go to
`ADMIN_ONLY`. Project-scoped data must be filtered with `pcc.team.access`. Work that needs a specific PC is defined as
an agent method in `core/src/pcc/agents/executor.py` with a test, and called with `svc.hub.call(..., needs=[...])`.
