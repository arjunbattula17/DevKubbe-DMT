// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Çekirdek API yanıt tipleri (core/src/pcc servis sözlükleriyle birebir). */

export type HealthStatus = "ok" | "warning" | "error" | "pending_phase" | "not_configured";

export interface HealthCheck {
  key: string;
  label_tr: string;
  status: HealthStatus;
  detail_tr: string;
  phase?: number;
  free_gb?: number;
  /** jobs_recent: son 24 saatte başarısız/tamamlanan iş sayısı. */
  failed?: number;
  completed?: number;
}

export interface HealthReport {
  overall: "ok" | "warning" | "error";
  checks: HealthCheck[];
  online: boolean;
  boot_id: string;
  version: string;
}

export interface SystemInfo {
  version: string;
  boot_id: string;
  started_at: string;
  pid: number;
  dev: boolean;
  data_root: string;
  db_path: string;
  backups_dir: string;
  logs_dir: string;
  python: string;
  sqlite: string;
  schema_version: number;
  online: boolean;
  /** Dış bağlantısı kasıtlı kapalı motorlar (false = kapalı; düğme devre dışı gösterilir). */
  engines?: EngineFlags;
}

export interface EngineFlags {
  pagespeed: boolean;
  uitest: boolean;
  pdf: boolean;
  ai_visibility: boolean;
  cloudflare_logs: boolean;
  indexnow: boolean;
  cloning: boolean;
  dependency_audit: boolean;
  telegram: boolean;
}

export interface ProjectHost {
  id: number;
  host: string;
  role: "primary" | "alias" | "api" | "cdn" | "other";
  created_at: string;
}

export interface ProjectConnection {
  id: number;
  kind: string;
  name: string;
  config: Record<string, string | null>;
  credential_id: number | null;
  status: string;
  last_ok_at: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

/** Projenin kendi deposunda bulunan logo (ana sayfa çekirdeği); `data` base64. */
export interface ProjectLogo {
  project_id: number;
  name: string;
  path: string;
  mime: string;
  data: string;
}

export interface Project {
  id: number;
  slug: string;
  name: string;
  status: "active" | "paused" | "archived";
  primary_domain: string | null;
  description: string | null;
  server_ref: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
  tags: string[];
  host_count?: number;
  connection_count?: number;
  gsc_property?: string | null;
  /** Elle bağlı mülk yoksa İndeksleme eşitlemesinde alan adıyla eşleşen Google mülkü (bilgi amaçlı). */
  gsc_matched?: string | null;
  repo_path?: string | null;
  /** Yayın Merkezi'nde tanımlı yerel klasör (repo_path'ten ayrı alan). */
  local_repo_path?: string | null;
}

export interface ProjectDetail extends Project {
  hosts: ProjectHost[];
  connections: ProjectConnection[];
}

export type JobStatus = "queued" | "running" | "completed" | "failed" | "retrying" | "cancelled" | "interrupted";

export interface Job {
  id: number;
  kind: string;
  title_tr: string;
  project_id: number | null;
  status: JobStatus;
  attempts: number;
  max_attempts: number;
  progress: number | null;
  progress_text: string | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  run_after: string;
  priority: number;
  created_by?: string | null;
  /** Faz 44: iş bir kişinin bilgisayarında (yerel ajan) yapıldıysa/yapılıyorsa. */
  agent_name?: string | null;
  agent_user?: string | null;
}

/** `/api/jobs/recent`: çalışan/kuyruktaki işler anlık; diğerleri son `hours` saatte bitenler. */
export interface JobsRecent {
  running: number;
  queued: number;
  retrying: number;
  failed: number;
  completed: number;
  cancelled: number;
  interrupted: number;
  hours: number;
}

export interface JobDetail extends Job {
  payload: Record<string, unknown>;
  result: Record<string, unknown> | null;
}

export interface JobLog {
  id: number;
  ts: string;
  level: "debug" | "info" | "warning" | "error";
  message: string;
  data: unknown;
}

export interface Schedule {
  id: number;
  key: string;
  project_id: number | null;
  job_kind: string;
  title_tr: string;
  params: Record<string, unknown>;
  interval_s: number;
  jitter_s: number;
  misfire: string;
  enabled: number;
  next_run_at: string;
  last_run_at: string | null;
  last_job_id: number | null;
  /** Son çalışmanın iş durumu ve (çalışmadan atlandıysa) Türkçe nedeni. */
  last_job_status?: JobStatus | null;
  last_skipped_tr?: string | null;
  /** Plan bir ayarla birlikte yönetiliyorsa o ayarın anahtarı (açıp kapatınca ayar da değişir). */
  setting_key?: string | null;
}

export interface AuditEntry {
  id: number;
  ts: string;
  actor_type: "user" | "system" | "agent";
  actor: string;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  project_id: number | null;
  summary_tr: string;
  details: Record<string, unknown>;
  risk: "A" | "B" | "C" | null;
  result: "ok" | "error" | "denied" | "pending";
}

export interface AuditActor {
  actor_type: string;
  actor: string;
  n: number;
}

export interface AuditVerify {
  ok: boolean;
  checked: number;
  broken_at: number | null;
}

export interface NotificationItem {
  id: number;
  ts: string;
  project_id: number | null;
  kind: string;
  severity: "info" | "success" | "warning" | "error" | "critical";
  title_tr: string;
  body_tr: string | null;
  read_at: string | null;
}

export interface NotificationsResponse {
  items: NotificationItem[];
  unread: number;
}

export interface NotificationRule {
  kind: string;
  title_tr: string;
  enabled: boolean;
  toast_enabled: boolean;
  custom: boolean;
}

export interface TelegramTestResult {
  ok: boolean;
  message_tr?: string;
}

export interface Backup {
  id: number;
  ts: string;
  kind: "manual" | "scheduled" | "pre_migration" | "pre_restore";
  path: string;
  bytes: number;
  sha256: string;
  schema_version: number;
  note: string | null;
  exists: boolean;
  /** 2026-12-10: son geri yükleme denemesi; hiç denenmediyse null (eski çekirdek göndermez). */
  verified_at?: string | null;
  verify_status?: "ok" | "failed" | null;
  verify_detail_tr?: string | null;
}

export interface Credential {
  id: number;
  label: string;
  kind: string;
  meta: Record<string, unknown>;
  created_at: string;
  rotated_at: string | null;
  last_used_at: string | null;
  protection: "dpapi" | "aesgcm-v1";
  /** Bu ortamın şifreleme yöntemiyle çözülebilir mi (ör. masaüstünden taşınan DPAPI kaydı sunucuda çözülemez). */
  usable: boolean;
}

export interface LegacyImport {
  id: number;
  snapshot_path: string;
  created_at: string;
  integrity: string;
  counts: Record<string, number>;
  source_counts: Record<string, number> | null;
  history_rows: number;
}

export interface LegacyStatus {
  /** Eski GSC aracı bu kurulumda kullanılıyor mu (yolu yazılı, dosyası ya da kopyası var). Eski çekirdekte yok. */
  configured?: boolean;
  source_path: string;
  source_exists: boolean;
  latest: LegacyImport | null;
  snapshot_count: number;
  history_rows: number;
}

export interface GscPoint {
  date: string;
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
}

export interface GscTotals {
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
  days: number;
}

export interface GscLegacySummary {
  available: boolean;
  reason_tr?: string;
  property?: string;
  domain?: string;
  days?: number;
  series?: GscPoint[];
  current?: GscTotals;
  previous?: GscTotals | null;
  index_verdicts?: { verdict: string; n: number }[];
  sitemaps?: { path: string; last_downloaded: string | null; errors: number | null; warnings: number | null; submitted: number | null }[];
  data_end?: string | null;
  /** Faz 55: gsc-panel kopyasının alındığı an (URL Denetimi sayıları bu eski kayıttandır). */
  snapshot_at?: string | null;
}

// --- Faz 8: Search Console (PCC'nin kendi motoru) -------------------------------------------------

export type GscOpportunityKind =
  | "low_ctr" | "position_4_10" | "position_11_20" | "traffic_drop" | "rank_drop"
  | "new_query" | "lost_query" | "cannibalization" | "index_anomaly";

export type GscOpportunityStatus = "open" | "resolved" | "ignored";

export interface GscOpportunity {
  id: number;
  project_id: number;
  property: string;
  kind: GscOpportunityKind;
  kind_tr: string;
  fingerprint: string;
  severity: string;
  title_tr: string;
  status: GscOpportunityStatus;
  status_tr: string;
  detail: Record<string, unknown>;
  metrics: Record<string, unknown>;
  opened_at: string;
  last_seen_at: string;
  resolved_at: string | null;
}

export interface GscPeriodTotals {
  start: string;
  /** Hariç tutulan bitiş günü; gösterimde `last_day` kullanılır. */
  end: string;
  last_day: string;
  /** Dönemde hiç günlük veri yoksa null (ölçülmedi). */
  clicks: number | null;
  impressions: number | null;
  days_with_data: number;
}

export interface GscComparison {
  days: number;
  current: GscPeriodTotals;
  previous: GscPeriodTotals;
  year_over_year: GscPeriodTotals;
}

export interface GscQuotaStatus {
  property: string;
  daily_remaining: number;
  minute_remaining: number;
  pacific_date: string;
}

export interface GscSitemapSubmission {
  id: number;
  project_id: number;
  property: string;
  sitemap_url: string;
  status: "pending_approval" | "approved" | "rejected" | "submitted";
  status_tr: string;
  requested_at: string;
  decided_at: string | null;
  decided_by: string | null;
  note_tr: string | null;
  /** Faz 19: onaydan sonra gerçek gönderim; hata olursa durum "approved" kalır ve yeniden denenebilir. */
  error_tr: string | null;
  submitted_at: string | null;
}

// --- Faz 35: Dizine eklenmeme nedenleri -------------------------------------------------------------

export type GscIndexReasonSource = "Web sitesi" | "Google sistemleri";

export type GscIndexValidationState = "baslamadi" | "basladi" | "basarili" | "basarisiz" | "bilinmiyor";

export type GscIndexPccState = "acik" | "beklenen" | "cozuluyor" | "dogrulamaya_hazir" | "dogrulama_basladi" | "duzeldi";

export interface GscIndexReason {
  id: number;
  project_id: number;
  property: string;
  reason_key: string;
  item_key: string;
  reason_tr: string;
  source: GscIndexReasonSource;
  page_count: number;
  validation_tr: string | null;
  validation_state: GscIndexValidationState;
  first_detected: string;
  report_date: string;
  read_at: string | null;
  examples_total: number;
  examples_read: number;
  in_report: 0 | 1;
  pcc_state: GscIndexPccState;
  task_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface GscIndexReasonUrl {
  id: number;
  reason_id: number;
  url: string;
  last_crawled: string | null;
  first_seen: string;
  last_seen: string;
  present: 0 | 1;
  diagnosis_tr: string | null;
  diagnosed_at: string | null;
}

export type GscFixActionKind = "coz" | "dogrula";

export type GscFixActionStatus = "onay_bekliyor" | "reddedildi" | "calisiyor" | "tamam" | "zaten_suruyor" | "desteklenmiyor" | "hata";

export interface GscFixAction {
  id: number;
  project_id: number;
  reason_id: number;
  kind: GscFixActionKind;
  status: GscFixActionStatus;
  detail_json: Record<string, unknown> | null;
  result_tr: string | null;
  requested_by: string | null;
  decided_by: string | null;
  job_id: number | null;
  created_at: string;
  decided_at: string | null;
  finished_at: string | null;
}

// --- Faz 40: Dizin sekmesi "Son işlemler" -----------------------------------------------------------
export type IndexActivityKind = "rapor" | "coz" | "dogrula" | "claude" | "sitemap";
export type IndexActivityState = "active" | "waiting" | "bad" | "ok" | "neutral";

export interface IndexActivityLine {
  text_tr: string;
  status_tr: string | null;
  state: IndexActivityState | null;
}

export interface IndexActivityItem {
  key: string;
  kind: IndexActivityKind;
  at: string;
  finished_at: string | null;
  state: IndexActivityState;
  status_tr: string;
  summary_tr: string;
  progress: number | null;
  count: number;
  lines: IndexActivityLine[];
}

export interface IndexActivity {
  items: IndexActivityItem[];
  total: number;
  last: Record<IndexActivityKind, IndexActivityItem | null>;
  active: boolean;
}

export interface ClaudeFixStartResult {
  run_id: number | null;
  skipped_tr: string | null;
}

export interface GscSolveResult {
  reasons: number;
  tasks_opened: number;
  expected: number;
  index_candidates: number;
  /** Örnek adresi okunamadığı için görev açılmayan (Claude'a gönderilmeyen) neden sayısı. */
  no_urls?: number;
  claude: ClaudeFixStartResult;
}

// --- Faz 36: "Sorunu çöz" → Claude ile otomatik düzeltme --------------------------------------------

export type ClaudeFixRunStatus = "kuyrukta" | "calisiyor" | "tamam" | "hata" | "iptal";
export type ClaudeFixReviewState = "bekliyor" | "onaylandi" | "reddedildi" | "geri_alindi";

export interface ClaudeFixRunListItem {
  id: number;
  status: ClaudeFixRunStatus;
  review_state: ClaudeFixReviewState;
  result_tr: string | null;
  error_tr: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  cost_usd: number | null;
  /** Faz 44 (sunucu): Claude'un çalıştığı bilgisayar ve başlatan kişi. */
  agent_id?: number | null;
  agent_name?: string | null;
  started_by?: string | null;
  /** Faz 50: GSC görevi mi (tasks) yoksa Yayın Merkezi'nde başarısız deploy mü (deploy) açtı.
   * Faz 51: Kontrol Takvimi'nde "Görevi yap" (calendar). */
  kind: "tasks" | "deploy" | "calendar";
  app_id: number | null;
  calendar_item_id?: number | null;
  /** Faz 51b: çalışmanın yaptığı takvim maddeleri ve araç profili (check = canlı kontrol: web + tarayıcı okuma). */
  calendar_item_ids?: number[];
  tool_profile?: "fix" | "check";
}

/** Faz 51b: "Zamanı gelen tüm görevleri yap" — proje başına bir Claude oturumu. */
export interface CalendarRunAllEntry {
  project_id: number | null;
  project_name: string | null;
  items: number;
  run_id: number | null;
  /** Faz 77: maddeler en çok 5'erli oturumlara bölünür; kaç oturum kuyruğa alındı. */
  sessions?: number;
  text_tr?: string;
}

/** Faz 98: zamanı gelen Claude görevlerini her gün kendiliğinden başlatma (GET/POST /api/claude/calendar/auto). */
export interface CalendarAuto {
  enabled: boolean;
  /** Türkiye saati, SS:DD. */
  at: string;
  /** Sunucuda Claude oturumlarının açılacağı kişi (açan kişi). */
  user_id: number | null;
  user_name: string | null;
  next_run_at: string | null;
  last_run_at: string | null;
}

export interface CalendarRunAllResult {
  started: CalendarRunAllEntry[];
  skipped: CalendarRunAllEntry[];
}

export interface ClaudeFixChangedFile {
  path: string;
  added: number | null;
  deleted: number | null;
  was_dirty_before: boolean;
  sensitive: boolean;
}

export interface ClaudeFixRun extends ClaudeFixRunListItem {
  project_id: number;
  job_id: number | null;
  task_ids: number[];
  prompt_tr: string;
  repo_path: string;
  branch: string | null;
  head_before: string | null;
  head_after: string | null;
  dirty_before: string[];
  changed_files: ClaudeFixChangedFile[];
  diff_text: string | null;
  warnings: string[];
  session_id: string | null;
  review_state: ClaudeFixReviewState;
  reviewed_by: string | null;
  reviewed_at: string | null;
  note_tr: string | null;
}

export interface GscValidateProposal {
  action_id: number;
  reason_id: number;
  reason_tr: string;
  still_broken_count: number;
  warning_tr: string | null;
}

export interface GscValidateSkipped {
  reason_id: number;
  reason_tr: string;
  skip_reason_tr: string;
}

export interface GscValidateProposeResult {
  proposals: GscValidateProposal[];
  skipped: GscValidateSkipped[];
}

export interface DiscoveryRepo {
  path: string;
  folder: string;
  is_worktree: boolean;
  remote_name: string | null;
  remote_url: string | null;
  branch: string | null;
  default_branch: string | null;
  dirty: number;
  ahead: number | null;
  behind: number | null;
  last_commit_at: string | null;
  stack: string | null;
  content_hints: Record<string, number>;
  top_hosts: [string, number][];
}

export interface DiscoverySuggestion {
  key: string;
  selected: boolean;
  exists: boolean;
  name: string;
  slug: string;
  primary_domain: string;
  gsc_property: string;
  repo: DiscoveryRepo | null;
  confidence: "yuksek" | "orta" | "dusuk";
  match_score: number;
  notes_tr: string[];
}

export interface DiscoveryResult {
  roots: string[];
  gsc_note: string | null;
  suggestions: DiscoverySuggestion[];
  unmatched_repos: DiscoveryRepo[];
  repo_count: number;
}

export interface SearchHit {
  entity_type: string;
  entity_id: string;
  project_id: number | null;
  title: string;
  preview: string;
}

export interface CoreEvent {
  type: string;
  ts: string;
  data: Record<string, unknown>;
}

export type SettingsMap = Record<string, unknown>;

// --- Faz 2: Strateji Motoru ---------------------------------------------------------------------
export type StrategyStatus = "draft" | "active" | "retired";

export interface StrategySummary {
  id: number;
  key: string;
  name: string;
  description: string | null;
  category: string;
  builtin: number;
  versions: { version: string; status: StrategyStatus; rule_count: number; updated_at: string }[];
  active_version: string | null;
  draft_version: string | null;
  latest_version: string | null;
  rule_count: number;
  assignment_count: number;
}

export interface StrategyVersionMeta {
  id: number;
  version: string;
  status: StrategyStatus;
  rule_count: number;
  content_hash: string;
  changelog: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
  activated_at: string | null;
  retired_at: string | null;
}

export interface Assignment {
  id: number;
  strategy_id: number;
  strategy_key: string;
  strategy_name: string;
  pinned_version_id: number | null;
  pinned_version: string | null;
  project_id: number | null;
  project_name: string | null;
  page_type_key: string | null;
  url_pattern: string | null;
  schedule: "manual" | "daily" | "weekly";
  enabled: number;
  resolved_version?: string | null;
  resolved_status?: string | null;
}

export interface StrategyDetail extends Omit<StrategySummary, "versions"> {
  versions: StrategyVersionMeta[];
  assignments: Assignment[];
}

export interface RuleSummary {
  id: string;
  name: string;
  category: string;
  severity: string;
  risk: "A" | "B" | "C";
  enabled: boolean;
  required: boolean;
  fix_scope: string;
  detector: string;
  detector_phase: number;
  detector_tr: string;
  tests: number;
  automation: "allowed" | "blocked";
  recommendation: string | null;
  executable: boolean;
  reliability: Reliability | null;
}

export interface RuleDocument {
  id: string;
  name: string;
  note?: string;
  recommendation?: string;
  detector: { type: string; params: Record<string, unknown> };
  [k: string]: unknown;
}

export interface StrategyVersion extends StrategyVersionMeta {
  key: string;
  source_text: string;
  source_format: "yaml" | "json";
  document: { name: string; description?: string; applies_to?: { page_types?: string[] }; rules: RuleDocument[] };
  rules: RuleSummary[];
  by_category: Record<string, number>;
}

export interface ValidationResult {
  ok: boolean;
  errors: { path: string; message: string }[];
  key?: string;
  name?: string;
  version?: string;
  rule_count?: number;
  content_hash?: string;
}

export interface StrategyDiff {
  from: string;
  to: string;
  strategy_fields: string[];
  added: RuleSummary[];
  removed: RuleSummary[];
  changed: { id: string; name: string; fields: string[]; logic_changed: boolean }[];
  unchanged: number;
}

export interface StrategyCatalog {
  detectors: { type: string; description_tr: string; phase: number }[];
  severities: string[];
  risks: string[];
  categories: string[];
  fix_scopes: string[];
  page_type_keys: Record<string, string>;
  default_slots: Record<string, string>;
}

export interface PageType {
  id: number;
  project_id: number;
  key: string;
  name_tr: string;
  match: { patterns: string[]; exclude?: string[] };
  slots: Record<string, string>;
  effective_slots: Record<string, string>;
  priority: number;
}

// --- Faz 3: Kural Motoru ---------------------------------------------------------------------------
export type RuleStatus = "PASS" | "FAIL" | "WARN" | "NOT_APPLICABLE" | "ERROR" | "SKIPPED";
export type Reliability = "reliable" | "unreliable" | "untested";

export interface RuleTestResultItem {
  index: number;
  kind: "GOOD" | "BAD" | "EDGE";
  expect: RuleStatus;
  got: RuleStatus | null;
  ok: boolean | null;
  message: string;
  note: string | null;
  mismatch: string[];
}

export interface RuleTestReport {
  rule_key: string;
  verdict: Reliability;
  verdict_tr?: string;
  name?: string;
  reason: string;
  reason_tr: string;
  blocking: boolean;
  total: number;
  passed: number;
  failed: number;
  skipped: number;
  duration_ms: number;
  engine_version: string;
  results: RuleTestResultItem[];
}

export interface SelfTestPreview {
  engine_version: string;
  can_activate: boolean;
  counts: Record<Reliability, number>;
  problems: string[];
  rules: RuleTestReport[];
}

export interface RuleLastTest {
  verdict: Reliability;
  reason_tr: string;
  total: number;
  passed: number;
  failed: number;
  skipped: number;
  engine_version: string;
  current_engine: boolean;
  created_at: string;
}

export interface RuleLibraryItem {
  rule_key: string;
  rule_version_id: number;
  name_tr: string;
  category: string;
  severity: string;
  risk: "A" | "B" | "C";
  fix_scope: string;
  detector_type: string;
  test_count: number;
  reliability: Reliability;
  reliability_tr: string;
  definition_hash: string;
  created_at: string;
  used_in: string[];
  detector_phase: number;
  executable: boolean;
  required_phase: number;
  automation: string;
  last_test: RuleLastTest | null;
}

export interface RuleTestRun extends RuleLastTest {
  id: number;
  reason: string;
  trigger: "activation" | "manual" | "engine_upgrade";
  duration_ms: number;
  results: RuleTestResultItem[];
}

export interface RuleVersionDetail {
  id: number;
  definition_hash: string;
  definition: RuleDocument;
  name_tr: string;
  category: string;
  severity: string;
  risk: "A" | "B" | "C";
  detector_type: string;
  test_count: number;
  reliability: Reliability;
  reliability_tr: string;
  created_at: string;
  executable: boolean;
  required_phase: number;
  last_test: RuleTestRun | null;
  used_in: { key: string; name: string; version: string; status: string }[];
}

/** Kütüphanede olmayan kuralı içeren taslak strateji sürümü. */
export interface RuleDraftRef {
  key: string;
  name: string;
  version: string;
}

export interface RuleDetail {
  rule_key: string;
  created_at: string;
  versions: RuleVersionDetail[];
}

export interface JsonSchemaProp {
  type?: string;
  anyOf?: { type?: string }[];
  default?: unknown;
  enum?: unknown[];
  $ref?: string;
}

export interface DetectorInfo {
  type: string;
  description_tr: string;
  phase: number;
  executable: boolean;
  network: boolean;
  params_schema: { properties?: Record<string, JsonSchemaProp>; required?: string[] } | null;
  suite_cases: number;
  /** Kodu hazır ama ayardan kapalı dedektörün nedeni (ör. AI değerlendirmesi kapalı). */
  disabled_tr?: string | null;
}

export interface SuiteResult {
  engine_version: string;
  total: number;
  passed: number;
  failed: number;
  failures: { detector: string; name: string; problems: string[] }[];
  duration_ms: number;
  detectors: Record<string, { cases: number; passed: number; tags: string[] }>;
}

export interface FixtureInfo {
  name: string;
  description: string | null;
  url: string | null;
}

export interface RuleEngineInfo {
  engine_version: string;
  suite: SuiteResult;
  detectors: DetectorInfo[];
  fixtures: FixtureInfo[];
}

export interface Outcome {
  status: RuleStatus;
  message: string;
  measured: Record<string, unknown>;
  evidence: Record<string, unknown>[];
  reason?: string;
  children?: Outcome[];
}

export interface LabRuleResult extends Outcome {
  rule: string;
  duration_ms: number;
  status_tr: string;
  name: string;
  severity?: string;
  category?: string;
  recommendation?: string | null;
}

export interface PageSummary {
  title: string | null;
  title_length: number;
  meta_description: string | null;
  h1: string[];
  canonical: string[];
  robots: string | null;
  lang?: string | null;
  og: Record<string, string | null>;
  headings: { level: number; text: string }[];
  schema_types: string[];
  jsonld_errors: string[];
  main_content: string | null;
  word_count: number;
  links: { internal: number; external: number };
  images: { total: number; missing_alt: number };
  truncated: boolean;
}

export interface LabFetch {
  requested_url: string;
  final_url: string;
  status: number;
  content_type: string | null;
  size: number;
  truncated: boolean;
  elapsed_ms: number;
  redirects: [number, string][];
  challenge: boolean;
}

export interface LabResult {
  ok: boolean;
  error?: string;
  rules_label?: string;
  page_url?: string;
  fetch?: LabFetch | null;
  context?: { project?: string; page_type?: string; page_type_name?: string };
  network?: boolean;
  page?: PageSummary;
  counts?: Record<RuleStatus, number>;
  results?: LabRuleResult[];
  duration_ms?: number;
}

export interface AiModels {
  available: boolean;
  endpoint: string;
  models: { name: string; size_gb: number; parameters: string | null }[];
  error?: string;
}

// --- Faz S: sunucu kipi (giriş, oturumlar, kullanıcılar, yerel ajan, taşıma) ---
export type Role = "admin" | "editor" | "viewer";

export interface AuthStatus {
  mode: "desktop" | "server";
  version: string;
  login_required: boolean;
  setup_done: boolean;
  /** Faz 46: sunucuyla çalışabilen en eski masaüstü sürümü. */
  min_client_version?: string;
}

export interface UpdateInfo {
  current: string;
  min_client_version: string;
  available: boolean;
  reason_tr?: string;
  version?: string;
  notes?: string;
  pub_date?: string;
  file?: string;
  size?: number;
  sha256?: string;
  /** Faz 52: Tauri güncelleme imzası; yoksa uygulama içinden kurulamaz. */
  signature?: string;
  /** Faz 83: paketin geldiği yer; "public" = herkese açık güncelleme sunucusu, yoksa bağlı merkezi sunucu. */
  source?: "public";
}

/** Faz 52: bu bilgisayarda derlenip gönderilmeyi bekleyen paket (yerel çekirdek `/api/updates/outbox`). */
export interface UpdateOutbox {
  available: boolean;
  reason_tr?: string;
  version?: string;
  file?: string;
  size?: number;
  sha256?: string;
  signature?: string;
  notes?: string;
}

/** Faz 83: herkese açık güncelleme sunucusuna yayın bağlantısı (yerel çekirdek; anahtar hiç dönmez). */
export interface PublicUpdateStatus {
  supported: boolean;
  reason_tr?: string;
  configured?: boolean;
  url?: string | null;
  usable?: boolean;
  live?: { ok: boolean; available?: boolean; version?: string | null; sha256?: string | null; reason_tr?: string | null };
}

/** Faz 83: web hosting / reseller hosting paneli bağlantısı (anahtar hiç dönmez). */
export type HostingKind = "cpanel" | "whm" | "plesk" | "directadmin";

export interface HostingConnection {
  name: string;
  kind: HostingKind;
  kind_label: string;
  base_url: string;
  user: string | null;
  usable: boolean;
  created_at: string;
}

export interface HostingDomain {
  domain: string;
  owner: string | null;
  project: { id: number; name: string } | null;
}

export interface HostingDomains {
  name: string;
  version: string | null;
  domains: HostingDomain[];
}

export interface UserRow {
  id: number;
  username: string;
  display_name: string | null;
  role: Role;
  role_tr: string;
  totp_enabled: boolean;
  must_change_password: boolean;
  disabled_at: string | null;
  created_at: string;
  last_login_at: string | null;
  active_sessions: number;
  github_login: string | null;
  git_emails: string[];
}

export interface Me extends UserRow {
  session_id: number;
  session_kind: "browser" | "desktop";
  scope: "full" | "enroll";
  recovery_codes_left: number;
}

export type LoginResult =
  | { stage: "totp"; challenge: string }
  | {
      stage: "enroll" | "done";
      token?: string;
      session_id: number;
      scope: "full" | "enroll";
      kind: "browser" | "desktop";
      expires_at: string;
      recovery_codes_left?: number;
    };

export interface EnrollBegin {
  secret: string;
  otpauth_uri: string;
  qr_svg: string;
}

export interface SessionRow {
  id: number;
  kind: "browser" | "desktop";
  scope: string;
  device_name: string | null;
  user_agent: string | null;
  ip: string | null;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  current?: boolean;
}

export interface AgentRow {
  id: number;
  name: string;
  user_id: number;
  capabilities: string[];
  reported: string[];
  usable: string[];
  busy: string[];
  version: string | null;
  last_seen_at: string | null;
  created_at: string;
  revoked_at: string | null;
  username: string;
  display_name: string | null;
  online: boolean;
}

export interface AgentClientStatus {
  configured: boolean;
  server_url: string | null;
  capabilities: string[];
  running: boolean;
  last_heartbeat: string | null;
  last_error: string | null;
  jobs_done: number;
  last_job: { id: number; kind: string; started_at: string; result?: string } | null;
  repos: Record<string, string>;
  repo_paths: Record<string, string>;
  scheduler_paused: boolean;
  calls_done: number;
  calls_failed: number;
  last_call: { id: number; method: string; title: string | null; started_at?: string; result?: "ok" | "error" } | null;
  /** Şu an bu bilgisayarda yapılan işlerin başlıkları. */
  active_calls: string[];
  server_version: string | null;
}

export interface TransferExport {
  filename: string;
  path: string;
  bytes: number;
  sha256: string;
  counts: Record<string, number>;
  schema: string[];
}

// --- Faz 4: Tarayıcı ---------------------------------------------------------------------------------------
export type PageState = "new" | "ok" | "redirect" | "removed" | "error" | "blocked" | "excluded";
export type ChangeKind = "new" | "changed" | "removed" | "returned" | "redirected";
export type AlertSeverity = "critical" | "error" | "warning";
export type CrawlRunStatus = "running" | "completed" | "partial" | "stopped" | "failed" | "cancelled";

export interface CrawlPage {
  id: number;
  url: string;
  path: string;
  page_type: string | null;
  state: PageState;
  last_status: number | null;
  in_sitemap: number;
  in_gsc: number;
  inlinks: number;
  depth: number | null;
  last_checked_at: string | null;
  last_changed_at: string | null;
  excluded_reason: string | null;
  last_error: string | null;
  title: string | null;
  word_count: number | null;
  /** Son anlamlı sürümde meta robots / X-Robots-Tag "noindex". */
  noindex?: boolean;
}

export interface PagesResponse {
  total: number;
  items: CrawlPage[];
  /** Seçili sayfa tipi içindeki durum sayıları. */
  states: Record<string, number>;
  /** Seçili durum içindeki sayfa tipi sayıları. */
  types: Record<string, number>;
  /** Projedeki bütün sayfalar (0 = proje hiç taranmadı). */
  project_total: number;
}

/** Sayfadan ayıklanan anlamlı alanlar (extract.py). */
export interface SnapshotFields {
  title?: string | null;
  description?: string | null;
  robots?: string | null;
  x_robots?: string | null;
  canonical?: string[];
  lang?: string | null;
  h1?: string[];
  headings?: [number, string][];
  schema?: { types: string[]; [k: string]: unknown }[];
  hreflang?: [string, string][];
  og?: Record<string, string>;
  word_count?: number;
  text_chars?: number;
  links_count?: { internal: number; external: number };
  images_count?: { total: number; missing_alt: number };
  jsonld_errors?: string[];
  content_scope?: string;
  truncated?: boolean;
}

export interface PageSnapshot {
  id: number;
  run_id: number | null;
  fetched_at: string;
  status: number;
  final_url: string | null;
  content_type: string | null;
  bytes: number | null;
  elapsed_ms: number | null;
  valid: number;
  fields: SnapshotFields;
  has_html: number;
  has_text: number;
}

export interface PageChange {
  id: number;
  project_id: number;
  page_id: number;
  run_id: number | null;
  detected_at: string;
  kind: ChangeKind;
  fields: string[];
  important: number;
  from_snapshot_id: number | null;
  to_snapshot_id: number | null;
  summary_tr: string;
  url?: string;
  path?: string;
  page_type?: string | null;
  project_name?: string;
}

/** `GET /api/changes/summary`: son N günün değişiklik sayıları; hiç taranmamış kapsamda sayılar `null`. */
export interface ChangeSummary {
  measured: boolean;
  days: number;
  since: string;
  counts: Record<ChangeKind, number | null>;
  total: number | null;
}

/** Değişen alanın önceki ve sonraki değeri, satır satır. `null` = o görüntüde ölçülmedi; `[]` = değer yok. */
export interface ChangeFieldDiff {
  field: string;
  old: string[] | null;
  new: string[] | null;
  truncated: boolean;
}

export interface ChangeSnapshotMeta {
  id: number;
  fetched_at: string;
  status: number;
  final_url: string | null;
}

/** `GET /api/changes/{id}`: değişikliğin ESKİ → YENİ ayrıntısı. */
export interface ChangeDetail extends PageChange {
  url: string;
  path: string;
  project_name: string;
  page_state: string;
  before: ChangeSnapshotMeta | null;
  after: ChangeSnapshotMeta | null;
  diffs: ChangeFieldDiff[];
  /** Ana metin değiştiyse: kelime sayıları ve iki metnin benzerliği (0–1; metin saklanmıyorsa null). */
  text: { old_words: number | null; new_words: number | null; similarity: number | null } | null;
}

export interface PageDetail {
  page: CrawlPage & {
    project_id: number;
    project_name: string;
    sources: string[];
    first_seen_at: string;
    last_seen_at: string;
    current_snapshot_id: number | null;
  };
  snapshots: PageSnapshot[];
  changes: PageChange[];
  outlinks: {
    target_url: string;
    internal: number;
    in_content: number;
    nofollow: number;
    anchor: string | null;
    target_state: PageState | null;
    target_status: number | null;
  }[];
  inlinks: { id: number; url: string; anchor: string | null; in_content: number }[];
  /** Listeler çekirdekte 300'de kesilir; gerçek toplamlar (eski çekirdek göndermez). */
  outlinks_total?: number;
  inlinks_total?: number;
  images: { url: string; alt: string | null; role: string }[];
}

export interface ServerStats {
  requests: number;
  errors_5xx: number;
  rate_limited: number;
  latency_p50_ms: number | null;
  latency_p95_ms: number | null;
  baseline_ms: number | null;
  trips: number;
  stopped: boolean;
  /** at: Unix zamanı (saniye). */
  events: { at: number; reason_tr: string; trip: number; action_tr: string }[];
}

export interface CrawlRun {
  id: number;
  job_id: number | null;
  kind: "nightly" | "full" | "pages" | "recheck";
  status: CrawlRunStatus;
  reason_tr: string | null;
  started_at: string;
  finished_at: string | null;
  deadline_at: string | null;
  note_tr: string | null;
  project_ids: number[];
  pages_done: number | null;
  pages_total: number | null;
  remaining: number | null;
  important_changes: number;
  errors: number;
  duration_s: number | null;
}

export interface CrawlRunDetail extends Omit<CrawlRun, "pages_done" | "pages_total" | "remaining" | "important_changes" | "errors" | "duration_s"> {
  stats: {
    duration_s?: number;
    pages_total?: number;
    pages_done?: number;
    remaining?: number;
    stop_reason?: string | null;
    projects?: Record<string, {
      name: string;
      server: string;
      stats: Record<string, number>;
      baseline: boolean;
      stopped_reason: string | null;
      robots_status: number | null;
    }>;
    servers?: Record<string, ServerStats>;
  };
}

export interface SitemapIssue {
  severity: "error" | "warning";
  message_tr: string;
  line: number | null;
  column: number | null;
  excerpt: string | null;
}

export interface SitemapRow {
  id: number;
  project_id: number;
  url: string;
  parent_id: number | null;
  kind: "index" | "urlset" | null;
  source: string;
  fetched_at: string | null;
  status: number | null;
  url_count: number;
  errors: SitemapIssue[];
  sha256: string | null;
}

export interface RobotsSnapshot {
  id: number;
  host: string;
  fetched_at: string;
  status: number;
  sha256: string | null;
  body?: string | null;
  sitemaps: string[];
  blocks_all: number;
  error: string | null;
}

export interface RobotsResponse {
  latest: RobotsSnapshot | null;
  history: RobotsSnapshot[];
}

export type TriangulationKind =
  "sitemap_unreachable" | "crawled_not_sitemap" | "gsc_not_sitemap" | "sitemap_not_gsc" | "sitemap_not_indexed";

export interface TriangulationSample {
  id: number;
  url: string;
  state: PageState;
  last_status: number | null;
  in_sitemap: number;
  in_gsc: number;
}

export interface TriangulationCategory {
  kind: TriangulationKind;
  title_tr: string;
  detail_tr: string;
  count: number;
  sample: TriangulationSample[];
  truncated: boolean;
}

export interface SitemapTriangulation {
  project_id: number;
  categories: TriangulationCategory[];
}

export interface IndexNowSubmission {
  id: number;
  project_id: number;
  sitemap_id: number | null;
  url_count: number;
  status: "pending_approval" | "approved" | "rejected" | "submitted";
  status_tr: string;
  requested_at: string;
  decided_at: string | null;
  decided_by: string | null;
  note_tr: string | null;
  /** Faz 19: onaydan sonra gerçek gönderim; hata olursa durum "approved" kalır ve yeniden denenebilir. */
  error_tr: string | null;
  submitted_at: string | null;
}

// --- Faz 10: Görsel Merkezi ------------------------------------------------------------------------

export type ImageFilterKind = "missing" | "blocked" | "duplicate" | "wrong_format" | "large" | "missing_alt" | "missing_og"
  | "no_cover" | "orphan";

/** Faz 54: "Kapak yok" kapsamı. Yalnız kendi cover_image seçicisini tanımlayan sayfa tipleri uygundur. */
export interface ImageCoverScope {
  /** Uygun (seçicili tipteki, yayında) sayfa sayısı. */
  eligible: number;
  /** Bugünkü seçiciyle ölçülmüş sayfa sayısı. */
  measured: number;
  /** Henüz yeni çıkarıcıyla/bu seçiciyle taranmamış sayfalar: "kapak yok" sayılmaz. */
  unmeasured: number;
  types: { key: string; name_tr: string; selector: string }[];
}

export interface ImageFilterSummary {
  kind: ImageFilterKind;
  title_tr: string;
  detail_tr: string;
  /** İndirme gerektiren filtre (eksik, kopya, biçim, boyut). */
  needs_fetch: boolean;
  /** null = ölçülmedi (hiç görsel indirilmedi; kapakta: seçici yok ya da hiçbir sayfa ölçülmedi); 0 sorun yok demek değildir. */
  count: number | null;
  /** Yalnız no_cover filtresinde. */
  cover?: ImageCoverScope;
}

export interface ImagesSummary {
  project_id: number;
  total: number;
  fetched: number;
  last_fetched_at: string | null;
  filters: ImageFilterSummary[];
}

export type AppStorePlatform = "android" | "ios";

export interface AppStoreSnapshot {
  checked_at: string;
  source: "public" | "official";
  /** null = bu kontrol ölçemedi (ör. ağ hatası); false = mağazada bulunamadı. */
  published: boolean | null;
  name: string | null;
  version: string | null;
  last_updated: string | null;
  rating: number | null;
  rating_count: number | null;
  price: number | null;
  currency: string | null;
  store_url: string | null;
  error: string | null;
}

export interface AppStoreListing {
  id: number;
  project_id: number;
  platform: AppStorePlatform;
  store_id: string;
  label: string | null;
  enabled: boolean;
  created_at: string;
  account_id: number | null;
  last: AppStoreSnapshot | null;
}

// --- Faz 48: Uygulamalar bölümü (resmi mağaza hesapları) ----------------------------------------------------

export type AppTone = "ok" | "wait" | "bad" | "neutral";
export type AppSection = "status" | "reviews" | "installs" | "analytics" | "vitals";

export interface AppStoreAccount {
  id: number;
  platform: AppStorePlatform;
  label: string;
  /** Gizli olmayan alanlar: iOS issuer_id/key_id/vendor_number · Android client_email/project_id/bucket. */
  meta: { issuer_id?: string; key_id?: string; vendor_number?: string | null; client_email?: string; project_id?: string; bucket?: string | null };
  last_test_at: string | null;
  last_test_ok: boolean | null;
  last_error: string | null;
  created_at: string;
  app_count: number;
}

export interface RemoteApp {
  store_id: string;
  name: string | null;
  remote_id: string | null;
  listing_id: number | null;
  project_name: string | null;
}

export interface AppRelease {
  id: number;
  kind: "version" | "submission" | "build" | "track";
  external_key: string;
  track: string | null;
  track_tr: string | null;
  version: string | null;
  state: string | null;
  state_tr: string;
  tone: AppTone;
  state_at: string | null;
  first_seen_at: string;
  last_seen_at: string;
  present: boolean;
  user_fraction: number | null;
  version_codes: string[] | null;
}

export interface AppEvent {
  at: string;
  kind: AppRelease["kind"];
  version: string | null;
  track: string | null;
  track_tr: string | null;
  from_state: string | null;
  to_state: string | null;
  from_tr: string | null;
  to_tr: { state_tr: string; tone: AppTone };
}

/** null = ölçülmedi (hesap yok ya da rapor gelmedi); 0 yalnız mağaza açıkça 0 dediyse. */
export interface AppSum {
  total: number;
  days_measured: number;
}

/** Ölçülen bütün günlerin toplamı; `since` ilk ölçülen gün. */
export interface AppTotal extends AppSum {
  since: string;
}

export interface AppSyncSection {
  section: AppSection;
  last_attempt_at: string | null;
  last_ok_at: string | null;
  last_error: string | null;
  failing: boolean;
}

export interface AppSummary {
  id: number;
  project_id: number;
  project_name: string;
  platform: AppStorePlatform;
  store_id: string;
  label: string | null;
  name: string;
  enabled: boolean;
  account_id: number | null;
  account_label: string | null;
  remote_id: string | null;
  public: Omit<AppStoreSnapshot, "source" | "price" | "currency"> | null;
  status: AppRelease | null;
  /** Eski sunucu bu alanı göndermez. */
  installs_total?: AppTotal | null;
  /** Son 30 gün (eskiden yeniye), ölçülmeyen gün null; hiç ölçüm yoksa null. Bu ve aşağıdaki isteğe bağlı alanları
   *  eski sunucu göndermez. */
  installs_trend?: (number | null)[] | null;
  /** Son ölçülen günde biten 7 gün ile önceki 7 gün; bir günü bile eksikse null. */
  installs_change?: { current: number; previous: number; until: string } | null;
  active_devices?: { day: string; value: number } | null;
  /** Son 14 günde ölçülen kararlılık; `over` = Google'ın kötü davranış eşiği aşıldı. */
  vitals?: Partial<Record<"user_crash_rate" | "user_anr_rate", { day: string; value: number; over: boolean }>> | null;
  installs_7d: AppSum | null;
  installs_28d: AppSum | null;
  visitors_28d: AppSum | null;
  reviews: { total: number; avg_rating: number | null; new_7d: number; low_7d: number; low_unanswered?: number } | null;
  sync: { last_ok_at: string | null; failing: AppSection[] } | null;
  /** Faz 48b: Play Console'dan okunan inceleme/politika durumu (yalnız Android; iOS'ta null). */
  console: AppConsoleSummary | null;
}

export type AppConsoleSeverity = "error" | "warning" | "info" | "resolved" | "unknown";

/** Play Console (Chrome ile salt-okunur, Faz 48b). `status_code`/`policy_read_at` null = okunmadı (kural 6);
 *  `active_issues` null = politika sayfası hiç okunmadı (0 değil). */
export interface AppConsoleSummary {
  status_code: string | null;
  status_tr: string;
  tone: AppTone;
  status_text: string | null;
  status_read_at: string | null;
  policy_read_at: string | null;
  active_issues: number | null;
  worst: AppConsoleSeverity | null;
  last_attempt_at: string | null;
  last_error: string | null;
  linked: boolean;
  link_source: "list" | "manual" | null;
}

export interface AppConsoleIssue {
  id: number;
  title: string;
  status_code: string | null;
  status_text: string | null;
  severity: AppConsoleSeverity;
  deadline: string | null;
  deadline_text: string | null;
  detail: string | null;
  first_seen_at: string;
  last_seen_at: string;
  present: boolean;
  gone_at: string | null;
}

export interface AppConsoleEvent {
  at: string;
  kind: "status" | "issue_new" | "issue_changed" | "issue_gone";
  from_value: string | null;
  to_value: string | null;
  text: string | null;
  from_tr?: string | null;
  to_tr?: string;
  tone?: AppTone;
}

export interface AppConsoleDetail extends AppConsoleSummary {
  review: { in_review: string[]; ready: string[]; not_sent: string[]; rejected: string[] };
  issues: AppConsoleIssue[];
  events: AppConsoleEvent[];
  console_url: string | null;
}

export interface AppDetail extends AppSummary {
  releases: AppRelease[];
  events: AppEvent[];
  sections: AppSyncSection[];
  latest: Record<string, { day: string; value: number } | null>;
  analytics_not_started: boolean;
  console: AppConsoleDetail | null;
}

/** Uygulamalar ana sayfasının ortak panelleri (`/api/apps/overview`); yalnız görülebilen projelerin uygulamaları. */
export interface AppsOverview {
  dates: string[];
  installs: Partial<Record<AppStorePlatform, {
    values: (number | null)[];
    /** null = seçilen aralıkta ölçüm yok. */
    total: number | null;
    until: string | null;
    apps_measured: number;
    apps: number;
  }>>;
  events: (AppEvent & { listing_id: number; platform: AppStorePlatform; app_name: string })[];
  reviews: {
    listing_id: number;
    platform: AppStorePlatform;
    app_name: string;
    id: number;
    rating: number | null;
    title: string | null;
    body: string;
    author: string | null;
    at: string;
    answered: boolean;
  }[];
}

export interface AppMetrics {
  dates: string[];
  series: Record<string, (number | null)[]>;
}

export interface AppReview {
  id: number;
  review_id: string;
  rating: number | null;
  title: string | null;
  body: string | null;
  author: string | null;
  territory: string | null;
  language: string | null;
  app_version: string | null;
  device: string | null;
  created_at: string | null;
  reply_body: string | null;
  reply_at: string | null;
  first_seen_at: string;
}

export interface AppReviews {
  total: number;
  items: AppReview[];
  by_rating: Record<string, number>;
}

export interface ImageRow {
  id: number;
  project_id: number;
  url: string;
  first_seen_at: string;
  last_seen_at: string;
  width: number | null;
  height: number | null;
  format: string | null;
  bytes: number | null;
  sha256: string | null;
  preview_blob: string | null;
  last_fetched_at: string | null;
  last_status: number | null;
  last_error: string | null;
  usage_count: number;
  ok: boolean;
  /** Kullanıldığı ilk birkaç sayfa (filtre listelerinde; eski çekirdekte yok). */
  pages?: string[];
}

export interface ImagesList {
  project_id: number;
  filter: Exclude<ImageFilterKind, "duplicate" | "missing_og" | "no_cover"> | null;
  items: ImageRow[];
}

export interface ImageDuplicateGroup {
  sha256: string;
  count: number;
  images: ImageRow[];
}

export interface ImagesDuplicateList {
  project_id: number;
  filter: "duplicate";
  groups: ImageDuplicateGroup[];
}

export interface ImagesMissingOgList {
  project_id: number;
  filter: "missing_og";
  pages: { id: number; url: string; page_type: string | null; state: PageState }[];
}

export interface ImagesNoCoverList {
  project_id: number;
  filter: "no_cover";
  /** Bugünkü seçiciyle ölçülüp kapak görseli bulunamayan sayfalar. */
  pages: { id: number; url: string; page_type: string | null; state: PageState; cover_selector: string;
    cover_checked_at: string }[];
  cover: ImageCoverScope;
}

export interface SiteAlert {
  id: number;
  project_id: number;
  project_name: string;
  kind: string;
  target: string;
  severity: AlertSeverity;
  title_tr: string;
  detail_tr: string | null;
  details: Record<string, unknown>;
  opened_at: string;
  last_seen_at: string;
  resolved_at: string | null;
}

export interface UptimeResponse {
  summary: {
    project_id: number;
    name: string;
    checks: number;
    ok: number;
    avg_ms: number | null;
    last_at: string;
    uptime: number | null;
    last: { status: number | null; ok: number; elapsed_ms: number | null; error: string | null } | null;
  }[];
  series: { project_id: number; checked_at: string; status: number | null; ok: number; elapsed_ms: number | null }[];
  tls: { project_id: number; host: string; checked_at: string; not_after: string | null; issuer: string | null; error: string | null }[];
}

export interface RepoWatch {
  mirror: {
    project_id: number;
    remote_url: string;
    default_branch: string;
    mirror_path: string;
    head_sha: string | null;
    last_fetch_at: string | null;
    last_error: string | null;
    quiet_until: string | null;
    /** Faz 43: sunucuda takvim/blog kaynağının okunduğu ana dal kopyası. */
    snapshot_sha: string | null;
    snapshot_at: string | null;
    snapshot_error: string | null;
  } | null;
  commits: RepoCommit[];
  watching: boolean;
}

export interface RepoCommit {
  id: number;
  sha: string;
  committed_at: string | null;
  author: string | null;
  subject: string | null;
  files: string[];
  detected_at: string;
  recheck: { urls?: number; reason_tr?: string; job_id?: number | null };
  /** Eşlenen PCC kullanıcısı; null = tanınmayan yazar (uydurulmaz). */
  user_id: number | null;
  username: string | null;
  user_display: string | null;
  pusher_login: string | null;
  /** github: GitHub'ın doğruladığı push hesabı; email: commit e-postası. */
  attribution: "github" | "email" | null;
  task_ids: number[];
}

/** Ana sayfa: git izlemenin tüm projelerde gördüğü son commitler (`/api/git/recent`). */
export interface GitRecentCommit {
  project_id: number;
  project_name: string;
  sha: string;
  committed_at: string | null;
  detected_at: string;
  author: string | null;
  subject: string | null;
  pusher_login: string | null;
  username: string | null;
  user_display: string | null;
}

export interface GitRecent {
  commits: GitRecentCommit[];
  /** Git izleme işi kayıtlı mı; değilse boş liste "commit yok" değil "izlenmiyor"dur. */
  watching: boolean;
  repos: number;
}

export interface GitHubStatus {
  configured: boolean;
  usable: boolean;
  updated_at: string | null;
  last_used_at: string | null;
  watching: boolean;
  server: boolean;
  repos: number;
  repo_errors: number;
  snapshot_errors: number;
}

export interface CrawlOverview {
  measured: boolean;
  totals: { pages: number; ok: number; removed: number; redirects: number; blog: number };
  checked: number;
  last_run: { id: number; kind: string; status: CrawlRunStatus; started_at: string; finished_at: string | null; note_tr: string | null } | null;
  next_nightly: string | null;
  next_nightly_tr: string | null;
  alerts: Partial<Record<AlertSeverity, number>>;
  changes_7d: number;
  projects: { id: number; name: string; pages: number; ok: number; blog: number; open_alerts: number; changes_7d: number }[];
  freshness: CrawlFreshness;
}

/** Son tam taramanın tazeliği: gece taraması bilgisayar kapalıyken ya da ayardan kapatılınca atlanır. */
export interface CrawlFreshness {
  last_full_at: string | null;
  age_hours: number | null;
  overdue: boolean;
  overdue_hours: number;
  /** Gece taraması ayarı açık mı (gecikmenin nedeni buna göre yazılır). */
  nightly_enabled: boolean;
}

// --- Faz 5: Bulgu Motoru -------------------------------------------------------------------------
export type FindingStatus = "open" | "reviewed" | "in_task" | "resolved" | "reopened" | "snoozed" | "ignored" | "false_positive" | "rule_changed";
export type FindingSeverity = "critical" | "high" | "medium" | "low" | "info";
export type FindingRisk = "A" | "B" | "C";

export interface FindingPriority {
  score: number;
  severity: string;
  severity_weight: number;
  risk: string;
  ease_weight: number;
  reliability: string;
  reliability_weight: number;
  traffic_weight: number;
  in_gsc: boolean;
  formula_tr: string;
}

export interface Finding {
  id: number;
  fingerprint: string;
  project_id: number;
  project_name: string;
  page_id: number | null;
  page_url?: string | null;
  target_key: string;
  rule_key: string;
  category: string;
  severity: FindingSeverity;
  risk: FindingRisk;
  status: FindingStatus;
  status_tr: string;
  message_tr: string;
  measured: Record<string, unknown>;
  evidence: Record<string, unknown>;
  page_type: string | null;
  cluster_key: string;
  priority_score: number;
  priority: FindingPriority;
  note_tr: string | null;
  opened_at: string;
  last_seen_at: string;
  resolved_at: string | null;
  snoozed_until: string | null;
  task_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface FindingHistoryEntry {
  from_status: FindingStatus | null;
  to_status: FindingStatus;
  note_tr: string | null;
  actor_type: string;
  actor: string | null;
  created_at: string;
  from_status_tr: string;
  to_status_tr: string;
}

export interface FindingDetail extends Finding {
  history: FindingHistoryEntry[];
}

export interface FindingCluster {
  cluster_key: string;
  project_id: number;
  project_name: string;
  rule_key: string;
  page_type: string | null;
  category: string;
  severity: FindingSeverity;
  risk: FindingRisk;
  count: number;
  /** Faz 64: kümedeki farklı sayfa sayısı (eski çekirdekte yok). */
  page_count?: number;
  max_priority: number;
  sample_message: string;
  opened_at: string;
}

/** Faz 64: Bulgular ve Görevler özet şeridi (`GET /api/findings/summary`, listeyle aynı süzgeçler). */
export interface FindingSummary {
  /** Hiç kural sonucu yoksa false: sayılar "0" değil "ölçülmedi" gösterilir (kural 6). */
  rules_ran: boolean;
  open_total: number;
  critical: number;
  high: number;
  /** Eşdeğeri Blog Makale kuralı aynı sayfada açık olduğu için listede gösterilmeyen Genel SEO bulgusu. */
  duplicates_hidden: number;
  tasks_open: number;
  tasks_waiting_approval: number;
}

export interface CoverageStrategyRow {
  assignment_id: number;
  strategy_key: string;
  strategy_name: string;
  page_type_key: string | null;
  total_pages: number;
  not_checked: number;
  outdated: number;
  not_checked_page_ids: number[];
  outdated_page_ids: number[];
}

export interface ProjectCoverage {
  project_id: number;
  not_checked_total: number;
  outdated_total: number;
  pending_total: number;
  strategies: CoverageStrategyRow[];
}

export interface QueueSummary {
  pending_total: number;
  projects: (ProjectCoverage & { project_name: string })[];
}

export interface DashboardOverview {
  /** Hiç kural sonucu yoksa false: bulgu sayıları "0" değil "ölçülmedi" gösterilir. */
  rules_ran: boolean;
  projects_total: number;
  pages_total: number;
  blogs_total: number;
  open_findings: number;
  critical_findings: number;
  high_findings: number;
  pending_checks: number;
  open_tasks: number;
  strategy_setup: StrategySetupStatus;
}

export interface StrategySetupStatus {
  active_assignments: number;
  quick_setup_available: boolean;
  pending: string[];
}

export interface StrategyQuickSetupResult {
  activated: string[];
  assigned: string[];
  problems: string[];
  findings_scans: number;
}

export interface ReadinessCounts {
  pass: number;
  fail: number;
  warn: number;
  other: number;
}

export interface ReadinessResponse {
  projects: { project_id: number; categories: Record<string, ReadinessCounts> }[];
  note_tr: string;
}

// --- Tüm projeler özeti (Görseller, GEO, Performans, Güvenlik, UI Testleri, Search Console) --------
export type OverviewArea = "images" | "geo" | "performance" | "security" | "uitest" | "gsc";

interface OverviewBase {
  project_id: number;
  name: string;
  domain: string | null;
}

export interface ImagesOverviewRow extends OverviewBase {
  /** false: site henüz hiç taranmadı; hiçbir sayı ölçülmedi (`counts` değerleri null). */
  crawled?: boolean;
  total: number;
  fetched: number;
  last_fetched_at: string | null;
  counts: Partial<Record<ImageFilterKind, number | null>>;
}

export interface GeoOverviewRow extends OverviewBase {
  scanned_at: string | null;
  bots?: number;
  robots_blocked?: number;
  probe_blocked?: number;
  llms_hosts?: number;
  llms_present?: number;
  entity_pages?: number;
  qa_pages?: number;
  author_pages?: number;
  date_pages?: number;
}

export interface SecurityOverviewRow extends OverviewBase {
  scanned_at: string | null;
  headers_missing?: number;
  cookies_weak?: number;
  cors_reflected?: number;
  exposed?: number;
  tls_min_days?: number | null;
  tls_unreachable?: number;
  /** Günlük SSL kontrolü (izleme): güvenlik taraması yokken sertifika sütunu bunu gösterir. */
  tls_daily_checked_at?: string | null;
  tls_daily_days?: number | null;
  tls_daily_error?: string | null;
}

export interface PerformanceOverviewRow extends OverviewBase {
  pages: number;
  measured: number;
  last_measured_at: string | null;
  worst_lcp_ms: number | null;
  worst_inp_ms: number | null;
  worst_cls: number | null;
}

export interface UiTestOverviewRow extends OverviewBase {
  run_at: string | null;
  status: "done" | "failed" | null;
  results?: number;
  failed?: number;
  overflow?: number;
  contrast_issues?: number;
  console_errors?: number;
  coverage_total: number;
  coverage_approved_pct: number;
  coverage_stale: number;
}

/** Widget "Performans" sekmesi (Faz 25): proje bağlı değilse `current`/`previous` hiç gelmez. */
export interface GscOverviewRow extends OverviewBase {
  connected: boolean;
  property?: string;
  current?: GscPeriodTotals;
  previous?: GscPeriodTotals;
}

export interface OverviewRows {
  images: ImagesOverviewRow;
  geo: GeoOverviewRow;
  performance: PerformanceOverviewRow;
  security: SecurityOverviewRow;
  uitest: UiTestOverviewRow;
  gsc: GscOverviewRow;
}

export interface OverviewResponse<A extends OverviewArea> {
  engine_enabled: boolean;
  rows: OverviewRows[A][];
}

export interface OverviewScanResult {
  jobs: { project_id: number; job_id: number; created: boolean }[];
  queued: number;
}

export interface TodayResponse {
  /** Yalnız kritik ve yüksek önemdeki açık bulgular (önceliğe göre, `limit` kadar). */
  findings: Finding[];
  /** Hiç kural sonucu yoksa false: sayılar "0" değil "ölçülmedi" gösterilir. */
  rules_ran: boolean;
  /** Tüm açık bulgular üzerinden (listeyle sınırlı değil). */
  critical_count: number;
  high_count: number;
  pending_checks: number;
  pending_projects: { project_id: number; project_name: string; pending_total: number }[];
}

export interface PageIntelligenceCategory {
  pass: number;
  fail: number;
  warn: number;
  other: number;
}

export interface PageIntelligenceReason {
  rule_key: string;
  name_tr: string;
  category: string;
  severity: string;
  status_tr: string;
}

export interface PageIntelligence {
  page: { id: number; url: string; page_type: string | null; state: string };
  categories: Record<string, PageIntelligenceCategory>;
  reasons: PageIntelligenceReason[];
  findings: Finding[];
  not_checked: boolean;
  outdated: boolean;
  note_tr: string;
}

// --- Faz 6: Görev Motoru ---------------------------------------------------------------------------
export type TaskStatus =
  | "new" | "reviewed" | "planned" | "in_progress" | "waiting_approval" | "done" | "deployed"
  | "verifying" | "verified" | "monitoring" | "completed" | "failed" | "rejected" | "ignored";
export type ActionChannel = "code_change" | "content_change" | "content_suggestion" | "gsc_action" | "indexnow" | "manual";

export interface Task {
  id: number;
  project_id: number;
  project_name: string;
  cluster_key: string | null;
  title_tr: string;
  description_tr: string | null;
  category: string | null;
  severity: FindingSeverity | null;
  risk: FindingRisk;
  action_channel: ActionChannel;
  action_channel_tr: string;
  status: TaskStatus;
  status_tr: string;
  assignee: string | null;
  /** Faz 42: ekipte atanan kişi (sunucu kipi); masaüstünde yok. */
  assignee_user_id?: number | null;
  claimed_at?: string | null;
  claim_expires_at?: string | null;
  created_by?: string | null;
  finding_count: number;
  /** Faz 64: görevin kaynağı — bulgudan, GSC "Sorunu çöz"den ya da elle (eski çekirdekte yok). */
  source?: "finding" | "gsc" | "manual";
  approved_at: string | null;
  approved_by: string | null;
  approval_note_tr: string | null;
  note_tr: string | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface TaskHistoryEntry {
  from_status: TaskStatus | null;
  to_status: TaskStatus;
  note_tr: string | null;
  actor_type: string;
  actor: string | null;
  created_at: string;
  from_status_tr: string | null;
  to_status_tr: string;
}

export interface TaskFindingRow {
  id: number;
  rule_key: string;
  message_tr: string;
  severity: FindingSeverity;
  status: FindingStatus;
}

export interface TaskDetail extends Task {
  findings: TaskFindingRow[];
  history: TaskHistoryEntry[];
  claim_active: boolean;
  comment_count: number;
  /** Commit iletisine yazılacak görev kodu (ör. PCC-12). */
  code: string;
  /** Faz 43: iletisinde görev kodu geçen, ana dala push edilmiş commit'ler. */
  commits: TaskCommit[];
}

export interface TaskCommit {
  sha: string;
  subject: string | null;
  author: string | null;
  user_id: number | null;
  committed_at: string | null;
  detected_at: string;
}

export interface TeamMember {
  id: number;
  username: string;
  display_name: string | null;
  role: Role;
  role_tr: string;
  all_projects: boolean;
  github_login: string | null;
  last_login_at: string | null;
  open_tasks: number;
  last_activity_at: string | null;
}

export interface TaskComment {
  id: number;
  task_id: number;
  author_user_id: number | null;
  author: string;
  author_display: string | null;
  body: string | null;
  mentions: string[];
  created_at: string;
  edited_at: string | null;
  deleted: boolean;
  deleted_at: string | null;
  deleted_by: string | null;
  mine: boolean;
}

export interface TeamActivityItem {
  id: number;
  ts: string;
  actor_type: string;
  actor: string;
  actor_display: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  project_id: number | null;
  project_name: string | null;
  summary_tr: string;
  details: Record<string, unknown>;
  result: string;
}

export interface TeamActivity {
  items: TeamActivityItem[];
  next_before_id: number | null;
}

export interface ProjectAccess {
  user_id: number;
  all_projects: boolean;
  admin: boolean;
  project_ids: number[];
}

export interface TaskBoardColumn {
  label: string;
  statuses: TaskStatus[];
  count: number;
  tasks: Task[];
}

export interface TaskBoard {
  columns: TaskBoardColumn[];
}

export interface ClusterTaskPreview {
  cluster_key: string;
  project_id: number;
  finding_count: number;
  page_count: number;
  risks: FindingRisk[];
  highest_risk: FindingRisk;
  sample_message_tr: string | null;
  finding_ids: number[];
}

// --- Faz 14: Claude/Terminal entegrasyonu ---------------------------------------------------------

export interface ClaudeKillSwitch {
  automation_kill_switch: boolean;
}

export interface ClaudeClonePlan {
  clone_path: string;
  branch_name: string;
  real_cloning_enabled: boolean;
  status_tr: string;
}

export interface ClaudeTaskPackage {
  policy_version: string;
  project: { id: number; name: string | null };
  task: {
    id: number; title_tr: string; category: string | null; severity: FindingSeverity | null;
    risk: FindingRisk; action_channel: ActionChannel; action_channel_tr: string;
  };
  findings: { id: number; rule_key: string | null; message_tr: string | null; severity: FindingSeverity | null }[];
  acceptance_criteria_tr: string[];
  security_policy_tr: string[];
  project_guidance_tr: string | null;
}

export interface ClaudePackageResponse {
  id: number;
  package: ClaudeTaskPackage;
  clone_plan: ClaudeClonePlan;
}

export type ClaudeApprovalKind = "branch_push" | "main_merge" | "command";
export type ClaudeApprovalDecision = "approved" | "rejected" | "expired";

export interface ClaudeApproval {
  id: number;
  task_id: number;
  task_title_tr: string;
  kind: ClaudeApprovalKind;
  risk: FindingRisk;
  summary_tr: string;
  detail: Record<string, unknown>;
  requested_at: string;
  expires_at: string;
  decided_at: string | null;
  decision: ClaudeApprovalDecision | null;
  decided_by: string | null;
  note_tr: string | null;
}

// --- Faz 11: Performans / UI ------------------------------------------------------------------------

export type PerformanceDevice = "mobile" | "desktop";

export interface PerformanceMeasurement {
  id: number;
  project_id: number;
  url: string;
  page_type: string | null;
  device: PerformanceDevice;
  source: "psi" | "crux";
  lcp_ms: number | null;
  inp_ms: number | null;
  cls: number | null;
  page_bytes: number | null;
  image_bytes: number | null;
  measured_at: string;
}

export interface PerformanceSummary {
  project_id: number;
  pages: { url: string; page_type: string | null; measured: boolean; latest: PerformanceMeasurement | null }[];
}

export interface PerformanceHistory {
  project_id: number;
  items: PerformanceMeasurement[];
}

export type UiTestDevice = "mobile" | "mobile-landscape" | "tablet" | "desktop";
export type UiTestTheme = "light" | "dark";
export type DarkModeMethod = "prefers-color-scheme" | "class-localstorage";

export interface UiTestConfig {
  project_id: number;
  dark_mode_method: DarkModeMethod;
  dark_mode_selector: string | null;
  devices: UiTestDevice[];
  updated_at: string | null;
}

export interface UiTestRun {
  id: number;
  project_id: number;
  started_at: string;
  finished_at: string | null;
  status: "running" | "done" | "failed";
  note_tr: string | null;
}

export interface UiTestResult {
  id: number;
  run_id: number;
  project_id: number;
  url: string;
  device: UiTestDevice;
  theme: UiTestTheme;
  status: "ok" | "fail" | "error";
  screenshot_hash: string | null;
  has_overflow: boolean | null;
  contrast_issues: string[];
  console_errors: string[];
  error_tr: string | null;
  created_at: string;
  details: {
    overflow_items?: string[];
    page_width?: number | null;
    viewport_width?: number | null;
    text_checked?: number;
    http_status?: number | null;
  };
  has_screenshot: boolean;
}

export interface UiTestRunsList {
  project_id: number;
  runs: UiTestRun[];
}

export interface UiTestLatest {
  project_id: number;
  run: UiTestRun | null;
  results: UiTestResult[];
  /** Sürmekte olan çalıştırma (son tamamlanan `run`'dan ayrı). */
  running: { id: number; started_at: string } | null;
}

// --- Faz 28: UI kapsamı -------------------------------------------------------------------------------
export type UiCoverageStatus = "yeniden_gerekli" | "test_edilmedi" | "sablonla_kapsandi" | "sorunlu"
  | "onay_bekliyor" | "onayli";

export interface UiCoverageSummary {
  project_id: number;
  total: number;
  approved: number;
  approved_pct: number;
  counts: Record<UiCoverageStatus, number>;
}

export interface UiCoveragePage {
  project_id: number;
  url: string;
  page_type: string | null;
  group_mode: "direct" | "sample" | "tail";
  status: UiCoverageStatus;
  tested_at: string | null;
  tested_run_id: number | null;
  auto_status: "ok" | "fail" | "error" | null;
  combos_done: number;
  approved_at: string | null;
  approve_note_tr: string | null;
  stale_since: string | null;
  stale_kind: string | null;
  stale_reason_tr: string | null;
}

export interface UiCoveragePagesList {
  project_id: number;
  total: number;
  pages: UiCoveragePage[];
}

export interface UiCoverageEvent {
  id: number;
  project_id: number;
  url: string | null;
  at: string;
  kind: string;
  detail_tr: string;
  ref_type: string | null;
  ref_id: string | null;
}

// --- Faz 12: Security (yalnızca pasif) --------------------------------------------------------------

export interface SecurityHeaderResult {
  host: string;
  header: string;
  present: boolean;
  value: string | null;
}

export interface SecurityCookieResult {
  host: string;
  cookie_name: string;
  secure: boolean;
  http_only: boolean;
  same_site: string | null;
}

export interface SecurityCorsResult {
  host: string;
  probe_origin: string;
  reflected: boolean;
  allow_credentials: boolean;
}

export interface SecurityTlsResult {
  host: string;
  reachable: boolean;
  not_after: string | null;
  days_remaining: number | null;
  issuer: string | null;
  chain_length: number | null;
  error_tr: string | null;
}

export interface SecurityExposedResult {
  host: string;
  path: string;
  kind: "dosya" | "panel";
  status: number;
  size_bytes: number | null;
  content_hash: string | null;
  exposed: boolean;
}

export interface SecuritySecretFinding {
  file_path: string;
  line_no: number;
  pattern_kind: string;
  masked: string;
  value_hash: string;
}

export interface SecurityDependencyResult {
  ecosystem: string;
  checked: boolean;
  low: number;
  moderate: number;
  high: number;
  critical: number;
  reason_tr: string | null;
}

export interface SecurityScan {
  id: number;
  project_id: number;
  started_at: string;
  finished_at: string | null;
  status: "running" | "done" | "failed";
  note_tr: string | null;
  headers: SecurityHeaderResult[];
  cookies: SecurityCookieResult[];
  cors: SecurityCorsResult[];
  tls: SecurityTlsResult[];
  exposed: SecurityExposedResult[];
  secrets: SecuritySecretFinding[];
  dependencies: SecurityDependencyResult[];
}

export interface SecurityLatest {
  available: boolean;
  reason_tr?: string;
  id?: number;
  project_id?: number;
  started_at?: string;
  finished_at?: string | null;
  status?: "running" | "done" | "failed";
  headers?: SecurityHeaderResult[];
  cookies?: SecurityCookieResult[];
  cors?: SecurityCorsResult[];
  tls?: SecurityTlsResult[];
  exposed?: SecurityExposedResult[];
  secrets?: SecuritySecretFinding[];
  dependencies?: SecurityDependencyResult[];
}

export interface SecurityScanListItem {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: "running" | "done" | "failed";
  note_tr: string | null;
}

// --- Faz 13: GEO ---------------------------------------------------------------------------------

export interface GeoBotAccessResult {
  host: string;
  bot_name: string;
  robots_allowed: boolean;
  probe_status: number | null;
  probe_blocked: string | null;
}

export interface GeoLlmsTxtResult {
  host: string;
  present: boolean;
  size_bytes: number | null;
  content_hash: string | null;
}

export interface GeoEntityCheck {
  url: string;
  page_type: string | null;
  has_qa: boolean;
  qa_count: number;
  has_author_schema: boolean;
  has_date_schema: boolean;
  has_organization_schema: boolean;
  same_as: string[];
  has_external_citation: boolean;
}

export interface GeoLatest {
  available: boolean;
  reason_tr?: string;
  id?: number;
  project_id?: number;
  started_at?: string;
  finished_at?: string | null;
  status?: "running" | "done" | "failed";
  bot_access?: GeoBotAccessResult[];
  llms_txt?: GeoLlmsTxtResult[];
  entity_checks?: GeoEntityCheck[];
}

export interface GeoScanListItem {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: "running" | "done" | "failed";
  note_tr: string | null;
}

export interface GeoLogSource {
  source_kind: "cloudflare" | "app" | "upload" | null;
  config?: Record<string, unknown>;
}

export interface GeoLogSummary {
  project_id: number;
  by_bot: { bot_name: string; hits: number }[];
}

export interface GeoAiVisibilityConfig {
  providers: string[];
  sample_count: number;
  budget_limit_usd: number;
}

// --- Faz 15: Etki Ölçümü -------------------------------------------------------------------------

export interface ImpactMeasurableTask {
  id: number;
  title_tr: string;
  completed_at: string;
}

export interface ImpactTotals {
  clicks: number;
  impressions: number;
  position: number;
  days: number;
}

export interface ImpactMeasureResult {
  measurable: boolean;
  reason_tr?: string;
  task_id: number;
  task_title_tr: string;
  anchor_pacific_date?: string;
  window_days?: number;
  page_count?: number;
  page?: { before: ImpactTotals; after: ImpactTotals; clicks_delta_pct: number | null };
  site_control?: { before: ImpactTotals; after: ImpactTotals; clicks_delta_pct: number | null };
  relative_clicks_delta_pct?: number | null;
  partial_window_tr?: string | null;
  language_note_tr?: string;
}

export interface ImpactCalendarNote {
  id: number | null;
  project_id: number | null;
  kind: "deploy" | "google_update" | "ramadan" | "hajj" | "manual" | "seo_work";
  kind_tr: string;
  date_start: string;
  date_end: string | null;
  title_tr: string;
  note_tr: string | null;
  source: "manual" | "gitwatch" | "fixed" | "seo_work";
  source_tr: string;
}

export type ReportFormat = "csv" | "json" | "excel" | "pdf";

export interface ReportResult {
  content_type: string;
  filename: string;
  data_base64: string;
}

export interface LocalRepoRow {
  project_id: number;
  slug: string;
  name: string;
  path: string;
  branch: string | null;
  upstream: string | null;
  dirty_count: number;
  dirty_files: string[];
  ahead: number;
  behind: number;
  pending: boolean;
  error: string | null;
  upstream_sha?: string | null;
  remote_repo?: string | null;
  fetched?: boolean;
  fetch_error?: string | null;
  /** Depoda henüz hiç commit yok (yeni `git init`); sorun sayılmaz. */
  no_commits?: boolean;
  /** Faz 44 (sunucu): deponun bulunduğu bilgisayar (isteği yapan kişinin ajanı). */
  agent_id?: number | null;
  agent_name?: string | null;
}

export interface LocalRepoPending {
  repos: LocalRepoRow[];
  unconfigured: { project_id: number; name: string }[];
  /** Yayın Merkezi listesinden çıkarılan projeler (proje silinmez). */
  hidden?: { project_id: number; name: string }[];
  /** "agent": sunucu kipi, depolar kişinin kendi bilgisayarında (yerel ajan). */
  mode?: "local" | "agent";
  agents?: { agent_id: number; name: string }[];
}

export interface CommitDetail {
  sha: string;
  found: boolean;
  reason?: string;
  github_url: string | null;
  author?: string;
  author_email?: string;
  authored_at?: string;
  committer?: string;
  committed_at?: string;
  message?: string;
  files?: { path: string; added: number | null; deleted: number | null }[];
}

export interface LocalRepoResult {
  project_id: number;
  name?: string;
  ok: boolean;
  committed: boolean;
  pulled?: boolean;
  pushed: boolean;
  count?: number;
  error?: string;
  note?: string;
  /** Commit edilmeyen (gizli olabilecek) dosyalar; diğer değişiklikler yine gönderildi. */
  warning?: string;
  blocked_secrets?: string[];
  /** Toplu push: aynı sunucuda önceki deploy bitince push edilecek. */
  queued?: boolean;
  server?: string;
  position?: number | null;
}

export interface DeployQueueTrain {
  server: string;
  label: string;
  current: { project_id: number | null; name: string; stage: "push" | "deploy" | "busy"; since: string } | null;
  items: { project_id: number; name: string; queued_at: string }[];
}

export interface CoolifyServer {
  id: number;
  name: string;
  base_url: string;
  enabled: boolean;
  insecure: boolean;
  version: string | null;
  last_ok_at: string | null;
  last_error: string | null;
  app_count: number;
}

export type CoolifyDeployStatus = "queued" | "in_progress" | "finished" | "failed" | "cancelled-by-user";

export interface CoolifyDeployment {
  deployment_uuid: string;
  status: CoolifyDeployStatus | string;
  commit_sha: string | null;
  commit_message: string | null;
  created_at: string | null;
  finished_at: string | null;
  log_tail: string | null;
  url: string | null;
}

export interface CoolifyApp {
  id: number;
  server_id: number;
  server_name: string;
  uuid: string;
  name: string;
  short_name: string;
  fqdn: string | null;
  git_repository: string | null;
  repo: string | null;
  git_branch: string | null;
  status: string | null;
  bad: boolean;
  project_id: number | null;
  project_name: string | null;
  match_reason: string | null;
  link_mode?: "auto" | "manual" | "ignored";
  project_hidden?: number;
  url: string;
  active: boolean;
  latest: CoolifyDeployment | null;
  deployments: CoolifyDeployment[];
}

export interface CoolifyOverview {
  servers: CoolifyServer[];
  apps: CoolifyApp[];
}

// --- Blog Merkezi -----------------------------------------------------------------------------------

export type BlogAdapter = "ts_metadata" | "frontmatter_md" | "ts_post_files" | "ts_array" | "crawl_only";
export type BlogState = "live" | "draft" | "push_pending" | "missing_live" | "live_but_draft" | "unchecked" | "redirect" | "live_error" | "removed";

export interface BlogOverviewRow {
  project_id: number;
  name: string;
  domain: string | null;
  adapter: BlogAdapter | null;
  can_publish: boolean;
  last_scan_at: string | null;
  last_error: string | null;
  last_live_check_at: string | null;
  /** crawl_only sitelerde taslaklar görülemez. */
  drafts_visible: boolean;
  /** Sitenin yazı listesiyle aynı hesap (çekirdek count_flags). */
  counts: BlogCounts;
  /** Hazırlık klasörü (sitenin blog sistemi dışındaki taslaklar) yoksa null. */
  staging: BlogStagingCounts | null;
}

export type BlogStagingKind = "same_slug" | "similar" | "new";
export type BlogStagingCounts = Record<BlogStagingKind | "all" | "unchecked", number>;

export interface BlogStagingMatch {
  url: string | null;
  path: string;
  title: string | null;
  score: number;
  same_slug: boolean;
  /** live: yayında; redirect: birleştirilmiş/taşınmış eski yazı; removed: kaldırılmış; source(_draft): repodaki yazı. */
  kind: "live" | "redirect" | "removed" | "source" | "source_draft" | null;
}

export interface BlogStagingItem {
  slug: string;
  title: string;
  titles: Record<string, string>;
  langs: string[];
  files: string[];
  word_count: number | null;
  keyword: string | null;
  notes: string[];
  modified_at: string | null;
  /** Karşılaştırılacak sayfa yoksa (site taranmadı) null: "yeni" denmez. */
  check: { kind: BlogStagingKind; matches: BlogStagingMatch[] } | null;
}

export interface BlogStaging {
  dirs: string[];
  counts: BlogStagingCounts | null;
  items: BlogStagingItem[];
  error?: string;
}

export type BlogFlag =
  | "live" | "draft" | "problem" | "push_pending" | "missing_live" | "broken" | "images" | "short" | "orphan" | "unchecked"
  | "needs_image";

export type BlogCounts = Record<BlogFlag | "all" | "published", number>;

export interface BlogSourceStats {
  word_count: number | null;
  image_count: number | null;
  internal_links: number | null;
  broken_links: number | null;
  images_missing_alt: number | null;
  images_missing_file: number | null;
  broken_uncertain: number | null;
  /** Sitede düz metin gösterilen (hedefi yayında olmayan) bağlantılar: kırık sayılmaz. */
  pending_links: number | null;
  external_links: number | null;
  headings: number | null;
  has_faq: boolean | null;
  title_len: number | null;
  description_len: number | null;
}

/** Canlı tarama verisi; ölçülmemiş alanlar null (0 değil). */
export interface BlogLive {
  page_id: number;
  url: string;
  state: string;
  status: number | null;
  last_checked_at: string | null;
  first_seen_at: string | null;
  inlinks: number | null;
  in_sitemap: boolean;
  in_gsc: boolean;
  error: string | null;
  word_count: number | null;
  images: number | null;
  images_missing_alt: number | null;
  internal_links: number | null;
  external_links: number | null;
  broken_links: number | null;
  title: string | null;
  description: string | null;
  h1: string[] | string | null;
  canonical: string | null;
  date_published: string | null;
  noindex: boolean;
  headings: number | null;
}

/** Faz 70: taslağın kapak görseli. Görselsiz yazı yayına alınmaz; Claude görsel üretmez. */
export type BlogImageState = "gerekli" | "eklendi" | "tamam" | "bilinmiyor";

export interface BlogImageInfo {
  state: BlogImageState;
  reason: "yok" | "dosya_yok" | "paylasilan" | "ayni_icerik" | null;
  reason_tr: string | null;
  /** Görselin yazılacağı repo yolu (biliniyorsa). */
  cover_file: string | null;
  /** Hedef dosya uzantısı (.webp, .jpg, .png); arayüz görseli bu biçime dönüştürür. */
  ext: string | null;
  /** DevKubbe'den eklenen son görsel (sunucuda kopya push'tan sonra görür). */
  uploaded: { path: string; created_at: string; created_by: string | null; agent_name: string | null } | null;
}

export interface BlogPost {
  slug: string;
  title: string;
  status: "draft" | "published";
  published_at: string | null;
  updated_at: string | null;
  url_path: string | null;
  url: string | null;
  source_file: string | null;
  cover_image: string | null;
  first_seen_at: string | null;
  status_changed_at: string | null;
  removed_at: string | null;
  notes: string[];
  source: BlogSourceStats | null;
  live: BlogLive | null;
  published_by_pcc_at: string | null;
  state: BlogState;
  /** Yazının girdiği filtre grupları (çekirdek post_flags; tek tanım). */
  flags: BlogFlag[];
  /** Taslağın kapak görseli durumu; yayındaki yazıda ve kaynağı dosyada olmayan sitede null. */
  image?: BlogImageInfo | null;
}

export interface BlogPostsResponse {
  project: { id: number; name: string; domain: string | null };
  source: {
    adapter: BlogAdapter;
    mode: "auto" | "manual";
    repo_path: string | null;
    last_scan_at: string | null;
    last_error: string | null;
    last_live_check_at: string | null;
    last_live_job_id: number | null;
    can_publish: boolean;
    label: string;
  };
  live_job: { id: number; status: string; created_at: string; started_at: string | null; finished_at: string | null } | null;
  git: { dirty_count: number; ahead: number };
  counts: BlogCounts;
  posts: BlogPost[];
  staging: BlogStaging | null;
}

export interface BlogBrokenLink {
  target: string;
  reason: string;
  certain: boolean;
  pending: boolean;
}

export interface BlogPostDetail extends BlogPost {
  analysis: {
    images_missing_file?: string[];
    broken_links?: BlogBrokenLink[];
    internal_unique?: number;
    has_cover?: boolean;
  };
  outlinks: { target_url: string; internal: number; in_content: number; nofollow: number; anchor: string | null; target_state: string | null; target_status: number | null }[];
  inlinks: { url: string; anchor: string | null; in_content: number }[];
  images: { url: string; alt: string | null; role: string }[];
  publish_log: { created_at: string; actor: string; files_json: string }[];
}

export interface BlogPublishResult {
  project_id: number;
  date: string;
  publishable: string[];
  refused: Record<string, string>;
  files: { path: string; dirty: boolean }[];
  applied: boolean;
  published_at?: string;
  /** Faz 70: kapak görseli gerektiği için yayına alınmayan taslaklar. */
  image_blocked?: string[];
}

/** Faz 70: projenin makale stratejisi (MAKALE-STRATEJISI.md). */
export type BlogStrategyState = "tam" | "eksik" | "yok" | "repo_yok";

export interface BlogStrategyRow {
  project_id: number;
  name: string;
  slug: string;
  domain: string | null;
  state: BlogStrategyState;
  /** Sunucuda kaydedildi ama ana dala henüz push edilmedi. */
  pending: boolean;
  pending_at: string | null;
  pending_by: string | null;
  source: "kopya" | "yerel";
  can_edit: boolean;
  missing: number | null;
  words: number | null;
  updated: string | null;
}

export interface BlogStrategyDetail extends Omit<BlogStrategyRow, "missing" | "words" | "updated"> {
  content: string | null;
  check: { sections: { title: string; present: boolean }[]; missing: string[]; words: number; min_words: number; updated: string | null; quality: "tam" | "eksik" } | null;
  filename: string;
  sections: string[];
  min_words: number;
  template: string;
}

export interface BlogRefreshResult {
  project_id?: number;
  scan?: { adapter: BlogAdapter; posts: number; error: string | null };
  queued?: number;
  job_id?: number | null;
  error?: string;
}

// --- Faz 19: İndeksleme ve Sitemap ------------------------------------------------------------------

export type IndexEngine = "google" | "bing" | "yandex";

export interface IndexingLogin {
  state: "idle" | "waiting" | "done" | "error";
  started_at?: string;
  finished_at?: string;
  auth_url?: string | null;
  error_tr?: string | null;
  /** Faz 45: "agent" — giriş, başlatan yöneticinin bağlı bilgisayarının tarayıcısında. */
  where?: "local" | "agent";
  agent?: string | null;
}

export interface IndexingGoogleStatus {
  client_configured: boolean;
  connected: boolean;
  email: string | null;
  scope: string | null;
  can_submit_sitemaps: boolean;
  login: IndexingLogin;
}

export interface IndexingChromeStatus {
  /** Sunucu kipinde Chrome ajanın bilgisayarındadır: port/profil/bulundu bilgisi sunucuda yoktur (null). */
  port: number | null;
  profile_dir: string | null;
  profile_exists: boolean | null;
  chrome_found: boolean | null;
  running: boolean;
  login: boolean | null;
  login_checked_at: string | null;
  server_mode: boolean;
  already_running?: boolean;
  agents?: { agent_id: number; name: string; username: string; online: boolean }[];
}

export interface GoogleQuotaNextAttempt {
  /** Faz 63: send = bir sonraki kontrolde gönderilir; retry = Google kota dedi, 3 saat sonra yeniden sorulur;
   *  wait = son parti kotasız bitti (hata/aday yok), 1 saat beklenir; full = günlük hak doldu; off = otomatik onay kapalı. */
  kind: "running" | "send" | "retry" | "wait" | "full" | "off";
  at: string | null;
  check_at: string | null;
  day_start_at: string;
}

export interface GoogleQuotaDay {
  day: string;
  sent: number;
  kota: boolean;
}

export interface IndexingGoogleQuota {
  pacific_date: string;
  limit: number;
  pcc_used: number;
  gsc_panel_used: number;
  remaining: number;
  gsc_panel_copy_at: string | null;
  kota_at: string | null;
  next_attempt: GoogleQuotaNextAttempt;
  history: GoogleQuotaDay[];
}

export interface IndexingEngineQuota {
  engine: IndexEngine;
  site: string;
  project_id: number | null;
  project_name: string | null;
  daily_quota: number | null;
  quota_checked_at: string | null;
  pcc_used_today: number;
  pcc_cap: number;
}

export interface IndexingQuota {
  google: IndexingGoogleQuota;
  engines: IndexingEngineQuota[];
}

export interface IndexingEngineSite {
  engine: IndexEngine;
  site: string;
  project_id: number | null;
  project_name: string | null;
  last_sync_at: string | null;
  last_error: string | null;
}

export interface IndexingStatus {
  google: IndexingGoogleStatus;
  chrome: IndexingChromeStatus;
  bing: { keys: { label: string; source: string | null; sites: number }[] };
  yandex: { connected: boolean; user_id: number | null; source: string | null; tested_with_real_api: boolean };
  /** `configured`: klasörü ayarlı mı (eski çekirdekte yok). */
  gsc_panel: { configured?: boolean; dir: string; client_secret: boolean; bing: boolean; yandex: boolean };
  sites: IndexingEngineSite[];
  quota: IndexingQuota;
}

export interface IndexingImportResult {
  dir: string;
  client_secret: "imported" | "unchanged" | "invalid" | "missing";
  client_secret_error?: string;
  bing_added: number;
  bing_existing: number;
  bing_invalid: number;
  yandex: "imported" | "unchanged" | "invalid" | "missing";
}

export interface EngineSitemap {
  id: number;
  project_id: number;
  engine: IndexEngine;
  path: string;
  type: string | null;
  last_submitted: string | null;
  last_downloaded: string | null;
  pending: number;
  errors: number;
  warnings: number;
  url_count: number | null;
  fetched_at: string;
}

export interface EngineIndexStat {
  date: string;
  in_index: number | null;
  excluded: number | null;
  extra: Record<string, unknown>;
}

/** Proje > İndeksleme URL Denetimi özeti. `total`/`indexed`/`not_indexed` tüm denetim kayıtlarıdır (eski/etkin olmayan
 * adresler ve denetlenmeyenler dahil; `not_indexed` = total − indexed). Faz 55: resmî sayı `sitemap`'tir. */
export interface InspectionSummary {
  total: number;
  indexed: number;
  not_indexed: number;
  inspected?: number;
  sitemap?: TrafficSitePages | null;
  sitemap_pages: number;
  sitemap_never_inspected: number;
  breakdown: { verdict: string; coverage: string; source: "pcc" | "gsc-panel"; n: number }[];
  last_inspected_at: string | null;
}

export interface IndexingProjectOverview {
  project_id: number;
  property: string | null;
  own_sitemaps: { id: number; url: string; kind: string | null; status: number | null; url_count: number | null; fetched_at: string | null; source: string }[];
  engine_sitemaps: EngineSitemap[];
  engine_stats: Record<IndexEngine, EngineIndexStat | null>;
  engine_sites: { engine: IndexEngine; site: string; daily_quota: number | null; quota_checked_at: string | null; last_sync_at: string | null; last_error: string | null }[];
  inspection: InspectionSummary | null;
}

export interface UrlInspection {
  project_id: number;
  url: string;
  property: string;
  source: "pcc" | "gsc-panel";
  inspected_at: string | null;
  verdict: string | null;
  coverage_state: string | null;
  indexing_state: string | null;
  robots_state: string | null;
  page_fetch_state: string | null;
  last_crawl_time: string | null;
  google_canonical: string | null;
  user_canonical: string | null;
  legacy_requested_at: string | null;
  legacy_new: number;
  legacy_in_sitemap: number;
}

export type IndexBatchStatus = "pending_approval" | "approved" | "rejected" | "running" | "done" | "failed";
export type IndexItemResult = "gonderildi" | "dizinde" | "kota" | "reddedildi" | "hata" | "yetki" | "kuyrukta" | "atlandi";

export interface IndexBatchItem {
  id: number;
  batch_id: number;
  project_id: number;
  project_name: string | null;
  site: string;
  url: string;
  position: number;
  reason_tr: string | null;
  result: IndexItemResult | null;
  result_tr: string | null;
  message: string | null;
  at: string | null;
}

export interface IndexBatch {
  id: number;
  engine: IndexEngine;
  engine_tr: string;
  project_id: number | null;
  project_name: string | null;
  status: IndexBatchStatus;
  status_tr: string;
  created_at: string;
  created_by: string;
  decided_at: string | null;
  decided_by: string | null;
  note_tr: string | null;
  job_id: number | null;
  started_at: string | null;
  finished_at: string | null;
  url_count: number;
  sent_count: number;
  target: number | null;
  summary: { warnings?: string[]; results?: Partial<Record<IndexItemResult, number>>; note_tr?: string };
  error_tr: string | null;
  n_sent?: number;
  n_indexed?: number;
  n_failed?: number;
  items?: IndexBatchItem[];
}

// --- Sitemap Merkezi (Faz 19b) ---------------------------------------------------------------------

export type SitemapSeverity = "critical" | "high" | "medium" | "low" | "info";
export type SitemapEngineState = "blocked" | "not_synced" | "error" | "missing" | "ok";

export type SitemapActionDo =
  | { type: "submit"; engines: IndexEngine[]; urls: string[]; force: boolean }
  | { type: "refresh" }
  | { type: "sync"; engines: IndexEngine[] }
  | { type: "connect"; engine: IndexEngine };

export interface SitemapAction {
  code: string;
  severity: SitemapSeverity;
  engine: IndexEngine | null;
  engine_tr: string | null;
  sitemap_url: string | null;
  title_tr: string;
  detail_tr: string | null;
  fix: "auto" | "manual";
  action: SitemapActionDo | null;
}

export interface SitemapRequirement {
  ok: boolean;
  code: string;
  engine: IndexEngine;
  engine_tr: string;
  site: string | null;
  sites?: string[];
  text_tr: string | null;
  action: SitemapActionDo | null;
  last_sync_at: string | null;
  last_error: string | null;
}

export interface OwnSitemap {
  id: number;
  url: string;
  parent_id: number | null;
  parent_url: string | null;
  kind: "index" | "urlset" | null;
  source: string;
  fetched_at: string | null;
  status: number | null;
  url_count: number | null;
  lastmod: string | null;
  children: number;
  error_count: number;
  warning_count: number;
  issues: string[];
  readable: boolean;
  own_host: boolean;
}

export interface EngineSitemapCell {
  path: string;
  type: string | null;
  last_submitted: string | null;
  last_downloaded: string | null;
  pending: boolean;
  errors: number | null;
  warnings: number | null;
  url_count: number | null;
  fetched_at: string | null;
  read_age_days: number | null;
}

export interface SitemapComparisonRow {
  url: string;
  key: string;
  on_site: OwnSitemap | null;
  in_robots: boolean;
  submit_candidate: boolean;
  engines: Record<IndexEngine, EngineSitemapCell | null>;
  variants: string[];
}

export interface SitemapComparison {
  project_id: number;
  rows: SitemapComparisonRow[];
  robots: { read: boolean; ok: boolean; sitemaps: string[]; fetched_at: string | null };
  requirements: Record<IndexEngine, SitemapRequirement>;
  engine_stats: Record<IndexEngine, { date: string; in_index: number | null; excluded: number | null } | null>;
  own_last_read_at: string | null;
  actions: SitemapAction[];
}

export interface SitemapOverviewRow {
  project_id: number;
  project_name: string;
  own_count: number;
  own_broken: number;
  candidates: number;
  robots_has_sitemap: boolean;
  own_last_read_at: string | null;
  engines: Record<IndexEngine, { state: SitemapEngineState; registered: number; missing: number; errors: number; reason_tr: string | null }>;
  actions: Record<SitemapSeverity, number>;
  action_count: number;
}

export interface SitemapOverview {
  projects: SitemapOverviewRow[];
  totals: Record<SitemapSeverity, number>;
}

export interface SitemapSubmitArgs {
  project_id: number | null;
  engines: IndexEngine[];
  force?: boolean;
  urls?: string[] | null;
}

export interface SitemapPlanItem {
  project_id: number;
  project_name: string;
  engine: IndexEngine;
  engine_tr: string;
  site: string;
  sitemap_url: string;
  will_send: boolean;
  reason_tr: string;
}

export interface SitemapPlan {
  items: SitemapPlanItem[];
  blockers: { project_id: number; project_name: string; engine: IndexEngine | null; text_tr: string }[];
  engines: IndexEngine[];
  force: boolean;
  send_count: number;
  skip_count: number;
}

export type SitemapRunStatus = "queued" | "running" | "done" | "failed";
export type SitemapItemStatus = "pending" | "submitted" | "failed" | "skipped";

export interface SitemapSubmitItem {
  id: number;
  run_id: number;
  project_id: number;
  project_name: string | null;
  engine: IndexEngine;
  engine_tr: string;
  site: string;
  sitemap_url: string;
  reason_tr: string | null;
  status: SitemapItemStatus;
  status_tr: string;
  message: string | null;
  at: string | null;
}

export interface SitemapSubmitRun {
  id: number;
  project_id: number | null;
  project_name: string | null;
  engines: IndexEngine[];
  force: boolean;
  status: SitemapRunStatus;
  status_tr: string;
  created_at: string;
  created_by: string;
  job_id: number | null;
  started_at: string | null;
  finished_at: string | null;
  item_count: number;
  summary: { results?: Partial<Record<SitemapItemStatus, number>>; refresh_errors?: unknown };
  error_tr: string | null;
  items: SitemapSubmitItem[];
}

// --- İndeksleme Etkinlik paneli (Faz 19c) -------------------------------------------------------------
export interface ActivityBlocker {
  id: number;
  kind: string;
  title_tr: string;
  status: JobStatus;
  project_name: string | null;
  progress: number | null;
  progress_text: string | null;
}

export interface ActivityJob extends Job {
  resource_key: string | null;
  resource_tr: string | null;
  project_name: string | null;
  summary_tr: string | null;
  hint_tr: string | null;
  wait: { position: number; ahead: number; reason_tr: string; blockers: ActivityBlocker[] } | null;
  /** Bitti ama sonucu sorunlu (hata, durma, başarısız gönderim). */
  problems: boolean;
}

export interface IndexingActivity {
  active: ActivityJob[];
  recent: ActivityJob[];
  online: boolean;
  server_time: string;
}

export interface IndexingSiteRow {
  project_id: number;
  project_name: string;
  has_gsc: boolean;
  sitemap_pages: number;
  /** Tüm denetim kayıtları (eski/etkin olmayan adresler dahil). */
  inspection: { total: number; indexed: number; last_at: string | null } | null;
  /** Faz 55: resmî sayı — sitemap'teki sayfalar · URL Denetimi. */
  sitemap_inspection?: TrafficSitePages | null;
  engines: Record<IndexEngine, { date: string; in_index: number | null; excluded: number | null } | null>;
  pending_batches: number;
  last_activity_at: string | null;
}

// --- Kontrol Takvimi ------------------------------------------------------------------------------
export type CalendarKind = "olcum" | "uygulama" | "kontrol" | "hatirlatma";
export type CalendarStatus = "bekliyor" | "yapildi" | "iptal";
export type CalendarGroup = "overdue" | "today" | "week" | "later" | "conditional" | "closed";

export interface CalendarItem {
  id: number;
  project_id: number | null;
  project_name: string | null;
  source: "file" | "pcc";
  ext_id: string;
  title: string;
  description: string | null;
  kind: CalendarKind;
  due_date: string | null;
  deadline: string | null;
  condition: string | null;
  deps: string[];
  file_status: CalendarStatus | null;
  file_added: string | null;
  file_closed: string | null;
  result: string | null;
  source_path: string | null;
  in_file: boolean;
  override_status: "yapildi" | "iptal" | null;
  override_due: string | null;
  override_note: string | null;
  override_at: string | null;
  created_at: string;
  updated_at: string;
  status: CalendarStatus;
  /** "claude": Claude [SONUÇ] satırında "yapıldı" dedi; dosyadaki kapanış push'tan sonra görünür (Faz 77). */
  closed_by: "file" | "pcc" | "claude" | null;
  due: string | null;
  late: boolean;
  group: CalendarGroup;
  /** Faz 51b: Claude maddeyi nasıl yapar — kod işi, canlı kontrol ya da Claude işi değil; karar kaynağı dosyadaki
   * "claude"/"kod" alanı, PCC'deki düzeltme ya da başlıktan tahmin. */
  mode: CalendarMode;
  mode_source: "file" | "pcc" | "guess";
  prompt_hint: string | null;
  /** Zamanı gelmiş, açık, projeye bağlı kod işi ya da canlı kontrol: "Görevi yap" gösterilir. */
  claude_ready: boolean;
  claude_run: { id: number; status: ClaudeFixRunStatus; review_state: ClaudeFixReviewState } | null;
  /** Faz 77: Claude'un bu maddeye son kararı ([SONUÇ] satırı); dosyada tarih değiştiyse null. */
  claude_verdict: CalendarClaudeVerdict | null;
  claude_note: string | null;
  /** Bitmeyen maddenin Claude'a yeniden gönderileceği gün (madde o güne kayar). */
  claude_next: string | null;
  claude_at: string | null;
  /** Claude "kullanıcı işi" dedi: toplu başlatma göndermez ("Görevi yap" ile tek tek denenebilir). */
  claude_waiting: boolean;
  /** Faz 86: maddeyi kim yapar (Senin işlerin / Claude'un işleri / Ölçümler). Eski çekirdek göndermez:
   * `calendar.ts` `ownerOf` aynı kuralla hesaplar. */
  owner?: CalendarOwner;
  /** Faz 86: dosyadaki "kullanici_adimi" — kullanıcının yapacağı işin sade, tek cümlelik anlatımı. */
  user_step?: string | null;
}

export type CalendarOwner = "kullanici" | "claude" | "olcum";

export type CalendarClaudeVerdict = "yapildi" | "bekliyor" | "kullanici" | "sorun" | "yapilamadi";

export type CalendarMode = "kod" | "kontrol" | "panel" | "yok";

export interface CalendarSource {
  project_id: number;
  project_name: string;
  path: string;
  status: "ok" | "missing" | "error";
  errors: string[];
  item_count: number;
  scanned_at: string;
}

export interface CalendarCounts {
  overdue: number;
  today: number;
  week: number;
  conditional: number;
}

export interface CalendarList {
  today: string;
  items: CalendarItem[];
  sources: CalendarSource[];
  counts: CalendarCounts;
}

export interface CalendarSummary {
  today: string;
  counts: CalendarCounts;
  due: CalendarItem[];
}

export interface CalendarItemInput {
  title: string;
  description?: string | null;
  kind: CalendarKind;
  project_id?: number | null;
  due_date?: string | null;
  deadline?: string | null;
  condition?: string | null;
}

// --- Faz 29: Trafik (gsc-panel panelinin ve widget'ının karşılığı; bkz. core/src/pcc/gsc/panel.py) -------------

export type TrafficEngine = "google" | "bing" | "yandex";
export type TrafficEngineFilter = "all" | TrafficEngine;
export type TrafficDimension = "query" | "page";
export type TrafficScope = "day" | "period";
/** Faz 88: karşılaştırma dönemi — hemen önceki aynı uzunluk ya da geçen yılın aynı haftaları (364 gün önce). */
export type TrafficCompare = "prev" | "yoy";
type PerEngine<T> = Partial<Record<TrafficEngine, T>>;

/** Pozisyon yalnız pozisyonu bilinen gösterimlerle ağırlıklıdır (Bing/Yandex günlük pozisyon vermez → null). */
export interface TrafficAgg {
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
  position_impressions: number;
}

export interface TrafficDayPair {
  clicks: number;
  impressions: number;
  prev_clicks: number;
  prev_impressions: number;
}

export interface TrafficLastDay extends TrafficDayPair {
  date: string;
  /** Kayıtlı geçmişin en yüksek günü mü (★). */
  record_clicks: boolean;
  record_impressions: boolean;
}

export interface TrafficWindow {
  start: string;
  end: string;
  prev_start: string;
  prev_end: string;
}

export interface TrafficSitemapSummary {
  count: number;
  submitted: number;
  errors: number;
  warnings: number;
  last_downloaded: string | null;
  newest_days: number | null;
  stale: number;
  duplicate: number;
}

/** Google URL Denetimi sayıları (yalnız etkin adresler). Kapsam (Faz 55): "bilinen adresler" — sitemap'teki
 * sayfalar + trafik alan ve gsc-panel listesindeki adresler. */
export interface TrafficInspection {
  total: number;
  inspected: number;
  indexed: number;
  added7: number;
  dropped7: number;
  unknown: number;
  last_inspected_at?: string | null;
}

/** Faz 30 — sitenin sayfaları ("X sayfada Y dizinde"): sitemap'teki sayfalar (PCC taraması; yoksa gsc-panel'in
 * sitemap listesi) ve bunların Google URL Denetimi durumu. Faz 55: tek sayı gereken yerde "resmî" sayı budur. */
export interface TrafficSitePages {
  total: number;
  inspected: number;
  indexed: number;
  /** Google'ın bilmediği (denetlenmiş, keşfedilmemiş) sayfalar; eski sunucuda gelmez. */
  unknown?: number;
  last_inspected_at?: string | null;
  source: "pcc" | "gsc-panel";
}

/** Motorun kendi dizin sayıları (Search Console raporu / Bing / Yandex); 7 günlük değişim yoksa null. */
export interface TrafficEngineReport {
  engine: TrafficEngine;
  date: string;
  fetched_at: string;
  in_index: number | null;
  excluded: number | null;
  /** Motorun ek sayıları (Bing: crawled/crawl_errors/…, Yandex: sqi/daily_quota); genel bakış listesinde gelmez. */
  extra?: Record<string, unknown>;
  source: string;
  reasons: { reason: string; source?: string; count: number }[];
  report_date: string | null;
  /** Rapor tarihi REPORT_STALE_DAYS'ten eskiyse true (Faz 34) — arayüz "güncel değil" rozeti gösterir. */
  stale?: boolean;
  in_index_7: number | null;
  excluded_7: number | null;
  history?: { date: string; in_index: number | null; excluded: number | null }[];
}

export interface TrafficWarning {
  level: "critical" | "serious" | "warning";
  code: string;
  engine: TrafficEngine;
  text: string;
}

export interface TrafficSiteEngine {
  site_id: string;
  current: TrafficAgg;
  previous: TrafficAgg;
  last_day: TrafficDayPair;
  series: number[];
  last_date: string | null;
  last_sync_at: string | null;
  last_error: string | null;
  pages_with_impressions: number | null;
  sitemap: TrafficSitemapSummary | null;
  report: TrafficEngineReport | null;
}

export interface TrafficSite {
  project_id: number;
  name: string;
  domain: string | null;
  property: string | null;
  kind: "domain" | "prefix" | "engine";
  engines: PerEngine<TrafficSiteEngine>;
  current: TrafficAgg;
  previous: TrafficAgg;
  series: number[];
  impressions_series: number[];
  last_day: TrafficLastDay;
  pages_with_impressions: number | null;
  sitemap: TrafficSitemapSummary | null;
  index: TrafficInspection | null;
  /** Sitemap'te sayfa yoksa (taranmadı, gsc-panel listesi de yok) null — 0 değil. */
  site_pages: TrafficSitePages | null;
  last_sync_at: string | null;
  warnings: TrafficWarning[];
  /** Chrome'da bu mülke erişen /u/N hesabı (bilinmiyorsa null: ayardaki hesap kullanılır). */
  account_no: number | null;
}

export interface TrafficCommon {
  engine: TrafficEngineFilter;
  engines: TrafficEngine[];
  available_engines: TrafficEngine[];
  engine_info: PerEngine<{ name: string; last_date: string | null; sites: number; behind: boolean }>;
  last_sync_at: string | null;
  last_inspection_at: string | null;
  google_account: number;
}

export interface TrafficTotal {
  current: TrafficAgg;
  previous: TrafficAgg;
  series: number[];
  impressions_series: number[];
  engines: PerEngine<{ current: TrafficAgg; previous: TrafficAgg; series: number[] }>;
  last_day: TrafficLastDay;
}

export type TrafficOverview =
  | (TrafficCommon & { empty: true; site_count: number })
  | (TrafficCommon & { empty: false; site_count: number; window: TrafficWindow; dates: string[]; total: TrafficTotal; sites: TrafficSite[] });

export interface TrafficSitemapRow {
  id: number;
  project_id: number;
  engine: TrafficEngine;
  path: string;
  type: string | null;
  last_submitted: string | null;
  last_downloaded: string | null;
  pending: number;
  errors: number;
  warnings: number;
  url_count: number | null;
  fetched_at: string;
  class: "main" | "stale" | "duplicate";
}

export interface TrafficNotIndexedUrl {
  url: string;
  coverage_state: string | null;
  verdict: string | null;
  last_crawl_time: string | null;
  inspected_at: string | null;
  dropped_at: string | null;
  robots_state: string | null;
  page_fetch_state: string | null;
  google_canonical: string | null;
  user_canonical: string | null;
  legacy_in_sitemap: number | null;
  source: string | null;
}

export interface TrafficGoogleIndex {
  summary: TrafficInspection | null;
  distribution: { coverage: string | null; verdict: string | null; n: number }[];
  not_indexed: TrafficNotIndexedUrl[];
  history: { date: string; indexed: number | null; inspected: number | null; total: number | null; source: string }[];
  report: TrafficEngineReport | null;
  daily_limit: number;
  today_inspected: number;
  last_inspected_at: string | null;
}

export interface TrafficDailySet {
  clicks: number[];
  impressions: number[];
  ctr: (number | null)[];
  position: (number | null)[];
}

interface TrafficSiteBase extends TrafficCommon {
  project_id: number;
  name: string;
  domain: string | null;
}

/** Motor okunmadıysa yalnız `{ engine }` döner (kural 6: sıfır değil, "henüz okunmadı"). */
export type TrafficEngineIndex = Partial<TrafficEngineReport> & { engine: TrafficEngine };

// ---- Faz 33: site ayrıntısı — segmentler, sorunlu sayfalar, olaylar/deploy ----------------------------------------

// ---- Faz 70: ana sayfa dünya haritası — bütün projelerin Google ülke kırılımı --------------------------------------

export interface TrafficCountryProject {
  project_id: number;
  name: string;
  clicks: number;
}

export interface TrafficCountryRow {
  /** ISO 3166-1 alpha-3, küçük harf (Search Console). */
  code: string;
  clicks: number;
  impressions: number;
  prev_clicks: number;
  projects: TrafficCountryProject[];
}

export type TrafficCountries =
  | { empty: true; reason: "google-only" | "no-google" | "no-data" }
  | {
      empty: false;
      window: { start: string; end: string; prev_start: string; prev_end: string };
      total_clicks: number;
      country_count: number;
      countries: TrafficCountryRow[];
      projects: TrafficCountryProject[];
    };

export interface TrafficDimRow {
  value: string;
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
  prev_clicks: number;
  prev_impressions: number;
}

export type TrafficSegments =
  | { empty: true }
  | {
      empty: false;
      window: TrafficWindow;
      coverage: { first_date: string | null; last_date: string | null; days_requested: number; days_with_data: number };
      device: { rows: TrafficDimRow[] };
      country: { rows: TrafficDimRow[] };
      appearance: { rows: TrafficDimRow[] };
    };

export type TrafficIssueSeverity = "critical" | "warning" | "info";

export interface TrafficIssueRow {
  page: string;
  page_id: number | null;
  severity: TrafficIssueSeverity;
  reason: string;
  clicks: number;
  impressions: number;
}

export interface TrafficIssues {
  empty: boolean;
  rows: TrafficIssueRow[];
  counts: Record<TrafficIssueSeverity, number>;
}

export interface TrafficCommit {
  sha: string;
  committed_at: string;
  author: string;
  subject: string;
}

export interface TrafficDeployImpact {
  sha: string;
  date: string;
  before: TrafficAgg;
  after: TrafficAgg | null;
  pending: boolean;
}

export interface TrafficTimelineNotification {
  id: number;
  ts: string;
  kind: string;
  severity: string;
  title_tr: string;
}

export interface TrafficTimeline {
  commits: TrafficCommit[];
  page_change_counts: Record<string, number>;
  notifications: TrafficTimelineNotification[];
  deploy_impact: TrafficDeployImpact[];
}

export type TrafficSiteDetail =
  | (TrafficSiteBase & { empty: true })
  | (TrafficSiteBase & {
      empty: false;
      compare?: TrafficCompare;
      property: string | null;
      site_ids: PerEngine<string>;
      window: TrafficWindow;
      /** Faz 88: motor başına iki dönemde verisi olan gün sayısı (verisi olmayan gün 0 sayılmaz). */
      coverage?: PerEngine<{ days: number; current: number; previous: number }>;
      daily: {
        dates: string[];
        prev_dates: string[];
        current: TrafficDailySet;
        previous: TrafficDailySet;
        engines: PerEngine<{ clicks: number[]; impressions: number[] }>;
        prev_engines?: PerEngine<{ clicks: number[]; impressions: number[] }>;
      };
      summary: TrafficSite;
      sitemaps: TrafficSitemapRow[];
      engine_index: PerEngine<TrafficEngineIndex>;
      index: TrafficGoogleIndex | null;
      account_no: number | null;
    });

export interface TrafficTopItem {
  key: string;
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
  prev_clicks: number;
  prev_position: number | null;
  engines: PerEngine<number>;
}

export type TrafficTop =
  | { empty: true; dimension: TrafficDimension }
  | {
      empty: false;
      dimension: TrafficDimension;
      window: TrafficWindow;
      items: TrafficTopItem[];
      error: string | null;
      unsupported: PerEngine<string>;
      fetched_at: string;
    };

export interface TrafficChangeRow {
  key: string;
  clicks: number;
  prev_clicks: number;
  impressions: number;
  prev_impressions: number;
  position: number | null;
  prev_position: number | null;
}

export interface TrafficChangeList {
  down: TrafficChangeRow[];
  up: TrafficChangeRow[];
  breakdown_current: number;
  breakdown_previous: number;
}

export type TrafficChanges =
  | { empty: true; dimension: TrafficDimension; scope: TrafficScope }
  | {
      empty: false;
      dimension: TrafficDimension;
      scope: TrafficScope;
      window: TrafficWindow;
      metrics: { clicks: TrafficChangeList; impressions: TrafficChangeList } | null;
      row_counts: { current: number; previous: number; total: number };
      truncated: boolean;
      error: string | null;
      unsupported: PerEngine<string>;
      engines: TrafficEngine[];
      fetched_at: string;
      site_total: { current: { clicks: number; impressions: number }; previous: { clicks: number; impressions: number } };
    };

/** Faz 88: aynı sorguda gösterim alan birden çok sayfa (yalnız Google). */
export interface TrafficCannibalPage {
  page: string;
  clicks: number;
  impressions: number;
  position: number | null;
  share: number;
}

export interface TrafficCannibalItem {
  query: string;
  clicks: number;
  impressions: number;
  page_count: number;
  top_share: number;
  pages: TrafficCannibalPage[];
}

export type TrafficCannibalization =
  | { empty: true; reason: "no_google" | "no_data" }
  | {
      empty: false;
      window: { start: string; end: string };
      query_count: number;
      items: TrafficCannibalItem[];
      truncated: boolean;
      error: string | null;
      fetched_at: string;
    };

/** Faz 88: URL deseni grubu — ana sayfa, tek seviyeli sayfalar ya da ilk klasör (dil öneki dahil). */
export interface TrafficPageGroup {
  kind: "home" | "root" | "folder";
  path: string;
  clicks: number;
  impressions: number;
  ctr: number | null;
  position: number | null;
  pages: number;
  prev_clicks: number;
  prev_impressions: number;
}

export type TrafficPageGroups =
  | { empty: true }
  | {
      empty: false;
      compare: TrafficCompare;
      window: TrafficWindow;
      engines: TrafficEngine[];
      group_count: number;
      items: TrafficPageGroup[];
      error: string | null;
      unsupported: PerEngine<string>;
      fetched_at: string;
    };

export interface TrafficIndexSite {
  project_id: number;
  name: string;
  domain: string | null;
  engines: TrafficEngine[];
  site_ids: PerEngine<string>;
  total: number;
  inspected: number;
  indexed: number;
  not_indexed: number;
  unknown: number;
  pending: number;
  added7: number;
  dropped7: number;
  reasons: { coverage: string | null; n: number }[];
  today_inspected: number;
  days_left: number;
  reports: PerEngine<TrafficEngineReport>;
  /** Faz 55: bilinen adreslerin son URL Denetimi anı. */
  last_inspected_at?: string | null;
  /** Faz 55: resmî sayı (sitemap'teki sayfalar · URL Denetimi); ölçülmediyse null. */
  site_pages?: TrafficSitePages | null;
}

/** Faz 55: resmî dizin sayısının (sitemap'teki sayfalar · URL Denetimi) siteler toplamı. */
export interface TrafficSitemapTotals {
  total: number;
  inspected: number;
  indexed: number;
  unknown: number;
  sites: number;
  last_inspected_at: string | null;
}

export interface TrafficBatchSummary {
  engine: TrafficEngine;
  id: number;
  status: string;
  created_at: string;
  finished_at: string | null;
  sent_count: number;
  url_count: number;
  error_tr: string | null;
  created_by: string;
}

export interface TrafficSubmitEngine {
  limit: number;
  used: number;
  /** Google: hesap geneli kalan hak (Bing/Yandex'te yok). */
  remaining?: number;
  /** Bekleyen aday sayısı; hesaplanmadıysa null. */
  pending: number | null;
  sites?: number;
  last_batch: TrafficBatchSummary | null;
}

export interface TrafficIndexOverview {
  engine: TrafficEngineFilter;
  engines: TrafficEngine[];
  sites: TrafficIndexSite[];
  totals: {
    total: number;
    inspected: number;
    indexed: number;
    not_indexed: number;
    unknown: number;
    pending: number;
    added7: number;
    dropped7: number;
    last_inspected_at?: string | null;
  };
  sitemap_totals?: TrafficSitemapTotals | null;
  engine_totals: PerEngine<{
    in_index: number;
    excluded: number | null;
    read: number;
    sites: number;
    in_index_7: number | null;
    excluded_7: number | null;
    last_read_at?: string | null;
    oldest_date?: string | null;
  }>;
  daily_limit: number;
  google_account: number;
  submit: { auto_approve: boolean; google: TrafficSubmitEngine; bing?: TrafficSubmitEngine; yandex?: TrafficSubmitEngine };
}

export interface TrafficEvent {
  id: number;
  ts: string;
  project_id: number | null;
  project_name: string | null;
  kind: string;
  severity: NotificationItem["severity"];
  title_tr: string;
  body_tr: string | null;
  read_at: string | null;
  engine: TrafficEngine | null;
  /** gsc-panel'den aktarılan eski olay. */
  imported: boolean;
}

export interface TrafficArrival {
  id: number;
  engine: TrafficEngine;
  date: string;
  previous_date: string | null;
  detected_at: string;
  previous_check_at: string | null;
  source: "pcc" | "gsc-panel";
}

export interface TrafficArrivals {
  items: TrafficArrival[];
  checked_at: Record<TrafficEngine, string | null>;
  wait_hours: number;
}

export interface TrafficJobsResult {
  jobs: { kind: string; job_id: number; created: boolean }[];
  queued: number;
}

// --- Faz 56: SEO Çalışmaları ------------------------------------------------------------------------
export type SeoWorkStatus = "yapilmadi" | "planlandi" | "suruyor" | "yapildi" | "gerekmez";
export type SeoWorkCategory = "backlink" | "teknik" | "icerik" | "yapisal_veri" | "hiz" | "yerel" | "geo" | "diger";

export interface SeoWorkCounts extends Record<SeoWorkStatus, number> {
  /** Çizelgedeki (görünen, arşivlenmemiş) proje sayısı. */
  total: number;
  /** "Gerekmez" denenler hariç: çalışmanın yapılması gereken proje sayısı. */
  applicable: number;
}

export interface SeoWork {
  id: number;
  title: string;
  category: SeoWorkCategory;
  category_tr: string;
  description: string | null;
  reference: string | null;
  sort_order: number;
  archived_at: string | null;
  archived_by: string | null;
  created_at: string;
  created_by: string | null;
  updated_at: string;
  updated_by: string | null;
  counts?: SeoWorkCounts;
}

// Faz 56b: yayın yerleri — çalışmanın bağlantısının durduğu dış sayfalar.
export type SeoWorkLinkKind = "yazi" | "profil" | "baglanti_sayfasi" | "belge" | "tanitim" | "forum" | "dizin" | "diger";
export type SeoWorkLinkStatus = "yayinda" | "dogrulandi" | "sorunlu" | "kaldirildi";
export type SeoWorkLinkRel = "takipli" | "takipsiz" | "bilinmiyor";

export interface SeoWorkLinkInput {
  url: string;
  platform: string | null;
  kind: SeoWorkLinkKind;
  title: string | null;
  target_url: string | null;
  anchor: string | null;
  rel: SeoWorkLinkRel;
  status: SeoWorkLinkStatus;
  published_on: string | null;
  verified_on: string | null;
  note: string | null;
}

export interface SeoWorkLink extends SeoWorkLinkInput {
  id: number;
  work_id: number;
  project_id: number;
  host: string;
  source: "elle" | "backlink_bot" | "web_arama";
  kind_tr: string;
  status_tr: string;
  rel_tr: string;
  source_tr: string;
  created_at: string;
  created_by: string | null;
  updated_at: string;
  updated_by: string | null;
}

export interface SeoWorkLinkCount {
  work_id: number;
  project_id: number;
  /** Kaldırılanlar hariç yayın yeri sayısı. */
  active: number;
  followed: number;
  verified: number;
}

export interface SeoWorkImportResult {
  new: number;
  updated: number;
  unchanged: number;
  skipped: number;
  problems: string[];
  sample: string[];
  applied: boolean;
}

export interface SeoWorkProject {
  id: number;
  slug: string;
  name: string;
  status: string;
  primary_domain: string | null;
}

export interface SeoWorkCell {
  work_id: number;
  project_id: number;
  status: SeoWorkStatus;
  status_tr: string;
  work_date: string | null;
  note: string | null;
  evidence: string | null;
  updated_at: string;
  updated_by: string | null;
}

export interface SeoWorkBoard {
  works: (SeoWork & { counts: SeoWorkCounts; links: { active: number; hosts: number } })[];
  projects: SeoWorkProject[];
  cells: SeoWorkCell[];
  link_counts: SeoWorkLinkCount[];
}

export interface SeoWorkHistoryRow {
  id: number;
  project_id: number | null;
  project_name: string | null;
  from_status: SeoWorkStatus | null;
  to_status: SeoWorkStatus | null;
  from_status_tr: string | null;
  to_status_tr: string | null;
  work_date: string | null;
  note: string | null;
  actor: string | null;
  created_at: string;
}

export interface SeoWorkDetail {
  work: SeoWork & { counts: SeoWorkCounts };
  projects: SeoWorkProject[];
  cells: SeoWorkCell[];
  history: SeoWorkHistoryRow[];
  links: SeoWorkLink[];
}

export interface ProjectSeoWork {
  id: number;
  title: string;
  category: SeoWorkCategory;
  category_tr: string;
  status: SeoWorkStatus;
  status_tr: string;
  work_date: string | null;
  note: string | null;
  evidence: string | null;
  updated_at: string | null;
  updated_by: string | null;
  link_count: number;
}

// --- Faz 59: Gelen Mesajlar ------------------------------------------------------------------------
export type InboxKind = "iletisim" | "talep" | "basvuru" | "kurban" | "bildirim" | "diger";
export type InboxStatus = "yeni" | "okundu" | "yanitlandi" | "kapandi" | "spam";

export interface InboxProject {
  id: number;
  slug: string;
  name: string;
  primary_domain: string | null;
  endpoint_url: string | null;
  default_url: string | null;
  connected: boolean;
  enabled: boolean;
  last_run_at: string | null;
  last_ok_at: string | null;
  last_error: string | null;
  last_new: number | null;
  skipped_total: number | null;
  source_updated_at: string | null;
  source_updated_by: string | null;
  message_count: number;
  new_count: number;
}

export interface InboxOverview {
  projects: InboxProject[];
  /** `by_status` Faz 66 ile geldi; eski çekirdekte yok (halka "dağılım yok" der). */
  counts: { total: number; new: number; last_day: number; last_week: number; by_status?: Record<InboxStatus, number> };
  kinds: { key: InboxKind; label: string }[];
  statuses: { key: InboxStatus; label: string }[];
}

export interface InboxMessage {
  id: number;
  project_id: number;
  project_name: string;
  project_slug: string;
  remote_id: string;
  kind: InboxKind;
  kind_tr: string;
  form: string | null;
  name: string | null;
  email: string | null;
  phone: string | null;
  subject: string | null;
  body: string | null;
  page: string | null;
  site_status: string | null;
  extra: Record<string, string>;
  received_at: string;
  fetched_at: string;
  status: InboxStatus;
  status_tr: string;
  note: string | null;
  status_at: string | null;
  status_by: string | null;
}

export interface InboxList {
  items: InboxMessage[];
  total: number;
  limit: number;
  offset: number;
}

export interface InboxTestResult {
  ok: boolean;
  message_tr: string;
}

// --- Faz 69: Gündem Radarı ---------------------------------------------------------------------------
export type RadarStatus = "yeni" | "izleniyor" | "yoksayildi" | "yaziliyor" | "taslak" | "yayinda";
export type RadarUrgency = "son_dakika" | "guncel" | "kalici";
export type RadarSourceKind = "rss" | "sitemap" | "page";

export interface RadarRun {
  started_at: string;
  finished_at: string | null;
  ok: boolean | null;
  summary_tr: string | null;
  error_tr: string | null;
}

export interface RadarOverview {
  counts: {
    total: number;
    last_day: number;
    last_week: number;
    unevaluated: number;
    important_week: number;
    open: number;
    by_status: Record<RadarStatus, number>;
    /** Faz 70: listeden kaldırılan konu sayısı (diğer sayılara girmez). */
    dismissed?: number;
    /** Faz 72: "Yeni makale yazılabilir" eşleşmesi olan konu sayısı (eski çekirdekte yok). */
    write_new?: number;
    /** Faz 75: en az bir sitede yazısı yazılmış (taslak/yayında) konu sayısı (eski çekirdekte yok). */
    written?: number;
  };
  runs: { fetch: RadarRun | null; evaluate: RadarRun | null; digest: RadarRun | null };
  sources: { total: number; enabled: number; failing: number };
  projects_enabled: number;
  /** Faz 75: depolardaki `.claude/gundem-radari.json` kayıtlarının son okuması (henüz okunmadıysa null). */
  post_files?: { files: number; linked: number; errors: string[] } | null;
  claude_ready: boolean;
  settings: {
    enabled: boolean;
    fetch_minutes: number;
    evaluate_at: string;
    report_at: string;
    model: string;
    hot_enabled: boolean;
    hot_threshold: number;
  };
  statuses: { key: RadarStatus; label: string }[];
  categories: { key: string; label: string }[];
  urgencies: { key: RadarUrgency; label: string }[];
  default_keywords: string[];
}

export interface RadarMatch {
  topic_id: number;
  project_id: number;
  project_name: string;
  project_slug: string;
  primary_domain: string | null;
  matched: string[];
  fit: number | null;
  action: "yeni" | "guncelle" | null;
  action_tr: string | null;
  angle_tr: string | null;
  title_suggestion: string | null;
  keyword: string | null;
  outline: string[];
  existing_url: string | null;
  existing_title: string | null;
  status: RadarStatus;
  status_tr: string;
  status_at: string | null;
  status_by: string | null;
  note: string | null;
  claude_run_id: number | null;
  post_slug: string | null;
  /** Faz 70: taslağın kapak görseli (yalnız "taslak" durumunda). */
  image_state?: "gerekli" | "eklendi" | "tamam" | null;
  /** Faz 72: güncel değerlendirmeye göre bu sitede yeni makale yazılabilir (eski çekirdekte yok). */
  write_new?: boolean;
  /** Faz 75: bu konu için yazılan/güncellenen yazılar (eski çekirdekte yok). */
  posts?: RadarPost[];
}

/** Faz 75: konuya bağlı yazı ("Makale yazdır", depodaki kayıt ya da elle). */
export interface RadarPost {
  slug: string;
  kind: "yeni" | "guncelleme";
  kind_tr: string;
  source: "claude" | "dosya" | "elle";
  source_tr: string;
  linked_at: string;
  linked_by: string;
  /** Blog Merkezi'nde henüz görünmüyorsa (push edilmedi) null. */
  title: string | null;
  post_status: "draft" | "published" | null;
  url_path: string | null;
  url: string | null;
}

export interface RadarItem {
  id: number;
  url: string;
  title: string;
  summary: string | null;
  published_at: string | null;
  fetched_at: string;
  publisher: string | null;
  source_name: string;
  official: boolean;
}

export interface RadarTopic {
  id: number;
  /** Türkçe başlık (Claude yazdıysa); yoksa haberin özgün başlığı. */
  title: string;
  /** Türkçe başlık özgünden farklıysa özgün (yabancı dildeki) başlık. */
  title_original?: string | null;
  /** Türkçe başlık henüz yokken başlığın geldiği kaynağın dili (tr/en/ar). */
  title_lang?: string | null;
  first_seen_at: string;
  last_seen_at: string;
  item_count: number;
  source_count: number;
  official: boolean;
  eval_state: "bekliyor" | "degerlendirildi" | "hata";
  eval_state_tr: string;
  eval_error: string | null;
  summary_tr: string | null;
  /** Değerlendirilmemiş konuda null (kural 6: düşük sayılmaz). */
  relevance: number | null;
  urgency: RadarUrgency | null;
  urgency_tr: string | null;
  category: string | null;
  category_tr: string | null;
  projects: RadarMatch[];
  /** Faz 72: görünür sitelerden en az birinde yeni makale yazılabilir. */
  write_new?: boolean;
  sources?: string[];
  items?: RadarItem[];
  /** Faz 70: listeden kaldırıldıysa zamanı (silinmez; "Kaldırılanlar" süzgecinde görünür). */
  dismissed_at?: string | null;
  dismissed_by?: string | null;
}

export interface RadarTopicList {
  items: RadarTopic[];
  total: number;
  limit: number;
  offset: number;
}

export interface RadarSource {
  id: number;
  name: string;
  kind: RadarSourceKind;
  kind_tr: string;
  url: string;
  link_prefix: string | null;
  lang: "tr" | "ar" | "en";
  official: boolean;
  filter: "anahtar" | "hepsi";
  filter_tr: string;
  enabled: boolean;
  builtin: string | null;
  note: string | null;
  last_run_at: string | null;
  last_ok_at: string | null;
  last_error: string | null;
  last_seen: number | null;
  last_new: number | null;
  item_count: number;
}

export interface RadarSourceTest {
  ok: boolean;
  error_tr: string | null;
  total: number;
  matching: number;
  items: { title: string; url: string; published_at: string | null; keywords: string[] }[];
}

export interface RadarProject {
  id: number;
  name: string;
  slug: string;
  primary_domain: string | null;
  enabled: boolean;
  custom_keywords: boolean;
  keywords: string[];
  focus_tr: string | null;
  topic_count: number;
  new_count: number;
  updated_at: string | null;
  updated_by: string | null;
}

export interface RadarReportRow {
  day: string;
  created_at: string;
  counts: { topics?: number; important?: number; unevaluated?: number };
}

export interface RadarArticleResult {
  run_id: number | null;
  skipped_tr: string | null;
}

// --- Faz 80: Büyüme Deneyleri ----------------------------------------------------------------------------------------

export type GrowthAction = "snippet" | "content";
export type GrowthState =
  | "hazirlaniyor" | "inceleme" | "push_bekliyor" | "olculuyor" | "izleniyor" | "geri_alma_hazir" | "toparlanma"
  | "kapandi" | "reddedildi" | "iptal";
export type GrowthVerdict = "kazandi" | "notr" | "zararli" | "yetersiz" | "karisik";

export interface GrowthQuery {
  query: string;
  clicks: number;
  impressions: number;
  position: number | null;
  ctr: number | null;
}

export interface GrowthCandidate {
  page_key: string;
  page_url: string;
  post_slug: string;
  post_title: string;
  source_file: string;
  action: GrowthAction;
  clicks: number;
  impressions: number;
  position: number;
  ctr: number;
  expected_ctr: number;
  /** 28 günlük beklenen ek tık — TAHMİN. */
  expected_clicks: number;
  /** Sorgu gösterimlerinin soru kalıplı (yapay zekâ özetine açık) payı, 0–1. */
  question_share?: number;
  win_prob: number;
  score: number;
  live_title: string | null;
  live_description: string | null;
  queries: GrowthQuery[];
  opportunity_count: number;
  autopilot_blocked: boolean;
}

export interface GrowthCandidates {
  period: { start: string; end: string } | null;
  candidates: GrowthCandidate[];
  skipped: Record<string, number>;
  total?: number;
  reason_tr?: string;
}

export interface GrowthTotals {
  clicks: number;
  impressions: number;
  position: number | null;
  ctr: number | null;
  days: number;
}

export interface GrowthCheckpoint {
  day: number;
  final: boolean;
  page_before: GrowthTotals;
  page_after: GrowthTotals;
  site_before: GrowthTotals;
  site_after: GrowthTotals;
  relative_pct: number | null;
  extra_clicks: number | null;
  /** Ana sorgulardaki ortalama sıra (ölçülemezse null). */
  rank_before?: number | null;
  rank_after?: number | null;
  verdict: GrowthVerdict | null;
  reason_tr: string;
}

export interface GrowthRun {
  id: number;
  status: string;
  review_state: string;
  diff_text: string | null;
  changed_files: { path: string; added: number | null; deleted: number | null }[];
  warnings: string[];
  result_tr: string | null;
  error_tr: string | null;
  agent_name: string | null;
}

export interface GrowthExperiment {
  id: number;
  project_id: number;
  project_name?: string;
  page_url: string;
  post_slug: string;
  source_file: string;
  action: GrowthAction;
  action_tr: string;
  origin: "elle" | "otomatik";
  state: GrowthState;
  state_tr: string;
  verdict: GrowthVerdict | null;
  verdict_label_tr: string | null;
  verdict_tr: string | null;
  expected_clicks: number | null;
  win_prob: number | null;
  extra_clicks: number | null;
  relative_pct: number | null;
  warning_tr: string | null;
  note_tr: string | null;
  anchor_date: string | null;
  revert_anchor: string | null;
  revert_reason_tr: string | null;
  created_at: string;
  updated_at: string;
  measure: GrowthCheckpoint[];
  confounders: { kind: string; date: string; title_tr: string }[];
  recovery: { recovered: boolean | null; relative_pct?: number | null }[];
  evidence: { queries?: GrowthQuery[]; live_title?: string | null; live_description?: string | null };
  events?: { at: string; actor: string; event: string; detail_tr: string | null }[];
  claude_run?: GrowthRun | null;
  revert_run?: GrowthRun | null;
}

export interface GrowthLearning {
  action: GrowthAction;
  counts: Record<GrowthVerdict, number>;
  decided: number;
  win_rate: number | null;
  harm_rate: number | null;
  avg_extra_clicks: number | null;
  win_prob: number | null;
  autopilot_blocked: boolean;
}

export interface GrowthOverview {
  counts: Record<GrowthState, number>;
  active: number;
  waiting_user: number;
  decided: number;
  measured_extra_clicks: number | null;
  learning: GrowthLearning[];
}

export interface GrowthSettings {
  project_id: number;
  autopilot: boolean;
  max_active: number;
  actions: GrowthAction[];
  updated_by: string | null;
  updated_at: string | null;
}

export interface GrowthStartResult {
  experiment_id: number | null;
  run_id?: number;
  skipped_tr: string | null;
}

export interface GrowthProjectSetting {
  project_id: number;
  name: string;
  autopilot: boolean;
  max_active: number;
  actions: GrowthAction[];
  active: number;
  published_posts: number;
  /** Yayında yazılardan kaynak dosyası depoda bulunanlar (yalnız bunlar denenebilir). */
  posts_with_file: number;
  eligible: boolean;
  reason_tr: string | null;
}

// --- Faz 83: Kurulum sayfası ------------------------------------------------------------------------------

export type SetupAnalysis = "no_domain" | "not_crawled" | "running" | "done" | "failed";

export interface SetupProject {
  id: number;
  name: string;
  domain: string | null;
  repo: boolean;
  analysis: SetupAnalysis;
  pages: number;
  open_findings: number;
  last_crawl_at: string | null;
}

export interface SetupStatus {
  desktop: boolean;
  projects: SetupProject[];
  rules: StrategySetupStatus;
  /** Sunucu kipinde boş ({}): araçlar kullanıcının bilgisayarındadır, sunucudaki durum gösterilmez. */
  tools: Partial<Record<"claude" | "git" | "ollama" | "chrome", { found: boolean }>>;
  /** Hangi sayfanın gösterecek kaydı var (eski çekirdekte yok). */
  has?: Record<"blog" | "findings" | "review" | "tasks" | "seo" | "indexing", boolean>;
}

export interface SetupFolderInfo {
  path: string;
  folder: string;
  name: string;
  is_git: boolean;
  remote_url: string | null;
  branch: string | null;
  dirty: number;
  stack: string | null;
  domains: { host: string; hits: number; exists_in: number | null }[];
  suggested_domain: string | null;
}

export interface SetupAddResult {
  project_id: number;
  slug: string;
  name: string;
  job_id: number | null;
  crawl_started: boolean;
  git: boolean;
  notes_tr: string[];
}

/** Yapay zekâ ile kurulum (pcc/setup_assistant.py). */
export type SetupPurpose = "site" | "blog" | "mobil" | "gelistirme" | "hepsi";

export interface SetupAssistantSession {
  id: string;
  tool: string;
  label: string;
  state: "running" | "exited";
}

export interface SetupAssistantStatus {
  desktop: boolean;
  folders_allowed: boolean;
  can_start: boolean;
  /** Sohbet neden açılamıyor. */
  reason_tr: string | null;
  /** `auto_start`: araç ilk iletiyi açılışta alır; değilse kullanıcı `first_message`ı kendisi yapıştırır. */
  tools: { id: string; label: string; available: boolean; hint: string | null; auto_start: boolean }[];
  session: SetupAssistantSession | null;
  first_message: string;
  purposes: SetupPurpose[];
  max_projects: number;
}

export interface SetupPlanProject {
  name: string;
  domain: string | null;
  folder: string | null;
  first_crawl: boolean;
  state: "new" | "exists" | "problem";
  will_crawl: boolean;
  project_id: number | null;
  project_name: string | null;
  problem_tr: string | null;
  notes_tr: string[];
}

export interface SetupPlanView {
  state: "none" | "invalid" | "ready";
  source: "file" | "text";
  written_at: string | null;
  errors: { path: string; message: string }[];
  /** Onaylanan plan ile uygulanan planın aynı olduğunu gösterir. */
  digest: string | null;
  plan: {
    purposes: SetupPurpose[];
    notes: string;
    counts: { new: number; exists: number; problem: number };
    projects: SetupPlanProject[];
  } | null;
}

export interface SetupApplyRow {
  name: string;
  domain: string | null;
  folder: string | null;
  state: "created" | "exists" | "failed";
  project_id: number | null;
  slug: string | null;
  crawl_started: boolean;
  job_id: number | null;
  notes_tr: string[];
  error_tr: string | null;
}

export interface SetupApplyResult {
  digest: string;
  purposes: SetupPurpose[];
  results: SetupApplyRow[];
  counts: { created: number; exists: number; failed: number; crawls: number };
}
