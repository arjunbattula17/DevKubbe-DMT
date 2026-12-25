// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** TanStack Query kancaları. Olay akışı (core.tsx) ilgili anahtarları geçersiz kılar. */
import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { tr } from "@/i18n/tr";
import { toast } from "@/lib/toast";
import { useCore } from "./core";
import { ApiError, del, get, getText, patch, post, put } from "./client";
import type {
  BlogAdapter,
  BlogOverviewRow,
  BlogPostDetail,
  BlogPostsResponse,
  BlogPublishResult,
  BlogRefreshResult,
  BlogStrategyDetail,
  BlogStrategyRow,
  CalendarItem,
  CalendarItemInput,
  CalendarAuto,
  CalendarList,
  CalendarStatus,
  CalendarSummary,
  AiModels,
  AppDetail,
  AppMetrics,
  AppReviews,
  AppsOverview,
  AppStoreAccount,
  AppStoreListing,
  AppStorePlatform,
  AppSummary,
  RemoteApp,
  Assignment,
  AuditActor,
  AuditEntry,
  AuditVerify,
  Backup,
  ChangeDetail,
  ChangeKind,
  ChangeSummary,
  ClaudeApproval,
  ClaudeApprovalDecision,
  ClaudeFixRun,
  ClaudeFixRunListItem,
  ClaudeFixStartResult,
  CalendarRunAllResult,
  CalendarMode,
  ClaudeKillSwitch,
  ClaudePackageResponse,
  ClusterTaskPreview,
  CommitDetail,
  CoolifyOverview,
  CoolifyServer,
  CrawlOverview,
  OverviewArea,
  OverviewResponse,
  OverviewScanResult,
  ReadinessResponse,
  StrategyQuickSetupResult,
  HostingConnection,
  HostingDomains,
  HostingKind,
  SetupAddResult,
  SetupFolderInfo,
  SetupStatus,
  StrategySetupStatus,
  CrawlRun,
  CrawlRunDetail,
  Credential,
  DashboardOverview,
  DeployQueueTrain,
  EngineFlags,
  DiscoveryResult,
  Finding,
  FindingCluster,
  FindingSummary,
  FindingDetail,
  FindingStatus,
  GeoAiVisibilityConfig,
  GeoLatest,
  GeoLogSource,
  GeoLogSummary,
  GeoScanListItem,
  GitHubStatus,
  GscComparison,
  GscFixAction,
  GscIndexReason,
  GscIndexReasonUrl,
  GscLegacySummary,
  GscOpportunity,
  GscOpportunityStatus,
  GscQuotaStatus,
  GscSitemapSubmission,
  GscSolveResult,
  GscValidateProposeResult,
  HealthReport,
  IndexActivity,
  ImageFilterKind,
  ImpactCalendarNote,
  ImpactMeasurableTask,
  ImpactMeasureResult,
  ImagesDuplicateList,
  ImagesList,
  ImagesMissingOgList,
  ImagesNoCoverList,
  ImagesSummary,
  IndexBatch,
  SitemapComparison,
  SitemapOverview,
  SitemapPlan,
  SitemapSubmitArgs,
  SitemapSubmitRun,
  IndexEngine,
  IndexingImportResult,
  IndexingProjectOverview,
  IndexingQuota,
  IndexingStatus,
  IndexNowSubmission,
  InboxKind,
  InboxList,
  InboxMessage,
  InboxOverview,
  InboxProject,
  InboxStatus,
  InboxTestResult,
  Job,
  JobDetail,
  JobsRecent,
  JobLog,
  LegacyStatus,
  LocalRepoPending,
  LocalRepoResult,
  NotificationRule,
  NotificationsResponse,
  PageChange,
  PageDetail,
  PageIntelligence,
  PagesResponse,
  PageType,
  PerformanceHistory,
  PerformanceSummary,
  Project,
  ProjectDetail,
  ProjectLogo,
  QueueSummary,
  RadarArticleResult,
  RadarOverview,
  RadarProject,
  RadarReportRow,
  RadarSource,
  RadarSourceKind,
  RadarSourceTest,
  RadarStatus,
  RadarTopic,
  RadarTopicList,
  ReportFormat,
  ReportResult,
  RepoWatch,
  RobotsResponse,
  RuleDetail,
  RuleDraftRef,
  RuleEngineInfo,
  RuleLibraryItem,
  Schedule,
  SearchHit,
  SecurityLatest,
  SecurityScanListItem,
  SelfTestPreview,
  SettingsMap,
  SiteAlert,
  SitemapRow,
  SitemapTriangulation,
  StrategyCatalog,
  StrategyDetail,
  StrategyDiff,
  StrategySummary,
  StrategyVersion,
  SystemInfo,
  Task,
  TaskBoard,
  TaskComment,
  TaskDetail,
  TaskStatus,
  TeamActivity,
  TeamMember,
  ProjectAccess,
  TodayResponse,
  TrafficArrivals,
  TrafficCannibalization,
  TrafficChanges,
  TrafficCompare,
  TrafficDimension,
  TrafficEngine,
  TrafficEngineFilter,
  TrafficEvent,
  TrafficIndexOverview,
  TrafficIssues,
  TrafficJobsResult,
  TrafficOverview,
  TrafficPageGroups,
  TrafficScope,
  TrafficSegments,
  TrafficCountries,
  TrafficSiteDetail,
  TrafficTimeline,
  TrafficTop,
  UiCoverageEvent,
  UiCoveragePagesList,
  UiCoverageSummary,
  UiTestConfig,
  UiTestLatest,
  UiTestRunsList,
  UptimeResponse,
  UrlInspection,
  IndexingActivity,
  IndexingSiteRow,
  ProjectSeoWork,
  SeoWork,
  SeoWorkBoard,
  SeoWorkCategory,
  SeoWorkCell,
  SeoWorkDetail,
  SeoWorkImportResult,
  SeoWorkLink,
  SeoWorkLinkInput,
  SeoWorkStatus,
  GitRecent,
  GrowthCandidates,
  GrowthExperiment,
  GrowthOverview,
  GrowthProjectSetting,
  GrowthSettings,
  GrowthStartResult,
} from "./types";

export function useReady() {
  const { core, authed } = useCore();
  return core.state === "ready" && authed;
}

export const useHealth = () =>
  useQuery({ queryKey: ["health"], queryFn: ({ signal }) => get<HealthReport>("/api/health", signal), enabled: useReady(), refetchInterval: 30000 });

export const useSystemInfo = () =>
  useQuery({ queryKey: ["system"], queryFn: ({ signal }) => get<SystemInfo>("/api/system/info", signal), enabled: useReady() });

/** Motorun gerçek dış bağlantısı kapalı mı? Bilgi gelene kadar `false` (düğme açık kalır, çekirdek yine reddeder). */
export function useEngineOff(key: keyof EngineFlags): boolean {
  const info = useSystemInfo();
  return info.data?.engines?.[key] === false;
}

export const useProjects = (includeArchived = false) =>
  useQuery({
    queryKey: ["projects", includeArchived],
    queryFn: ({ signal }) => get<Project[]>(`/api/projects?include_archived=${includeArchived}`, signal),
    enabled: useReady(),
  });

/** Projelerin depodan bulunan logoları; ["projects"] yenilenince ve 5 dakikada bir yenilenir. */
export const useProjectLogos = () =>
  useQuery({
    queryKey: ["projects", "logos"],
    queryFn: ({ signal }) => get<ProjectLogo[]>("/api/project-logos", signal),
    enabled: useReady(),
    // Sunucuda logo, depo kopyası (git izleme, ~10 dk) kurulunca gelir: liste birkaç dakikada bir tazelenir.
    staleTime: 2 * 60_000,
    refetchInterval: 5 * 60_000,
  });

export const useProject = (id: number) =>
  useQuery({ queryKey: ["project", id], queryFn: ({ signal }) => get<ProjectDetail>(`/api/projects/${id}`, signal), enabled: useReady() && id > 0 });

export const useProjectGsc = (id: number, days: number, enabled = true) =>
  useQuery({
    queryKey: ["projectGsc", id, days],
    queryFn: ({ signal }) => get<GscLegacySummary>(`/api/projects/${id}/gsc-legacy?days=${days}`, signal),
    enabled: useReady() && enabled && id > 0,
    staleTime: 5 * 60 * 1000,
  });

// --- Faz 8: Search Console (PCC'nin kendi motoru) -------------------------------------------------

export const useGscOpportunities = (projectId: number, status: string = "open") =>
  useQuery({
    queryKey: ["gscOpportunities", projectId, status],
    queryFn: ({ signal }) => get<GscOpportunity[]>(`/api/projects/${projectId}/gsc/opportunities?status=${status}`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useGscComparison = (projectId: number, days: number) =>
  useQuery({
    queryKey: ["gscComparison", projectId, days],
    queryFn: ({ signal }) => get<GscComparison>(`/api/projects/${projectId}/gsc/comparison?days=${days}`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useGscQuota = (projectId: number) =>
  useQuery({
    queryKey: ["gscQuota", projectId],
    queryFn: ({ signal }) => get<GscQuotaStatus>(`/api/projects/${projectId}/gsc/quota`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useGscSitemapSubmissions = (projectId: number) =>
  useQuery({
    queryKey: ["gscSitemapSubmissions", projectId],
    queryFn: ({ signal }) => get<GscSitemapSubmission[]>(`/api/projects/${projectId}/gsc/sitemap-submissions`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useGscSync = (projectId: number) =>
  useAction((days: number) => post<{ job_id: number; created: boolean }>(`/api/projects/${projectId}/gsc/sync`, { days }),
    [["jobs"]]);

export const useGscTransitionOpportunity = () =>
  useAction(
    ({ id, status }: { id: number; status: GscOpportunityStatus }) =>
      post<GscOpportunity>(`/api/gsc/opportunities/${id}/transition`, { status }),
    [["gscOpportunities"]],
  );

export const useGscRequestSitemapSubmission = (projectId: number) =>
  useAction((sitemap_url: string) =>
    post<GscSitemapSubmission>(`/api/projects/${projectId}/gsc/sitemap-submissions`, { sitemap_url }),
    [["gscSitemapSubmissions", String(projectId)], ["indexActivity", String(projectId)]]);

export const useGscRetrySitemapSubmission = (projectId: number) =>
  useAction((id: number) => post<GscSitemapSubmission>(`/api/gsc/sitemap-submissions/${id}/submit`),
    [["gscSitemapSubmissions", String(projectId)], ["indexActivity", String(projectId)]]);

export const useGscDecideSitemapSubmission = (projectId: number) =>
  useAction(
    ({ id, approve }: { id: number; approve: boolean }) =>
      post<GscSitemapSubmission>(`/api/gsc/sitemap-submissions/${id}/decide`, { approve }),
    [["gscSitemapSubmissions", String(projectId)], ["indexActivity", String(projectId)]],
  );

// --- Faz 35: Dizine eklenmeme nedenleri ---------------------------------------------------------

export const useGscReasons = (projectId: number) =>
  useQuery({
    queryKey: ["gscReasons", projectId],
    queryFn: ({ signal }) => get<GscIndexReason[]>(`/api/projects/${projectId}/indexing/reasons`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useGscReasonUrls = (reasonId: number, present?: boolean, enabled = true) =>
  useQuery({
    queryKey: ["gscReasonUrls", reasonId, present],
    queryFn: ({ signal }) =>
      get<GscIndexReasonUrl[]>(
        `/api/indexing/reasons/${reasonId}/urls?${present === undefined ? "" : `present=${present}&`}limit=200&offset=0`,
        signal,
      ),
    enabled: useReady() && enabled && reasonId > 0,
  });

export const useGscSolveReasons = (projectId: number) =>
  useAction(
    (reason_ids?: number[]) => post<GscSolveResult>(`/api/projects/${projectId}/indexing/reasons/solve`, { reason_ids }),
    [["gscReasons", String(projectId)], ["gscFixActions", String(projectId)], ["indexActivity", String(projectId)], ["claudeFixRuns", String(projectId)]],
  );

export const useGscProposeValidation = (projectId: number) =>
  useAction(
    (reason_ids: number[]) =>
      post<GscValidateProposeResult>(`/api/projects/${projectId}/indexing/reasons/validate`, { reason_ids }),
    [["gscFixActions", String(projectId)], ["indexActivity", String(projectId)]],
  );

export const useGscDecideFixAction = (projectId: number) =>
  useAction(
    ({ action_id, approve, note_tr }: { action_id: number; approve: boolean; note_tr?: string }) =>
      post<{ status: string; job_id?: number }>(`/api/indexing/fix-actions/${action_id}/decide`, { approve, note_tr }),
    [["gscFixActions", String(projectId)], ["gscReasons", String(projectId)], ["indexActivity", String(projectId)]],
  );

export const useGscFixActions = (projectId: number) =>
  useQuery({
    queryKey: ["gscFixActions", projectId],
    queryFn: ({ signal }) => get<GscFixAction[]>(`/api/projects/${projectId}/indexing/fix-actions?limit=50`, signal),
    enabled: useReady() && projectId > 0,
  });

// Faz 40: Dizin sekmesi "Son işlemler" (rapor okuma, "Sorunu çöz", "Düzeltmeyi uygula", sitemap gönderimi).
// Çalışan bir işlem varken 3 sn'de bir tazelenir; durum değişince listeye kendiliğinden yansır.
export const useIndexActivity = (projectId: number) =>
  useQuery({
    queryKey: ["indexActivity", projectId],
    queryFn: ({ signal }) => get<IndexActivity>(`/api/projects/${projectId}/indexing/recent-activity?limit=30`, signal),
    enabled: useReady() && projectId > 0,
    refetchInterval: (q) => (q.state.data?.active ? 3000 : false),
  });

// --- Faz 36: "Sorunu çöz" → Claude ile otomatik düzeltme ----------------------------------------

export const useClaudeFixRuns = (projectId: number) =>
  useQuery({
    queryKey: ["claudeFixRuns", projectId],
    queryFn: ({ signal }) => get<ClaudeFixRunListItem[]>(`/api/claude/projects/${projectId}/fix-runs`, signal),
    enabled: useReady() && projectId > 0,
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "kuyrukta" || r.status === "calisiyor") ? 3000 : false),
  });

export const useClaudeFixRun = (runId: number | null) =>
  useQuery({
    queryKey: ["claudeFixRun", runId],
    queryFn: ({ signal }) => get<ClaudeFixRun>(`/api/claude/fix-runs/${runId}`, signal),
    enabled: useReady() && !!runId,
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "kuyrukta" || q.state.data.status === "calisiyor") ? 3000 : false),
  });

export const useStartClaudeFixRun = (projectId: number) =>
  useAction(
    () => post<ClaudeFixStartResult>(`/api/claude/projects/${projectId}/fix-runs`, {}),
    [["claudeFixRuns", String(projectId)], ["indexActivity", String(projectId)]],
  );

export const useReviewClaudeFixRun = (projectId: number) =>
  useAction(
    ({ runId, approve, note_tr }: { runId: number; approve: boolean; note_tr?: string }) =>
      post<ClaudeFixRun>(`/api/claude/fix-runs/${runId}/review`, { approve, note_tr }),
    [["claudeFixRuns", String(projectId)], ["claudeFixRun"], ["calendar"]],
  );

export const useRevertClaudeFixRun = (projectId: number) =>
  useAction(
    ({ runId }: { runId: number }) =>
      post<{ reverted: string[]; skipped: string[] }>(`/api/claude/fix-runs/${runId}/revert`, { confirm: true }),
    [["claudeFixRuns", String(projectId)], ["claudeFixRun"], ["calendar"]],
  );

// --- Faz 50: Yayın Merkezi'nde başarısız deploy için "Sorunu çöz" --------------------------------

export const useStartDeployFix = () =>
  useAction(
    ({ appId }: { appId: number }) => post<ClaudeFixStartResult>(`/api/claude/apps/${appId}/deploy-fix-runs`, {}),
    [],
  );

// --- Faz 29: Trafik (gsc-panel paneli + widget) ------------------------------------------------------
// Anahtar kökü "traffic": senkron/denetim/dizine ekleme işleri bitince hepsi birlikte tazelenir (core.tsx).

export const useTrafficOverview = (days: number, engine: TrafficEngineFilter, enabled = true) =>
  useQuery({
    queryKey: ["traffic", "overview", days, engine],
    queryFn: ({ signal }) => get<TrafficOverview>(`/api/gsc/panel?days=${days}&engine=${engine}`, signal),
    enabled: useReady() && enabled,
    placeholderData: keepPreviousData,
  });

export const useTrafficCountries = (days: number, engine: TrafficEngineFilter, enabled = true) =>
  useQuery({
    queryKey: ["traffic", "countries", days, engine],
    queryFn: ({ signal }) => get<TrafficCountries>(`/api/gsc/countries?days=${days}&engine=${engine}`, signal),
    enabled: useReady() && enabled,
    placeholderData: keepPreviousData,
  });

export const useTrafficSite = (projectId: number, days: number, engine: TrafficEngineFilter, compare: TrafficCompare = "prev") =>
  useQuery({
    queryKey: ["traffic", "site", projectId, days, engine, ...(compare === "prev" ? [] : [compare])],
    queryFn: ({ signal }) =>
      get<TrafficSiteDetail>(`/api/gsc/panel/${projectId}?days=${days}&engine=${engine}${compare === "prev" ? "" : `&compare=${compare}`}`, signal),
    enabled: useReady() && projectId > 0,
    placeholderData: keepPreviousData,
  });

/** Sorgu/sayfa kırılımları arama motorlarından canlı çekilir (çekirdekte 6 saat önbellek); burada da 10 dk taze sayılır. */
export const useTrafficTop = (projectId: number, dimension: TrafficDimension, days: number, engine: TrafficEngineFilter) =>
  useQuery({
    queryKey: ["traffic", "top", projectId, dimension, days, engine],
    queryFn: ({ signal }) => get<TrafficTop>(`/api/gsc/panel/${projectId}/top?dimension=${dimension}&days=${days}&engine=${engine}`, signal),
    enabled: useReady() && projectId > 0,
    staleTime: 10 * 60 * 1000,
    placeholderData: keepPreviousData,
  });

export const useTrafficChanges = (
  projectId: number,
  dimension: TrafficDimension,
  scope: TrafficScope,
  days: number,
  engine: TrafficEngineFilter,
  compare: TrafficCompare = "prev",
) =>
  useQuery({
    queryKey: ["traffic", "changes", projectId, dimension, scope, days, engine, ...(compare === "prev" ? [] : [compare])],
    queryFn: ({ signal }) =>
      get<TrafficChanges>(
        `/api/gsc/panel/${projectId}/changes?dimension=${dimension}&scope=${scope}&days=${days}&engine=${engine}${compare === "prev" ? "" : `&compare=${compare}`}`,
        signal,
      ),
    enabled: useReady() && projectId > 0,
    staleTime: 10 * 60 * 1000,
    placeholderData: keepPreviousData,
  });

/** Faz 88: aynı sorguda yarışan sayfalar (yalnız Google; canlı, çekirdekte 6 saat önbellek). */
export const useTrafficCannibalization = (projectId: number, days: number) =>
  useQuery({
    queryKey: ["traffic", "cannibalization", projectId, days],
    queryFn: ({ signal }) => get<TrafficCannibalization>(`/api/gsc/panel/${projectId}/cannibalization?days=${days}`, signal),
    enabled: useReady() && projectId > 0,
    staleTime: 10 * 60 * 1000,
    placeholderData: keepPreviousData,
  });

/** Faz 88: URL deseni bazlı sayfa grupları (iki dönem). */
export const useTrafficGroups = (projectId: number, days: number, engine: TrafficEngineFilter, compare: TrafficCompare) =>
  useQuery({
    queryKey: ["traffic", "groups", projectId, days, engine, compare],
    queryFn: ({ signal }) =>
      get<TrafficPageGroups>(`/api/gsc/panel/${projectId}/groups?days=${days}&engine=${engine}&compare=${compare}`, signal),
    enabled: useReady() && projectId > 0,
    staleTime: 10 * 60 * 1000,
    placeholderData: keepPreviousData,
  });

/** Faz 33: cihaz/ülke/arama görünümü kırılımı (yalnız Google). */
export const useTrafficSegments = (projectId: number, days: number, engine: TrafficEngineFilter) =>
  useQuery({
    queryKey: ["traffic", "segments", projectId, days, engine],
    queryFn: ({ signal }) => get<TrafficSegments>(`/api/gsc/panel/${projectId}/segments?days=${days}&engine=${engine}`, signal),
    enabled: useReady() && projectId > 0,
    placeholderData: keepPreviousData,
  });

/** Faz 33: GSC trafiği alan sayfalar ile tarama durumunun kesişimi. */
export const useTrafficIssues = (projectId: number, days: number, engine: TrafficEngineFilter) =>
  useQuery({
    queryKey: ["traffic", "issues", projectId, days, engine],
    queryFn: ({ signal }) => get<TrafficIssues>(`/api/gsc/panel/${projectId}/issues?days=${days}&engine=${engine}`, signal),
    enabled: useReady() && projectId > 0,
    placeholderData: keepPreviousData,
  });

/** Faz 33: deploy/olay zaman çizelgesi ve deploy etkisi. */
export const useTrafficTimeline = (projectId: number, days: number) =>
  useQuery({
    queryKey: ["traffic", "timeline", projectId, days],
    queryFn: ({ signal }) => get<TrafficTimeline>(`/api/gsc/panel/${projectId}/timeline?days=${days}`, signal),
    enabled: useReady() && projectId > 0,
    placeholderData: keepPreviousData,
  });

export const useTrafficIndex = (engine: TrafficEngineFilter) =>
  useQuery({
    queryKey: ["traffic", "index", engine],
    queryFn: ({ signal }) => get<TrafficIndexOverview>(`/api/gsc/index?engine=${engine}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });

export const useTrafficEvents = (engine: TrafficEngine | null) =>
  useQuery({
    queryKey: ["traffic", "events", engine ?? "all"],
    queryFn: ({ signal }) => get<TrafficEvent[]>(`/api/gsc/events?limit=200${engine ? `&engine=${engine}` : ""}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });

export const useTrafficArrivals = (engine: TrafficEngine | null) =>
  useQuery({
    queryKey: ["traffic", "arrivals", engine ?? "all"],
    queryFn: ({ signal }) => get<TrafficArrivals>(`/api/gsc/arrivals?limit=60${engine ? `&engine=${engine}` : ""}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });

export const useTrafficRefresh = () => useAction(() => post<TrafficJobsResult>("/api/gsc/refresh"), [["jobs"]]);
export const useTrafficInspectAll = () => useAction(() => post<TrafficJobsResult>("/api/gsc/inspect-all"), [["jobs"]]);
export const useTrafficIndexNow = () => useAction(() => post<TrafficJobsResult>("/api/gsc/index-now"), [["jobs"]]);
/** Faz 34: "Raporu şimdi oku" — Search Console raporu günlük planı beklemeden okunur (site ayrıntısı). */
export const useTrafficGoogleReportRun = () =>
  useAction((projectId: number) => post<TrafficJobsResult>("/api/gsc/google-report/run", { project_id: projectId }), [["jobs"], ["indexActivity"]]);
export const useMarkNotificationsRead = () =>
  useAction((ids: number[]) => post<{ marked: number; unread: number }>("/api/notifications/read", { ids }), [["notifications"], ["traffic", "events"]]);

export const useJobs = (status?: string, limit = 100) =>
  useQuery({
    queryKey: ["jobs", status ?? "all", limit],
    queryFn: ({ signal }) => get<Job[]>(`/api/jobs?limit=${limit}${status ? `&status=${status}` : ""}`, signal),
    placeholderData: keepPreviousData,
    enabled: useReady(),
  });

export const useJobCounts = () =>
  useQuery({ queryKey: ["jobs", "counts"], queryFn: ({ signal }) => get<Record<string, number>>("/api/jobs/counts", signal), enabled: useReady() });

/** Arka Plan İşleri özeti (Faz 64): çalışan/kuyruk anlık, başarısız/tamamlanan son 24 saatte bitenler. */
export const useJobsRecent = () =>
  useQuery({ queryKey: ["jobs", "recent"], queryFn: ({ signal }) => get<JobsRecent>("/api/jobs/recent", signal), enabled: useReady() });

export const useJob = (id: number | null) =>
  useQuery({
    queryKey: ["job", id],
    queryFn: ({ signal }) => get<JobDetail>(`/api/jobs/${id}`, signal),
    enabled: useReady() && id !== null,
    refetchInterval: (q) => (q.state.data && ["queued", "running", "retrying"].includes(q.state.data.status) ? 1500 : false),
  });

export const useJobLogs = (id: number | null) =>
  useQuery({ queryKey: ["job", id, "logs"], queryFn: ({ signal }) => get<JobLog[]>(`/api/jobs/${id}/logs`, signal), enabled: useReady() && id !== null });

export const useSchedules = () =>
  useQuery({ queryKey: ["jobs", "schedules"], queryFn: ({ signal }) => get<Schedule[]>("/api/schedules", signal), enabled: useReady() });

export const useAudit = (opts: { limit?: number; projectId?: number; action?: string } = {}) => {
  const q = new URLSearchParams({ limit: String(opts.limit ?? 200) });
  if (opts.projectId) q.set("project_id", String(opts.projectId));
  if (opts.action) q.set("action", opts.action);
  return useQuery({ queryKey: ["audit", opts], queryFn: ({ signal }) => get<AuditEntry[]>(`/api/audit?${q}`, signal), enabled: useReady() });
};

/** Denetim kaydı süzgeçleri (Faz 64); boş alan süzmez. `since`/`until` UTC ISO zaman. */
export interface AuditFilter {
  action?: string;
  actor?: string;
  actorType?: string;
  result?: string;
  risk?: string;
  since?: string;
  until?: string;
  q?: string;
}

/** Sayfa sayfa denetim kaydı: her sayfa bir öncekinin en eski kaydından (before_id) devam eder. */
export const useAuditPages = (f: AuditFilter, pageSize = 100) =>
  useInfiniteQuery({
    queryKey: ["audit", "pages", f, pageSize],
    queryFn: ({ signal, pageParam }) => {
      const q = new URLSearchParams({ limit: String(pageSize) });
      const map: [string, string | undefined][] = [["action", f.action], ["actor", f.actor], ["actor_type", f.actorType],
        ["result", f.result], ["risk", f.risk], ["since", f.since], ["until", f.until], ["q", f.q]];
      for (const [k, v] of map) if (v) q.set(k, v);
      if (pageParam) q.set("before_id", String(pageParam));
      return get<AuditEntry[]>(`/api/audit?${q}`, signal);
    },
    initialPageParam: 0,
    getNextPageParam: (last) => (last.length < pageSize ? undefined : last[last.length - 1]?.id),
    placeholderData: keepPreviousData,
    enabled: useReady(),
  });

export const useAuditActors = () =>
  useQuery({ queryKey: ["audit", "actors"], queryFn: ({ signal }) => get<AuditActor[]>("/api/audit/actors", signal), enabled: useReady() });

export const useAuditVerify = () =>
  useQuery({ queryKey: ["audit", "verify"], queryFn: ({ signal }) => get<AuditVerify>("/api/audit/verify", signal), enabled: useReady() });

export const useNotifications = (unreadOnly = false) =>
  useQuery({
    queryKey: ["notifications", unreadOnly],
    queryFn: ({ signal }) => get<NotificationsResponse>(`/api/notifications?limit=200&unread_only=${unreadOnly}`, signal),
    enabled: useReady(),
  });

export const useBackups = () => useQuery({ queryKey: ["backups"], queryFn: ({ signal }) => get<Backup[]>("/api/backups", signal), enabled: useReady() });

export const useNotificationRules = () =>
  useQuery({ queryKey: ["notification-rules"], queryFn: ({ signal }) => get<NotificationRule[]>("/api/notifications/rules", signal), enabled: useReady() });

export const useCredentials = () =>
  useQuery({ queryKey: ["credentials"], queryFn: ({ signal }) => get<Credential[]>("/api/credentials", signal), enabled: useReady() });

export const useSettings = () =>
  useQuery({ queryKey: ["settings"], queryFn: ({ signal }) => get<SettingsMap>("/api/settings", signal), enabled: useReady() });

export const useLegacy = () =>
  useQuery({ queryKey: ["legacy"], queryFn: ({ signal }) => get<LegacyStatus>("/api/legacy/gsc", signal), enabled: useReady() });

export const useSearch = (q: string) =>
  useQuery({
    queryKey: ["search", q],
    queryFn: ({ signal }) => get<SearchHit[]>(`/api/search?q=${encodeURIComponent(q)}`, signal),
    enabled: useReady() && q.trim().length > 0,
    staleTime: 10000,
  });

export const useDiscoveryResult = (jobId: number | null) => {
  const job = useJob(jobId);
  return { job, result: (job.data?.result ?? null) as DiscoveryResult | null };
};

/** Genel amaçlı değişiklik kancası: başarıdan sonra verilen anahtarları tazeler. */
/** Ortak işlem bildirimi seçenekleri: `success` verilirse başarıda kısa "kaydedildi" kartı; `silent` hatada kart açmaz
 * (yalnız satır içi hata gösteren ya da arka planda yeniden deneyen işlemler için). */
export interface ActionToastOptions {
  success?: string;
  silent?: boolean;
}

export function useAction<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>, invalidate: string[][] = [], opts: ActionToastOptions = {}) {
  const qc = useQueryClient();
  const retryRef = useRef<(args: TArgs) => void>(() => undefined);
  const mutation = useMutation({
    mutationFn: fn,
    onError: (error, args) => {
      // 401 oturum ekranına döner; ayrıca kart açılmaz. Hata satır içinde de (ErrorNote) gösterilir; kart, ekranın
      // başka yerinde kalan ya da sayfadan çıkılmış işlemin sonucunu da görünür kılar.
      if (opts.silent || (error instanceof ApiError && error.status === 401)) return;
      toast.error(tr.toast.failed, error instanceof Error ? error.message : tr.errors.generic, {
        label: tr.toast.retry,
        run: () => retryRef.current(args),
      });
    },
    onSuccess: () => {
      if (opts.success) toast.ok(opts.success);
      // Anahtar parçaları metin olarak karşılaştırılır: çağrılar `String(projectId)` verir, sorgu anahtarları
      // ise sayı tutar (["gscFixActions", 5]); react-query'nin kendi eşleşmesi tür farkında tutmaz ve liste
      // yenilenmezdi (Faz 40).
      for (const key of invalidate) {
        void qc.invalidateQueries({ predicate: (q) => key.every((part, i) => String(q.queryKey[i]) === part) });
      }
    },
  });
  const { mutate } = mutation;
  useEffect(() => {
    retryRef.current = mutate;
  }, [mutate]);
  return mutation;
}

/** Faz 92: çekirdeğin yapay zekâ yanıt dili arayüz diliyle aynı tutulur. */
export const persistLanguage = (lang: string) => actions.patch("/api/settings", { changes: { "app.language": lang } });

export const actions = { get, getText, post, patch, put, del };

// --- Faz 14: Claude/Terminal entegrasyonu ---------------------------------------------------------

export const useClaudeKillSwitch = () =>
  useQuery({ queryKey: ["claude", "kill-switch"], queryFn: ({ signal }) => get<ClaudeKillSwitch>("/api/claude/kill-switch", signal), enabled: useReady() });

export const useClaudeSetKillSwitch = () => useAction((enabled: boolean) => put<ClaudeKillSwitch>("/api/claude/kill-switch", { enabled }), [["claude", "kill-switch"]]);

export const useClaudeCreatePackage = () => useAction((taskId: number) => post<ClaudePackageResponse>(`/api/claude/tasks/${taskId}/package`));

export const useClaudeApprovals = () =>
  useQuery({ queryKey: ["claude", "approvals"], queryFn: ({ signal }) => get<ClaudeApproval[]>("/api/claude/approvals", signal), enabled: useReady(), refetchInterval: 10000 });

export const useClaudeDecideApproval = () =>
  useAction(
    ({ id, decision, note_tr }: { id: number; decision: ClaudeApprovalDecision; note_tr?: string }) =>
      post<ClaudeApproval>(`/api/claude/approvals/${id}/decide`, { decision, note_tr }),
    [["claude", "approvals"]],
  );

// --- Faz 2: Strateji Motoru ---------------------------------------------------------------------
export const useStrategies = () =>
  useQuery({ queryKey: ["strategies"], queryFn: ({ signal }) => get<StrategySummary[]>("/api/strategies", signal), enabled: useReady() });

export const useStrategy = (key: string) =>
  useQuery({ queryKey: ["strategies", key], queryFn: ({ signal }) => get<StrategyDetail>(`/api/strategies/${key}`, signal), enabled: useReady() && !!key });

export const useStrategyVersion = (key: string, version: string | null) =>
  useQuery({
    queryKey: ["strategies", key, "v", version],
    queryFn: ({ signal }) => get<StrategyVersion>(`/api/strategies/${key}/versions/${version}`, signal),
    enabled: useReady() && !!key && !!version,
  });

export const useStrategyDiff = (key: string, from: string | null, to: string | null) =>
  useQuery({
    queryKey: ["strategies", key, "diff", from, to],
    queryFn: ({ signal }) => get<StrategyDiff>(`/api/strategies/${key}/diff?from=${from}&to=${to}`, signal),
    enabled: useReady() && !!from && !!to && from !== to,
  });

/** Dışa aktarma metni (yalnız pencere açıkken istenir; hata pencerede gösterilir, süresiz bekleme olmaz). */
export const useStrategyExport = (key: string, version: string, format: "yaml" | "json", open: boolean) =>
  useQuery({
    queryKey: ["strategies", key, "export", version, format],
    queryFn: ({ signal }) =>
      get<{ filename: string; text: string }>(`/api/strategies/${key}/export?version=${encodeURIComponent(version)}&format=${format}`, signal),
    enabled: useReady() && open && !!key && !!version,
  });

export const useStrategyCatalog = () =>
  useQuery({ queryKey: ["strategyCatalog"], queryFn: ({ signal }) => get<StrategyCatalog>("/api/strategy-catalog", signal), enabled: useReady(), staleTime: Infinity });

/** Sayfa tipi anahtarı → Türkçe ad (stratejilerin bildiği ortak anahtarlar); bilinmeyen anahtar olduğu gibi döner. */
export function usePageTypeName() {
  const catalog = useStrategyCatalog();
  return (key: string) => catalog.data?.page_type_keys[key] ?? key;
}

export const usePageTypes = (projectId: number) =>
  useQuery({ queryKey: ["pageTypes", projectId], queryFn: ({ signal }) => get<PageType[]>(`/api/projects/${projectId}/page-types`, signal), enabled: useReady() && projectId > 0 });

export const useProjectStrategies = (projectId: number) =>
  useQuery({ queryKey: ["strategies", "project", projectId], queryFn: ({ signal }) => get<Assignment[]>(`/api/projects/${projectId}/strategies`, signal), enabled: useReady() && projectId > 0 });

// --- Faz 3: Kural Motoru ---
export const useRules = () => useQuery({ queryKey: ["rules"], queryFn: ({ signal }) => get<RuleLibraryItem[]>("/api/rules", signal), enabled: useReady() });

export const useRule = (key: string) =>
  useQuery({ queryKey: ["rules", key], queryFn: ({ signal }) => get<RuleDetail>(`/api/rules/${key}`, signal), enabled: useReady() && !!key });

/** Kütüphanede olmayan kuralı içeren taslak stratejiler (kural bulunamadı ekranı için). */
export const useRuleDrafts = (key: string, enabled: boolean) =>
  useQuery({
    queryKey: ["rules", key, "drafts"],
    queryFn: ({ signal }) => get<RuleDraftRef[]>(`/api/rules/${key}/drafts`, signal),
    enabled: useReady() && !!key && enabled,
  });

export const useRuleEngine = () =>
  useQuery({ queryKey: ["ruleEngine"], queryFn: ({ signal }) => get<RuleEngineInfo>("/api/rule-engine", signal), enabled: useReady(), staleTime: 60_000 });

/** Strateji sürümündeki kuralların testleri (kaydedilmez; etkinleştirme önizlemesi). */
export const useSelftestPreview = (key: string, version: string | null, enabled: boolean) =>
  useQuery({
    queryKey: ["strategies", key, "selftest", version],
    queryFn: () => post<SelfTestPreview>(`/api/strategies/${key}/versions/${version}/selftest`),
    enabled: useReady() && enabled && !!version,
  });

export const useAiModels = (enabled: boolean) =>
  useQuery({ queryKey: ["aiModels"], queryFn: ({ signal }) => get<AiModels>("/api/rule-engine/ai/models", signal), enabled: useReady() && enabled, staleTime: 30_000 });

// --- Faz 4: Tarayıcı (tüm anahtarlar "crawl" ile başlar; tarama bitince hepsi birden tazelenir) ---
export interface PageFilters {
  state?: string;
  pageType?: string;
  q?: string;
  flag?: string;
  sort?: string;
  limit?: number;
  offset?: number;
}

export const usePages = (projectId: number, f: PageFilters) => {
  const q = new URLSearchParams({ limit: String(f.limit ?? 100), offset: String(f.offset ?? 0), sort: f.sort ?? "url" });
  if (f.state) q.set("state", f.state);
  if (f.pageType) q.set("page_type", f.pageType);
  if (f.q?.trim()) q.set("q", f.q.trim());
  if (f.flag) q.set("flag", f.flag);
  return useQuery({
    queryKey: ["crawl", "pages", projectId, f],
    queryFn: ({ signal }) => get<PagesResponse>(`/api/projects/${projectId}/pages?${q}`, signal),
    enabled: useReady() && projectId > 0,
    placeholderData: keepPreviousData,
  });
};

export const usePageDetail = (id: number) =>
  useQuery({ queryKey: ["crawl", "page", id], queryFn: ({ signal }) => get<PageDetail>(`/api/pages/${id}`, signal), enabled: useReady() && id > 0 });

export const useChanges = (f: { projectId?: number; kind?: ChangeKind | ""; important?: boolean; limit?: number }) => {
  const q = new URLSearchParams({ limit: String(f.limit ?? 100) });
  if (f.projectId) q.set("project_id", String(f.projectId));
  if (f.kind) q.set("kind", f.kind);
  if (f.important !== undefined) q.set("important", String(f.important));
  return useQuery({
    queryKey: ["crawl", "changes", f],
    queryFn: ({ signal }) => get<PageChange[]>(`/api/changes?${q}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });
};

export type ChangeFilter = { projectId?: number; kind?: ChangeKind | ""; important?: boolean };

/** Değişiklik akışı sayfa sayfa: "Daha fazla" bir önceki sayfanın son kaydından (`before_id`) devam eder. */
export const useChangeFeed = (f: ChangeFilter, pageSize = 50) =>
  useInfiniteQuery({
    queryKey: ["crawl", "changes", "feed", f, pageSize],
    initialPageParam: undefined as number | undefined,
    queryFn: ({ signal, pageParam }) => {
      const q = new URLSearchParams({ limit: String(pageSize) });
      if (f.projectId) q.set("project_id", String(f.projectId));
      if (f.kind) q.set("kind", f.kind);
      if (f.important !== undefined) q.set("important", String(f.important));
      if (pageParam) q.set("before_id", String(pageParam));
      return get<PageChange[]>(`/api/changes?${q}`, signal);
    },
    getNextPageParam: (last) => (last.length < pageSize ? undefined : last[last.length - 1]?.id),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });

export const useChangeSummary = (f: { projectId?: number; important?: boolean; days?: number }) => {
  const q = new URLSearchParams({ days: String(f.days ?? 7) });
  if (f.projectId) q.set("project_id", String(f.projectId));
  if (f.important !== undefined) q.set("important", String(f.important));
  return useQuery({
    queryKey: ["crawl", "changes", "summary", f],
    queryFn: ({ signal }) => get<ChangeSummary>(`/api/changes/summary?${q}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });
};

export const useChangeDetail = (id: number | null) =>
  useQuery({
    queryKey: ["crawl", "change", id],
    queryFn: ({ signal }) => get<ChangeDetail>(`/api/changes/${id}`, signal),
    enabled: useReady() && id !== null && id > 0,
  });

export const useCrawlRuns = (projectId?: number, limit = 30) =>
  useQuery({
    queryKey: ["crawl", "runs", projectId ?? 0, limit],
    queryFn: ({ signal }) => get<CrawlRun[]>(`/api/crawl/runs?limit=${limit}${projectId ? `&project_id=${projectId}` : ""}`, signal),
    enabled: useReady(),
    // Süren tarama varken ara istatistikler 30 sn'de bir yazılır.
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "running") ? 15000 : false),
  });

export const useCrawlRun = (id: number | null) =>
  useQuery({
    queryKey: ["crawl", "run", id],
    queryFn: ({ signal }) => get<CrawlRunDetail>(`/api/crawl/runs/${id}`, signal),
    enabled: useReady() && id !== null,
    refetchInterval: (q) => (q.state.data?.status === "running" ? 15000 : false),
  });

export const useSitemaps = (projectId: number) =>
  useQuery({ queryKey: ["crawl", "sitemaps", projectId], queryFn: ({ signal }) => get<SitemapRow[]>(`/api/projects/${projectId}/sitemaps`, signal), enabled: useReady() && projectId > 0 });

export const useRobots = (projectId: number) =>
  useQuery({ queryKey: ["crawl", "robots", projectId], queryFn: ({ signal }) => get<RobotsResponse>(`/api/projects/${projectId}/robots`, signal), enabled: useReady() && projectId > 0 });

// --- Faz 9: Sitemap üçgenlemesi ve IndexNow onay akışı ----------------------------------------------

export const useSitemapTriangulation = (projectId: number) =>
  useQuery({
    queryKey: ["crawl", "sitemapTriangulation", projectId],
    queryFn: ({ signal }) => get<SitemapTriangulation>(`/api/projects/${projectId}/sitemap-triangulation`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useIndexNowSubmissions = (projectId: number) =>
  useQuery({
    queryKey: ["crawl", "indexNowSubmissions", projectId],
    queryFn: ({ signal }) => get<IndexNowSubmission[]>(`/api/projects/${projectId}/indexnow-submissions`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useRequestIndexNowSubmission = (projectId: number) =>
  useAction((sitemapId: number | null) =>
    post<IndexNowSubmission>(`/api/projects/${projectId}/indexnow-submissions`, { sitemap_id: sitemapId }),
    [["crawl", "indexNowSubmissions", String(projectId)]]);

export const useDecideIndexNowSubmission = (projectId: number) =>
  useAction(
    ({ id, approve }: { id: number; approve: boolean }) =>
      post<IndexNowSubmission>(`/api/indexnow-submissions/${id}/decide`, { approve }),
    [["crawl", "indexNowSubmissions", String(projectId)]],
  );

// --- Faz 10: Görsel Merkezi -------------------------------------------------------------------------

export const useImagesSummary = (projectId: number) =>
  useQuery({
    queryKey: ["images", "summary", projectId],
    queryFn: ({ signal }) => get<ImagesSummary>(`/api/projects/${projectId}/images/summary`, signal),
    enabled: useReady() && projectId > 0,
  });

/** Projenin görsellerini şimdi indirir (elle, tarama bütçesiyle). */
export const useFetchProjectImages = (projectId: number) =>
  useAction(() => post<{ job_id: number; created: boolean }>(`/api/projects/${projectId}/images/fetch`), [["jobs"]]);

// --- Faz 47: Uygulama Mağazası İzleme ---------------------------------------------------------------

export const useAppStoreListings = (projectId: number) =>
  useQuery({
    queryKey: ["appstore", projectId],
    queryFn: ({ signal }) => get<AppStoreListing[]>(`/api/projects/${projectId}/appstore`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useAddAppStoreListing = (projectId: number) =>
  useAction(
    (body: { platform: AppStorePlatform; store_id: string; label?: string }) =>
      post<AppStoreListing>(`/api/projects/${projectId}/appstore`, body),
    [["appstore", String(projectId)]],
  );

export const useRemoveAppStoreListing = (projectId: number) =>
  useAction((listingId: number) => del(`/api/appstore/${listingId}`), [["appstore", String(projectId)]]);

export const useCheckAppStoreListing = (projectId: number) =>
  useAction(
    (listingId: number) => post<{ job_id: number; created: boolean }>(`/api/appstore/${listingId}/check`),
    [["jobs"], ["appstore", String(projectId)]],
  );

// --- Faz 48: Uygulamalar bölümü ---------------------------------------------------------------------------

export const useApps = (enabled = true) =>
  useQuery({ queryKey: ["apps", "list"], queryFn: ({ signal }) => get<AppSummary[]>("/api/apps", signal), enabled: useReady() && enabled });

export const useAppsOverview = (days: number) =>
  useQuery({
    queryKey: ["apps", "overview", days],
    queryFn: ({ signal }) => get<AppsOverview>(`/api/apps/overview?days=${days}`, signal),
    placeholderData: keepPreviousData,
    enabled: useReady(),
  });

export const useApp = (id: number) =>
  useQuery({ queryKey: ["apps", "detail", id], queryFn: ({ signal }) => get<AppDetail>(`/api/apps/${id}`, signal), enabled: useReady() && id > 0 });

export const useAppMetrics = (id: number, days: number) =>
  useQuery({
    queryKey: ["apps", "metrics", id, days],
    queryFn: ({ signal }) => get<AppMetrics>(`/api/apps/${id}/metrics?days=${days}`, signal),
    enabled: useReady() && id > 0,
  });

export const useAppReviews = (id: number, filter: { rating: number | null; q: string; unanswered: boolean; offset: number }) =>
  useQuery({
    queryKey: ["apps", "reviews", id, filter.rating, filter.q, filter.unanswered, filter.offset],
    queryFn: ({ signal }) => {
      const qs = new URLSearchParams({ limit: "50", offset: String(filter.offset) });
      if (filter.rating) qs.set("rating", String(filter.rating));
      if (filter.q.trim()) qs.set("q", filter.q.trim());
      if (filter.unanswered) qs.set("unanswered", "true");
      return get<AppReviews>(`/api/apps/${id}/reviews?${qs.toString()}`, signal);
    },
    enabled: useReady() && id > 0,
    placeholderData: keepPreviousData,
  });

export const useAddApp = () =>
  useAction(
    (body: { project_id: number; platform: AppStorePlatform; store_id: string; label?: string; account_id?: number | null }) =>
      post<AppStoreListing>("/api/apps", body),
    [["apps"], ["appstore"], ["appstoreAccounts"]],
  );

export const useSyncApp = () =>
  useAction((id: number) => post<{ job_id: number; created: boolean }>(`/api/apps/${id}/sync`, {}), [["jobs"], ["apps"]]);

export const useUpdateApp = () =>
  useAction(
    ({ id, ...body }: { id: number; label?: string; enabled?: boolean; account_id?: number | null; unlink?: boolean }) =>
      patch<AppDetail>(`/api/apps/${id}`, body),
    [["apps"], ["appstore"], ["appstoreAccounts"]],
  );

export const useRemoveApp = () =>
  useAction((id: number) => del(`/api/appstore/${id}`), [["apps"], ["appstore"], ["appstoreAccounts"]]);

// Faz 48b: Play Console (Chrome ile salt-okunur) — tetikleme ve elle bağlama yalnız yönetici.
export const useReadPlayConsole = () =>
  useAction(
    (id: number | null) =>
      post<{ job_id: number; created: boolean }>(id === null ? "/api/apps/console/read" : `/api/apps/${id}/console/read`, {}),
    [["jobs"], ["apps"]],
  );

export const useLinkPlayConsole = () =>
  useAction(
    ({ id, url }: { id: number; url: string | null }) => put<{ linked: boolean }>(`/api/apps/${id}/console-link`, { url }),
    [["apps"]],
  );

export const useStartAppAnalytics = () =>
  useAction((id: number) => post<{ request_id: string; existing: boolean }>(`/api/apps/${id}/analytics/start`), [["apps"]]);

export const useAppStoreAccounts = (enabled = true) =>
  useQuery({
    queryKey: ["appstoreAccounts"],
    queryFn: ({ signal }) => get<AppStoreAccount[]>("/api/appstore/accounts", signal),
    enabled: useReady() && enabled,
  });

export const useAddIosAccount = () =>
  useAction(
    (body: { label: string; issuer_id: string; key_id: string; private_key: string; vendor_number: string | null }) =>
      post<AppStoreAccount>("/api/appstore/accounts/ios", body),
    [["appstoreAccounts"]],
  );

export const useAddAndroidAccount = () =>
  useAction(
    (body: { label: string; service_account_json: string; bucket: string | null }) =>
      post<AppStoreAccount>("/api/appstore/accounts/android", body),
    [["appstoreAccounts"]],
  );

export const useUpdateAppStoreAccount = () =>
  useAction(
    ({ id, ...body }: { id: number; label?: string; vendor_number?: string; bucket?: string }) =>
      patch<AppStoreAccount>(`/api/appstore/accounts/${id}`, body),
    [["appstoreAccounts"]],
  );

export const useRemoveAppStoreAccount = () =>
  useAction((id: number) => del(`/api/appstore/accounts/${id}`), [["appstoreAccounts"], ["apps"]]);

export const useTestAppStoreAccount = () =>
  useAction(
    (id: number) => post<{ ok: boolean; error: string | null; app_count: number | null }>(`/api/appstore/accounts/${id}/test`),
    [["appstoreAccounts"]],
  );

export const useRemoteApps = (accountId: number | null) =>
  useQuery({
    queryKey: ["appstoreAccounts", "remote", accountId],
    queryFn: ({ signal }) => get<RemoteApp[]>(`/api/appstore/accounts/${accountId}/remote-apps`, signal),
    enabled: useReady() && accountId !== null,
    retry: false,
  });

/** Görsel listesi en çok bu kadar kayıt (görsel, sayfa ya da kopya grubu) döndürür; toplam yalnız özet çipindedir. */
export const IMAGES_LIST_LIMIT = 100;

export const useImagesList = (projectId: number, filterKind: ImageFilterKind | null) =>
  useQuery({
    queryKey: ["images", "list", projectId, filterKind],
    queryFn: () => {
      const params = new URLSearchParams({ limit: String(IMAGES_LIST_LIMIT) });
      if (filterKind) params.set("filter", filterKind);
      return get<ImagesList | ImagesDuplicateList | ImagesMissingOgList | ImagesNoCoverList>(
        `/api/projects/${projectId}/images?${params.toString()}`);
    },
    enabled: useReady() && projectId > 0 && filterKind !== null,
  });

export const useImagePreview = (projectId: number, imageId: number | null) =>
  useQuery({
    queryKey: ["images", "preview", projectId, imageId],
    queryFn: ({ signal }) => get<{ content_type: string; data_base64: string }>(`/api/projects/${projectId}/images/${imageId}/preview`, signal),
    enabled: useReady() && projectId > 0 && imageId !== null,
    staleTime: Infinity,
  });

export const useAlerts = (projectId?: number) =>
  useQuery({
    queryKey: ["crawl", "alerts", projectId ?? 0],
    queryFn: ({ signal }) => get<SiteAlert[]>(`/api/alerts${projectId ? `?project_id=${projectId}` : ""}`, signal),
    enabled: useReady(),
    refetchInterval: 60000,
  });

export const useUptime = (projectId?: number, hours = 24) =>
  useQuery({
    queryKey: ["crawl", "uptime", projectId ?? 0, hours],
    queryFn: ({ signal }) => get<UptimeResponse>(`/api/uptime?hours=${hours}${projectId ? `&project_id=${projectId}` : ""}`, signal),
    enabled: useReady(),
    refetchInterval: 60000,
  });

export const useGitHubStatus = () =>
  useQuery({ queryKey: ["git", "github"], queryFn: ({ signal }) => get<GitHubStatus>("/api/git/github", signal), enabled: useReady() });

export const useGitRecent = (limit = 5) =>
  useQuery({
    queryKey: ["git", "recent", limit],
    queryFn: ({ signal }) => get<GitRecent>(`/api/git/recent?limit=${limit}`, signal),
    enabled: useReady(),
    refetchInterval: 120000,
  });

export const useRepoWatch = (projectId: number) =>
  useQuery({ queryKey: ["crawl", "repo", projectId], queryFn: ({ signal }) => get<RepoWatch>(`/api/projects/${projectId}/repo`, signal), enabled: useReady() && projectId > 0 });

export const useCrawlOverview = () =>
  useQuery({ queryKey: ["crawl", "overview"], queryFn: ({ signal }) => get<CrawlOverview>("/api/crawl/overview", signal), enabled: useReady(), refetchInterval: 60000 });

/** Sayfa sürümünün ana metni ya da ham HTML'i (düz metin; arayüzde yalnızca gösterilir, çalıştırılmaz). */
export const useSnapshotBlob = (pageId: number, snapshotId: number, kind: "html" | "text") =>
  useQuery({
    queryKey: ["crawl", "blob", pageId, snapshotId, kind],
    queryFn: () => getText(`/api/pages/${pageId}/snapshots/${snapshotId}/${kind}`),
    enabled: useReady(),
    staleTime: Infinity,
  });

// --- Faz 5: Bulgu Motoru ---------------------------------------------------------------------------
export interface FindingFilters {
  projectId?: number;
  status?: FindingStatus;
  severity?: string;
  ruleKey?: string;
  clusterKey?: string;
  /** Faz 64: tek sayfanın bulguları. */
  pageId?: number;
  limit?: number;
}

/** Faz 64: sayfa tipi kapsamı ve yinelenen (eşdeğeri Blog kuralı açık) SEO bulgularını gösterme. */
export interface FindingScope {
  pageType?: string;
  excludePageType?: string;
  includeDuplicates?: boolean;
}

function setScope(q: URLSearchParams, s: FindingScope) {
  if (s.pageType) q.set("page_type", s.pageType);
  if (s.excludePageType) q.set("exclude_page_type", s.excludePageType);
  if (s.includeDuplicates) q.set("include_duplicates", "true");
}

export const useFindings = (f: FindingFilters & FindingScope = {}) => {
  const q = new URLSearchParams({ limit: String(f.limit ?? 200) });
  if (f.projectId) q.set("project_id", String(f.projectId));
  if (f.pageId) q.set("page_id", String(f.pageId));
  setScope(q, f);
  if (f.status) q.set("status", f.status);
  if (f.severity) q.set("severity", f.severity);
  if (f.ruleKey) q.set("rule_key", f.ruleKey);
  if (f.clusterKey) q.set("cluster_key", f.clusterKey);
  return useQuery({
    queryKey: ["findings", "list", f],
    queryFn: ({ signal }) => get<Finding[]>(`/api/findings?${q}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });
};

export const useFindingClusters = (projectId?: number, scope: FindingScope = {}) => {
  const q = new URLSearchParams();
  if (projectId) q.set("project_id", String(projectId));
  setScope(q, scope);
  return useQuery({
    queryKey: ["findings", "clusters", projectId ?? 0, scope],
    queryFn: ({ signal }) => get<FindingCluster[]>(`/api/findings/clusters${q.size ? `?${q}` : ""}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });
};

/** Faz 64: Bulgular ve Görevler özet şeridi (görev olayıyla da yenilenir: anahtar "findings" + "tasks"). */
export const useFindingSummary = (projectId?: number, scope: FindingScope = {}) => {
  const q = new URLSearchParams();
  if (projectId) q.set("project_id", String(projectId));
  setScope(q, scope);
  return useQuery({
    queryKey: ["findings", "summary", projectId ?? 0, scope],
    queryFn: ({ signal }) => get<FindingSummary>(`/api/findings/summary${q.size ? `?${q}` : ""}`, signal),
    enabled: useReady(),
    refetchInterval: 60000,
  });
};

export const useFindingDetail = (id: number | null) =>
  useQuery({
    queryKey: ["findings", "detail", id],
    queryFn: ({ signal }) => get<FindingDetail>(`/api/findings/${id}`, signal),
    enabled: useReady() && id !== null,
  });

export const useFindingTransition = () =>
  useAction(
    ({ id, status, note_tr }: { id: number; status: FindingStatus; note_tr?: string }) =>
      post<FindingDetail>(`/api/findings/${id}/transition`, { status, note_tr }),
    [["findings"]],
  );

export const useFindingsScan = () =>
  useAction(
    ({ projectId, pageIds }: { projectId: number; pageIds?: number[] }) =>
      post<Record<string, number>>(`/api/projects/${projectId}/findings/scan`, { page_ids: pageIds }),
    [["findings"], ["dashboard"]],
  );

export const useDashboardOverview = () =>
  useQuery({ queryKey: ["dashboard", "overview"], queryFn: ({ signal }) => get<DashboardOverview>("/api/dashboard/overview", signal), enabled: useReady(), refetchInterval: 60000 });

/** Hazır stratejilerin kurulum durumu (strateji olayıyla yenilenir). */
export const useStrategySetup = () =>
  useQuery({ queryKey: ["strategies", "setup"], queryFn: ({ signal }) => get<StrategySetupStatus>("/api/strategy-setup", signal), enabled: useReady() });

/** Kurulum sayfası (Faz 83): proje analizi sürerken sık, bitince seyrek yenilenir. "Hiç taranmadı" (not_crawled)
 * kalıcı olabilir (ör. etkin olmayan proje gece taranmaz): sık yoklamaz; tarama bitince `crawl.finished` olayı tazeler. */
export const useSetupStatus = (enabled = true) =>
  useQuery({
    queryKey: ["setup", "status"],
    queryFn: ({ signal }) => get<SetupStatus>("/api/setup/status", signal),
    enabled: useReady() && enabled,
    refetchInterval: (q) => (q.state.data?.projects.some((p) => p.analysis === "running") ? 5000 : 30000),
  });

/** Faz 83: hosting panelleri (cPanel/WHM/Plesk/DirectAdmin; yalnız yönetici, salt-okunur). */
export const useHostingConnections = (enabled = true) =>
  useQuery({
    queryKey: ["hosting", "list"],
    queryFn: ({ signal }) => get<HostingConnection[]>("/api/hosting", signal),
    enabled: useReady() && enabled,
  });

export interface HostingForm { kind: HostingKind; base_url: string; user: string | null; token: string }

export const useHostingTest = () =>
  useAction((b: HostingForm) => post<{ ok: boolean; version: string | null; domain_count: number }>("/api/hosting/test", b));

export const useHostingAdd = () =>
  useAction((b: HostingForm & { name: string }) => post<HostingConnection>("/api/hosting", b), [["hosting"], ["audit"], ["credentials"]]);

export const useHostingRemove = () =>
  useAction((name: string) => del<{ ok: boolean }>(`/api/hosting/${encodeURIComponent(name)}`), [["hosting"], ["audit"], ["credentials"]]);

export const useHostingDomains = (name: string | null) =>
  useQuery({
    queryKey: ["hosting", "domains", name],
    queryFn: ({ signal }) => get<HostingDomains>(`/api/hosting/${encodeURIComponent(name ?? "")}/domains`, signal),
    enabled: useReady() && name !== null,
    staleTime: 60_000,
  });

export const useHostingAddProject = () =>
  useAction(({ name, domain }: { name: string; domain: string }) =>
    post<{ project_id: number; name: string; job_id: number; crawl_started: boolean }>(`/api/hosting/${encodeURIComponent(name)}/add-project`, { domain }),
    [["hosting"], ["setup"], ["projects"], ["jobs"], ["dashboard"]]);

/** Yalnız site adresiyle proje: var olan proje ekleme ve tarama uçları. Tarama başlatılamazsa proje kalır, nedeni ayrı
 * döner (bütün işlemi yeniden denemek "alan adı başka projede" hatası verirdi). */
export const useAddSiteByAddress = () =>
  useAction(async ({ host, name }: { host: string; name: string }) => {
    const p = await post<ProjectDetail>("/api/projects", { name, primary_domain: host });
    const crawl_error = await post<unknown>(`/api/projects/${p.id}/crawl`, { mode: "full" })
      .then(() => null, (e: unknown) => (e instanceof Error ? e.message : tr.errors.generic));
    return { project_id: p.id, name: p.name, crawl_started: crawl_error === null, crawl_error, notes_tr: [] as string[] };
  }, [["setup"], ["projects"], ["jobs"], ["dashboard"]]);

export const useSetupPickFolder = () => useAction(() => post<{ path: string | null }>("/api/setup/pick-folder"));

export const useSetupInspectFolder = () => useAction((path: string) => post<SetupFolderInfo>("/api/setup/inspect-folder", { path }));

export const useSetupAddProject = () =>
  useAction((b: { path: string; name?: string | null; domain?: string | null }) => post<SetupAddResult>("/api/setup/add-project", b),
    [["setup"], ["projects"], ["jobs"], ["dashboard"]]);

export const useStrategyQuickSetup = () =>
  useAction(() => post<StrategyQuickSetupResult>("/api/strategy-setup", { confirm: true }), [["strategies"], ["dashboard"], ["findings"], ["jobs"]]);

/** Proje × kural kategorisi sayıları (bulgu olayıyla yenilenir). */
export const useReadiness = (projectId?: number) =>
  useQuery({
    queryKey: ["findings", "readiness", projectId ?? "all"],
    queryFn: ({ signal }) => get<ReadinessResponse>(projectId ? `/api/readiness?project_id=${projectId}` : "/api/readiness", signal),
    enabled: useReady(),
  });

/** Tüm projeler özeti (Görseller, GEO, Performans, Güvenlik, UI Testleri). */
export const useOverview = <A extends OverviewArea>(area: A) =>
  useQuery({ queryKey: ["overview", area], queryFn: ({ signal }) => get<OverviewResponse<A>>(`/api/overview/${area}`, signal), enabled: useReady(), refetchInterval: 60000 });

export const useOverviewScanAll = (area: "images" | "geo" | "security" | "uitest") =>
  useAction(() => post<OverviewScanResult>(`/api/overview/${area}/scan`, { confirm: true }), [["overview", area], ["jobs"]]);

export const useToday = (limit = 50) =>
  useQuery({ queryKey: ["dashboard", "today", limit], queryFn: ({ signal }) => get<TodayResponse>(`/api/dashboard/today?limit=${limit}`, signal), enabled: useReady(), refetchInterval: 60000 });

export const useQueueSummary = () =>
  useQuery({ queryKey: ["dashboard", "queue"], queryFn: ({ signal }) => get<QueueSummary>("/api/dashboard/queue", signal), enabled: useReady(), refetchInterval: 60000 });

export const usePageIntelligence = (pageId: number) =>
  useQuery({ queryKey: ["findings", "pageIntelligence", pageId], queryFn: ({ signal }) => get<PageIntelligence>(`/api/pages/${pageId}/intelligence`, signal), enabled: useReady() && pageId > 0 });

// --- Faz 6: Görev Motoru ---------------------------------------------------------------------------
export interface TaskFilters {
  projectId?: number;
  status?: TaskStatus;
  category?: string;
  severity?: string;
  risk?: string;
  actionChannel?: string;
  assignee?: string;
  /** Faz 42: belirli kişiye atananlar ya da atanmamışlar. */
  assigneeUserId?: number;
  unassigned?: boolean;
  limit?: number;
}

export const useTasks = (f: TaskFilters = {}) => {
  const q = new URLSearchParams({ limit: String(f.limit ?? 300) });
  if (f.projectId) q.set("project_id", String(f.projectId));
  if (f.status) q.set("status", f.status);
  if (f.category) q.set("category", f.category);
  if (f.severity) q.set("severity", f.severity);
  if (f.risk) q.set("risk", f.risk);
  if (f.actionChannel) q.set("action_channel", f.actionChannel);
  if (f.assignee) q.set("assignee", f.assignee);
  if (f.assigneeUserId) q.set("assignee_user_id", String(f.assigneeUserId));
  if (f.unassigned) q.set("unassigned", "true");
  return useQuery({
    queryKey: ["tasks", "list", f],
    queryFn: ({ signal }) => get<Task[]>(`/api/tasks?${q}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });
};

export const useTaskBoard = (projectId?: number, who: { assigneeUserId?: number; unassigned?: boolean } = {}) => {
  const q = new URLSearchParams();
  if (projectId) q.set("project_id", String(projectId));
  if (who.assigneeUserId) q.set("assignee_user_id", String(who.assigneeUserId));
  if (who.unassigned) q.set("unassigned", "true");
  return useQuery({
    queryKey: ["tasks", "board", projectId ?? 0, who],
    queryFn: ({ signal }) => get<TaskBoard>(`/api/tasks/board${q.size ? `?${q}` : ""}`, signal),
    enabled: useReady(),
    refetchInterval: 60000,
  });
};

export const useTaskDetail = (id: number | null) =>
  useQuery({
    queryKey: ["tasks", "detail", id],
    queryFn: ({ signal }) => get<TaskDetail>(`/api/tasks/${id}`, signal),
    enabled: useReady() && id !== null,
  });

export const useClusterTaskPreview = (clusterKey: string | null, projectId: number | undefined) =>
  useQuery({
    queryKey: ["tasks", "clusterPreview", clusterKey, projectId],
    queryFn: ({ signal }) => get<ClusterTaskPreview>(`/api/findings/clusters/${clusterKey}/task-preview?project_id=${projectId}`, signal),
    enabled: useReady() && clusterKey !== null && projectId !== undefined,
  });

export const useCreateTaskFromFinding = () =>
  useAction(
    ({ findingId, actionChannel, titleTr, assignee }: { findingId: number; actionChannel: string; titleTr?: string; assignee?: string }) =>
      post<TaskDetail>(`/api/findings/${findingId}/create-task`, { action_channel: actionChannel, title_tr: titleTr, assignee }),
    [["tasks"], ["findings"]],
  );

export const useCreateTaskFromCluster = () =>
  useAction(
    ({ clusterKey, projectId, actionChannel, titleTr, assignee }:
      { clusterKey: string; projectId: number; actionChannel: string; titleTr?: string; assignee?: string }) =>
      post<TaskDetail>(`/api/findings/clusters/${clusterKey}/create-task`,
        { project_id: projectId, action_channel: actionChannel, title_tr: titleTr, assignee }),
    [["tasks"], ["findings"]],
  );

export const useTaskTransition = () =>
  useAction(
    ({ id, status, note_tr }: { id: number; status: TaskStatus; note_tr?: string }) =>
      post<TaskDetail>(`/api/tasks/${id}/transition`, { status, note_tr }),
    [["tasks"], ["findings"]],
  );

export const useTaskApprove = () =>
  useAction(
    ({ id, note_tr }: { id: number; note_tr: string }) => post<TaskDetail>(`/api/tasks/${id}/approve`, { note_tr }),
    [["tasks"]],
  );

// --- Faz 42: Ekip iş akışı ---------------------------------------------------------------------------

export const useTeamMembers = (projectId?: number) =>
  useQuery({
    queryKey: ["team", "members", projectId ?? 0],
    queryFn: ({ signal }) => get<TeamMember[]>(`/api/team/members${projectId ? `?project_id=${projectId}` : ""}`, signal),
    enabled: useReady(),
    staleTime: 60_000,
  });

export const useTeamActivity = (f: { projectId?: number; actor?: string; includeSystem?: boolean; limit?: number } = {}) => {
  const q = new URLSearchParams({ limit: String(f.limit ?? 150) });
  if (f.projectId) q.set("project_id", String(f.projectId));
  if (f.actor) q.set("actor", f.actor);
  if (f.includeSystem) q.set("include_system", "true");
  return useQuery({
    queryKey: ["audit", "team", f],
    queryFn: ({ signal }) => get<TeamActivity>(`/api/team/activity?${q}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
  });
};

export const useTaskComments = (taskId: number | null) =>
  useQuery({
    queryKey: ["tasks", "comments", taskId],
    queryFn: ({ signal }) => get<TaskComment[]>(`/api/tasks/${taskId}/comments`, signal),
    enabled: useReady() && taskId !== null,
  });

export const useTaskAssign = () =>
  useAction(({ id, userId }: { id: number; userId: number | null }) => post<TaskDetail>(`/api/tasks/${id}/assign`, { user_id: userId }),
    [["tasks"], ["team"]]);

export const useTaskClaim = () =>
  useAction(({ id, force }: { id: number; force?: boolean }) => post<TaskDetail>(`/api/tasks/${id}/claim`, { force: !!force }),
    [["tasks"], ["team"]]);

export const useTaskRelease = () =>
  useAction((id: number) => post<TaskDetail>(`/api/tasks/${id}/release`), [["tasks"], ["team"]]);

export const useTaskCommentAdd = () =>
  useAction(({ taskId, body }: { taskId: number; body: string }) => post<TaskComment>(`/api/tasks/${taskId}/comments`, { body }),
    [["tasks"]]);

export const useTaskCommentEdit = () =>
  useAction(({ id, body }: { id: number; body: string }) => patch<TaskComment>(`/api/task-comments/${id}`, { body }), [["tasks"]]);

export const useTaskCommentDelete = () =>
  useAction((id: number) => del<{ deleted: boolean }>(`/api/task-comments/${id}`), [["tasks"]]);

export const useUserProjects = (userId: number | null) =>
  useQuery({
    queryKey: ["users", userId, "projects"],
    queryFn: ({ signal }) => get<ProjectAccess>(`/api/users/${userId}/projects`, signal),
    enabled: useReady() && userId !== null,
  });

export const useSetUserProjects = () =>
  useAction(({ userId, allProjects, projectIds }: { userId: number; allProjects: boolean; projectIds: number[] }) =>
    put<ProjectAccess>(`/api/users/${userId}/projects`, { all_projects: allProjects, project_ids: projectIds }),
  [["users"], ["team"], ["projects"]]);

// --- Faz 11: Performans / UI -----------------------------------------------------------------------

export const usePerformanceSummary = (projectId: number) =>
  useQuery({
    queryKey: ["performance", "summary", projectId],
    queryFn: ({ signal }) => get<PerformanceSummary>(`/api/projects/${projectId}/performance/summary`, signal),
    enabled: useReady() && projectId > 0,
  });

export const usePerformanceHistory = (projectId: number, url: string | null) =>
  useQuery({
    queryKey: ["performance", "history", projectId, url],
    queryFn: ({ signal }) => get<PerformanceHistory>(`/api/projects/${projectId}/performance/history?url=${encodeURIComponent(url ?? "")}`, signal),
    enabled: useReady() && projectId > 0 && url !== null,
  });

export const useMeasurePerformance = (projectId: number) =>
  useAction(
    () => post<{ job_id: number }>("/api/jobs", { kind: "performance.measure", payload: {}, project_id: projectId }),
    [["performance", "summary", String(projectId)]],
  );

export const useUiTestConfig = (projectId: number) =>
  useQuery({
    queryKey: ["uitest", "config", projectId],
    queryFn: ({ signal }) => get<UiTestConfig>(`/api/projects/${projectId}/uitest/config`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useSetUiTestConfig = (projectId: number) =>
  useAction(
    (body: { dark_mode_method: string; dark_mode_selector?: string | null; devices?: string[] }) =>
      put<UiTestConfig>(`/api/projects/${projectId}/uitest/config`, body),
    [["uitest", "config", String(projectId)]],
  );

export const useUiTestLatest = (projectId: number) =>
  useQuery({
    queryKey: ["uitest", "latest", projectId],
    queryFn: ({ signal }) => get<UiTestLatest>(`/api/projects/${projectId}/uitest/latest`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useUiTestRuns = (projectId: number) =>
  useQuery({
    queryKey: ["uitest", "runs", projectId],
    queryFn: ({ signal }) => get<UiTestRunsList>(`/api/projects/${projectId}/uitest/runs`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useUiTestScreenshot = (projectId: number, resultId: number | null) =>
  useQuery({
    queryKey: ["uitest", "screenshot", projectId, resultId],
    queryFn: ({ signal }) =>
      get<{ content_type: string; data_base64: string }>(`/api/projects/${projectId}/uitest/results/${resultId}/screenshot`, signal),
    enabled: useReady() && projectId > 0 && resultId !== null,
    staleTime: Infinity,
  });

export const useRunUiTest = (projectId: number) =>
  useAction(
    () => post<{ job_id: number }>("/api/jobs", { kind: "uitest.run", payload: {}, project_id: projectId }),
    [["uitest", "latest", String(projectId)], ["uitest", "runs", String(projectId)]],
  );

// --- Faz 28: UI kapsamı -------------------------------------------------------------------------------
const COVERAGE_KEYS = (projectId: number): string[][] =>
  [["uitest", "coverage", String(projectId)], ["overview", "uitest"]];

export const useUiCoverageSummary = (projectId: number) =>
  useQuery({
    queryKey: ["uitest", "coverage", "summary", projectId],
    queryFn: ({ signal }) => get<UiCoverageSummary>(`/api/projects/${projectId}/uitest/coverage`, signal),
    enabled: useReady() && projectId > 0,
  });

/** Kapsam listesi çekirdekte sayfalıdır (varsayılan 50); `offset` ile sonraki sayfalar istenir. */
export const UI_COVERAGE_PAGE_LIMIT = 50;

export const useUiCoveragePages = (projectId: number, state?: string | null, q?: string, offset = 0, limit = UI_COVERAGE_PAGE_LIMIT) =>
  useQuery({
    queryKey: ["uitest", "coverage", "pages", projectId, state ?? null, q ?? "", offset, limit],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams();
      if (state) params.set("state", state);
      if (q) params.set("q", q);
      params.set("limit", String(limit));
      params.set("offset", String(offset));
      const qs = params.toString();
      return get<UiCoveragePagesList>(`/api/projects/${projectId}/uitest/coverage/pages${qs ? `?${qs}` : ""}`, signal);
    },
    enabled: useReady() && projectId > 0,
  });

export const useUiCoverageEvents = (projectId: number, url?: string | null) =>
  useQuery({
    queryKey: ["uitest", "coverage", "events", projectId, url ?? null],
    queryFn: ({ signal }) => {
      const qs = url ? `?url=${encodeURIComponent(url)}` : "";
      return get<{ events: UiCoverageEvent[] }>(`/api/projects/${projectId}/uitest/coverage/events${qs}`, signal);
    },
    enabled: useReady() && projectId > 0,
  });

export const useApproveUiCoverage = (projectId: number) =>
  useAction(
    (body: { urls: string[]; note?: string | null; accept_issues?: boolean }) =>
      post(`/api/projects/${projectId}/uitest/coverage/approve`, body),
    COVERAGE_KEYS(projectId),
  );

export const useUnapproveUiCoverage = (projectId: number) =>
  useAction(
    (body: { urls: string[] }) => post(`/api/projects/${projectId}/uitest/coverage/unapprove`, body),
    COVERAGE_KEYS(projectId),
  );

export const useRetestUiCoverage = (projectId: number) =>
  useAction(
    (body: { urls: string[] }) => post<{ job_id: number }>(`/api/projects/${projectId}/uitest/coverage/retest`, body),
    COVERAGE_KEYS(projectId),
  );

export const useRunUiCoverage = (projectId: number) =>
  useAction(
    () => post<{ job_id: number }>(`/api/projects/${projectId}/uitest/coverage/run`, { confirm: true }),
    COVERAGE_KEYS(projectId),
  );

// --- Faz 12: Security (yalnızca pasif) ---------------------------------------------------------------

export const useSecurityLatest = (projectId: number) =>
  useQuery({
    queryKey: ["security", "latest", projectId],
    queryFn: ({ signal }) => get<SecurityLatest>(`/api/projects/${projectId}/security/latest`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useSecurityHistory = (projectId: number) =>
  useQuery({
    queryKey: ["security", "history", projectId],
    queryFn: ({ signal }) => get<SecurityScanListItem[]>(`/api/projects/${projectId}/security/history`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useRunSecurityScan = (projectId: number) =>
  useAction(
    () => post<{ job_id: number }>(`/api/projects/${projectId}/security/scan`, {}),
    [["security", "latest", String(projectId)], ["security", "history", String(projectId)]],
  );

// --- Faz 13: GEO --------------------------------------------------------------------------------

export const useGeoLatest = (projectId: number) =>
  useQuery({
    queryKey: ["geo", "latest", projectId],
    queryFn: ({ signal }) => get<GeoLatest>(`/api/projects/${projectId}/geo/latest`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useGeoHistory = (projectId: number) =>
  useQuery({
    queryKey: ["geo", "history", projectId],
    queryFn: ({ signal }) => get<GeoScanListItem[]>(`/api/projects/${projectId}/geo/history`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useRunGeoScan = (projectId: number) =>
  useAction(
    () => post<{ job_id: number }>(`/api/projects/${projectId}/geo/scan`, {}),
    [["geo", "latest", String(projectId)], ["geo", "history", String(projectId)]],
  );

export const useGeoLogSource = (projectId: number) =>
  useQuery({
    queryKey: ["geo", "log-source", projectId],
    queryFn: ({ signal }) => get<GeoLogSource>(`/api/projects/${projectId}/geo/log-source`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useSetGeoLogSource = (projectId: number) =>
  useAction(
    (sourceKind: string) => put<GeoLogSource>(`/api/projects/${projectId}/geo/log-source`, { source_kind: sourceKind }),
    [["geo", "log-source", String(projectId)]],
  );

export const useImportGeoLogFile = (projectId: number) =>
  useAction(
    (content: string) => post<{ imported: number }>(`/api/projects/${projectId}/geo/log-import`, { content }),
    [["geo", "log-summary", String(projectId)]],
  );

export const useGeoLogSummary = (projectId: number) =>
  useQuery({
    queryKey: ["geo", "log-summary", projectId],
    queryFn: ({ signal }) => get<GeoLogSummary>(`/api/projects/${projectId}/geo/log-summary`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useGeoAiVisibilityConfig = (projectId: number) =>
  useQuery({
    queryKey: ["geo", "ai-visibility", projectId],
    queryFn: ({ signal }) => get<GeoAiVisibilityConfig>(`/api/projects/${projectId}/geo/ai-visibility`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useRunGeoAiVisibility = (projectId: number) =>
  useAction(() => post<void>(`/api/projects/${projectId}/geo/ai-visibility/run`, {}));

// --- Faz 15: Etki Ölçümü -------------------------------------------------------------------------

export const useImpactMeasurableTasks = (projectId: number) =>
  useQuery({
    queryKey: ["impact", "measurable-tasks", projectId],
    queryFn: ({ signal }) => get<ImpactMeasurableTask[]>(`/api/projects/${projectId}/impact/measurable-tasks`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useImpactMeasure = (taskId: number | null) =>
  useQuery({
    queryKey: ["impact", "measure", taskId],
    queryFn: ({ signal }) => get<ImpactMeasureResult>(`/api/impact/tasks/${taskId}/measure`, signal),
    enabled: useReady() && !!taskId,
  });

export const useImpactCalendar = (projectId: number) =>
  useQuery({
    queryKey: ["impact", "calendar", projectId],
    queryFn: ({ signal }) => get<ImpactCalendarNote[]>(`/api/projects/${projectId}/impact/calendar`, signal),
    enabled: useReady() && projectId > 0,
  });

export const useAddImpactCalendarNote = (projectId: number) =>
  useAction(
    (body: { kind: string; date_start: string; date_end?: string | null; title_tr: string; note_tr?: string | null }) =>
      post<ImpactCalendarNote>("/api/impact/calendar", { project_id: projectId, ...body }),
    [["impact", "calendar", String(projectId)]],
  );

// --- Faz 16: Raporlar -------------------------------------------------------------------------------
export const useGenerateReport = (projectId: number) =>
  useAction((format: ReportFormat) => post<ReportResult>(`/api/projects/${projectId}/report?format=${format}`));

// --- Yerel repo: bekleyen commit / push ---------------------------------------------------------

/** Ekrana her girişte uzak depolar da taranır (fetch); başkasının push ettiği commit'ler "Çekilecek" olarak görünür. */
export const useLocalRepoPending = () =>
  useQuery({
    queryKey: ["localrepo"],
    queryFn: ({ signal }) => get<LocalRepoPending>("/api/localrepo/pending?fetch=true", signal),
    enabled: useReady(),
    refetchOnMount: "always",
    refetchOnWindowFocus: false,
    staleTime: 0,
  });

/** Uzak depo taraması (fetch) sürerken bilgisayardaki durum hemen görünsün diye taramasız hızlı okuma. Tam liste
 * gelince kapatılır (`enabled`); anahtarı ayrıdır, ["localrepo"] yenilemeleri bunu yeniden çağırmaz. */
export const useLocalRepoQuick = (enabled: boolean) =>
  useQuery({
    queryKey: ["localrepoQuick"],
    queryFn: ({ signal }) => get<LocalRepoPending>("/api/localrepo/pending", signal),
    enabled: useReady() && enabled,
    refetchOnWindowFocus: false,
    staleTime: 0,
  });

export const useLocalRepoPullOne = () =>
  useAction((id: number) => post<LocalRepoResult>(`/api/localrepo/${id}/pull`, { confirm: true }), [["localrepo"], ["audit"]]);

export const useLocalRepoPullAll = () =>
  useAction(() => post<LocalRepoResult[]>("/api/localrepo/pull-all", { confirm: true }), [["localrepo"], ["audit"]]);

export const useLocalRepoPushOne = () =>
  useAction(({ id, message }: { id: number; message: string }) =>
    post<LocalRepoResult>(`/api/localrepo/${id}/commit-push`, { confirm: true, message }), [["localrepo"], ["localrepoNav"], ["audit"]]);

export const useLocalRepoPushAll = () =>
  useAction((message: string) => post<LocalRepoResult[]>("/api/localrepo/commit-push-all", { confirm: true, message }),
    [["localrepo"], ["localrepoNav"], ["deployQueue"], ["audit"]]);

/** Menüdeki "push bekliyor" rozeti: taramasız (fetch yok) yerel durum, dakikada bir ve pencereye dönülünce. Push
 * çoğu zaman DevKubbe dışından (panel, terminal) yapılır; rozet bunu en geç bir dakikada görür. */
export const useLocalRepoNav = (enabled = true) =>
  useQuery({
    queryKey: ["localrepoNav"],
    queryFn: ({ signal }) => get<LocalRepoPending>("/api/localrepo/pending", signal),
    enabled: useReady() && enabled,
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
    staleTime: 30_000,
  });

/** Toplu push'un deploy sırası; "localrepo.queue" olayıyla anında, sıra doluyken ayrıca 10 sn'de bir tazelenir. */
export const useDeployQueue = () =>
  useQuery({
    queryKey: ["deployQueue"],
    queryFn: ({ signal }) => get<{ trains: DeployQueueTrain[] }>("/api/localrepo/queue", signal),
    enabled: useReady(),
    refetchInterval: (q) => (q.state.data?.trains.length ? 10000 : false),
  });

export const useDeployQueueCancel = () =>
  useAction(() => post<{ ok: boolean; removed: string[] }>("/api/localrepo/queue/cancel"), [["deployQueue"], ["audit"]]);

export const useSetLocalRepoPath = () =>
  useAction(({ id, path }: { id: number; path: string }) => patch<ProjectDetail>(`/api/projects/${id}`, { local_repo_path: path }),
    [["localrepo"], ["projects"]]);

/** Listeden çıkar / geri ekle: tarama beklenmeden önbellek hemen güncellenir. */
export const useLocalRepoVisibility = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, hidden }: { id: number; hidden: boolean; name: string }) =>
      post<{ ok: boolean }>(`/api/localrepo/${id}/visibility`, { hidden }),
    onSuccess: (_r, { id, hidden, name }) => {
      if (hidden) {
        qc.setQueryData<LocalRepoPending>(["localrepo"], (d) => d && {
          ...d,
          repos: d.repos.filter((x) => x.project_id !== id),
          unconfigured: d.unconfigured.filter((x) => x.project_id !== id),
          hidden: [...(d.hidden ?? []), { project_id: id, name }],
        });
        void qc.invalidateQueries({ queryKey: ["coolify"] });
      } else {
        void qc.invalidateQueries({ queryKey: ["localrepo"] });
        void qc.invalidateQueries({ queryKey: ["coolify"] });
      }
      void qc.invalidateQueries({ queryKey: ["audit"] });
    },
  });
};

/** Sunucu kipi: projenin bu kişinin bilgisayarındaki klasör bağını kaldırır (klasöre dokunulmaz). */
export const useLocalRepoUnmap = () =>
  useAction((id: number) => post<{ ok: boolean }>(`/api/localrepo/${id}/unmap`), [["localrepo"]]);

export const useLocalRepoAddFolder = () =>
  useAction((b: { path: string; project_id?: number | null; name?: string | null }) =>
    post<{ ok: boolean; project_id: number }>("/api/localrepo/add-folder", b), [["localrepo"], ["projects"], ["coolify"]]);

export const useCommitDetail = (projectId: number | null, sha: string | null) =>
  useQuery({
    queryKey: ["commit", projectId, sha],
    queryFn: ({ signal }) => get<CommitDetail>(`/api/localrepo/${projectId}/commit/${sha}`, signal),
    enabled: useReady() && projectId !== null && !!sha && sha !== "HEAD",
    staleTime: Infinity,
  });

// --- Coolify deploy takibi -----------------------------------------------------------------------

/** Deploy sürerken 10 sn'de bir, değilse dakikada bir; ayrıca "coolify.*" olaylarında anında yenilenir. */
export const useCoolifyOverview = () =>
  useQuery({
    queryKey: ["coolify"],
    queryFn: ({ signal }) => get<CoolifyOverview>("/api/coolify/overview", signal),
    enabled: useReady(),
    refetchInterval: (q) => (q.state.data?.apps.some((a) => a.active) ? 10000 : 60000),
  });

export const useCoolifyAddServer = () =>
  useAction((b: { name: string; base_url: string; token: string }) => post<CoolifyServer>("/api/coolify/servers", b),
    [["coolify"], ["audit"]]);

export const useCoolifyUpdateServer = () =>
  useAction(({ id, ...b }: { id: number; base_url?: string; token?: string; enabled?: boolean }) =>
    patch<CoolifyServer>(`/api/coolify/servers/${id}`, b), [["coolify"], ["audit"]]);

export const useCoolifySync = () => useAction(() => post<Record<string, unknown>>("/api/coolify/sync"), [["coolify"]]);

export const useCoolifyLinkApp = () =>
  useAction(({ id, ...b }: { id: number; mode: "manual" | "ignored" | "auto"; project_id?: number | null }) =>
    post<Record<string, unknown>>(`/api/coolify/apps/${id}/link`, b), [["coolify"], ["localrepo"], ["audit"]]);

/** Faz 60: Coolify'da yeniden dağıtım (dalın son commit'i; push gerekmez). Yalnız yönetici, açık onayla. */
export const useCoolifyRedeploy = () =>
  useAction(({ id, force }: { id: number; force: boolean }) =>
    post<{ ok: boolean; deployment_uuid: string | null }>(`/api/coolify/apps/${id}/redeploy`, { confirm: true, force }),
    [["coolify"], ["audit"]]);

export const useCoolifyCreateProject = () =>
  useAction((id: number) => post<ProjectDetail>(`/api/coolify/apps/${id}/create-project`),
    [["coolify"], ["localrepo"], ["projects"]]);

// --- Blog Merkezi ---------------------------------------------------------------------------------

export const useBlogOverview = () =>
  useQuery({ queryKey: ["blog", "overview"], queryFn: ({ signal }) => get<BlogOverviewRow[]>("/api/blog/overview", signal), enabled: useReady() });

/** Canlı kontrol işi sürerken liste kısa aralıkla tazelenir (bitince olayla da tazelenir). */
export const useBlogPosts = (projectId: number | null) =>
  useQuery({
    queryKey: ["blog", "posts", projectId],
    queryFn: ({ signal }) => get<BlogPostsResponse>(`/api/blog/${projectId}/posts`, signal),
    enabled: useReady() && projectId !== null,
    refetchInterval: (q) => (["queued", "running", "retrying"].includes(q.state.data?.live_job?.status ?? "") ? 5000 : false),
  });

export const useBlogPost = (projectId: number | null, slug: string | null) =>
  useQuery({
    queryKey: ["blog", "post", projectId, slug],
    queryFn: ({ signal }) => get<BlogPostDetail>(`/api/blog/${projectId}/posts/${encodeURIComponent(slug ?? "")}`, signal),
    enabled: useReady() && projectId !== null && !!slug,
  });

export const useBlogRefreshAll = () => useAction(() => post<BlogRefreshResult[]>("/api/blog/refresh-all", {}), [["blog"], ["jobs"]]);

export const useBlogRefresh = () => useAction((id: number) => post<BlogRefreshResult>(`/api/blog/${id}/refresh`, {}), [["blog"], ["jobs"]]);

export const useBlogRecheckAll = () =>
  useAction((id: number) => post<BlogRefreshResult>(`/api/blog/${id}/recheck-all`, { confirm: true }), [["blog"], ["jobs"], ["audit"]]);

export const useBlogPublish = () =>
  useAction(({ id, slugs, confirm, allowNoImage = false }: { id: number; slugs: string[]; confirm: boolean; allowNoImage?: boolean }) =>
    post<BlogPublishResult>(`/api/blog/${id}/publish`, { slugs, confirm, allow_no_image: allowNoImage }), [["blog"], ["localrepo"], ["audit"], ["radar"]]);

/** Faz 70: taslağın kapak görseli (base64, arayüzde hedef biçime dönüştürülmüş). */
export const usePutBlogImage = () =>
  useAction(({ id, slug, data }: { id: number; slug: string; data: string }) =>
    post<{ path: string; bytes: number; relocated: boolean; agent_name: string | null }>(`/api/blog/${id}/posts/${encodeURIComponent(slug)}/image`, { data }),
    [["blog"], ["localrepo"], ["audit"], ["radar"]]);

// --- Faz 70: makale stratejileri --------------------------------------------------------------------
export const useBlogStrategies = () =>
  useQuery({ queryKey: ["blogStrategy", "list"], queryFn: ({ signal }) => get<BlogStrategyRow[]>("/api/blog-strategies", signal), enabled: useReady() });

export const useBlogStrategy = (projectId: number | null) =>
  useQuery({
    queryKey: ["blogStrategy", "one", projectId],
    queryFn: ({ signal }) => get<BlogStrategyDetail>(`/api/blog-strategies/${projectId}`, signal),
    enabled: useReady() && projectId !== null,
  });

export const useSaveBlogStrategy = () =>
  useAction(({ id, content }: { id: number; content: string }) => put<BlogStrategyDetail>(`/api/blog-strategies/${id}`, { content }),
    [["blogStrategy"], ["audit"]]);

export const useBlogSetSource = () =>
  useAction(({ id, adapter }: { id: number; adapter: BlogAdapter | "auto" }) => put<unknown>(`/api/blog/${id}/source`, { adapter }),
    [["blog"], ["audit"]]);

// --- Faz 19: İndeksleme ve Sitemap ------------------------------------------------------------------

type Enqueued = { job_id: number; created: boolean };

/** Google girişi beklenirken ve Chrome açılırken durum sık yenilenir. */
export const useIndexingStatus = (enabled = true) =>
  useQuery({
    queryKey: ["indexing", "status"],
    queryFn: ({ signal }) => get<IndexingStatus>("/api/indexing/status", signal),
    enabled: useReady() && enabled,
    refetchInterval: (q) => (q.state.data?.google.login.state === "waiting" ? 2000 : 30000),
  });

export const useIndexingQuota = () =>
  useQuery({ queryKey: ["indexing", "quota"], queryFn: ({ signal }) => get<IndexingQuota>("/api/indexing/quota", signal), enabled: useReady() });

const INDEXING = [["indexing"]];

export const useIndexingImport = () =>
  useAction(() => post<IndexingImportResult>("/api/indexing/import/gsc-panel"), INDEXING);

export const useGoogleClientSecret = () =>
  useAction((text: string) => post<{ project_id: string | null }>("/api/indexing/google/client-secret", { text }), INDEXING);

export const useGoogleLogin = () => useAction(() => post<unknown>("/api/indexing/google/login"), INDEXING);

export const useGoogleLogout = () => useAction(() => post<unknown>("/api/indexing/google/logout"), INDEXING);

export const useChromeOpen = () => useAction(() => post<unknown>("/api/indexing/chrome/open"), INDEXING);

export const useChromeCheck = () => useAction(() => post<unknown>("/api/indexing/chrome/check"), INDEXING);

export const useAddBingKey = () =>
  useAction((key: string) => post<{ label: string; added: boolean }>("/api/indexing/bing/keys", { key }), INDEXING);

export const useRemoveBingKey = () =>
  useAction((label: string) => del<unknown>(`/api/indexing/bing/keys/${encodeURIComponent(label)}`), INDEXING);

export const useSetYandexToken = () =>
  useAction((token: string) => post<unknown>("/api/indexing/yandex/token", { token }), INDEXING);

export const useRemoveYandexToken = () => useAction(() => del<unknown>("/api/indexing/yandex/token"), INDEXING);

export const useEngineSync = () =>
  useAction((args: { project_id?: number | null; engines?: IndexEngine[] | null }) =>
    post<Enqueued>("/api/indexing/engines/sync", args), [["jobs"]]);

export const useIndexingProject = (projectId: number) =>
  useQuery({
    queryKey: ["indexing", "project", projectId],
    queryFn: ({ signal }) => get<IndexingProjectOverview>(`/api/projects/${projectId}/indexing`, signal),
    enabled: useReady() && projectId > 0,
  });

/** URL Denetimi listesinde en çok bu kadar (en yeni) sonuç gelir; arayüz sınırda not gösterir. */
export const INSPECTION_LIST_LIMIT = 300;

export const useUrlInspections = (projectId: number, verdict: "PASS" | "NOT_PASS" | "", q: string) =>
  useQuery({
    queryKey: ["indexing", "inspections", projectId, verdict, q],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ limit: String(INSPECTION_LIST_LIMIT) });
      if (verdict) params.set("verdict", verdict);
      if (q) params.set("q", q);
      return get<UrlInspection[]>(`/api/projects/${projectId}/indexing/inspections?${params.toString()}`, signal);
    },
    enabled: useReady() && projectId > 0,
    // Arama/süzgeç değişince eski liste yeni yanıt gelene kadar kalır: tablo her harfte iskelete dönmez. Başka
    // projenin listesi yer tutucu olarak gösterilmez.
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[2] === projectId ? prev : undefined),
  });

export const useInspectUrls = (projectId: number) =>
  useAction((args: { urls?: string[] | null; limit?: number }) =>
    post<Enqueued>(`/api/projects/${projectId}/indexing/inspect`, args), [["jobs"]]);

/** Gönderilmekte olan parti varsa liste sık yenilenir. */
export const useIndexBatches = (engine?: IndexEngine | "", projectId?: number) =>
  useQuery({
    queryKey: ["indexing", "batches", engine ?? "", projectId ?? 0],
    queryFn: () => {
      const params = new URLSearchParams();
      if (engine) params.set("engine", engine);
      if (projectId) params.set("project_id", String(projectId));
      return get<IndexBatch[]>(`/api/indexing/batches?${params.toString()}`);
    },
    enabled: useReady(),
    refetchInterval: (q) => ((q.state.data ?? []).some((b) => b.status === "approved" || b.status === "running") ? 4000 : false),
  });

export const useIndexBatch = (batchId: number | null) =>
  useQuery({
    queryKey: ["indexing", "batch", batchId],
    queryFn: ({ signal }) => get<IndexBatch>(`/api/indexing/batches/${batchId}`, signal),
    enabled: useReady() && !!batchId,
    refetchInterval: (q) => (q.state.data && ["approved", "running"].includes(q.state.data.status) ? 3000 : false),
  });

export const usePrepareBatch = () =>
  useAction((args: { engine: IndexEngine; project_ids?: number[] | null; limit?: number | null }) =>
    post<IndexBatch>("/api/indexing/batches", args), INDEXING);

export const useDecideBatch = () =>
  useAction(({ id, approve }: { id: number; approve: boolean }) =>
    post<IndexBatch>(`/api/indexing/batches/${id}/decide`, { approve }), INDEXING);

// --- Sitemap Merkezi (Faz 19b) --------------------------------------------------------------------

const SITEMAPS = [["indexing", "sitemaps"]];

export const useSitemapOverview = () =>
  useQuery({ queryKey: ["indexing", "sitemaps", "overview"], queryFn: ({ signal }) => get<SitemapOverview>("/api/indexing/sitemaps/overview", signal), enabled: useReady() });

export const useSitemapComparison = (projectId: number | null) =>
  useQuery({
    queryKey: ["indexing", "sitemaps", "comparison", projectId],
    queryFn: ({ signal }) => get<SitemapComparison>(`/api/projects/${projectId}/sitemap-comparison`, signal),
    enabled: useReady() && !!projectId,
  });

/** Gönderimde olan kayıt varsa liste sık yenilenir; bitince karşılaştırma da tazelenir. */
export const useSitemapRuns = (projectId: number | null, limit = 5) =>
  useQuery({
    queryKey: ["indexing", "sitemaps", "runs", projectId ?? 0, limit],
    queryFn: ({ signal }) => get<SitemapSubmitRun[]>(`/api/indexing/sitemaps/runs?limit=${limit}${projectId ? `&project_id=${projectId}` : ""}`, signal),
    enabled: useReady(),
    refetchInterval: (q) => ((q.state.data ?? []).some((r) => r.status === "queued" || r.status === "running") ? 3000 : false),
  });

/** Önizleme yan etkisizdir; pencere her açıldığında taze hesaplanır. */
export const useSitemapPreview = (args: SitemapSubmitArgs | null) =>
  useQuery({
    queryKey: ["indexing", "sitemaps", "preview", args],
    queryFn: () => post<SitemapPlan>("/api/indexing/sitemaps/submit/preview", args),
    enabled: useReady() && !!args,
    gcTime: 0,
    staleTime: 0,
  });

export const useSitemapSubmit = () =>
  useAction((args: SitemapSubmitArgs) => post<SitemapSubmitRun>("/api/indexing/sitemaps/submit", args), SITEMAPS);

export const useSitemapRefresh = () =>
  useAction((args: { project_id: number | null }) => post<Enqueued>("/api/indexing/sitemaps/refresh", args), [["jobs"]]);

// --- İndeksleme Etkinlik paneli (Faz 19c) ------------------------------------------------------------

/** Etkin iş varken 2 sn, yokken 15 sn aralıkla yoklanır; ayrıca iş olayları (SSE) "jobs" anahtarını tazeler. */
export const useIndexingActivity = (projectId: number | null) =>
  useQuery({
    queryKey: ["jobs", "indexing-activity", projectId ?? 0],
    queryFn: ({ signal }) => get<IndexingActivity>(`/api/indexing/activity?limit=15${projectId ? `&project_id=${projectId}` : ""}`, signal),
    enabled: useReady(),
    refetchInterval: (q) => ((q.state.data?.active.length ?? 0) > 0 ? 2000 : 15000),
  });

export const useIndexingSites = () =>
  useQuery({ queryKey: ["indexing", "sites"], queryFn: ({ signal }) => get<IndexingSiteRow[]>("/api/indexing/sites", signal), enabled: useReady() });

export const useCancelJob = () =>
  useAction((id: number) => post<{ status: string }>(`/api/jobs/${id}/cancel`), [["jobs"]]);

/** İş adımları; iş sürerken 2 sn aralıkla tazelenir. */
export const useJobLogsLive = (id: number | null, live: boolean) =>
  useQuery({
    queryKey: ["job", id, "logs"],
    queryFn: ({ signal }) => get<JobLog[]>(`/api/jobs/${id}/logs`, signal),
    enabled: useReady() && id !== null,
    refetchInterval: live ? 2000 : false,
  });

// --- Kontrol Takvimi ------------------------------------------------------------------------------

export const useCalendar = (projectId: number | null) =>
  useQuery({
    queryKey: ["calendar", "items", projectId],
    queryFn: ({ signal }) => get<CalendarList>(`/api/calendar/items${projectId === null ? "" : `?project_id=${projectId}`}`, signal),
    enabled: useReady(),
    // Faz 51: "Görevi yap" çalışması sürerken madde durumu (Claude dosyada kapattı mı) kendiliğinden tazelenir.
    refetchInterval: (q) => (q.state.data?.items.some((it) => it.claude_run?.status === "kuyrukta" || it.claude_run?.status === "calisiyor") ? 3000 : false),
  });

export const useCalendarSummary = () =>
  useQuery({ queryKey: ["calendar", "summary"], queryFn: ({ signal }) => get<CalendarSummary>("/api/calendar/summary", signal), enabled: useReady(), refetchInterval: 300_000 });

export const useCalendarCreate = () => useAction((body: CalendarItemInput) => post<CalendarItem>("/api/calendar/items", body), [["calendar"]]);
/** Madde değiştiren işlem: yanıttaki güncel madde listeye hemen yazılır (sunucuda tam liste birkaç saniye
 * sürebilir; beklerken düğme "çalışmıyor" görünüyordu), ardından liste ve özet arka planda tazelenir. */
function useCalendarItemAction<TArgs>(fn: (args: TArgs) => Promise<CalendarItem>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (item) => {
      qc.setQueriesData<CalendarList>({ queryKey: ["calendar", "items"] }, (old) =>
        old && { ...old, items: old.items.map((it) => (it.id === item.id ? item : it)) });
      void qc.invalidateQueries({ queryKey: ["calendar"] });
    },
  });
}
export const useCalendarSetStatus = () =>
  useCalendarItemAction(({ id, status, note }: { id: number; status: CalendarStatus; note?: string | null }) =>
    post<CalendarItem>(`/api/calendar/items/${id}/status`, { status, note: note ?? null }));
export const useCalendarPostpone = () =>
  useCalendarItemAction(({ id, due_date, note }: { id: number; due_date: string; note?: string | null }) =>
    post<CalendarItem>(`/api/calendar/items/${id}/postpone`, { due_date, note: note ?? null }));
// Faz 51: "Görevi yap" (Claude terminali) ve maddenin kod işi olup olmadığını düzeltme.
export const useCalendarSetMode = () =>
  useAction(({ id, mode }: { id: number; mode: CalendarMode | null }) =>
    post<CalendarItem>(`/api/calendar/items/${id}/mode`, { mode }), [["calendar"]]);
export const useStartCalendarTask = () =>
  useAction(({ id }: { id: number }) => post<ClaudeFixStartResult>(`/api/claude/calendar-items/${id}/fix-runs`, {}),
    [["calendar"], ["claudeFixRun"]]);
/** Faz 51b: zamanı gelen tüm Claude işleri; proje başına bir oturum, pencereler sırayla açılır. */
export const useStartAllCalendarTasks = () =>
  useAction(({ projectId, waiting = false }: { projectId: number | null; waiting?: boolean }) =>
    post<CalendarRunAllResult>("/api/claude/calendar/run-all", { project_id: projectId, waiting }), [["calendar"], ["claudeFixRun"]]);
/** Faz 98: "Otomatik yap" — zamanı gelen görevler her gün ayarlı saatte kendiliğinden başlar. */
export const useCalendarAuto = () =>
  useQuery({
    queryKey: ["calendar", "auto"],
    queryFn: ({ signal }) => get<CalendarAuto>("/api/claude/calendar/auto", signal),
    enabled: useReady(),
  });
export const useSetCalendarAuto = () =>
  useAction((body: { enabled?: boolean; at?: string }) => post<CalendarAuto>("/api/claude/calendar/auto", body),
    [["calendar"]]);
export const useCalendarRescan = () => useAction(() => post<{ projects: number; items: number; errors: number }>("/api/calendar/rescan", {}), [["calendar"]]);

// --- Faz 56: SEO Çalışmaları ------------------------------------------------------------------------
export const useSeoWorks = (includeArchived = false) =>
  useQuery({
    queryKey: ["seoWorks", "board", includeArchived],
    queryFn: ({ signal }) => get<SeoWorkBoard>(`/api/seo-works?include_archived=${includeArchived}`, signal),
    enabled: useReady(),
  });

export const useSeoWork = (id: number | null) =>
  useQuery({
    queryKey: ["seoWorks", "detail", id],
    queryFn: ({ signal }) => get<SeoWorkDetail>(`/api/seo-works/${id}`, signal),
    enabled: useReady() && id !== null && id > 0,
  });

export const useProjectSeoWorks = (projectId: number) =>
  useQuery({
    queryKey: ["seoWorks", "project", projectId],
    queryFn: ({ signal }) => get<ProjectSeoWork[]>(`/api/projects/${projectId}/seo-works`, signal),
    enabled: useReady() && projectId > 0,
  });

export interface SeoWorkInput {
  title: string;
  category: SeoWorkCategory;
  description: string | null;
  reference: string | null;
}

export const useSaveSeoWork = () =>
  useAction(
    ({ id, body }: { id: number | null; body: SeoWorkInput }) =>
      id === null ? post<SeoWork>("/api/seo-works", body) : post<SeoWork>(`/api/seo-works/${id}`, body),
    [["seoWorks"]],
  );

export const useArchiveSeoWork = () =>
  useAction(({ id, archived }: { id: number; archived: boolean }) => post<SeoWork>(`/api/seo-works/${id}/archive`, { archived }), [["seoWorks"]]);

export const useSetSeoWorkCell = () =>
  useAction(
    ({ workId, projectId, body }: { workId: number; projectId: number; body: { status: SeoWorkStatus; work_date: string | null; note: string | null; evidence: string | null } }) =>
      post<SeoWorkCell>(`/api/seo-works/${workId}/projects/${projectId}`, body),
    // Etki sekmesi yapılan çalışmaları tarihli işaret olarak gösterir.
    [["seoWorks"], ["impact", "calendar"]],
  );

// Faz 56b: yayın yerleri. Silme yok; kalkan bağlantı "kaldırıldı" durumuna alınır.
export const useSaveSeoWorkLink = () =>
  useAction(
    ({ workId, projectId, linkId, body }: { workId: number; projectId: number; linkId: number | null; body: SeoWorkLinkInput }) =>
      linkId === null
        ? post<SeoWorkLink>(`/api/seo-works/${workId}/projects/${projectId}/links`, body)
        : post<SeoWorkLink>(`/api/seo-works/${workId}/links/${linkId}`, body),
    [["seoWorks"]],
  );

export const useImportSeoWorkLinks = () =>
  useAction(
    ({ workId, projectId, text, confirm }: { workId: number; projectId: number; text: string; confirm: boolean }) =>
      post<SeoWorkImportResult>(`/api/seo-works/${workId}/projects/${projectId}/links/import`, { text, confirm }),
    [["seoWorks"]],
  );

// --- Faz 59: Gelen Mesajlar -------------------------------------------------------------------------
export interface InboxFilter {
  projectId: number | null;
  status: InboxStatus | "acik" | "";
  kind: InboxKind | "";
  q: string;
  offset: number;
}

export const useInboxOverview = (enabled = true) =>
  useQuery({
    queryKey: ["inbox", "overview"],
    queryFn: ({ signal }) => get<InboxOverview>("/api/inbox", signal),
    enabled: useReady() && enabled,
    refetchInterval: 60_000,
  });

export const useInboxMessages = (f: InboxFilter, limit = 50) => {
  const q = new URLSearchParams({ limit: String(limit), offset: String(f.offset) });
  if (f.projectId !== null) q.set("project_id", String(f.projectId));
  if (f.status) q.set("status", f.status);
  if (f.kind) q.set("kind", f.kind);
  if (f.q.trim()) q.set("q", f.q.trim());
  return useQuery({
    queryKey: ["inbox", "messages", q.toString()],
    queryFn: ({ signal }) => get<InboxList>(`/api/inbox/messages?${q.toString()}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });
};

export const useSetInboxStatus = () =>
  useAction(
    ({ id, status, note }: { id: number; status: InboxStatus; note?: string }) =>
      post<InboxMessage>(`/api/inbox/messages/${id}`, note === undefined ? { status } : { status, note }),
    [["inbox"]],
  );

export const useInboxMarkRead = () =>
  useAction(({ projectId }: { projectId: number | null }) => post<{ updated: number }>("/api/inbox/mark-read", { project_id: projectId }), [["inbox"]]);

/** Anahtar yalnız gönderilir; hiçbir yanıtta geri dönmez. Boş bırakılırsa mevcut anahtar korunur. */
export const useSaveInboxSource = () =>
  useAction(
    ({ projectId, body }: { projectId: number; body: { endpoint_url?: string | null; token?: string | null; enabled?: boolean } }) =>
      post<InboxProject>(`/api/inbox/sources/${projectId}`, body),
    [["inbox"]],
  );

export const useTestInboxSource = () =>
  useAction(({ projectId }: { projectId: number }) => post<InboxTestResult>(`/api/inbox/sources/${projectId}/test`, {}), [["inbox"]]);

export const useInboxPoll = () =>
  useAction(({ projectId }: { projectId: number | null }) => post<{ job_id: number; created: boolean }>("/api/inbox/poll", { project_id: projectId }), [["jobs"]]);

// --- Faz 69: Gündem Radarı --------------------------------------------------------------------------
export interface RadarFilter {
  projectId: number | null;
  status: RadarStatus | "acik" | "kaldirildi" | "yazilabilir" | "yazildi" | "";
  days: number | null;
  minRelevance: number | null;
  q: string;
  offset: number;
}

export const useRadarOverview = (enabled = true) =>
  useQuery({
    queryKey: ["radar", "overview"],
    queryFn: ({ signal }) => get<RadarOverview>("/api/radar", signal),
    enabled: useReady() && enabled,
    refetchInterval: 120_000,
  });

export const useRadarTopics = (f: RadarFilter, limit = 50) => {
  const q = new URLSearchParams({ limit: String(limit), offset: String(f.offset) });
  if (f.projectId !== null) q.set("project_id", String(f.projectId));
  if (f.status) q.set("status", f.status);
  if (f.days) q.set("days", String(f.days));
  if (f.minRelevance !== null) q.set("min_relevance", String(f.minRelevance));
  if (f.q.trim()) q.set("q", f.q.trim());
  return useQuery({
    queryKey: ["radar", "topics", q.toString()],
    queryFn: ({ signal }) => get<RadarTopicList>(`/api/radar/topics?${q.toString()}`, signal),
    enabled: useReady(),
    placeholderData: keepPreviousData,
    refetchInterval: 120_000,
  });
};

export const useRadarTopic = (id: number | null) =>
  useQuery({
    queryKey: ["radar", "topic", id],
    queryFn: ({ signal }) => get<RadarTopic>(`/api/radar/topics/${id}`, signal),
    enabled: useReady() && id !== null,
  });

export const useSetRadarStatus = () =>
  useAction(
    ({ topicId, projectId, status, note }: { topicId: number; projectId: number; status: RadarStatus; note?: string }) =>
      post<RadarTopic>(`/api/radar/topics/${topicId}/status`, note === undefined ? { project_id: projectId, status } : { project_id: projectId, status, note }),
    [["radar"]],
  );

/** Faz 70: konuyu listeden kaldırır ya da geri alır (silinmez). */
export const useDismissRadarTopic = () =>
  useAction(({ topicId, dismissed }: { topicId: number; dismissed: boolean }) =>
    post<RadarTopic>(`/api/radar/topics/${topicId}/dismiss`, { dismissed }), [["radar"]]);

/** Faz 75: Blog Merkezi'ndeki yazıyı konuya bağlar ("bu konu için yazıldı/güncellendi"). */
export const useLinkRadarPost = () =>
  useAction(
    ({ topicId, projectId, slug, kind }: { topicId: number; projectId: number; slug: string; kind: "yeni" | "guncelleme" }) =>
      post<RadarTopic>(`/api/radar/topics/${topicId}/posts`, { project_id: projectId, slug, kind }),
    [["radar"]],
  );

/** Faz 75: yazı bağlantısını kaldırır (silinmez). */
export const useUnlinkRadarPost = () =>
  useAction(
    ({ topicId, projectId, slug }: { topicId: number; projectId: number; slug: string }) =>
      post<RadarTopic>(`/api/radar/topics/${topicId}/posts/remove`, { project_id: projectId, slug }),
    [["radar"]],
  );

export const useStartRadarArticle = () =>
  useAction(
    ({ topicId, projectId }: { topicId: number; projectId: number }) =>
      post<RadarArticleResult>(`/api/radar/topics/${topicId}/article`, { project_id: projectId }),
    [["radar"], ["claudeFixRuns"]],
  );

export const useRadarSources = () =>
  useQuery({ queryKey: ["radar", "sources"], queryFn: ({ signal }) => get<RadarSource[]>("/api/radar/sources", signal), enabled: useReady() });

export interface RadarSourceInput {
  name: string;
  kind: RadarSourceKind;
  url: string;
  link_prefix?: string | null;
  lang?: "tr" | "ar" | "en";
  filter?: "anahtar" | "hepsi";
  official?: boolean;
  enabled?: boolean;
}

export const useAddRadarSource = () => useAction((body: RadarSourceInput) => post<RadarSource>("/api/radar/sources", body), [["radar"]]);

export const useUpdateRadarSource = () =>
  useAction(({ id, body }: { id: number; body: Partial<Omit<RadarSourceInput, "kind" | "url">> }) => patch<RadarSource>(`/api/radar/sources/${id}`, body), [["radar"]]);

export const useTestRadarSource = () =>
  useAction((body: { kind: RadarSourceKind; url: string; link_prefix?: string | null }) => post<RadarSourceTest>("/api/radar/sources/test", body));

export const useRadarProjects = () =>
  useQuery({ queryKey: ["radar", "projects"], queryFn: ({ signal }) => get<RadarProject[]>("/api/radar/projects", signal), enabled: useReady() });

export const useSetRadarProject = () =>
  useAction(
    ({ projectId, body }: { projectId: number; body: { enabled?: boolean; keywords?: string[]; reset_keywords?: boolean; focus?: string } }) =>
      post<RadarProject>(`/api/radar/projects/${projectId}`, body),
    [["radar"]],
  );

export const useRadarReports = () =>
  useQuery({ queryKey: ["radar", "reports"], queryFn: ({ signal }) => get<RadarReportRow[]>("/api/radar/reports", signal), enabled: useReady() });

export const useRadarFetch = () =>
  useAction((sourceId: number | null) => post<{ job_id: number; created: boolean }>("/api/radar/fetch", { source_id: sourceId }), [["jobs"]]);

export const useRadarEvaluate = () => useAction(() => post<{ job_id: number; created: boolean }>("/api/radar/evaluate", {}), [["jobs"]]);

export interface RadarReport extends RadarReportRow {
  topics: RadarTopic[];
}

export const useRadarReport = (day: string | null) =>
  useQuery({
    queryKey: ["radar", "report", day],
    queryFn: ({ signal }) => get<RadarReport>(`/api/radar/reports/${day}`, signal),
    enabled: useReady() && day !== null,
  });

// --- Faz 80: Büyüme Deneyleri (Trafik > Büyüme Deneyleri) --------------------------------------------------------------

export const useGrowthOverview = (projectId: number | null, enabled = true) =>
  useQuery({
    queryKey: ["growth", "overview", projectId],
    queryFn: ({ signal }) => get<GrowthOverview>(`/api/growth/overview${projectId ? `?project_id=${projectId}` : ""}`, signal),
    enabled: useReady() && enabled,
  });

export const useGrowthExperiments = (projectId: number | null) =>
  useQuery({
    queryKey: ["growth", "experiments", projectId],
    queryFn: ({ signal }) => get<GrowthExperiment[]>(`/api/growth/experiments${projectId ? `?project_id=${projectId}` : ""}`, signal),
    enabled: useReady(),
  });

export const useGrowthExperiment = (id: number | null) =>
  useQuery({
    queryKey: ["growth", "experiment", id],
    queryFn: ({ signal }) => get<GrowthExperiment>(`/api/growth/experiments/${id}`, signal),
    enabled: useReady() && !!id,
  });

export const useGrowthCandidates = (projectId: number | null) =>
  useQuery({
    queryKey: ["growth", "candidates", projectId],
    queryFn: ({ signal }) => get<GrowthCandidates>(`/api/projects/${projectId}/growth/candidates`, signal),
    enabled: useReady() && !!projectId,
  });

export const useGrowthSettings = (projectId: number | null) =>
  useQuery({
    queryKey: ["growth", "settings", projectId],
    queryFn: ({ signal }) => get<GrowthSettings>(`/api/projects/${projectId}/growth/settings`, signal),
    enabled: useReady() && !!projectId,
  });

export const useGrowthUpdateSettings = (projectId: number) =>
  useAction((body: Partial<Pick<GrowthSettings, "autopilot" | "max_active" | "actions">>) =>
    post<GrowthSettings>(`/api/projects/${projectId}/growth/settings`, body), [["growth"]]);

export const useGrowthStart = (projectId: number) =>
  useAction((body: { page_key: string; action: string }) =>
    post<GrowthStartResult>(`/api/projects/${projectId}/growth/experiments`, body), [["growth"], ["jobs"]]);

export type GrowthStep = "approve" | "reject" | "cancel" | "live" | "close" | "revert";

export const useGrowthStep = () =>
  useAction(({ id, step, body }: { id: number; step: GrowthStep; body?: Record<string, unknown> }) =>
    post<GrowthExperiment>(`/api/growth/experiments/${id}/${step}`, body ?? {}), [["growth"], ["jobs"]]);

export const useGrowthCycle = () =>
  useAction(() => post<{ job_id: number; created: boolean }>("/api/growth/cycle"), [["jobs"]]);

export const useGrowthAllSettings = () =>
  useQuery({
    queryKey: ["growth", "allSettings"],
    queryFn: ({ signal }) => get<GrowthProjectSetting[]>("/api/growth/settings", signal),
    enabled: useReady(),
  });

export const useGrowthBulkAutopilot = () =>
  useAction((body: { autopilot: boolean; project_ids?: number[] }) =>
    post<GrowthProjectSetting[]>("/api/growth/settings/bulk", body), [["growth"]]);
