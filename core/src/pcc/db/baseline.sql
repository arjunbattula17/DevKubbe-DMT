-- baseline-version: 66
-- 0001..0066 migration'larının birleşik şeması.
-- scripts/make_baseline.py üretir; elle düzenlenmez. Boş veritabanında migrate() bunu çalıştırır
-- ve 1..66 sürümlerini uygulanmış yazar.

CREATE TABLE app_meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
) STRICT;
CREATE TABLE projects (
  id             INTEGER PRIMARY KEY,
  slug           TEXT NOT NULL UNIQUE CHECK (slug GLOB '[a-z0-9]*' AND length(slug) BETWEEN 2 AND 60),
  name           TEXT NOT NULL CHECK (length(trim(name)) > 0),
  status         TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'archived')),
  primary_domain TEXT,
  description    TEXT,
  server_ref     TEXT,
  notes          TEXT,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL
, local_repo_path TEXT, release_hidden INTEGER NOT NULL DEFAULT 0 CHECK (release_hidden IN (0, 1))) STRICT;
CREATE TABLE project_hosts (
  id         INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host       TEXT NOT NULL UNIQUE COLLATE NOCASE,
  role       TEXT NOT NULL DEFAULT 'primary' CHECK (role IN ('primary', 'alias', 'api', 'cdn', 'other')),
  created_at TEXT NOT NULL
) STRICT;
CREATE TABLE credentials (
  id           INTEGER PRIMARY KEY,
  label        TEXT NOT NULL UNIQUE,
  kind         TEXT NOT NULL,
  secret_blob BLOB NOT NULL,
  meta_json    TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta_json)),
  created_at   TEXT NOT NULL,
  rotated_at   TEXT,
  last_used_at TEXT
, protection TEXT NOT NULL DEFAULT 'dpapi'
  CHECK (protection IN ('dpapi', 'aesgcm-v1'))) STRICT;
CREATE TABLE project_connections (
  id            INTEGER PRIMARY KEY,
  project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  kind          TEXT NOT NULL CHECK (kind IN ('gsc', 'repo', 'coolify', 'cloudflare', 'bing', 'indexnow',
                                              'psi', 'ai', 'server', 'logs')),
  name          TEXT NOT NULL DEFAULT 'varsayilan',
  config_json   TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(config_json)),
  credential_id INTEGER REFERENCES credentials(id) ON DELETE SET NULL,
  status        TEXT NOT NULL DEFAULT 'unknown' CHECK (status IN ('unknown', 'ok', 'warning', 'error', 'disabled')),
  last_ok_at    TEXT,
  last_error    TEXT,
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL,
  UNIQUE (project_id, kind, name)
) STRICT;
CREATE TABLE tags (
  id    INTEGER PRIMARY KEY,
  name  TEXT NOT NULL UNIQUE COLLATE NOCASE,
  color TEXT
) STRICT;
CREATE TABLE entity_tags (
  tag_id      INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
  entity_type TEXT NOT NULL,
  entity_id   INTEGER NOT NULL,
  PRIMARY KEY (tag_id, entity_type, entity_id)
) STRICT;
CREATE TABLE settings (
  scope      TEXT NOT NULL DEFAULT 'global',
  scope_id   INTEGER NOT NULL DEFAULT 0,
  key        TEXT NOT NULL,
  value_json TEXT NOT NULL CHECK (json_valid(value_json)),
  updated_at TEXT NOT NULL,
  PRIMARY KEY (scope, scope_id, key)
) STRICT;
CREATE TABLE audit_logs (
  id           INTEGER PRIMARY KEY,
  ts           TEXT NOT NULL,
  actor_type   TEXT NOT NULL CHECK (actor_type IN ('user', 'system', 'agent')),
  actor        TEXT NOT NULL,
  action       TEXT NOT NULL,
  entity_type  TEXT,
  entity_id    TEXT,
  project_id   INTEGER,
  summary_tr   TEXT NOT NULL,
  details_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(details_json)),
  risk         TEXT CHECK (risk IN ('A', 'B', 'C')),
  result       TEXT NOT NULL DEFAULT 'ok' CHECK (result IN ('ok', 'error', 'denied', 'pending')),
  prev_hash    TEXT NOT NULL,
  hash         TEXT NOT NULL UNIQUE
) STRICT;
CREATE TABLE jobs (
  id               INTEGER PRIMARY KEY,
  kind             TEXT NOT NULL,
  title_tr         TEXT NOT NULL,
  project_id       INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  payload_json     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload_json)),
  dedupe_key       TEXT,
  resource_key     TEXT,
  priority         INTEGER NOT NULL DEFAULT 100,
  status           TEXT NOT NULL DEFAULT 'queued'
                   CHECK (status IN ('queued', 'running', 'completed', 'failed', 'retrying', 'cancelled', 'interrupted')),
  attempts         INTEGER NOT NULL DEFAULT 0,
  max_attempts     INTEGER NOT NULL DEFAULT 3,
  run_after        TEXT NOT NULL,
  owner_boot       TEXT,
  heartbeat_at     TEXT,
  cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK (cancel_requested IN (0, 1)),
  progress         REAL,
  progress_text    TEXT,
  result_json      TEXT CHECK (result_json IS NULL OR json_valid(result_json)),
  error            TEXT,
  parent_id        INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
  schedule_id      INTEGER,
  created_at       TEXT NOT NULL,
  started_at       TEXT,
  finished_at      TEXT
, agent_capability TEXT, agent_id INTEGER, created_by TEXT) STRICT;
CREATE TABLE job_logs (
  id        INTEGER PRIMARY KEY,
  job_id    INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  ts        TEXT NOT NULL,
  level     TEXT NOT NULL CHECK (level IN ('debug', 'info', 'warning', 'error')),
  message   TEXT NOT NULL,
  data_json TEXT CHECK (data_json IS NULL OR json_valid(data_json))
) STRICT;
CREATE TABLE schedules (
  id          INTEGER PRIMARY KEY,
  key         TEXT NOT NULL UNIQUE,
  project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
  job_kind    TEXT NOT NULL,
  title_tr    TEXT NOT NULL,
  params_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(params_json)),
  interval_s  INTEGER NOT NULL CHECK (interval_s >= 60),
  jitter_s    INTEGER NOT NULL DEFAULT 0 CHECK (jitter_s >= 0),
  misfire     TEXT NOT NULL DEFAULT 'run_once' CHECK (misfire IN ('run_once', 'skip')),
  enabled     INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  next_run_at TEXT NOT NULL,
  last_run_at TEXT,
  last_job_id INTEGER,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
) STRICT;
CREATE TABLE notifications (
  id              INTEGER PRIMARY KEY,
  ts              TEXT NOT NULL,
  project_id      INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  kind            TEXT NOT NULL,
  severity        TEXT NOT NULL CHECK (severity IN ('info', 'success', 'warning', 'error', 'critical')),
  title_tr        TEXT NOT NULL,
  body_tr         TEXT,
  entity_type     TEXT,
  entity_id       TEXT,
  dedupe_key      TEXT,
  read_at         TEXT,
  delivered_os_at TEXT
, target_user_id INTEGER REFERENCES users(id) ON DELETE CASCADE) STRICT;
CREATE TABLE backups (
  id             INTEGER PRIMARY KEY,
  ts             TEXT NOT NULL,
  kind           TEXT NOT NULL CHECK (kind IN ('manual', 'scheduled', 'pre_migration', 'pre_restore')),
  path           TEXT NOT NULL,
  bytes          INTEGER NOT NULL,
  sha256         TEXT NOT NULL,
  schema_version INTEGER NOT NULL,
  note           TEXT,
  removed_at     TEXT
, verified_at TEXT, verify_status TEXT CHECK (verify_status IN ('ok', 'failed')), verify_detail_tr TEXT) STRICT;
CREATE TABLE legacy_imports (
  id              INTEGER PRIMARY KEY,
  source          TEXT NOT NULL,
  source_path     TEXT NOT NULL,
  snapshot_path   TEXT NOT NULL,
  snapshot_sha256 TEXT NOT NULL,
  integrity       TEXT NOT NULL,
  counts_json     TEXT NOT NULL CHECK (json_valid(counts_json)),
  source_counts_json TEXT CHECK (source_counts_json IS NULL OR json_valid(source_counts_json)),
  history_rows    INTEGER NOT NULL DEFAULT 0,
  created_at      TEXT NOT NULL,
  removed_at      TEXT
) STRICT;
CREATE TABLE legacy_url_inspection_history (
  site             TEXT NOT NULL,
  url              TEXT NOT NULL,
  observed_at      TEXT NOT NULL,
  change_kind      TEXT NOT NULL CHECK (change_kind IN ('baseline', 'new', 'changed', 'removed')),
  verdict          TEXT,
  coverage         TEXT,
  indexing         TEXT,
  robots           TEXT,
  fetch            TEXT,
  last_crawl       TEXT,
  google_canonical TEXT,
  user_canonical   TEXT,
  inspected_at     TEXT,
  PRIMARY KEY (site, url, observed_at)
) STRICT;
CREATE VIRTUAL TABLE search_index USING fts5(
  title_norm,
  body_norm,
  entity_type UNINDEXED,
  entity_id UNINDEXED,
  project_id UNINDEXED,
  title UNINDEXED,
  preview UNINDEXED,
  tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TABLE strategies (
  id          INTEGER PRIMARY KEY,
  key         TEXT NOT NULL UNIQUE CHECK (key GLOB '[a-z0-9]*' AND length(key) BETWEEN 2 AND 60),
  name        TEXT NOT NULL,
  description TEXT,
  category    TEXT NOT NULL DEFAULT 'general',
  builtin     INTEGER NOT NULL DEFAULT 0 CHECK (builtin IN (0, 1)),
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  archived_at TEXT
) STRICT;
CREATE TABLE strategy_versions (
  id            INTEGER PRIMARY KEY,
  strategy_id   INTEGER NOT NULL REFERENCES strategies(id) ON DELETE RESTRICT,
  version       TEXT NOT NULL CHECK (version GLOB '[0-9]*.[0-9]*.[0-9]*'),
  status        TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'retired')),
  document_json TEXT NOT NULL CHECK (json_valid(document_json)),
  source_text   TEXT NOT NULL,
  source_format TEXT NOT NULL CHECK (source_format IN ('yaml', 'json')),
  content_hash  TEXT NOT NULL,
  rule_count    INTEGER NOT NULL DEFAULT 0,
  changelog     TEXT,
  created_by    TEXT NOT NULL DEFAULT 'kullanici',
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL,
  activated_at  TEXT,
  retired_at    TEXT,
  UNIQUE (strategy_id, version)
) STRICT;
CREATE TABLE rules (
  id            INTEGER PRIMARY KEY,
  rule_key      TEXT NOT NULL UNIQUE CHECK (rule_key GLOB '[A-Z]*-[0-9][0-9][0-9]*'),
  superseded_by TEXT,
  created_at    TEXT NOT NULL
) STRICT;
CREATE TABLE rule_versions (
  id              INTEGER PRIMARY KEY,
  rule_id         INTEGER NOT NULL REFERENCES rules(id) ON DELETE RESTRICT,
  definition_hash TEXT NOT NULL,
  logic_hash      TEXT NOT NULL,
  definition_json TEXT NOT NULL CHECK (json_valid(definition_json)),
  name_tr         TEXT NOT NULL,
  category        TEXT NOT NULL,
  severity        TEXT NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low', 'info')),
  risk            TEXT NOT NULL CHECK (risk IN ('A', 'B', 'C')),
  fix_scope       TEXT NOT NULL CHECK (fix_scope IN ('template', 'content', 'either')),
  detector_type   TEXT NOT NULL,
  test_count      INTEGER NOT NULL DEFAULT 0,
  reliability     TEXT NOT NULL DEFAULT 'untested' CHECK (reliability IN ('untested', 'reliable', 'unreliable')),
  created_at      TEXT NOT NULL,
  UNIQUE (rule_id, definition_hash)
) STRICT;
CREATE TABLE strategy_rules (
  strategy_version_id INTEGER NOT NULL REFERENCES strategy_versions(id) ON DELETE CASCADE,
  rule_version_id     INTEGER NOT NULL REFERENCES rule_versions(id) ON DELETE RESTRICT,
  position            INTEGER NOT NULL,
  enabled             INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  required            INTEGER NOT NULL DEFAULT 1 CHECK (required IN (0, 1)),
  PRIMARY KEY (strategy_version_id, rule_version_id)
) STRICT;
CREATE TABLE page_types (
  id         INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  key        TEXT NOT NULL CHECK (key GLOB '[a-z]*'),
  name_tr    TEXT NOT NULL,
  match_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(match_json)),
  slots_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(slots_json)),
  priority   INTEGER NOT NULL DEFAULT 100,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (project_id, key)
) STRICT;
CREATE TABLE strategy_assignments (
  id                INTEGER PRIMARY KEY,
  strategy_id       INTEGER NOT NULL REFERENCES strategies(id) ON DELETE CASCADE,
  pinned_version_id INTEGER REFERENCES strategy_versions(id) ON DELETE RESTRICT,
  project_id        INTEGER REFERENCES projects(id) ON DELETE CASCADE,
  page_type_key     TEXT,
  url_pattern       TEXT,
  schedule          TEXT NOT NULL DEFAULT 'manual' CHECK (schedule IN ('manual', 'daily', 'weekly')),
  enabled           INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  created_at        TEXT NOT NULL,
  updated_at        TEXT NOT NULL
) STRICT;
CREATE TABLE rule_test_runs (
  id              INTEGER PRIMARY KEY,
  rule_key        TEXT NOT NULL,
  definition_hash TEXT NOT NULL,
  engine_version  TEXT NOT NULL,
  verdict         TEXT NOT NULL CHECK (verdict IN ('reliable', 'unreliable', 'untested')),
  reason          TEXT NOT NULL,
  reason_tr       TEXT NOT NULL,
  total           INTEGER NOT NULL,
  passed          INTEGER NOT NULL,
  failed          INTEGER NOT NULL,
  skipped         INTEGER NOT NULL,
  results_json    TEXT NOT NULL CHECK (json_valid(results_json)),
  trigger         TEXT NOT NULL CHECK (trigger IN ('activation', 'manual', 'engine_upgrade')),
  duration_ms     INTEGER NOT NULL,
  created_at      TEXT NOT NULL
) STRICT;
CREATE TABLE ai_judgements (
  cache_key   TEXT PRIMARY KEY,
  rule_key    TEXT NOT NULL,
  model       TEXT NOT NULL,
  verdict     TEXT NOT NULL CHECK (verdict IN ('PASS', 'WARN', 'FAIL')),
  result_json TEXT NOT NULL CHECK (json_valid(result_json)),
  created_at  TEXT NOT NULL
) STRICT;
CREATE TABLE users (
  id                   INTEGER PRIMARY KEY,
  username             TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (length(username) BETWEEN 3 AND 40),
  display_name         TEXT,
  role                 TEXT NOT NULL DEFAULT 'editor' CHECK (role IN ('admin', 'editor', 'viewer')),
  password_hash        TEXT NOT NULL,
  must_change_password INTEGER NOT NULL DEFAULT 0 CHECK (must_change_password IN (0, 1)),
  totp_secret_blob     BLOB,
  totp_enabled         INTEGER NOT NULL DEFAULT 0 CHECK (totp_enabled IN (0, 1)),
  totp_last_step       INTEGER,
  disabled_at          TEXT,
  created_at           TEXT NOT NULL,
  updated_at           TEXT NOT NULL,
  last_login_at        TEXT
, github_login TEXT, git_emails_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(git_emails_json)), all_projects INTEGER NOT NULL DEFAULT 1 CHECK (all_projects IN (0, 1))) STRICT;
CREATE TABLE recovery_codes (
  id         INTEGER PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  code_hash  TEXT NOT NULL,
  used_at    TEXT,
  created_at TEXT NOT NULL
) STRICT;
CREATE TABLE user_sessions (
  id           INTEGER PRIMARY KEY,
  user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash   TEXT NOT NULL UNIQUE,
  kind         TEXT NOT NULL CHECK (kind IN ('browser', 'desktop')),
  scope        TEXT NOT NULL DEFAULT 'full' CHECK (scope IN ('full', 'enroll')),
  device_name  TEXT,
  user_agent   TEXT,
  ip           TEXT,
  created_at   TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  expires_at   TEXT NOT NULL,
  auth_at      TEXT NOT NULL,
  revoked_at   TEXT
) STRICT;
CREATE TABLE login_challenges (
  id          TEXT PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind        TEXT NOT NULL CHECK (kind IN ('browser', 'desktop')),
  device_name TEXT,
  user_agent  TEXT,
  ip          TEXT,
  attempts    INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL,
  expires_at  TEXT NOT NULL
) STRICT;
CREATE TABLE auth_failures (
  id  INTEGER PRIMARY KEY,
  key TEXT NOT NULL,
  at  TEXT NOT NULL
) STRICT;
CREATE TABLE agents (
  id                INTEGER PRIMARY KEY,
  name              TEXT NOT NULL,
  user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash        TEXT NOT NULL UNIQUE,
  capabilities_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(capabilities_json)),
  version           TEXT,
  last_seen_at      TEXT,
  created_at        TEXT NOT NULL,
  revoked_at        TEXT
, reported_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(reported_json))) STRICT;
CREATE TABLE crawl_runs (
  id               INTEGER PRIMARY KEY,
  job_id           INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
  kind             TEXT NOT NULL CHECK (kind IN ('nightly', 'full', 'pages', 'recheck')),
  status           TEXT NOT NULL DEFAULT 'running'
                   CHECK (status IN ('running', 'completed', 'partial', 'stopped', 'failed', 'cancelled')),
  reason_tr        TEXT,
  project_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(project_ids_json)),
  started_at       TEXT NOT NULL,
  finished_at      TEXT,
  deadline_at      TEXT,
  stats_json       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(stats_json)),
  note_tr          TEXT
) STRICT;
CREATE TABLE pages (
  id                  INTEGER PRIMARY KEY,
  project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url                 TEXT NOT NULL,
  path                TEXT NOT NULL,
  page_type           TEXT,
  state               TEXT NOT NULL DEFAULT 'new'
                      CHECK (state IN ('new', 'ok', 'redirect', 'removed', 'error', 'blocked', 'excluded')),
  sources_json        TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(sources_json)),
  in_sitemap          INTEGER NOT NULL DEFAULT 0 CHECK (in_sitemap IN (0, 1)),
  in_gsc              INTEGER NOT NULL DEFAULT 0 CHECK (in_gsc IN (0, 1)),
  depth               INTEGER,
  inlinks             INTEGER NOT NULL DEFAULT 0,
  first_seen_at       TEXT NOT NULL,
  last_seen_at        TEXT NOT NULL,
  last_checked_at     TEXT,
  last_status         INTEGER,
  last_error          TEXT,
  last_changed_at     TEXT,
  current_snapshot_id INTEGER,
  etag                TEXT,
  last_modified       TEXT,
  excluded_reason     TEXT, cover_selector TEXT, cover_url TEXT, cover_checked_at TEXT,
  UNIQUE (project_id, url)
) STRICT;
CREATE TABLE page_snapshots (
  id                INTEGER PRIMARY KEY,
  page_id           INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
  run_id            INTEGER REFERENCES crawl_runs(id) ON DELETE SET NULL,
  fetched_at        TEXT NOT NULL,
  status            INTEGER NOT NULL,
  final_url         TEXT,
  redirects_json    TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(redirects_json)),
  content_type      TEXT,
  bytes             INTEGER,
  elapsed_ms        INTEGER,
  valid             INTEGER NOT NULL DEFAULT 1 CHECK (valid IN (0, 1)),
  fields_json       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(fields_json)),
  hashes_json       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(hashes_json)),
  html_blob         TEXT,
  text_blob         TEXT,
  extractor_version TEXT NOT NULL
) STRICT;
CREATE TABLE page_changes (
  id               INTEGER PRIMARY KEY,
  project_id       INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  page_id          INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
  run_id           INTEGER REFERENCES crawl_runs(id) ON DELETE SET NULL,
  detected_at      TEXT NOT NULL,
  kind             TEXT NOT NULL CHECK (kind IN ('new', 'changed', 'removed', 'returned', 'redirected')),
  fields_json      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(fields_json)),
  important        INTEGER NOT NULL DEFAULT 1 CHECK (important IN (0, 1)),
  from_snapshot_id INTEGER,
  to_snapshot_id   INTEGER,
  summary_tr       TEXT NOT NULL
) STRICT;
CREATE TABLE links (
  id             INTEGER PRIMARY KEY,
  project_id     INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  source_page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
  target_url     TEXT NOT NULL,
  target_page_id INTEGER REFERENCES pages(id) ON DELETE SET NULL,
  internal       INTEGER NOT NULL CHECK (internal IN (0, 1)),
  in_content     INTEGER NOT NULL DEFAULT 0 CHECK (in_content IN (0, 1)),
  nofollow       INTEGER NOT NULL DEFAULT 0 CHECK (nofollow IN (0, 1)),
  anchor         TEXT
) STRICT;
CREATE TABLE images (
  id            INTEGER PRIMARY KEY,
  project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url           TEXT NOT NULL,
  first_seen_at TEXT NOT NULL,
  last_seen_at  TEXT NOT NULL, width INTEGER, height INTEGER, format TEXT, bytes INTEGER, sha256 TEXT, preview_blob TEXT, last_fetched_at TEXT, last_status INTEGER, last_error TEXT, etag TEXT, last_modified TEXT,
  UNIQUE (project_id, url)
) STRICT;
CREATE TABLE image_usages (
  image_id   INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
  page_id    INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
  alt        TEXT,
  role       TEXT NOT NULL DEFAULT 'content' CHECK (role IN ('content', 'og', 'other')), optimized INTEGER NOT NULL DEFAULT 0 CHECK (optimized IN (0, 1)),
  PRIMARY KEY (image_id, page_id)
) STRICT;
CREATE TABLE sitemaps (
  id          INTEGER PRIMARY KEY,
  project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url         TEXT NOT NULL,
  parent_id   INTEGER REFERENCES sitemaps(id) ON DELETE SET NULL,
  kind        TEXT CHECK (kind IN ('index', 'urlset')),
  source      TEXT NOT NULL,
  fetched_at  TEXT,
  status      INTEGER,
  url_count   INTEGER NOT NULL DEFAULT 0,
  errors_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(errors_json)),
  sha256      TEXT,
  UNIQUE (project_id, url)
) STRICT;
CREATE TABLE sitemap_urls (
  sitemap_id INTEGER NOT NULL REFERENCES sitemaps(id) ON DELETE CASCADE,
  url        TEXT NOT NULL,
  lastmod    TEXT,
  PRIMARY KEY (sitemap_id, url)
) STRICT, WITHOUT ROWID;
CREATE TABLE robots_snapshots (
  id            INTEGER PRIMARY KEY,
  project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host          TEXT NOT NULL,
  fetched_at    TEXT NOT NULL,
  status        INTEGER NOT NULL,
  sha256        TEXT,
  body          TEXT,
  sitemaps_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(sitemaps_json)),
  blocks_all    INTEGER NOT NULL DEFAULT 0 CHECK (blocks_all IN (0, 1)),
  error         TEXT
) STRICT;
CREATE TABLE uptime_checks (
  id         INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  checked_at TEXT NOT NULL,
  url        TEXT NOT NULL,
  status     INTEGER,
  ok         INTEGER NOT NULL CHECK (ok IN (0, 1)),
  elapsed_ms INTEGER,
  error      TEXT
) STRICT;
CREATE TABLE tls_status (
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host       TEXT NOT NULL,
  checked_at TEXT NOT NULL,
  not_after  TEXT,
  issuer     TEXT,
  error      TEXT,
  PRIMARY KEY (project_id, host)
) STRICT;
CREATE TABLE site_alerts (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  kind         TEXT NOT NULL,
  target       TEXT NOT NULL DEFAULT '',
  severity     TEXT NOT NULL CHECK (severity IN ('critical', 'error', 'warning')),
  title_tr     TEXT NOT NULL,
  detail_tr    TEXT,
  details_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(details_json)),
  opened_at    TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  resolved_at  TEXT
) STRICT;
CREATE TABLE repo_mirrors (
  project_id     INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  remote_url     TEXT NOT NULL,
  default_branch TEXT NOT NULL,
  mirror_path    TEXT NOT NULL,
  head_sha       TEXT,
  last_fetch_at  TEXT,
  last_error     TEXT,
  quiet_until    TEXT
, snapshot_sha TEXT, snapshot_path TEXT, snapshot_at TEXT, snapshot_error TEXT) STRICT;
CREATE TABLE repo_commits (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  sha          TEXT NOT NULL,
  parent_sha   TEXT,
  committed_at TEXT,
  author       TEXT,
  subject      TEXT,
  files_json   TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(files_json)),
  detected_at  TEXT NOT NULL,
  recheck_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(recheck_json)), author_email TEXT, user_id INTEGER REFERENCES users(id) ON DELETE SET NULL, pusher_login TEXT, attribution TEXT CHECK (attribution IN ('github', 'email')), task_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(task_ids_json)),
  UNIQUE (project_id, sha)
) STRICT;
CREATE TABLE page_rule_status (
  page_id             INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
  rule_key            TEXT NOT NULL,
  project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  strategy_id         INTEGER NOT NULL REFERENCES strategies(id) ON DELETE CASCADE,
  strategy_version_id INTEGER NOT NULL REFERENCES strategy_versions(id) ON DELETE RESTRICT,
  rule_version_id     INTEGER NOT NULL REFERENCES rule_versions(id) ON DELETE RESTRICT,
  definition_hash     TEXT NOT NULL,
  engine_version      TEXT NOT NULL,
  status              TEXT NOT NULL CHECK (status IN ('PASS', 'FAIL', 'WARN', 'NOT_APPLICABLE', 'ERROR', 'SKIPPED')),
  finding_id          INTEGER REFERENCES findings(id) ON DELETE SET NULL,
  run_at              TEXT NOT NULL,
  PRIMARY KEY (page_id, rule_key)
) STRICT;
CREATE TABLE findings (
  id               INTEGER PRIMARY KEY,
  fingerprint      TEXT NOT NULL UNIQUE,
  project_id       INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  page_id          INTEGER REFERENCES pages(id) ON DELETE CASCADE,
  target_key       TEXT NOT NULL,
  rule_key         TEXT NOT NULL,
  rule_version_id  INTEGER NOT NULL REFERENCES rule_versions(id) ON DELETE RESTRICT,
  definition_hash  TEXT NOT NULL,
  engine_version   TEXT NOT NULL,
  category         TEXT NOT NULL,
  severity         TEXT NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low', 'info')),
  risk             TEXT NOT NULL CHECK (risk IN ('A', 'B', 'C')),
  status           TEXT NOT NULL DEFAULT 'open'
                   CHECK (status IN ('open', 'reviewed', 'in_task', 'resolved', 'reopened', 'snoozed',
                                      'ignored', 'false_positive', 'rule_changed')),
  message_tr       TEXT NOT NULL,
  measured_json    TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(measured_json)),
  evidence_json    TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(evidence_json)),
  page_type        TEXT,
  cluster_key      TEXT NOT NULL,
  priority_score   REAL NOT NULL DEFAULT 0,
  priority_json    TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(priority_json)),
  note_tr          TEXT,
  opened_at        TEXT NOT NULL,
  last_seen_at     TEXT NOT NULL,
  resolved_at      TEXT,
  snoozed_until    TEXT,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
, task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL) STRICT;
CREATE TABLE finding_history (
  id          INTEGER PRIMARY KEY,
  finding_id  INTEGER NOT NULL REFERENCES findings(id) ON DELETE CASCADE,
  from_status TEXT,
  to_status   TEXT NOT NULL,
  note_tr     TEXT,
  actor_type  TEXT NOT NULL DEFAULT 'system',
  actor       TEXT NOT NULL DEFAULT 'sistem',
  created_at  TEXT NOT NULL
) STRICT;
CREATE TABLE tasks (
  id               INTEGER PRIMARY KEY,
  project_id       INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  cluster_key      TEXT,
  title_tr         TEXT NOT NULL,
  description_tr   TEXT,
  category         TEXT,
  severity         TEXT CHECK (severity IN ('critical', 'high', 'medium', 'low', 'info')),
  risk             TEXT NOT NULL CHECK (risk IN ('A', 'B', 'C')),
  action_channel   TEXT NOT NULL CHECK (action_channel IN
                   ('code_change', 'content_change', 'content_suggestion', 'gsc_action', 'indexnow', 'manual')),
  status           TEXT NOT NULL DEFAULT 'new' CHECK (status IN
                   ('new', 'reviewed', 'planned', 'in_progress', 'waiting_approval', 'done', 'deployed',
                    'verifying', 'verified', 'monitoring', 'completed', 'failed', 'rejected', 'ignored')),
  assignee         TEXT,
  finding_count    INTEGER NOT NULL DEFAULT 0,
  approved_at      TEXT,
  approved_by      TEXT,
  approval_note_tr TEXT,
  note_tr          TEXT,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  started_at       TEXT,
  completed_at     TEXT
, verify_attempts INTEGER NOT NULL DEFAULT 0, next_verify_at TEXT, deploy_evidence_tr TEXT, created_by TEXT, assignee_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL, claimed_at TEXT, claim_expires_at TEXT) STRICT;
CREATE TABLE task_history (
  id          INTEGER PRIMARY KEY,
  task_id     INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  from_status TEXT,
  to_status   TEXT NOT NULL,
  note_tr     TEXT,
  actor_type  TEXT NOT NULL DEFAULT 'system',
  actor       TEXT NOT NULL DEFAULT 'sistem',
  created_at  TEXT NOT NULL
) STRICT;
CREATE TABLE task_verifications (
  id               INTEGER PRIMARY KEY,
  task_id          INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  attempt_no       INTEGER NOT NULL,
  scheduled_at     TEXT NOT NULL,
  run_at           TEXT,
  passed           INTEGER CHECK (passed IN (0, 1)),
  pages_checked    INTEGER NOT NULL DEFAULT 0,
  pages_passed     INTEGER NOT NULL DEFAULT 0,
  http_status      INTEGER,
  cf_cache_status  TEXT,
  nonce            TEXT,
  rule_results_json TEXT,
  note_tr          TEXT,
  created_at       TEXT NOT NULL
) STRICT;
CREATE TABLE claude_task_packages (
  id            INTEGER PRIMARY KEY,
  task_id       INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  policy_version TEXT NOT NULL,
  package_json  TEXT NOT NULL CHECK (json_valid(package_json)),
  clone_path    TEXT NOT NULL,
  branch_name   TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  created_by    TEXT NOT NULL
) STRICT;
CREATE TABLE claude_approvals (
  id            INTEGER PRIMARY KEY,
  task_id       INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  kind          TEXT NOT NULL CHECK (kind IN ('branch_push', 'main_merge', 'command')),
  risk          TEXT NOT NULL CHECK (risk IN ('A', 'B', 'C')),
  summary_tr    TEXT NOT NULL,
  detail_json   TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(detail_json)),
  requested_at  TEXT NOT NULL,
  expires_at    TEXT NOT NULL,
  decided_at    TEXT,
  decision      TEXT CHECK (decision IN ('approved', 'rejected', 'expired')),
  decided_by    TEXT,
  note_tr       TEXT
) STRICT;
CREATE TABLE gsc_page_daily (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  property     TEXT NOT NULL,
  date         TEXT NOT NULL,
  page         TEXT NOT NULL,
  clicks       INTEGER NOT NULL DEFAULT 0,
  impressions  INTEGER NOT NULL DEFAULT 0,
  ctr          REAL NOT NULL DEFAULT 0,
  position     REAL NOT NULL DEFAULT 0,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
) STRICT;
CREATE TABLE gsc_query_daily (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  property     TEXT NOT NULL,
  date         TEXT NOT NULL,
  query        TEXT NOT NULL,
  clicks       INTEGER NOT NULL DEFAULT 0,
  impressions  INTEGER NOT NULL DEFAULT 0,
  ctr          REAL NOT NULL DEFAULT 0,
  position     REAL NOT NULL DEFAULT 0,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
) STRICT;
CREATE TABLE gsc_page_query (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  property     TEXT NOT NULL,
  period_start TEXT NOT NULL,
  period_end   TEXT NOT NULL,
  page         TEXT NOT NULL,
  query        TEXT NOT NULL,
  clicks       INTEGER NOT NULL DEFAULT 0,
  impressions  INTEGER NOT NULL DEFAULT 0,
  ctr          REAL NOT NULL DEFAULT 0,
  position     REAL NOT NULL DEFAULT 0,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
) STRICT;
CREATE TABLE gsc_dim_daily (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  property     TEXT NOT NULL,
  dimension    TEXT NOT NULL CHECK (dimension IN ('country', 'device', 'searchAppearance')),
  date         TEXT NOT NULL,
  value        TEXT NOT NULL,
  clicks       INTEGER NOT NULL DEFAULT 0,
  impressions  INTEGER NOT NULL DEFAULT 0,
  ctr          REAL NOT NULL DEFAULT 0,
  position     REAL NOT NULL DEFAULT 0,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
) STRICT;
CREATE TABLE gsc_site_totals (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  property     TEXT NOT NULL,
  date         TEXT NOT NULL,
  clicks       INTEGER NOT NULL DEFAULT 0,
  impressions  INTEGER NOT NULL DEFAULT 0,
  ctr          REAL NOT NULL DEFAULT 0,
  position     REAL NOT NULL DEFAULT 0,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
) STRICT;
CREATE TABLE gsc_inspection_quota_daily (
  id           INTEGER PRIMARY KEY,
  property     TEXT NOT NULL,
  pacific_date TEXT NOT NULL,
  count        INTEGER NOT NULL DEFAULT 0,
  updated_at   TEXT NOT NULL
) STRICT;
CREATE TABLE gsc_inspection_quota_minute (
  id            INTEGER PRIMARY KEY,
  property      TEXT NOT NULL,
  minute_bucket TEXT NOT NULL,
  count         INTEGER NOT NULL DEFAULT 0,
  updated_at    TEXT NOT NULL
) STRICT;
CREATE TABLE gsc_opportunities (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  property     TEXT NOT NULL,
  kind         TEXT NOT NULL CHECK (kind IN ('low_ctr', 'position_4_10', 'position_11_20', 'traffic_drop',
                                              'rank_drop', 'new_query', 'lost_query', 'cannibalization',
                                              'index_anomaly')),
  fingerprint  TEXT NOT NULL UNIQUE,
  severity     TEXT NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low', 'info')),
  title_tr     TEXT NOT NULL,
  detail_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(detail_json)),
  metrics_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metrics_json)),
  status       TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'ignored')),
  opened_at    TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  resolved_at  TEXT,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
) STRICT;
CREATE TABLE gsc_sitemap_submissions (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  property     TEXT NOT NULL,
  sitemap_url  TEXT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'pending_approval'
               CHECK (status IN ('pending_approval', 'approved', 'rejected', 'submitted')),
  requested_at TEXT NOT NULL,
  decided_at   TEXT,
  decided_by   TEXT,
  note_tr      TEXT
, error_tr TEXT, submitted_at TEXT) STRICT;
CREATE TABLE indexnow_submissions (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  sitemap_id   INTEGER REFERENCES sitemaps(id) ON DELETE SET NULL,
  url_count    INTEGER NOT NULL DEFAULT 0,
  status       TEXT NOT NULL DEFAULT 'pending_approval'
               CHECK (status IN ('pending_approval', 'approved', 'rejected', 'submitted')),
  requested_at TEXT NOT NULL,
  decided_at   TEXT,
  decided_by   TEXT,
  note_tr      TEXT
) STRICT;
CREATE TABLE performance_measurements (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url          TEXT NOT NULL,
  page_type    TEXT,
  device       TEXT NOT NULL CHECK (device IN ('mobile', 'desktop')),
  source       TEXT NOT NULL CHECK (source IN ('psi', 'crux')),
  lcp_ms       REAL,
  inp_ms       REAL,
  cls          REAL,
  page_bytes   INTEGER,
  image_bytes  INTEGER,
  measured_at  TEXT NOT NULL,
  created_at   TEXT NOT NULL
) STRICT;
CREATE TABLE ui_test_configs (
  project_id          INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  dark_mode_method    TEXT NOT NULL DEFAULT 'prefers-color-scheme'
                       CHECK (dark_mode_method IN ('prefers-color-scheme', 'class-localstorage')),
  dark_mode_selector  TEXT,
  devices_json        TEXT NOT NULL DEFAULT '[]',
  updated_at          TEXT NOT NULL
) STRICT;
CREATE TABLE ui_test_runs (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  started_at   TEXT NOT NULL,
  finished_at  TEXT,
  status       TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'failed')),
  note_tr      TEXT
) STRICT;
CREATE TABLE ui_test_results (
  id                  INTEGER PRIMARY KEY,
  run_id              INTEGER NOT NULL REFERENCES ui_test_runs(id) ON DELETE CASCADE,
  project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url                 TEXT NOT NULL,
  device              TEXT NOT NULL,
  theme               TEXT NOT NULL CHECK (theme IN ('light', 'dark')),
  status              TEXT NOT NULL CHECK (status IN ('ok', 'fail', 'error')),
  screenshot_hash     TEXT,
  has_overflow        INTEGER,
  contrast_issues_json TEXT NOT NULL DEFAULT '[]',
  console_errors_json  TEXT NOT NULL DEFAULT '[]',
  error_tr            TEXT,
  created_at          TEXT NOT NULL
, details_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(details_json))) STRICT;
CREATE TABLE security_scans (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  started_at   TEXT NOT NULL,
  finished_at  TEXT,
  status       TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'failed')),
  note_tr      TEXT
) STRICT;
CREATE TABLE security_header_results (
  id           INTEGER PRIMARY KEY,
  scan_id      INTEGER NOT NULL REFERENCES security_scans(id) ON DELETE CASCADE,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host         TEXT NOT NULL,
  header       TEXT NOT NULL,
  present      INTEGER NOT NULL,
  value        TEXT,
  created_at   TEXT NOT NULL
) STRICT;
CREATE TABLE security_cookie_results (
  id           INTEGER PRIMARY KEY,
  scan_id      INTEGER NOT NULL REFERENCES security_scans(id) ON DELETE CASCADE,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host         TEXT NOT NULL,
  cookie_name  TEXT NOT NULL,
  secure       INTEGER NOT NULL,
  http_only    INTEGER NOT NULL,
  same_site    TEXT,
  created_at   TEXT NOT NULL
) STRICT;
CREATE TABLE security_cors_results (
  id            INTEGER PRIMARY KEY,
  scan_id       INTEGER NOT NULL REFERENCES security_scans(id) ON DELETE CASCADE,
  project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host          TEXT NOT NULL,
  probe_origin  TEXT NOT NULL,
  reflected     INTEGER NOT NULL,
  allow_credentials INTEGER NOT NULL DEFAULT 0,
  created_at    TEXT NOT NULL
) STRICT;
CREATE TABLE security_tls_results (
  id             INTEGER PRIMARY KEY,
  scan_id        INTEGER NOT NULL REFERENCES security_scans(id) ON DELETE CASCADE,
  project_id     INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host           TEXT NOT NULL,
  reachable      INTEGER NOT NULL,
  not_after      TEXT,
  days_remaining INTEGER,
  issuer         TEXT,
  chain_length   INTEGER,
  error_tr       TEXT,
  created_at     TEXT NOT NULL
) STRICT;
CREATE TABLE security_exposed_results (
  id           INTEGER PRIMARY KEY,
  scan_id      INTEGER NOT NULL REFERENCES security_scans(id) ON DELETE CASCADE,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host         TEXT NOT NULL,
  path         TEXT NOT NULL,
  kind         TEXT NOT NULL CHECK (kind IN ('dosya', 'panel')),
  status       INTEGER NOT NULL,
  size_bytes   INTEGER,
  content_hash TEXT,
  exposed      INTEGER NOT NULL,
  created_at   TEXT NOT NULL
) STRICT;
CREATE TABLE security_secret_findings (
  id           INTEGER PRIMARY KEY,
  scan_id      INTEGER NOT NULL REFERENCES security_scans(id) ON DELETE CASCADE,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  file_path    TEXT NOT NULL,
  line_no      INTEGER NOT NULL,
  pattern_kind TEXT NOT NULL,
  masked       TEXT NOT NULL,
  value_hash   TEXT NOT NULL,
  created_at   TEXT NOT NULL
) STRICT;
CREATE TABLE security_dependency_results (
  id            INTEGER PRIMARY KEY,
  scan_id       INTEGER NOT NULL REFERENCES security_scans(id) ON DELETE CASCADE,
  project_id    INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  ecosystem     TEXT NOT NULL,
  checked       INTEGER NOT NULL,
  low           INTEGER NOT NULL DEFAULT 0,
  moderate      INTEGER NOT NULL DEFAULT 0,
  high          INTEGER NOT NULL DEFAULT 0,
  critical      INTEGER NOT NULL DEFAULT 0,
  reason_tr     TEXT,
  created_at    TEXT NOT NULL
) STRICT;
CREATE TABLE geo_scans (
  id          INTEGER PRIMARY KEY,
  project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  started_at  TEXT NOT NULL,
  finished_at TEXT,
  status      TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'failed')),
  note_tr     TEXT
) STRICT;
CREATE TABLE geo_bot_access_results (
  id              INTEGER PRIMARY KEY,
  scan_id         INTEGER NOT NULL REFERENCES geo_scans(id) ON DELETE CASCADE,
  project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host            TEXT NOT NULL,
  bot_name        TEXT NOT NULL,
  robots_allowed  INTEGER NOT NULL,
  probe_status    INTEGER,
  probe_blocked   TEXT,
  created_at      TEXT NOT NULL
) STRICT;
CREATE TABLE geo_llms_txt_results (
  id           INTEGER PRIMARY KEY,
  scan_id      INTEGER NOT NULL REFERENCES geo_scans(id) ON DELETE CASCADE,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  host         TEXT NOT NULL,
  present      INTEGER NOT NULL,
  size_bytes   INTEGER,
  content_hash TEXT,
  created_at   TEXT NOT NULL
) STRICT;
CREATE TABLE geo_entity_checks (
  id                       INTEGER PRIMARY KEY,
  scan_id                  INTEGER NOT NULL REFERENCES geo_scans(id) ON DELETE CASCADE,
  project_id               INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url                      TEXT NOT NULL,
  page_type                TEXT,
  has_qa                   INTEGER NOT NULL DEFAULT 0,
  qa_count                 INTEGER NOT NULL DEFAULT 0,
  has_author_schema        INTEGER NOT NULL DEFAULT 0,
  has_date_schema          INTEGER NOT NULL DEFAULT 0,
  has_organization_schema  INTEGER NOT NULL DEFAULT 0,
  same_as_json             TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(same_as_json)),
  has_external_citation    INTEGER NOT NULL DEFAULT 0,
  created_at                TEXT NOT NULL
) STRICT;
CREATE TABLE geo_bot_log_sources (
  project_id  INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  source_kind TEXT NOT NULL CHECK (source_kind IN ('cloudflare', 'app', 'upload')),
  config_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(config_json)),
  updated_at  TEXT NOT NULL
) STRICT;
CREATE TABLE geo_bot_log_entries (
  id          INTEGER PRIMARY KEY,
  project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  source_kind TEXT NOT NULL,
  occurred_at TEXT NOT NULL DEFAULT '',
  bot_name    TEXT NOT NULL,
  path        TEXT NOT NULL DEFAULT '',
  status      INTEGER,
  created_at  TEXT NOT NULL
) STRICT;
CREATE TABLE geo_ai_visibility_config (
  project_id       INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  providers_json   TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(providers_json)),
  sample_count     INTEGER NOT NULL DEFAULT 3 CHECK (sample_count BETWEEN 1 AND 10),
  budget_limit_usd REAL NOT NULL DEFAULT 0,
  updated_at       TEXT NOT NULL
) STRICT;
CREATE TABLE impact_calendar_notes (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER REFERENCES projects(id) ON DELETE CASCADE,  -- NULL = tüm projeler için geçerli (örn. Ramazan/Hac)
  kind         TEXT NOT NULL CHECK (kind IN ('deploy', 'google_update', 'ramadan', 'hajj', 'manual')),
  date_start   TEXT NOT NULL,
  date_end     TEXT,
  title_tr     TEXT NOT NULL,
  note_tr      TEXT,
  source       TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'gitwatch', 'fixed')),
  created_at   TEXT NOT NULL
) STRICT;
CREATE TABLE notification_rules (
  kind          TEXT PRIMARY KEY,
  enabled       INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  toast_enabled INTEGER NOT NULL DEFAULT 1 CHECK (toast_enabled IN (0, 1)),
  updated_at    TEXT NOT NULL
) STRICT;
CREATE TABLE coolify_servers (
  id               INTEGER PRIMARY KEY,
  name             TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
  base_url         TEXT NOT NULL CHECK (base_url GLOB 'http*://*'),
  credential_label TEXT NOT NULL,
  enabled          INTEGER NOT NULL DEFAULT 1,
  version          TEXT,
  last_ok_at       TEXT,
  last_error       TEXT,
  synced_once      INTEGER NOT NULL DEFAULT 0,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
) STRICT;
CREATE TABLE coolify_apps (
  id             INTEGER PRIMARY KEY,
  server_id      INTEGER NOT NULL REFERENCES coolify_servers(id) ON DELETE CASCADE,
  uuid           TEXT NOT NULL,
  name           TEXT NOT NULL,
  fqdn           TEXT,
  git_repository TEXT,
  git_branch     TEXT,
  status         TEXT,
  project_id     INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  match_reason   TEXT,
  first_seen_at  TEXT NOT NULL,
  last_seen_at   TEXT NOT NULL,
  gone_at        TEXT, link_mode TEXT NOT NULL DEFAULT 'auto' CHECK (link_mode IN ('auto', 'manual', 'ignored')),
  UNIQUE (server_id, uuid)
) STRICT;
CREATE TABLE coolify_deployments (
  id              INTEGER PRIMARY KEY,
  app_id          INTEGER NOT NULL REFERENCES coolify_apps(id) ON DELETE CASCADE,
  deployment_uuid TEXT NOT NULL UNIQUE,
  status          TEXT NOT NULL,
  commit_sha      TEXT,
  commit_message  TEXT,
  created_at      TEXT,
  finished_at     TEXT,
  log_tail        TEXT,
  url             TEXT,
  first_seen_at   TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  notified_status TEXT
) STRICT;
CREATE TABLE engine_sitemaps (
  id              INTEGER PRIMARY KEY,
  project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  engine          TEXT NOT NULL CHECK (engine IN ('google', 'bing', 'yandex')),
  path            TEXT NOT NULL,
  type            TEXT,
  last_submitted  TEXT,
  last_downloaded TEXT,
  pending         INTEGER NOT NULL DEFAULT 0 CHECK (pending IN (0, 1)),
  errors          INTEGER NOT NULL DEFAULT 0,
  warnings        INTEGER NOT NULL DEFAULT 0,
  url_count       INTEGER,
  fetched_at      TEXT NOT NULL,
  UNIQUE (project_id, engine, path)
) STRICT;
CREATE TABLE engine_index_stats (
  id          INTEGER PRIMARY KEY,
  project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  engine      TEXT NOT NULL CHECK (engine IN ('google', 'bing', 'yandex')),
  date        TEXT NOT NULL,
  in_index    INTEGER,
  excluded    INTEGER,
  extra_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra_json)),
  fetched_at  TEXT NOT NULL,
  UNIQUE (project_id, engine, date)
) STRICT;
CREATE TABLE engine_sites (
  id                INTEGER PRIMARY KEY,
  engine            TEXT NOT NULL CHECK (engine IN ('google', 'bing', 'yandex')),
  site              TEXT NOT NULL,
  project_id        INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  credential_label  TEXT,
  account_no        INTEGER,
  verified          INTEGER NOT NULL DEFAULT 1 CHECK (verified IN (0, 1)),
  daily_quota       INTEGER,
  quota_checked_at  TEXT,
  last_sync_at      TEXT,
  last_error        TEXT,
  UNIQUE (engine, site)
) STRICT;
CREATE TABLE url_inspections (
  id                INTEGER PRIMARY KEY,
  project_id        INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  property          TEXT NOT NULL,
  url               TEXT NOT NULL,
  inspected_at      TEXT NOT NULL,
  verdict           TEXT,
  coverage_state    TEXT,
  indexing_state    TEXT,
  robots_state      TEXT,
  page_fetch_state  TEXT,
  last_crawl_time   TEXT,
  google_canonical  TEXT,
  user_canonical    TEXT,
  raw_json          TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(raw_json))
) STRICT;
CREATE TABLE url_inspection_latest (
  project_id          INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url                 TEXT NOT NULL,
  property            TEXT NOT NULL,
  source              TEXT NOT NULL CHECK (source IN ('pcc', 'gsc-panel')),
  inspected_at        TEXT,
  verdict             TEXT,
  coverage_state      TEXT,
  indexing_state      TEXT,
  robots_state        TEXT,
  page_fetch_state    TEXT,
  last_crawl_time     TEXT,
  google_canonical    TEXT,
  user_canonical      TEXT,
  legacy_requested_at TEXT,
  legacy_new          INTEGER NOT NULL DEFAULT 0 CHECK (legacy_new IN (0, 1)),
  legacy_in_sitemap   INTEGER NOT NULL DEFAULT 0 CHECK (legacy_in_sitemap IN (0, 1)), legacy_active INTEGER NOT NULL DEFAULT 1 CHECK (legacy_active IN (0, 1)), indexed_at TEXT, dropped_at TEXT,
  PRIMARY KEY (project_id, url)
) STRICT;
CREATE TABLE index_batches (
  id           INTEGER PRIMARY KEY,
  engine       TEXT NOT NULL CHECK (engine IN ('google', 'bing', 'yandex')),
  project_id   INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  status       TEXT NOT NULL DEFAULT 'pending_approval'
               CHECK (status IN ('pending_approval', 'approved', 'rejected', 'running', 'done', 'failed')),
  created_at   TEXT NOT NULL,
  created_by   TEXT NOT NULL DEFAULT 'kullanici',
  decided_at   TEXT,
  decided_by   TEXT,
  note_tr      TEXT,
  job_id       INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
  started_at   TEXT,
  finished_at  TEXT,
  url_count    INTEGER NOT NULL DEFAULT 0,
  sent_count   INTEGER NOT NULL DEFAULT 0,
  target       INTEGER,
  summary_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(summary_json)),
  error_tr     TEXT
) STRICT;
CREATE TABLE index_batch_items (
  id          INTEGER PRIMARY KEY,
  batch_id    INTEGER NOT NULL REFERENCES index_batches(id) ON DELETE CASCADE,
  project_id  INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  site        TEXT NOT NULL,
  url         TEXT NOT NULL,
  position    INTEGER NOT NULL,
  reason_tr   TEXT,
  result      TEXT CHECK (result IS NULL OR result IN
                ('gonderildi', 'dizinde', 'kota', 'reddedildi', 'hata', 'yetki', 'kuyrukta', 'atlandi')),
  message     TEXT,
  at          TEXT,
  UNIQUE (batch_id, url)
) STRICT;
CREATE TABLE index_quota_daily (
  engine     TEXT NOT NULL CHECK (engine IN ('google', 'bing', 'yandex')),
  account    TEXT NOT NULL,
  day        TEXT NOT NULL,
  count      INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (engine, account, day)
) STRICT;
CREATE TABLE blog_sources (
  project_id      INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  adapter         TEXT NOT NULL CHECK (adapter IN ('ts_metadata', 'frontmatter_md', 'ts_post_files', 'ts_array',
                                                   'crawl_only')),
  config_json     TEXT NOT NULL DEFAULT '{}',
  mode            TEXT NOT NULL DEFAULT 'auto' CHECK (mode IN ('auto', 'manual')),
  repo_path       TEXT,
  detected_at     TEXT NOT NULL,
  last_scan_at    TEXT,
  last_error      TEXT,
  last_live_check_at TEXT,
  last_live_job_id INTEGER
) STRICT;
CREATE TABLE blog_posts (
  id                 INTEGER PRIMARY KEY,
  project_id         INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  slug               TEXT NOT NULL,
  title              TEXT NOT NULL,
  status             TEXT NOT NULL CHECK (status IN ('draft', 'published')),
  published_at       TEXT,
  updated_at         TEXT,
  url_path           TEXT,
  source_file        TEXT,
  cover_image        TEXT,
  source_hash        TEXT NOT NULL,
  word_count         INTEGER,
  image_count        INTEGER,
  internal_links     INTEGER,
  broken_links       INTEGER,
  analysis_json      TEXT NOT NULL DEFAULT '{}',
  notes_json         TEXT NOT NULL DEFAULT '[]',
  first_seen_at      TEXT NOT NULL,
  last_seen_at       TEXT NOT NULL,
  status_changed_at  TEXT,
  removed_at         TEXT,
  UNIQUE (project_id, slug)
) STRICT;
CREATE TABLE blog_publish_log (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  slug         TEXT NOT NULL,
  files_json   TEXT NOT NULL DEFAULT '[]',
  actor        TEXT NOT NULL,
  created_at   TEXT NOT NULL
) STRICT;
CREATE TABLE sitemap_submit_runs (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER REFERENCES projects(id) ON DELETE SET NULL,  -- boş = tüm siteler
  engines_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(engines_json)),
  force        INTEGER NOT NULL DEFAULT 0 CHECK (force IN (0, 1)),
  status       TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
  created_at   TEXT NOT NULL,
  created_by   TEXT NOT NULL DEFAULT 'kullanici',
  job_id       INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
  started_at   TEXT,
  finished_at  TEXT,
  item_count   INTEGER NOT NULL DEFAULT 0,
  summary_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(summary_json)),
  error_tr     TEXT
) STRICT;
CREATE TABLE sitemap_submit_items (
  id          INTEGER PRIMARY KEY,
  run_id      INTEGER NOT NULL REFERENCES sitemap_submit_runs(id) ON DELETE CASCADE,
  project_id  INTEGER REFERENCES projects(id) ON DELETE SET NULL,
  engine      TEXT NOT NULL CHECK (engine IN ('google', 'bing', 'yandex')),
  site        TEXT NOT NULL,
  sitemap_url TEXT NOT NULL,
  reason_tr   TEXT,
  status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'submitted', 'failed', 'skipped')),
  message     TEXT,
  at          TEXT,
  UNIQUE (run_id, engine, site, sitemap_url)
) STRICT;
CREATE TABLE calendar_items (
  id              INTEGER PRIMARY KEY,
  project_id      INTEGER REFERENCES projects(id) ON DELETE CASCADE,  -- boş = genel (yalnız PCC maddesi)
  source          TEXT NOT NULL CHECK (source IN ('file', 'pcc')),
  ext_id          TEXT NOT NULL CHECK (length(ext_id) BETWEEN 1 AND 120),
  title           TEXT NOT NULL CHECK (length(trim(title)) > 0),
  description     TEXT,
  kind            TEXT NOT NULL CHECK (kind IN ('olcum', 'uygulama', 'kontrol', 'hatirlatma')),
  due_date        TEXT CHECK (due_date IS NULL OR date(due_date) = due_date),
  deadline        TEXT CHECK (deadline IS NULL OR date(deadline) = deadline),
  condition_tr    TEXT,
  deps_json       TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(deps_json)),
  file_status     TEXT CHECK (file_status IS NULL OR file_status IN ('bekliyor', 'yapildi', 'iptal')),
  file_added      TEXT,
  file_closed     TEXT,
  file_result     TEXT,
  source_path     TEXT,
  in_file         INTEGER NOT NULL DEFAULT 1 CHECK (in_file IN (0, 1)),
  override_status TEXT CHECK (override_status IS NULL OR override_status IN ('yapildi', 'iptal')),
  override_due    TEXT CHECK (override_due IS NULL OR date(override_due) = override_due),
  override_note   TEXT,
  override_at     TEXT,
  created_by      TEXT NOT NULL DEFAULT 'pcc',
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  last_seen_at    TEXT, file_code INTEGER CHECK (file_code IS NULL OR file_code IN (0, 1)), file_prompt TEXT, override_code INTEGER CHECK (override_code IS NULL OR override_code IN (0, 1)), claude_verdict TEXT, claude_note TEXT, claude_next TEXT, claude_due_for TEXT, claude_run_id INTEGER, claude_at TEXT, file_user_step TEXT, file_mode TEXT
  CHECK (file_mode IS NULL OR file_mode IN ('kod', 'kontrol', 'panel', 'yok')), override_mode TEXT
  CHECK (override_mode IS NULL OR override_mode IN ('kod', 'kontrol', 'panel', 'yok')),
  UNIQUE (project_id, source, ext_id)
) STRICT;
CREATE TABLE calendar_sources (
  project_id  INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  path        TEXT NOT NULL,
  status      TEXT NOT NULL CHECK (status IN ('ok', 'missing', 'error')),
  errors_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(errors_json)),
  item_count  INTEGER NOT NULL DEFAULT 0,
  scanned_at  TEXT NOT NULL
) STRICT;
CREATE TABLE ui_coverage (
  project_id         INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url                TEXT NOT NULL,
  page_id            INTEGER REFERENCES pages(id) ON DELETE SET NULL,
  page_type          TEXT,
  group_mode         TEXT NOT NULL DEFAULT 'direct' CHECK (group_mode IN ('direct', 'sample', 'tail')),
  in_scope           INTEGER NOT NULL DEFAULT 1 CHECK (in_scope IN (0, 1)),
  tested_at          TEXT,
  tested_run_id      INTEGER REFERENCES ui_test_runs(id) ON DELETE SET NULL,
  auto_status        TEXT CHECK (auto_status IN ('ok', 'fail', 'error')),
  combos_done        INTEGER NOT NULL DEFAULT 0,
  approved_at        TEXT,
  approved_run_id    INTEGER REFERENCES ui_test_runs(id) ON DELETE SET NULL,
  approve_note_tr    TEXT,
  stale_since        TEXT,
  stale_kind         TEXT CHECK (stale_kind IN ('new', 'content', 'git', 'global', 'config', 'manual')),
  stale_reason_tr    TEXT,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  PRIMARY KEY (project_id, url)
) STRICT;
CREATE TABLE ui_coverage_events (
  id         INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url        TEXT,
  at         TEXT NOT NULL,
  kind       TEXT NOT NULL,
  detail_tr  TEXT NOT NULL,
  ref_type   TEXT,
  ref_id     TEXT
) STRICT;
CREATE TABLE engine_traffic_daily (
  project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  engine      TEXT NOT NULL CHECK (engine IN ('bing', 'yandex')),
  site        TEXT NOT NULL,
  date        TEXT NOT NULL,
  clicks      INTEGER NOT NULL DEFAULT 0,
  impressions INTEGER NOT NULL DEFAULT 0,
  source      TEXT NOT NULL DEFAULT 'pcc' CHECK (source IN ('pcc', 'gsc-panel')),
  fetched_at  TEXT NOT NULL,
  PRIMARY KEY (project_id, engine, site, date)
) STRICT;
CREATE TABLE gsc_index_history (
  project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  date        TEXT NOT NULL,
  indexed     INTEGER,
  inspected   INTEGER,
  total       INTEGER,
  source      TEXT NOT NULL DEFAULT 'pcc' CHECK (source IN ('pcc', 'gsc-panel')),
  recorded_at TEXT NOT NULL,
  PRIMARY KEY (project_id, date)
) STRICT;
CREATE TABLE gsc_data_arrivals (
  id                INTEGER PRIMARY KEY,
  engine            TEXT NOT NULL CHECK (engine IN ('google', 'bing', 'yandex')),
  date              TEXT NOT NULL,
  previous_date     TEXT,
  detected_at       TEXT NOT NULL,
  previous_check_at TEXT,
  source            TEXT NOT NULL DEFAULT 'pcc' CHECK (source IN ('pcc', 'gsc-panel')),
  UNIQUE (engine, date, source)
) STRICT;
CREATE TABLE gsc_breakdown_cache (
  key        TEXT PRIMARY KEY,
  value_json TEXT NOT NULL CHECK (json_valid(value_json)),
  fetched_at TEXT NOT NULL
) STRICT;
CREATE TABLE gsc_index_reasons (
  id              INTEGER PRIMARY KEY,
  project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  property        TEXT NOT NULL,
  reason_key      TEXT NOT NULL,
  item_key        TEXT,
  reason_tr       TEXT NOT NULL,
  source          TEXT CHECK (source IN ('Web sitesi', 'Google sistemleri')),
  page_count      INTEGER,
  validation_tr   TEXT,
  validation_state TEXT NOT NULL DEFAULT 'bilinmiyor'
                    CHECK (validation_state IN ('baslamadi', 'basladi', 'basarili', 'basarisiz', 'bilinmiyor')),
  first_detected  TEXT,
  report_date     TEXT,
  read_at         TEXT,
  examples_total  INTEGER,
  examples_read   INTEGER NOT NULL DEFAULT 0,
  in_report       INTEGER NOT NULL DEFAULT 1 CHECK (in_report IN (0, 1)),
  pcc_state       TEXT NOT NULL DEFAULT 'acik'
                    CHECK (pcc_state IN ('acik', 'beklenen', 'cozuluyor', 'dogrulamaya_hazir',
                                          'dogrulama_basladi', 'duzeldi')),
  task_id         INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  UNIQUE (project_id, reason_key)
) STRICT;
CREATE TABLE gsc_index_reason_urls (
  id            INTEGER PRIMARY KEY,
  reason_id     INTEGER NOT NULL REFERENCES gsc_index_reasons(id) ON DELETE CASCADE,
  url           TEXT NOT NULL,
  last_crawled  TEXT,
  first_seen    TEXT NOT NULL,
  last_seen     TEXT NOT NULL,
  present       INTEGER NOT NULL DEFAULT 1 CHECK (present IN (0, 1)),
  diagnosis_tr  TEXT,
  diagnosed_at  TEXT,
  UNIQUE (reason_id, url)
) STRICT;
CREATE TABLE gsc_fix_actions (
  id           INTEGER PRIMARY KEY,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  reason_id    INTEGER REFERENCES gsc_index_reasons(id) ON DELETE SET NULL,
  kind         TEXT NOT NULL CHECK (kind IN ('coz', 'dogrula')),
  status       TEXT NOT NULL DEFAULT 'onay_bekliyor'
                 CHECK (status IN ('onay_bekliyor', 'reddedildi', 'calisiyor', 'tamam', 'zaten_suruyor',
                                    'desteklenmiyor', 'hata')),
  detail_json  TEXT CHECK (detail_json IS NULL OR json_valid(detail_json)),
  result_tr    TEXT,
  requested_by TEXT NOT NULL,
  decided_by   TEXT,
  job_id       INTEGER,
  created_at   TEXT NOT NULL,
  decided_at   TEXT,
  finished_at  TEXT
) STRICT;
CREATE TABLE notification_reads (
  notification_id INTEGER NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
  user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  read_at         TEXT NOT NULL,
  PRIMARY KEY (notification_id, user_id)
) STRICT;
CREATE TABLE task_comments (
  id             INTEGER PRIMARY KEY,
  task_id        INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  author_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  author         TEXT NOT NULL,
  body           TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 5000),
  mentions_json  TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(mentions_json)),
  created_at     TEXT NOT NULL,
  edited_at      TEXT,
  deleted_at     TEXT,
  deleted_by     TEXT
) STRICT;
CREATE TABLE project_members (
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  added_at   TEXT NOT NULL,
  added_by   TEXT,
  PRIMARY KEY (project_id, user_id)
) STRICT;
CREATE TABLE task_commits (
  task_id      INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  sha          TEXT NOT NULL,
  subject      TEXT,
  author       TEXT,
  user_id      INTEGER REFERENCES users(id) ON DELETE SET NULL,
  committed_at TEXT,
  detected_at  TEXT NOT NULL,
  PRIMARY KEY (task_id, sha)
) STRICT;
CREATE TABLE app_store_listings (
  id         INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  platform   TEXT NOT NULL CHECK (platform IN ('android', 'ios')),
  store_id   TEXT NOT NULL,   -- android: paket adı (com.firma.uygulama) · ios: bundle id ya da sayısal track id
  label      TEXT,            -- kullanıcının verdiği kısa ad (opsiyonel)
  enabled    INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, account_id INTEGER REFERENCES app_store_accounts(id) ON DELETE SET NULL, remote_id TEXT, archived_at TEXT,
  UNIQUE (project_id, platform, store_id)
) STRICT;
CREATE TABLE app_store_snapshots (
  id            INTEGER PRIMARY KEY,
  listing_id    INTEGER NOT NULL REFERENCES app_store_listings(id) ON DELETE CASCADE,
  checked_at    TEXT NOT NULL,
  source        TEXT NOT NULL CHECK (source IN ('public', 'official')),
  published     INTEGER,            -- 1 = mağazada bulundu, 0 = bulunamadı/kaldırılmış, NULL = bu kontrol ölçemedi (ör. ağ hatası)
  name          TEXT,
  version       TEXT,
  last_updated  TEXT,               -- ISO 8601 (yalnız iOS'ta güvenilir; Play'de bu sürümde NULL)
  rating        REAL,
  rating_count  INTEGER,
  price         REAL,
  currency      TEXT,
  store_url     TEXT,
  error         TEXT,
  raw_json      TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(raw_json))
) STRICT;
CREATE TABLE app_store_accounts (
  id               INTEGER PRIMARY KEY,
  platform         TEXT NOT NULL CHECK (platform IN ('android', 'ios')),
  label            TEXT NOT NULL,
  credential_label TEXT NOT NULL UNIQUE,
  meta_json        TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta_json)),  -- issuer_id, key_id, vendor_number / client_email, bucket
  last_test_at     TEXT,
  last_test_ok     INTEGER,          -- NULL = hiç denenmedi
  last_error       TEXT,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
) STRICT;
CREATE TABLE app_store_releases (
  id            INTEGER PRIMARY KEY,
  listing_id    INTEGER NOT NULL REFERENCES app_store_listings(id) ON DELETE CASCADE,
  kind          TEXT NOT NULL CHECK (kind IN ('version', 'submission', 'build', 'track')),
  external_key  TEXT NOT NULL,
  track         TEXT,               -- Play: production/beta/alpha/internal… · iOS: IOS/MAC_OS…
  version       TEXT,
  state         TEXT,               -- mağazanın ham durum kodu (ör. WAITING_FOR_REVIEW, completed)
  state_at      TEXT,               -- mağazanın verdiği tarih (gönderim/yükleme/oluşturma)
  first_seen_at TEXT NOT NULL,
  last_seen_at  TEXT NOT NULL,
  present       INTEGER NOT NULL DEFAULT 1,
  raw_json      TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(raw_json)),
  UNIQUE (listing_id, kind, external_key)
) STRICT;
CREATE TABLE app_store_release_events (
  id          INTEGER PRIMARY KEY,
  release_id  INTEGER NOT NULL REFERENCES app_store_releases(id) ON DELETE CASCADE,
  listing_id  INTEGER NOT NULL REFERENCES app_store_listings(id) ON DELETE CASCADE,
  at          TEXT NOT NULL,
  from_state  TEXT,                 -- NULL = ilk görülüş
  to_state    TEXT
) STRICT;
CREATE TABLE app_store_reviews (
  id            INTEGER PRIMARY KEY,
  listing_id    INTEGER NOT NULL REFERENCES app_store_listings(id) ON DELETE CASCADE,
  review_id     TEXT NOT NULL,
  rating        INTEGER,
  title         TEXT,
  body          TEXT,
  author        TEXT,
  territory     TEXT,
  language      TEXT,
  app_version   TEXT,
  device        TEXT,
  created_at    TEXT,               -- mağazadaki yazılma/son düzenlenme zamanı
  reply_body    TEXT,
  reply_at      TEXT,
  first_seen_at TEXT NOT NULL,
  last_seen_at  TEXT NOT NULL,
  present       INTEGER NOT NULL DEFAULT 1,
  UNIQUE (listing_id, review_id)
) STRICT;
CREATE TABLE app_store_metrics (
  listing_id INTEGER NOT NULL REFERENCES app_store_listings(id) ON DELETE CASCADE,
  day        TEXT NOT NULL,         -- YYYY-MM-DD (mağazanın raporladığı gün)
  metric     TEXT NOT NULL,
  value      REAL NOT NULL,
  source     TEXT NOT NULL,         -- asc_sales, asc_analytics, play_stats, play_reporting
  fetched_at TEXT NOT NULL,
  PRIMARY KEY (listing_id, day, metric)
) STRICT, WITHOUT ROWID;
CREATE TABLE app_store_sync_state (
  listing_id      INTEGER NOT NULL REFERENCES app_store_listings(id) ON DELETE CASCADE,
  section         TEXT NOT NULL,
  last_attempt_at TEXT,
  last_ok_at      TEXT,
  last_error      TEXT,
  cursor_json     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(cursor_json)),
  PRIMARY KEY (listing_id, section)
) STRICT, WITHOUT ROWID;
CREATE TABLE google_quota_probe (
  pacific_date TEXT PRIMARY KEY,
  target       INTEGER NOT NULL,
  step         INTEGER NOT NULL,
  sent         INTEGER NOT NULL DEFAULT 0,
  hit_quota    INTEGER NOT NULL DEFAULT 0,
  finished     INTEGER NOT NULL DEFAULT 0,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL
, interval_minutes INTEGER NOT NULL DEFAULT 0, burst_size       INTEGER NOT NULL DEFAULT 0, attempts         INTEGER NOT NULL DEFAULT 0, last_sent_at     TEXT, kota_site           TEXT, crosscheck_site     TEXT, crosscheck_batch_id INTEGER, crosscheck_result   TEXT, crosscheck_at       TEXT, kota_at TEXT) STRICT;
CREATE TABLE google_quota_retry (
  id                 INTEGER PRIMARY KEY,
  pacific_date       TEXT NOT NULL,
  attempt            INTEGER NOT NULL,
  gap_minutes        INTEGER NOT NULL,
  since_kota_minutes INTEGER NOT NULL,
  batch_id           INTEGER REFERENCES index_batches(id) ON DELETE SET NULL,
  result             TEXT CHECK (result IS NULL OR result IN ('geri_geldi', 'kota', 'sonucsuz')),
  sent               INTEGER NOT NULL DEFAULT 0,
  created_at         TEXT NOT NULL,
  finished_at        TEXT
) STRICT;
CREATE TABLE play_console_state (
  listing_id      INTEGER PRIMARY KEY REFERENCES app_store_listings(id) ON DELETE CASCADE,
  account_no      INTEGER,          -- play.google.com/console/u/<N>/ (Chrome'daki Google hesabı sırası)
  developer_id    TEXT,             -- Play Console geliştirici hesabı kimliği (adresten)
  app_id          TEXT,             -- Play Console uygulama kimliği (adresten; paket adı değil)
  link_source     TEXT CHECK (link_source IN ('list', 'manual')),  -- kimlik nereden geldi
  status_code     TEXT,             -- pcc.appstore.console_parse.CONSOLE_STATES anahtarı; NULL = okunmadı
  status_text     TEXT,             -- Play Console'un gösterdiği ham durum metni
  review_json     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(review_json)),  -- yayın özeti satırları
  status_read_at  TEXT,             -- durum en son ne zaman başarıyla okundu
  policy_read_at  TEXT,             -- politika durumu en son ne zaman başarıyla okundu (NULL = hiç okunmadı)
  last_attempt_at TEXT,
  last_error      TEXT              -- son denemenin Türkçe hatası (NULL = son deneme tam başarılı)
) STRICT;
CREATE TABLE play_console_issues (
  id            INTEGER PRIMARY KEY,
  listing_id    INTEGER NOT NULL REFERENCES app_store_listings(id) ON DELETE CASCADE,
  issue_key     TEXT NOT NULL,      -- başlığın sadeleştirilmiş hâli (okumalar arasında aynı sorunu bulmak için)
  title         TEXT NOT NULL,
  status_code   TEXT,
  status_text   TEXT,
  severity      TEXT NOT NULL CHECK (severity IN ('error', 'warning', 'info', 'resolved', 'unknown')),
  deadline      TEXT,               -- YYYY-MM-DD (tanınabildiyse)
  deadline_text TEXT,               -- sayfadaki ham son tarih metni
  detail        TEXT,
  first_seen_at TEXT NOT NULL,
  last_seen_at  TEXT NOT NULL,
  present       INTEGER NOT NULL DEFAULT 1,
  gone_at       TEXT,
  UNIQUE (listing_id, issue_key)
) STRICT;
CREATE TABLE play_console_events (
  id         INTEGER PRIMARY KEY,
  listing_id INTEGER NOT NULL REFERENCES app_store_listings(id) ON DELETE CASCADE,
  at         TEXT NOT NULL,
  kind       TEXT NOT NULL CHECK (kind IN ('status', 'issue_new', 'issue_changed', 'issue_gone')),
  from_value TEXT,
  to_value   TEXT,
  text       TEXT
) STRICT;
CREATE TABLE seo_works (
  id          INTEGER PRIMARY KEY,
  title       TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 200),
  category    TEXT NOT NULL DEFAULT 'diger' CHECK (category IN
              ('backlink', 'teknik', 'icerik', 'yapisal_veri', 'hiz', 'yerel', 'geo', 'diger')),
  description TEXT,
  reference   TEXT,
  sort_order  INTEGER NOT NULL DEFAULT 0,
  archived_at TEXT,
  archived_by TEXT,
  created_at  TEXT NOT NULL,
  created_by  TEXT,
  updated_at  TEXT NOT NULL,
  updated_by  TEXT
) STRICT;
CREATE TABLE seo_work_projects (
  work_id    INTEGER NOT NULL REFERENCES seo_works(id) ON DELETE CASCADE,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  status     TEXT NOT NULL CHECK (status IN ('yapilmadi', 'planlandi', 'suruyor', 'yapildi', 'gerekmez')),
  work_date  TEXT,
  note       TEXT,
  evidence   TEXT,
  updated_at TEXT NOT NULL,
  updated_by TEXT,
  PRIMARY KEY (work_id, project_id)
) STRICT;
CREATE TABLE seo_work_history (
  id          INTEGER PRIMARY KEY,
  work_id     INTEGER NOT NULL REFERENCES seo_works(id) ON DELETE CASCADE,
  project_id  INTEGER REFERENCES projects(id) ON DELETE CASCADE,
  from_status TEXT,
  to_status   TEXT,
  work_date   TEXT,
  note        TEXT,
  actor       TEXT,
  created_at  TEXT NOT NULL
) STRICT;
CREATE TABLE seo_work_links (
  id           INTEGER PRIMARY KEY,
  work_id      INTEGER NOT NULL REFERENCES seo_works(id) ON DELETE CASCADE,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  url          TEXT NOT NULL CHECK (length(url) BETWEEN 8 AND 2000),
  host         TEXT NOT NULL,
  platform     TEXT,
  kind         TEXT NOT NULL DEFAULT 'yazi' CHECK (kind IN
               ('yazi', 'profil', 'baglanti_sayfasi', 'belge', 'tanitim', 'forum', 'dizin', 'diger')),
  title        TEXT,
  target_url   TEXT,
  anchor       TEXT,
  rel          TEXT NOT NULL DEFAULT 'bilinmiyor' CHECK (rel IN ('takipli', 'takipsiz', 'bilinmiyor')),
  status       TEXT NOT NULL DEFAULT 'yayinda' CHECK (status IN ('yayinda', 'dogrulandi', 'sorunlu', 'kaldirildi')),
  published_on TEXT,
  verified_on  TEXT,
  note         TEXT,
  source       TEXT NOT NULL DEFAULT 'elle' CHECK (source IN ('elle', 'backlink_bot', 'web_arama')),
  created_at   TEXT NOT NULL,
  created_by   TEXT,
  updated_at   TEXT NOT NULL,
  updated_by   TEXT,
  UNIQUE (work_id, project_id, url)
) STRICT;
CREATE TABLE inbox_sources (
  project_id       INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  endpoint_url     TEXT NOT NULL CHECK (length(endpoint_url) BETWEEN 10 AND 500),
  credential_label TEXT NOT NULL,
  enabled          INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  cursor           TEXT,
  last_run_at      TEXT,
  last_ok_at       TEXT,
  last_error       TEXT,
  last_new         INTEGER,
  skipped_total    INTEGER NOT NULL DEFAULT 0,
  created_at       TEXT NOT NULL,
  created_by       TEXT,
  updated_at       TEXT NOT NULL,
  updated_by       TEXT
) STRICT;
CREATE TABLE inbox_messages (
  id          INTEGER PRIMARY KEY,
  project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  remote_id   TEXT NOT NULL,
  kind        TEXT NOT NULL CHECK (kind IN ('iletisim', 'talep', 'basvuru', 'kurban', 'bildirim', 'diger')),
  form        TEXT,
  name        TEXT,
  email       TEXT,
  phone       TEXT,
  subject     TEXT,
  body        TEXT,
  page        TEXT,
  site_status TEXT,
  extra_json  TEXT,
  received_at TEXT NOT NULL,
  fetched_at  TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'yeni' CHECK (status IN ('yeni', 'okundu', 'yanitlandi', 'kapandi', 'spam')),
  note        TEXT,
  status_at   TEXT,
  status_by   TEXT,
  UNIQUE (project_id, remote_id)
) STRICT;
CREATE TABLE review_items (
  id              INTEGER PRIMARY KEY,
  project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  page_id         INTEGER REFERENCES pages(id) ON DELETE SET NULL,
  url             TEXT NOT NULL CHECK (length(url) BETWEEN 8 AND 2000),
  source          TEXT NOT NULL CHECK (source IN ('change', 'manual', 'uitest')),
  reason_tr       TEXT NOT NULL,
  change_kind     TEXT CHECK (change_kind IS NULL OR change_kind IN ('new', 'changed', 'returned')),
  fields_json     TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(fields_json)),
  change_id       INTEGER,
  change_count    INTEGER NOT NULL DEFAULT 0,
  last_change_at  TEXT,
  status          TEXT NOT NULL DEFAULT 'bekliyor'
                    CHECK (status IN ('bekliyor', 'inceleniyor', 'tamam', 'sorunlu', 'atlandi')),
  cells_json      TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(cells_json)),
  note_tr         TEXT,
  claude_run_id   INTEGER,
  claude_note_tr  TEXT,
  claude_at       TEXT,
  prev_item_id    INTEGER REFERENCES review_items(id) ON DELETE SET NULL,
  created_at      TEXT NOT NULL,
  created_by      TEXT,
  updated_at      TEXT NOT NULL,
  updated_by      TEXT,
  closed_at       TEXT,
  closed_by       TEXT
) STRICT;
CREATE TABLE review_item_events (
  id        INTEGER PRIMARY KEY,
  item_id   INTEGER NOT NULL REFERENCES review_items(id) ON DELETE CASCADE,
  at        TEXT NOT NULL,
  kind      TEXT NOT NULL,
  detail_tr TEXT NOT NULL,
  actor     TEXT
) STRICT;
CREATE TABLE review_settings (
  project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  auto_mode  TEXT NOT NULL CHECK (auto_mode IN ('kapali', 'yeni', 'tasarim', 'onemli')),
  updated_at TEXT NOT NULL,
  updated_by TEXT
) STRICT;
CREATE TABLE radar_sources (
  id             INTEGER PRIMARY KEY,
  name           TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
  kind           TEXT NOT NULL CHECK (kind IN ('rss', 'sitemap', 'page')),
  url            TEXT NOT NULL UNIQUE CHECK (length(url) BETWEEN 10 AND 500),
  link_prefix    TEXT CHECK (link_prefix IS NULL OR length(link_prefix) <= 200),
  lang           TEXT NOT NULL DEFAULT 'tr' CHECK (lang IN ('tr', 'ar', 'en')),
  official       INTEGER NOT NULL DEFAULT 0 CHECK (official IN (0, 1)),
  filter         TEXT NOT NULL DEFAULT 'anahtar' CHECK (filter IN ('anahtar', 'hepsi')),
  enabled        INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  builtin        TEXT UNIQUE,
  note           TEXT,
  etag           TEXT,
  last_modified  TEXT,
  last_run_at    TEXT,
  last_ok_at     TEXT,
  last_error     TEXT,
  last_seen      INTEGER,
  last_new       INTEGER,
  items_total    INTEGER NOT NULL DEFAULT 0,
  created_at     TEXT NOT NULL,
  created_by     TEXT,
  updated_at     TEXT NOT NULL,
  updated_by     TEXT
) STRICT;
CREATE TABLE radar_topics (
  id              INTEGER PRIMARY KEY,
  title           TEXT NOT NULL,
  tokens_json     TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(tokens_json)),
  first_seen_at   TEXT NOT NULL,
  last_seen_at    TEXT NOT NULL,
  item_count      INTEGER NOT NULL DEFAULT 0,
  source_count    INTEGER NOT NULL DEFAULT 0,
  official        INTEGER NOT NULL DEFAULT 0 CHECK (official IN (0, 1)),
  eval_state      TEXT NOT NULL DEFAULT 'bekliyor' CHECK (eval_state IN ('bekliyor', 'degerlendirildi', 'hata')),
  eval_attempts   INTEGER NOT NULL DEFAULT 0,
  eval_at         TEXT,
  eval_error      TEXT,
  eval_model      TEXT,
  eval_items      INTEGER,
  summary_tr      TEXT,
  relevance       INTEGER CHECK (relevance IS NULL OR relevance BETWEEN 0 AND 100),
  urgency         TEXT CHECK (urgency IS NULL OR urgency IN ('son_dakika', 'guncel', 'kalici')),
  category        TEXT,
  hot_notified_at TEXT
, title_tr TEXT CHECK (title_tr IS NULL OR length(title_tr) <= 200), dismissed_at TEXT, dismissed_by TEXT, eval_version INTEGER) STRICT;
CREATE TABLE radar_items (
  id           INTEGER PRIMARY KEY,
  source_id    INTEGER NOT NULL REFERENCES radar_sources(id) ON DELETE CASCADE,
  topic_id     INTEGER REFERENCES radar_topics(id) ON DELETE SET NULL,
  url          TEXT NOT NULL CHECK (length(url) BETWEEN 8 AND 2000),
  title        TEXT NOT NULL,
  summary      TEXT,
  publisher    TEXT,
  published_at TEXT,
  fetched_at   TEXT NOT NULL,
  lang         TEXT NOT NULL DEFAULT 'tr',
  UNIQUE (source_id, url)
) STRICT;
CREATE TABLE radar_topic_projects (
  topic_id          INTEGER NOT NULL REFERENCES radar_topics(id) ON DELETE CASCADE,
  project_id        INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  matched_json      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(matched_json)),
  matched_at        TEXT NOT NULL,
  fit               INTEGER CHECK (fit IS NULL OR fit BETWEEN 0 AND 100),
  action            TEXT CHECK (action IS NULL OR action IN ('yeni', 'guncelle')),
  angle_tr          TEXT,
  title_suggestion  TEXT,
  keyword           TEXT,
  outline_json      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(outline_json)),
  existing_url      TEXT,
  existing_title    TEXT,
  status            TEXT NOT NULL DEFAULT 'yeni'
                      CHECK (status IN ('yeni', 'izleniyor', 'yoksayildi', 'yaziliyor', 'taslak', 'yayinda')),
  status_at         TEXT,
  status_by         TEXT,
  note              TEXT,
  claude_run_id     INTEGER,
  post_slug         TEXT,
  PRIMARY KEY (topic_id, project_id)
) STRICT;
CREATE TABLE radar_project_settings (
  project_id    INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  enabled       INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
  keywords_json TEXT CHECK (keywords_json IS NULL OR json_valid(keywords_json)),
  updated_at    TEXT NOT NULL,
  updated_by    TEXT
, focus_tr TEXT CHECK (focus_tr IS NULL OR length(focus_tr) <= 500)) STRICT;
CREATE TABLE radar_reports (
  id           INTEGER PRIMARY KEY,
  day          TEXT NOT NULL UNIQUE,
  created_at   TEXT NOT NULL,
  topics_json  TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(topics_json)),
  counts_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(counts_json))
) STRICT;
CREATE TABLE radar_runs (
  id           INTEGER PRIMARY KEY,
  kind         TEXT NOT NULL CHECK (kind IN ('fetch', 'evaluate', 'digest')),
  started_at   TEXT NOT NULL,
  finished_at  TEXT,
  ok           INTEGER CHECK (ok IS NULL OR ok IN (0, 1)),
  summary_tr   TEXT,
  error_tr     TEXT,
  details_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(details_json))
) STRICT;
CREATE TABLE blog_strategy_drafts (
  project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  content    TEXT NOT NULL,
  sha256     TEXT NOT NULL,
  saved_at   TEXT NOT NULL,
  saved_by   TEXT NOT NULL,
  agent_name TEXT
) STRICT;
CREATE TABLE blog_image_uploads (
  id         INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  slug       TEXT NOT NULL,
  path       TEXT NOT NULL,
  sha256     TEXT NOT NULL,
  bytes      INTEGER NOT NULL CHECK (bytes > 0),
  relocated  INTEGER NOT NULL DEFAULT 0 CHECK (relocated IN (0, 1)),
  created_at TEXT NOT NULL,
  created_by TEXT NOT NULL,
  agent_name TEXT
) STRICT;
CREATE TABLE radar_topic_posts (
  topic_id    INTEGER NOT NULL REFERENCES radar_topics(id) ON DELETE CASCADE,
  project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  slug        TEXT NOT NULL CHECK (length(slug) BETWEEN 1 AND 300),
  kind        TEXT NOT NULL DEFAULT 'yeni' CHECK (kind IN ('yeni', 'guncelleme')),
  source      TEXT NOT NULL CHECK (source IN ('claude', 'dosya', 'elle')),
  linked_at   TEXT NOT NULL,
  linked_by   TEXT NOT NULL,
  removed_at  TEXT,
  removed_by  TEXT,
  PRIMARY KEY (topic_id, project_id, slug)
) STRICT;
CREATE TABLE growth_settings (
  project_id         INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
  autopilot          INTEGER NOT NULL DEFAULT 0 CHECK (autopilot IN (0, 1)),
  max_active         INTEGER NOT NULL DEFAULT 3 CHECK (max_active BETWEEN 1 AND 20),
  actions_json       TEXT NOT NULL DEFAULT '["snippet","content"]' CHECK (json_valid(actions_json)),
  enabled_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  updated_by         TEXT,
  updated_at         TEXT NOT NULL
) STRICT;
CREATE TABLE growth_experiments (
  id               INTEGER PRIMARY KEY,
  project_id       INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  page_url         TEXT NOT NULL,
  post_slug        TEXT NOT NULL,
  source_file      TEXT NOT NULL,
  action           TEXT NOT NULL CHECK (action IN ('snippet', 'content')),
  origin           TEXT NOT NULL DEFAULT 'elle' CHECK (origin IN ('elle', 'otomatik')),
  state            TEXT NOT NULL CHECK (state IN ('hazirlaniyor', 'inceleme', 'push_bekliyor', 'olculuyor',
                     'izleniyor', 'geri_alma_hazir', 'toparlanma', 'kapandi', 'reddedildi', 'iptal')),
  verdict          TEXT CHECK (verdict IN ('kazandi', 'notr', 'zararli', 'yetersiz', 'karisik')),
  verdict_tr       TEXT,
  verdict_at       TEXT,
  learning_weight  REAL,
  score            REAL,
  expected_clicks  REAL,
  win_prob         REAL,
  evidence_json    TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(evidence_json)),
  claude_run_id    INTEGER,
  warning_tr       TEXT,
  approved_at      TEXT,
  commit_sha       TEXT,
  live_at          TEXT,
  anchor_date      TEXT,
  measure_json     TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(measure_json)),
  confounders_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(confounders_json)),
  revert_reason_tr TEXT,
  revert_run_id    INTEGER,
  revert_at        TEXT,
  revert_commit_sha TEXT,
  revert_live_at   TEXT,
  revert_anchor    TEXT,
  recovery_json    TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(recovery_json)),
  note_tr          TEXT,
  created_by       TEXT,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  closed_at        TEXT
) STRICT;
CREATE TABLE growth_events (
  id            INTEGER PRIMARY KEY,
  experiment_id INTEGER NOT NULL REFERENCES growth_experiments(id) ON DELETE CASCADE,
  at            TEXT NOT NULL,
  actor         TEXT NOT NULL,
  event         TEXT NOT NULL,
  detail_tr     TEXT,
  data_json     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(data_json))
) STRICT;
CREATE TABLE "claude_fix_runs" (
  id                 INTEGER PRIMARY KEY,
  project_id         INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  job_id             INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
  status             TEXT NOT NULL CHECK (status IN ('kuyrukta', 'calisiyor', 'tamam', 'hata', 'iptal'))
                       DEFAULT 'kuyrukta',
  task_ids_json      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(task_ids_json)),
  prompt_tr          TEXT NOT NULL,
  repo_path          TEXT NOT NULL,
  branch             TEXT,
  head_before        TEXT,
  head_after         TEXT,
  dirty_before_json  TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(dirty_before_json)),
  changed_files_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(changed_files_json)),
  diff_text          TEXT,
  warnings_json      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(warnings_json)),
  result_tr          TEXT,
  error_tr           TEXT,
  session_id         TEXT,
  cost_usd           REAL,
  duration_ms        INTEGER,
  review_state       TEXT NOT NULL CHECK (review_state IN ('bekliyor', 'onaylandi', 'reddedildi', 'geri_alindi'))
                       DEFAULT 'bekliyor',
  reviewed_by        TEXT,
  reviewed_at        TEXT,
  note_tr            TEXT,
  created_at         TEXT NOT NULL,
  started_at         TEXT,
  finished_at        TEXT,
  agent_id           INTEGER REFERENCES agents(id) ON DELETE SET NULL,
  agent_name         TEXT,
  started_by         TEXT,
  kind               TEXT NOT NULL DEFAULT 'tasks'
                       CHECK (kind IN ('tasks', 'deploy', 'calendar', 'inspect', 'article', 'growth')),
  app_id             INTEGER REFERENCES coolify_apps(id) ON DELETE SET NULL,
  deployment_uuid    TEXT,
  calendar_item_id   INTEGER REFERENCES calendar_items(id) ON DELETE SET NULL,
  calendar_item_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(calendar_item_ids_json)),
  tool_profile       TEXT NOT NULL DEFAULT 'fix' CHECK (tool_profile IN ('fix', 'check', 'inspect')),
  review_item_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(review_item_ids_json))
) STRICT;
CREATE INDEX ix_project_hosts_project ON project_hosts(project_id);
CREATE INDEX ix_connections_project ON project_connections(project_id);
CREATE INDEX ix_entity_tags_entity ON entity_tags(entity_type, entity_id);
CREATE INDEX ix_audit_project_ts ON audit_logs(project_id, ts);
CREATE INDEX ix_audit_entity ON audit_logs(entity_type, entity_id);
CREATE INDEX ix_jobs_claim ON jobs(status, run_after, priority);
CREATE INDEX ix_jobs_created ON jobs(created_at);
CREATE UNIQUE INDEX ux_jobs_dedupe_active ON jobs(dedupe_key)
  WHERE dedupe_key IS NOT NULL AND status IN ('queued', 'running', 'retrying');
CREATE INDEX ix_job_logs_job ON job_logs(job_id, id);
CREATE INDEX ix_schedules_due ON schedules(enabled, next_run_at);
CREATE INDEX ix_notifications_unread ON notifications(read_at, ts);
CREATE INDEX ix_notifications_dedupe ON notifications(dedupe_key, ts);
CREATE INDEX ix_legacy_hist_observed ON legacy_url_inspection_history(observed_at);
CREATE UNIQUE INDEX ux_strategy_one_active ON strategy_versions(strategy_id) WHERE status = 'active';
CREATE INDEX ix_rule_versions_rule ON rule_versions(rule_id);
CREATE INDEX ix_assignments_strategy ON strategy_assignments(strategy_id);
CREATE INDEX ix_assignments_project ON strategy_assignments(project_id);
CREATE INDEX ix_rule_test_runs_def ON rule_test_runs(rule_key, definition_hash, id);
CREATE INDEX ix_recovery_codes_user ON recovery_codes(user_id);
CREATE INDEX ix_user_sessions_user ON user_sessions(user_id);
CREATE INDEX ix_auth_failures_key ON auth_failures(key, at);
CREATE INDEX ix_crawl_runs_started ON crawl_runs(started_at);
CREATE INDEX ix_pages_project_state ON pages(project_id, state);
CREATE INDEX ix_pages_project_checked ON pages(project_id, last_checked_at);
CREATE INDEX ix_page_snapshots_page ON page_snapshots(page_id, id);
CREATE INDEX ix_page_changes_project ON page_changes(project_id, detected_at);
CREATE INDEX ix_page_changes_page ON page_changes(page_id, id);
CREATE INDEX ix_links_source ON links(source_page_id);
CREATE INDEX ix_links_target_url ON links(project_id, target_url);
CREATE INDEX ix_links_target_page ON links(target_page_id);
CREATE INDEX ix_image_usages_page ON image_usages(page_id);
CREATE INDEX ix_robots_project ON robots_snapshots(project_id, id);
CREATE INDEX ix_uptime_project ON uptime_checks(project_id, checked_at);
CREATE UNIQUE INDEX ux_site_alerts_open ON site_alerts(project_id, kind, target) WHERE resolved_at IS NULL;
CREATE INDEX ix_site_alerts_project ON site_alerts(project_id, opened_at);
CREATE INDEX ix_repo_commits_project ON repo_commits(project_id, detected_at);
CREATE INDEX ix_prs_project ON page_rule_status(project_id, strategy_version_id);
CREATE INDEX ix_prs_strategy ON page_rule_status(strategy_id);
CREATE INDEX ix_findings_project_status ON findings(project_id, status);
CREATE INDEX ix_findings_page ON findings(page_id);
CREATE INDEX ix_findings_cluster ON findings(cluster_key, status);
CREATE INDEX ix_findings_priority ON findings(status, priority_score DESC);
CREATE INDEX ix_finding_history_finding ON finding_history(finding_id, id);
CREATE INDEX ix_tasks_project_status ON tasks(project_id, status);
CREATE INDEX ix_tasks_cluster ON tasks(cluster_key);
CREATE INDEX ix_task_history_task ON task_history(task_id, id);
CREATE INDEX ix_findings_task ON findings(task_id);
CREATE INDEX ix_task_verifications_task ON task_verifications(task_id, attempt_no);
CREATE INDEX ix_claude_task_packages_task ON claude_task_packages(task_id);
CREATE INDEX ix_claude_approvals_task ON claude_approvals(task_id);
CREATE INDEX ix_claude_approvals_pending ON claude_approvals(decision, expires_at);
CREATE UNIQUE INDEX ux_gsc_page_daily ON gsc_page_daily(project_id, property, date, page);
CREATE INDEX ix_gsc_page_daily_page ON gsc_page_daily(project_id, page, date);
CREATE UNIQUE INDEX ux_gsc_query_daily ON gsc_query_daily(project_id, property, date, query);
CREATE INDEX ix_gsc_query_daily_query ON gsc_query_daily(project_id, query, date);
CREATE UNIQUE INDEX ux_gsc_page_query ON gsc_page_query(project_id, property, period_start, period_end, page, query);
CREATE INDEX ix_gsc_page_query_query ON gsc_page_query(project_id, property, period_start, period_end, query);
CREATE UNIQUE INDEX ux_gsc_dim_daily ON gsc_dim_daily(project_id, property, dimension, date, value);
CREATE UNIQUE INDEX ux_gsc_site_totals ON gsc_site_totals(project_id, property, date);
CREATE UNIQUE INDEX ux_gsc_quota_daily ON gsc_inspection_quota_daily(property, pacific_date);
CREATE UNIQUE INDEX ux_gsc_quota_minute ON gsc_inspection_quota_minute(property, minute_bucket);
CREATE INDEX ix_gsc_opportunities_project ON gsc_opportunities(project_id, status);
CREATE INDEX ix_gsc_opportunities_kind ON gsc_opportunities(kind, status);
CREATE INDEX ix_gsc_sitemap_submissions_project ON gsc_sitemap_submissions(project_id, status);
CREATE INDEX ix_indexnow_submissions_project ON indexnow_submissions(project_id, status);
CREATE INDEX ix_images_project_sha ON images(project_id, sha256);
CREATE INDEX ix_images_project_fetched ON images(project_id, last_fetched_at);
CREATE INDEX ix_perf_project_url ON performance_measurements(project_id, url, device, measured_at);
CREATE INDEX ix_ui_runs_project ON ui_test_runs(project_id, started_at);
CREATE INDEX ix_ui_results_run ON ui_test_results(run_id);
CREATE INDEX ix_ui_results_project ON ui_test_results(project_id, created_at);
CREATE INDEX ix_security_scans_project ON security_scans(project_id, started_at);
CREATE INDEX ix_security_headers_scan ON security_header_results(scan_id, host);
CREATE INDEX ix_security_cookies_scan ON security_cookie_results(scan_id, host);
CREATE INDEX ix_security_exposed_scan ON security_exposed_results(scan_id, host);
CREATE INDEX ix_geo_scans_project ON geo_scans(project_id, started_at);
CREATE INDEX ix_geo_bot_access_scan ON geo_bot_access_results(scan_id, host);
CREATE INDEX ix_geo_entity_scan ON geo_entity_checks(scan_id);
CREATE INDEX ix_geo_bot_log_entries_project ON geo_bot_log_entries(project_id, bot_name);
CREATE INDEX ix_impact_calendar_notes_project ON impact_calendar_notes(project_id, date_start);
CREATE INDEX ix_coolify_apps_project ON coolify_apps(project_id);
CREATE INDEX ix_coolify_deployments_app ON coolify_deployments(app_id, created_at);
CREATE INDEX ix_url_inspections_url ON url_inspections(project_id, url, inspected_at);
CREATE INDEX ix_index_batches_engine ON index_batches(engine, created_at);
CREATE INDEX ix_index_batch_items_url ON index_batch_items(url, result);
CREATE INDEX blog_posts_project_status ON blog_posts(project_id, status);
CREATE INDEX blog_publish_log_project ON blog_publish_log(project_id, slug);
CREATE INDEX ix_sitemap_submit_runs_created ON sitemap_submit_runs(created_at);
CREATE INDEX ix_sitemap_submit_items_project ON sitemap_submit_items(project_id, engine, at);
CREATE INDEX ix_calendar_items_due ON calendar_items(due_date);
CREATE INDEX ix_ui_coverage_stale ON ui_coverage(project_id, stale_since);
CREATE INDEX ix_ui_coverage_group ON ui_coverage(project_id, group_mode);
CREATE INDEX ix_ui_coverage_events_project ON ui_coverage_events(project_id, url, at);
CREATE INDEX ix_engine_traffic_daily_date ON engine_traffic_daily(engine, date);
CREATE INDEX ix_gsc_data_arrivals_detected ON gsc_data_arrivals(detected_at);
CREATE INDEX ix_gsc_index_reasons_project ON gsc_index_reasons(project_id, in_report);
CREATE INDEX ix_gsc_index_reason_urls_reason ON gsc_index_reason_urls(reason_id, present);
CREATE INDEX ix_gsc_fix_actions_project ON gsc_fix_actions(project_id, kind, status);
CREATE INDEX ix_gsc_fix_actions_reason ON gsc_fix_actions(reason_id);
CREATE UNIQUE INDEX ux_users_github_login ON users(github_login COLLATE NOCASE) WHERE github_login IS NOT NULL;
CREATE INDEX ix_notification_reads_user ON notification_reads(user_id, notification_id);
CREATE INDEX ix_tasks_assignee_user ON tasks(assignee_user_id, status);
CREATE INDEX ix_task_comments_task ON task_comments(task_id, id);
CREATE INDEX ix_notifications_target ON notifications(target_user_id, ts);
CREATE INDEX ix_project_members_user ON project_members(user_id, project_id);
CREATE INDEX ix_task_commits_project ON task_commits(project_id, detected_at);
CREATE INDEX ix_app_store_snapshots_listing ON app_store_snapshots(listing_id, checked_at DESC);
CREATE INDEX ix_app_store_release_events_listing ON app_store_release_events(listing_id, at DESC);
CREATE INDEX ix_app_store_reviews_listing ON app_store_reviews(listing_id, created_at DESC);
CREATE INDEX ix_google_quota_retry_day ON google_quota_retry(pacific_date, id);
CREATE INDEX ix_play_console_issues_listing ON play_console_issues(listing_id, present, severity);
CREATE INDEX ix_play_console_events_listing ON play_console_events(listing_id, at DESC);
CREATE INDEX ix_seo_work_projects_project ON seo_work_projects(project_id);
CREATE INDEX ix_seo_work_history_work ON seo_work_history(work_id, id);
CREATE INDEX ix_seo_work_links_project ON seo_work_links(project_id);
CREATE INDEX ix_seo_work_links_host ON seo_work_links(host);
CREATE INDEX ix_inbox_messages_received ON inbox_messages(received_at DESC);
CREATE INDEX ix_inbox_messages_project ON inbox_messages(project_id, received_at DESC);
CREATE INDEX ix_inbox_messages_status ON inbox_messages(status);
CREATE UNIQUE INDEX ux_review_items_open ON review_items(project_id, url)
  WHERE status IN ('bekliyor', 'inceleniyor', 'sorunlu');
CREATE INDEX ix_review_items_status ON review_items(status, created_at);
CREATE INDEX ix_review_items_project ON review_items(project_id, status);
CREATE INDEX ix_review_items_page ON review_items(page_id);
CREATE INDEX ix_review_items_claude ON review_items(claude_run_id);
CREATE INDEX ix_review_item_events_item ON review_item_events(item_id, at);
CREATE INDEX ix_radar_topics_seen ON radar_topics(last_seen_at DESC);
CREATE INDEX ix_radar_topics_eval ON radar_topics(eval_state);
CREATE INDEX ix_radar_items_topic ON radar_items(topic_id);
CREATE INDEX ix_radar_items_fetched ON radar_items(fetched_at DESC);
CREATE INDEX ix_radar_tp_project ON radar_topic_projects(project_id, status);
CREATE INDEX ix_radar_runs_kind ON radar_runs(kind, started_at DESC);
CREATE INDEX ix_radar_topics_dismissed ON radar_topics(dismissed_at);
CREATE INDEX ix_blog_image_uploads_post ON blog_image_uploads(project_id, slug, created_at DESC);
CREATE INDEX ix_radar_topic_posts_project ON radar_topic_posts(project_id, slug);
CREATE INDEX ix_growth_experiments_project ON growth_experiments(project_id, state);
CREATE INDEX ix_growth_experiments_run ON growth_experiments(claude_run_id);
CREATE INDEX ix_growth_experiments_revert_run ON growth_experiments(revert_run_id);
CREATE UNIQUE INDEX ux_growth_experiments_active_page ON growth_experiments(project_id, page_url)
  WHERE state IN ('hazirlaniyor', 'inceleme', 'push_bekliyor', 'olculuyor', 'izleniyor', 'geri_alma_hazir',
                  'toparlanma');
CREATE INDEX ix_growth_events_experiment ON growth_events(experiment_id, at);
CREATE INDEX ix_claude_fix_runs_project ON claude_fix_runs(project_id, created_at);
CREATE INDEX ix_claude_fix_runs_job ON claude_fix_runs(job_id);
CREATE INDEX ix_claude_fix_runs_calendar ON claude_fix_runs(calendar_item_id);
CREATE TRIGGER trg_strategy_version_immutable
BEFORE UPDATE OF version, document_json, source_text, source_format, content_hash, rule_count ON strategy_versions
WHEN OLD.status <> 'draft'
BEGIN
  SELECT RAISE(ABORT, 'Aktif ya da emekli strateji sürümünün içeriği değiştirilemez; yeni bir sürüm oluşturun');
END;
CREATE TRIGGER trg_strategy_version_status_forward
BEFORE UPDATE OF status ON strategy_versions
WHEN NOT ((OLD.status = 'draft' AND NEW.status IN ('draft', 'active'))
       OR (OLD.status = 'active' AND NEW.status IN ('active', 'retired'))
       OR (OLD.status = 'retired' AND NEW.status = 'retired'))
BEGIN
  SELECT RAISE(ABORT, 'Strateji sürümü durumu yalnızca taslak → aktif → emekli yönünde değişebilir');
END;
CREATE TRIGGER trg_strategy_version_nodelete
BEFORE DELETE ON strategy_versions
WHEN OLD.status <> 'draft'
BEGIN
  SELECT RAISE(ABORT, 'Aktif ya da emekli strateji sürümü silinemez');
END;
