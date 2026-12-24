// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Sayfa şartları: bir sayfanın işe yaraması için neyin kurulmuş olması gerektiği ve bunun ölçülmüş durumu. Saf işlevler;
 * veri `useRequirements`'tan gelir, Kurulum adımları (features/setup/steps.ts) aynı ölçütleri kullanır.
 *
 * - Ölçülemeyen şart ("unknown") sayfayı ASLA kilitlemez; okuma hatası tanıtım değil hatadır (kural 6).
 * - Sayfanın daha önce verisi varsa (`evidence`) şart sonradan eksilse de sayfa açıktır.
 * - Bağlantının kurulduğu yerler `NEVER_LOCKED`'dadır: kullanıcı eksik şartı oradan tamamlar.
 */
import type {
  AppStoreAccount, AppSummary, CoolifyServer, GrowthOverview, IndexingEngineSite, InboxOverview, LocalRepoPending, Project, RadarOverview, SetupStatus,
  TrafficOverview,
} from "@/api/types";
import { resolveIndexingTab } from "@/features/indexing/tabs";

// --- ortak ölçütler (Kurulum adımları da bunları çağırır) ---------------------------------------------------------------

export const hasAny = (list: readonly unknown[]) => list.length > 0;
export const analyzedCount = (projects: readonly { analysis: string }[]) => projects.filter((p) => p.analysis === "done").length;
export const rulesActive = (s: Pick<SetupStatus, "rules">) => s.rules.active_assignments > 0;
/** Projeyle eşleşen mülkler. Sayfa şartı (`search`) her arama motorunu sayar; Kurulum'un Search Console adımı `engine`
 * vererek yalnız Google'ı sayar (o adım Google'ı bağlatır). */
export const matchedSites = <T extends Pick<IndexingEngineSite, "project_id" | "engine">>(sites: readonly T[], engine?: T["engine"]) =>
  sites.filter((s) => s.project_id !== null && (engine === undefined || s.engine === engine));
export const enabledServers = (servers: readonly CoolifyServer[]) => servers.filter((s) => s.enabled);
/** Bağlı mağaza hesabı: son bağlantı denemesi başarısız olan hesap bağlı sayılmaz. */
export const connectedStores = <T extends Pick<AppStoreAccount, "last_test_ok">>(accounts: readonly T[]) => accounts.filter((a) => a.last_test_ok !== false);
export const healthyServers = (servers: readonly CoolifyServer[]) => enabledServers(servers).filter((s) => s.last_ok_at && !s.last_error);

// --- girdiler --------------------------------------------------------------------------------------------------------------

/** Bir kaynağın okunma durumu. "unavailable": çekirdek bu bilgiyi vermiyor (yetki yok, eski sürüm) → ölçülemedi. */
export type Source<T> = { state: "ok"; data: T } | { state: "loading" | "error" | "unavailable" };

export interface Inputs {
  projects: Source<Pick<Project, "id" | "name" | "primary_domain">[]>;
  setup: Source<Pick<SetupStatus, "projects" | "rules" | "tools" | "has">>;
  indexing: Source<{ sites: Pick<IndexingEngineSite, "project_id" | "engine">[] }>;
  traffic: Source<Pick<TrafficOverview, "empty" | "last_sync_at">>;
  repos: Source<Pick<LocalRepoPending, "repos" | "unconfigured">>;
  coolify: Source<{ servers: CoolifyServer[] }>;
  apps: Source<Pick<AppSummary, "id">[]>;
  /** Yalnız uygulama listesi boşken okunur; sunucuda yalnız yönetici okuyabilir. */
  storeAccounts: Source<Pick<AppStoreAccount, "id" | "last_test_ok">[]>;
  inbox: Source<Pick<InboxOverview, "projects" | "counts">>;
  radar: Source<Pick<RadarOverview, "projects_enabled" | "runs" | "counts">>;
  growth: Source<Pick<GrowthOverview, "counts">>;
  /** Sunucuya bağlı mı (her zaman bilinir). */
  server: boolean;
}

// --- şartlar -----------------------------------------------------------------------------------------------------------------

export type ReqKey = "project" | "domain" | "crawl" | "rules" | "search" | "repo" | "claude" | "coolify" | "store" | "inbox" | "radar" | "server";
/** "waiting": hiç başlamadı ya da kuyrukta (çekirdek ikisini ayırmaz); "collecting": ilk veri toplanıyor. */
export type ReqState = "ok" | "missing" | "waiting" | "collecting" | "failed" | "loading" | "error" | "unknown";

function read<T>(src: Source<T>, measure: (data: T) => ReqState): ReqState {
  if (src.state === "ok") return measure(src.data);
  return src.state === "unavailable" ? "unknown" : src.state;
}
const present = (ok: boolean): ReqState => (ok ? "ok" : "missing");

function crawl(projects: SetupStatus["projects"]): ReqState {
  const some = (a: string) => projects.some((p) => p.analysis === a);
  // Yeniden taranan ya da son taraması başarısız olan projenin eski sayfaları durur.
  if (some("done") || projects.some((p) => p.pages > 0)) return "ok";
  if (some("running")) return "collecting";
  if (some("not_crawled")) return "waiting";
  return some("failed") ? "failed" : "missing";
}

const REQUIREMENTS: Record<ReqKey, (i: Inputs) => ReqState> = {
  project: (i) => read(i.projects, (l) => present(hasAny(l))),
  domain: (i) => read(i.projects, (l) => present(l.some((p) => p.primary_domain))),
  crawl: (i) => read(i.setup, (s) => crawl(s.projects)),
  rules: (i) => read(i.setup, (s) => present(rulesActive(s))),
  search: (i) => {
    const matched = read(i.indexing, (d) => present(hasAny(matchedSites(d.sites))));
    const noData = i.traffic.state === "ok" && i.traffic.data.empty && !i.traffic.data.last_sync_at;
    return matched === "ok" && noData ? "collecting" : matched;
  },
  // Klasörü tanımsız projesi olanda da sayfa açılır: klasör orada tanımlanır.
  repo: (i) => read(i.repos, (r) => present(hasAny(r.repos) || hasAny(r.unconfigured))),
  // Sunucu kipinde araç listesi boş gelir: ölçülemedi.
  claude: (i) => read(i.setup, (s) => (s.tools.claude ? present(s.tools.claude.found) : "unknown")),
  coolify: (i) => read(i.coolify, ({ servers }) => {
    const on = enabledServers(servers);
    return hasAny(on) && on.every((s) => !s.last_ok_at && !s.last_error) ? "collecting" : present(hasAny(on));
  }),
  // Hesap bağlanınca tamamdır; hesapsız (paket adıyla) uygulama eklemiş kullanıcıda da tamam sayılır.
  store: (i) => read(i.apps, (a) => (hasAny(a) ? "ok" : read(i.storeAccounts, (l) => present(hasAny(connectedStores(l)))))),
  inbox: (i) => read(i.inbox, ({ projects }) => {
    const on = projects.filter((p) => p.connected);
    return hasAny(on) && on.every((p) => !p.last_run_at) ? "waiting" : present(hasAny(on));
  }),
  radar: (i) => read(i.radar, (r) => (r.projects_enabled > 0 && !r.runs.fetch ? "waiting" : present(r.projects_enabled > 0))),
  server: (i) => present(i.server),
};

const later = { state: "loading" } as const;
/** Yalnız birkaç kaynağa bakan çağıranlar için başlangıç: okunmayan kaynak "bakılıyor" kalır. */
export const NOT_READ: Inputs = {
  projects: later, setup: later, indexing: later, traffic: later, repos: later, coolify: later, apps: later, storeAccounts: later, inbox: later,
  radar: later, growth: later, server: false,
};

export const reqState = (key: ReqKey, i: Inputs): ReqState => REQUIREMENTS[key](i);

/** Eksik şartın tamamlandığı yer. Alan adı ve tarama ilgili projenin ayrıntısındadır; proje yoksa ekleme yeri (sunucuda
 * klasörden ekleme çalışmaz: proje listesi). */
export function reqTarget(key: ReqKey, at: { projectId?: number; server: boolean }): string {
  const add = at.server ? "/projeler" : "/kurulum?adim=projects";
  const project = (tab: string) => (at.projectId ? `/projeler/${at.projectId}?sekme=${tab}` : add);
  switch (key) {
    case "domain": return project("settings");
    case "crawl": return project("pages");
    case "rules": return "/kurulum?adim=rules";
    case "search": return "/kurulum?adim=gsc";
    case "claude": return "/kurulum?adim=tools";
    case "coolify": return "/kurulum?adim=hosting";
    case "store": return "/uygulamalar?sekme=accounts";
    case "inbox": return "/gelen-mesajlar?sekme=sources";
    case "radar": return "/gundem?sekme=siteler";
    case "server": return "/ayarlar/sunucu";
    default: return add;
  }
}

/** İlk veri beklenirken bakılacak yer (toplama oradan izlenir ya da elle başlatılır). */
export function collectTarget(key: ReqKey, at: { projectId?: number; server: boolean }): string {
  if (key === "search") return "/indeksleme?tab=connections";
  return key === "radar" ? "/gundem?sekme=kaynaklar" : reqTarget(key, at);
}

/** Sunucuda düzenleyicinin de tamamlayabildiği şartlar (`server_guard.EDITOR_WRITE`); kalanlar yönetici işidir. */
const EDITOR_CAN: ReadonlySet<ReqKey> = new Set<ReqKey>(["crawl", "rules", "repo"]);
export const canComplete = (key: ReqKey, can: { edit: boolean; admin: boolean }) => (EDITOR_CAN.has(key) ? can.edit : can.admin);

// --- sayfa kılavuzu -----------------------------------------------------------------------------------------------------------

export type Evidence = "pages" | "blog" | "findings" | "review" | "tasks" | "seo" | "indexing" | "traffic" | "inbox" | "radar" | "growth";
export type Sample = "chart" | "list" | "table" | "cards" | "flow" | "thumbs" | "map";

export interface PageGuide {
  path: string;
  /** Sayfanın sekmesi; `param` varsayılanı "sekme". */
  tab?: string;
  param?: string;
  /** Sırası önemli: ilk eksik şart kullanıcıya gösterilen hedeftir. */
  needs: readonly ReqKey[];
  /** Şartlar tamamken sayfanın beklediği ilk veri. */
  collects?: "crawl" | "search";
  /** Varsa sayfayı her koşulda açan, daha önce toplanmış veri. */
  evidence?: Evidence;
  sample: Sample;
  level: "basic" | "later" | "expert";
}

const SITE = ["project", "domain"] as const;

export const PAGE_GUIDES: readonly PageGuide[] = [
  { path: "/blog", needs: SITE, collects: "crawl", evidence: "blog", sample: "flow", level: "basic" },
  { path: "/degisiklikler", needs: SITE, collects: "crawl", evidence: "pages", sample: "list", level: "basic" },
  { path: "/kontroller", tab: "guvenlik", needs: SITE, evidence: "pages", sample: "table", level: "basic" },
  { path: "/trafik", tab: "performans", needs: ["search"], collects: "search", evidence: "traffic", sample: "chart", level: "basic" },
  { path: "/trafik", tab: "dizin", needs: ["search"], collects: "search", evidence: "traffic", sample: "table", level: "basic" },
  { path: "/indeksleme", tab: "index", param: "tab", needs: ["project", "search"], evidence: "indexing", sample: "table", level: "basic" },
  { path: "/bulgular", tab: "kumeler", needs: ["project", "rules"], collects: "crawl", evidence: "findings", sample: "list", level: "basic" },
  { path: "/bulgular", tab: "bulgular", needs: ["project", "rules"], collects: "crawl", evidence: "findings", sample: "list", level: "basic" },

  { path: "/gorseller", needs: SITE, evidence: "pages", sample: "thumbs", level: "later" },
  { path: "/indeksleme", tab: "sitemaps", param: "tab", needs: SITE, evidence: "pages", sample: "table", level: "later" },
  { path: "/indeksleme", tab: "requests", param: "tab", needs: ["search"], evidence: "indexing", sample: "list", level: "later" },
  { path: "/kontroller", tab: "performans", needs: SITE, evidence: "pages", sample: "cards", level: "later" },
  { path: "/kontroller", tab: "geo", needs: SITE, evidence: "pages", sample: "table", level: "later" },
  { path: "/trafik", tab: "bildirimler", needs: ["search"], evidence: "traffic", sample: "list", level: "later" },
  { path: "/yayin", needs: ["repo"], sample: "flow", level: "later" },
  { path: "/uygulamalar", tab: "apps", needs: ["store"], sample: "cards", level: "later" },
  { path: "/gelen-mesajlar", tab: "messages", needs: ["project", "inbox"], evidence: "inbox", sample: "list", level: "later" },
  { path: "/raporlar", needs: ["project"], sample: "table", level: "later" },
  { path: "/seo-calismalari", needs: ["project"], evidence: "seo", sample: "table", level: "later" },
  { path: "/bulgular", tab: "gorevler", needs: ["project"], evidence: "tasks", sample: "list", level: "later" },

  { path: "/gundem", tab: "konular", needs: ["project", "claude", "radar"], evidence: "radar", sample: "list", level: "expert" },
  { path: "/gundem", tab: "stratejiler", needs: ["project", "repo"], sample: "list", level: "expert" },
  { path: "/gundem", tab: "raporlar", needs: ["radar"], evidence: "radar", sample: "list", level: "expert" },
  { path: "/gundem", tab: "siteler", needs: ["project"], sample: "table", level: "expert" },
  { path: "/trafik", tab: "buyume", needs: ["search", "repo", "claude"], evidence: "growth", sample: "chart", level: "expert" },
  { path: "/trafik", tab: "veri-gelisi", needs: ["search"], evidence: "traffic", sample: "table", level: "expert" },
  { path: "/kontrol-kuyrugu", needs: SITE, evidence: "review", sample: "table", level: "expert" },
  { path: "/kontroller", tab: "ui", needs: SITE, evidence: "pages", sample: "table", level: "expert" },
  { path: "/ekip", needs: ["server"], sample: "list", level: "expert" },
];

/** Ana sayfanın görünümleri: "/" kilitlenmez, yalnız seçilen görünümün yerinde tanıtım çizilir. */
export const HOME_VIEW_GUIDES: Record<"beyin" | "harita" | "projeler", PageGuide> = {
  beyin: { path: "/", tab: "beyin", param: "gorunum", needs: ["project"], sample: "map", level: "later" },
  harita: { path: "/", tab: "harita", param: "gorunum", needs: ["search"], collects: "search", evidence: "traffic", sample: "map", level: "later" },
  projeler: { path: "/", tab: "projeler", param: "gorunum", needs: ["project"], sample: "map", level: "later" },
};

/** Kılavuzun kalıcı kimliği: metinler (`tr.guide.pages`) ve "daha önce açıldı" ipucu bununla bulunur. */
export const guideId = (g: Pick<PageGuide, "path" | "tab">): string => `${g.path === "/" ? "anasayfa" : g.path.slice(1)}${g.tab ? `-${g.tab}` : ""}`;

/** Hiçbir zaman kilitlenmeyen adresler ("yol" ya da "yol?sekme=değer"). Ayarlar düzeni ve ayrıntı adresleri kılavuzda
 * olmadıkları için zaten kilitlenmez. */
export const NEVER_LOCKED: readonly string[] = [
  "/", "/takvim", "/bildirimler", "/terminaller", "/kurulum", "/sistem", "/isler", "/ayarlar",
  "/indeksleme?tab=connections", "/uygulamalar?sekme=accounts", "/gundem?sekme=kaynaklar", "/gundem?sekme=ayarlar", "/gelen-mesajlar?sekme=sources",
];

/** Adresin kılavuzu; kilitlenmeyen, ayrıntı ya da bilinmeyen adreste yok. Tanınmayan sekme sayfanın ilk sekmesidir. */
export function guideFor(pathname: string, search = ""): PageGuide | null {
  const guides = PAGE_GUIDES.filter((g) => g.path === pathname);
  const first = guides[0];
  if (!first) return null;
  const params = new URLSearchParams(search);
  if (pathname === "/trafik" && params.get("site")) return null; // site ayrıntısı
  if (first.tab === undefined) return first;
  const param = first.param ?? "sekme";
  const raw = pathname === "/indeksleme" ? resolveIndexingTab(params.get(param)).tab : params.get(param);
  if (raw !== null && NEVER_LOCKED.includes(`${pathname}?${param}=${raw}`)) return null;
  return guides.find((g) => g.tab === raw) ?? first;
}

// --- sayfa durumu ---------------------------------------------------------------------------------------------------------------

export interface PageStatus {
  state: "loading" | "open" | "intro" | "collecting" | "error";
  needs: { key: ReqKey; state: ReqState }[];
  /** Kullanıcının götürüleceği şart (intro: ilk eksik; collecting: beklenen; error: başarısız tarama, okuma hatasında yok). */
  target?: ReqKey;
  /** Şartın eksik ya da beklemede olduğu ilk proje (alan adı, tarama). */
  project?: { id: number; name: string };
  /** collecting'de: iş hiç başlamadı ya da kuyrukta. */
  waiting?: boolean;
}

const hasPages = (s: Pick<SetupStatus, "projects">) => s.projects.some((p) => p.pages > 0);
const traffic = (i: Inputs) => read(i.traffic, (t) => present(!t.empty));
/** Kurulum durumundaki "kaydı var" bilgisi; eski çekirdekte alan yoksa yalnız tarama sayıları kullanılır. */
const has = (key: keyof NonNullable<SetupStatus["has"]>, also: (s: Pick<SetupStatus, "projects">) => boolean = () => false) =>
  (i: Inputs) => read(i.setup, (s) => present(Boolean(s.has?.[key]) || also(s)));
/** Kaynaklardan biri veri gösteriyorsa var; yoksa henüz okunmayan ya da okunamayan kaynak belirleyicidir. */
const either = (...states: ReqState[]): ReqState => (["ok", "loading", "error"] as const).find((s) => states.includes(s)) ?? "missing";

/** Kurulum durumundan okunan kanıtlar (yalnız şart eksikken istenir). */
export const SETUP_EVIDENCE: ReadonlySet<Evidence> = new Set<Evidence>(["pages", "blog", "findings", "review", "tasks", "seo", "indexing"]);
export const TRAFFIC_EVIDENCE: ReadonlySet<Evidence> = new Set<Evidence>(["traffic", "indexing"]);

const EVIDENCE: Record<Evidence, (i: Inputs) => ReqState> = {
  pages: (i) => read(i.setup, (s) => present(hasPages(s))),
  blog: has("blog", hasPages),
  findings: has("findings", (s) => s.projects.some((p) => p.open_findings > 0)),
  review: has("review", hasPages),
  tasks: has("tasks"),
  seo: has("seo"),
  indexing: (i) => either(has("indexing")(i), traffic(i)),
  traffic,
  inbox: (i) => read(i.inbox, (d) => present(d.counts.total > 0)),
  radar: (i) => read(i.radar, (d) => present(d.counts.total > 0)),
  growth: (i) => read(i.growth, (g) => present(Object.values(g.counts).some((n) => n > 0))),
};

/** Şartın takıldığı ilk proje: kullanıcı doğrudan onun sayfasına götürülür. */
export function stuckProject(target: ReqKey, i: Pick<Inputs, "projects" | "setup">): PageStatus["project"] {
  if (target === "domain" && i.projects.state === "ok") {
    const p = i.projects.data.find((x) => !x.primary_domain);
    return p && { id: p.id, name: p.name };
  }
  if (target !== "crawl" || i.setup.state !== "ok") return undefined;
  const { projects } = i.setup.data;
  const p = ["running", "not_crawled", "failed", "no_domain"].map((a) => projects.find((x) => x.analysis === a)).find(Boolean);
  return p && { id: p.id, name: p.name };
}

export function pageState(guide: PageGuide, i: Inputs): PageStatus {
  const status = decide(guide, i);
  const project = status.target && stuckProject(status.target, i);
  return project ? { ...status, project } : status;
}

function decide(guide: PageGuide, i: Inputs): PageStatus {
  const needs = guide.needs.map((key) => ({ key, state: reqState(key, i) }));
  const past = guide.evidence ? EVIDENCE[guide.evidence](i) : "missing";
  if (past === "ok") return { state: "open", needs };
  const find = (state: ReqState) => needs.find((n) => n.state === state);

  const missing = find("missing");
  if (missing) {
    // Eski veri olup olmadığı bilinmeden tanıtım gösterilmez.
    if (past === "loading" || past === "error") return { state: past, needs };
    return { state: "intro", needs, target: missing.key };
  }
  if (find("loading")) return { state: "loading", needs };
  if (find("error")) return { state: "error", needs };

  if (guide.collects && !guide.needs.includes(guide.collects)) needs.push({ key: guide.collects, state: reqState(guide.collects, i) });
  const first = needs.find((n) => n.state !== "ok" && n.state !== "unknown");
  if (!first) return { state: "open", needs };
  switch (first.state) {
    case "collecting":
    case "waiting":
      return { state: "collecting", needs, target: first.key, waiting: first.state === "waiting" };
    case "failed": return { state: "error", needs, target: first.key };
    case "missing": return { state: "intro", needs, target: first.key };
    default: return { state: first.state === "loading" ? "loading" : "error", needs };
  }
}
