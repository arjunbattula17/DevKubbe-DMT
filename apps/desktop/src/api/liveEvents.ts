// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Canlı olay akışı (SSE) → sorgu tazeleme kuralları. CoreProvider bağlantıyı kurar; hangi olayın hangi sorguyu
 * yenileyeceği burada, tek yerde durur (testler de bu modülü doğrudan dener).
 *
 * İlkeler:
 * - İş ilerlemesi (`job.progress`, aynı durumla gelen `job.updated`) liste sorgularını yeniden istemez; önbellekteki
 *   iş satırı yerinde yamanır. Liste yalnız iş oluşunca ya da durumu değişince yenilenir.
 * - Bir iş BİTİNCE yalnız o işin ürettiği veriyi gösteren sorgular yenilenir (`JOB_DONE_KEYS`).
 * - "Her şeyi yenile" (yeniden bağlanma, uyanma, uzun süre arka planda kalma) yerel repo listesini git fetch ile
 *   değil, yerel durumdan (`fetch=false`) tazeler: her bağlantıda tüm depolar uzaktan çekilmez.
 */
import type { QueryClient } from "@tanstack/react-query";
import { get } from "./client";
import type { CoreEvent, Job, JobDetail, LocalRepoPending } from "./types";

type Key = readonly unknown[];

export const JOB_DONE = new Set(["completed", "failed", "cancelled", "interrupted"]);

const GSC_DATA: Key[] = [
  ["projectGsc"], ["gscOpportunities"], ["gscComparison"], ["gscQuota"], ["gscSitemapSubmissions"], ["impact"], ["traffic"],
  ["growth"],
];

/** İş türü bitince yenilenecek sorgu kökleri (tek merkez). İlk eşleşen kural uygulanır. */
export const JOB_DONE_KEYS: readonly (readonly [RegExp, readonly Key[]])[] = [
  [/^gsc\.(sync|sync_all)$/, [...GSC_DATA, ["indexing"]]],
  [/^gsc\.(inspect|inspect_all)$/, [["gscQuota"], ["indexing"], ["indexActivity"], ["traffic"]]],
  [/^indexing\.(google_report|validate_fix)$/, [["gscReasons"], ["gscReasonUrls"], ["gscFixActions"], ["indexActivity"], ["indexing"], ["traffic"]]],
  [/^indexing\.(engine_sync|send|auto_index|sitemap_submit)$/, [["indexing"], ["traffic"], ["gscQuota"], ["gscSitemapSubmissions"], ["indexActivity"]]],
  // Faz 63: 30 dakikada bir çalışır, çoğu kez hiçbir şey yapmaz; yalnız günlük düzen kutusu tazelenir.
  [/^indexing\.google_quota_tick$/, [["indexing", "quota"], ["indexing", "status"]]],
  [/^legacy\.gsc_snapshot$/, [["legacy"], ["projectGsc"], ["traffic"]]],
  [/^uitest\./, [["uitest"], ["overview"]]],
  [/^images\.fetch$/, [["images"], ["overview"]]],
  [/^geo\.scan$/, [["geo"], ["overview"]]],
  [/^security\.scan$/, [["security"], ["overview"]]],
  [/^performance\.measure$/, [["performance"], ["overview"]]],
  // Git izleme: repo durumu, deploy takibi, görev bağlama; sunucuda takvim/blog kopyası da yenilenir.
  [/^git\.watch$/, [["crawl", "repo"], ["git", "recent"], ["coolify"], ["calendar"], ["blog"], ["tasks"], ["growth"]]],
  [/^appstore\.(check|sync|console)$/, [["apps"], ["appstore"]]],
  [/^inbox\.poll$/, [["inbox"]]],
  [/^radar\./, [["radar"]]],
  [/^task\.verify$/, [["tasks"], ["impact"]]],
  [/^discovery\.scan$/, [["projects"]]],
  [/^calendar\.scan$/, [["calendar"]]],
  [/^claude\.(fix_run|calendar_run)$/, [["claudeFixRuns"], ["claudeFixRun"], ["calendar"]]],
  [/^claude\.article_run$/, [["claudeFixRuns"], ["claudeFixRun"], ["radar"], ["blog"]]],
  // Faz 80: Büyüme Deneyleri — Claude hazırlığı bitince deney "inceleme"ye geçer; günlük tur ölçer/karar verir.
  [/^claude\.growth_run$/, [["claudeFixRuns"], ["claudeFixRun"], ["growth"]]],
  [/^growth\.cycle$/, [["growth"]]],
  [/^monitor\.uptime$/, [["crawl", "uptime"]]],
  [/^findings\.scan$/, [["findings"], ["dashboard"]]],
];

/** Bitince yerel repo listesi (git fetch'siz) tazelenen işler: depoda dosya/commit değiştirebilirler. */
const QUIET_REPO_JOBS = /^(git\.watch|claude\.(fix_run|calendar_run|article_run|growth_run)|growth\.cycle)$/;
/** Durumu değişince kurulum durumu (projenin ilk taraması: bekliyor, sürüyor, bitti) yenilenen işler. */
const CRAWL_JOBS = /^crawl\.(project|pages|nightly|catchup)$/;
/** Durumu değişince İndeksleme sorguları (etkinlik, "çalışıyor" göstergeleri) yenilenen işler. */
const INDEXING_JOBS = /^(indexing\.(?!google_quota_tick$)|gsc\.(?!refresh$)|crawl\.sitemaps$)/;

/** Taramanın (gece, proje, sayfa kontrolü, sitemap okuma) bitişiyle değişen veriler. */
export const CRAWL_FINISHED_KEYS: readonly Key[] = [
  ["crawl"], ["blog"], ["health"], ["images"], ["overview"], ["indexing", "sitemaps"], ["uitest", "coverage"],
  // Kurulum sayfası proje analizini (taranmadı → tamam) tarama bitince gösterir; artık 5 sn'de bir yoklamıyor.
  ["setup"],
];

export function doneKeys(kind: string): readonly Key[] {
  return JOB_DONE_KEYS.find(([re]) => re.test(kind))?.[1] ?? [];
}

/** Yerel repo listesini git fetch yapmadan (yalnız yerel durum) tazeler; liste hiç açılmadıysa istek atılmaz. */
export function quietLocalRepo(qc: QueryClient): void {
  if (!qc.getQueryState(["localrepo"])) return;
  void get<LocalRepoPending>("/api/localrepo/pending?fetch=false")
    .then((d) => qc.setQueryData(["localrepo"], d))
    .catch(() => undefined);
}

/** Her şeyi yenile — yerel repo listesi hariç (o, fetch'siz tazelenir). */
export function invalidateEverything(qc: QueryClient): void {
  void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "localrepo" });
  quietLocalRepo(qc);
}

/** Olay patlamalarında aynı sorgu art arda istenmesin: tazelemeler kısa bir pencerede toplanır. */
export function createBatcher(qc: QueryClient, windowMs = 250) {
  const pending = new Map<string, Key>();
  let everything = false;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const flush = () => {
    timer = null;
    if (everything) invalidateEverything(qc);
    else for (const key of pending.values()) void qc.invalidateQueries({ queryKey: key });
    everything = false;
    pending.clear();
  };
  return {
    invalidate(queryKey?: Key) {
      if (queryKey) pending.set(JSON.stringify(queryKey), queryKey);
      else everything = true;
      timer ??= setTimeout(flush, windowMs);
    },
    dispose() {
      if (timer) clearTimeout(timer);
      timer = null;
    },
  };
}

type JobPatch = Partial<Pick<Job, "progress" | "progress_text" | "status" | "error" | "attempts" | "started_at" | "finished_at" | "run_after">>;

const PATCH_FIELDS = ["progress", "progress_text", "status", "error", "attempts", "started_at", "finished_at", "run_after"] as const;

/** Önbellekteki iş satırlarını (liste ve ayrıntı) yerinde günceller; liste yeniden istenmez. */
export function patchJob(qc: QueryClient, id: number, patch: JobPatch): void {
  qc.setQueriesData<unknown>({ queryKey: ["jobs"] }, (old: unknown) => {
    if (!Array.isArray(old)) return old;
    let hit = false;
    const next = old.map((j: unknown) => {
      // Yalnız iş satırları (plan listesi de dizi ama ilerleme alanı yok).
      if (j && typeof j === "object" && (j as Job).id === id && "progress_text" in j) {
        hit = true;
        return { ...(j as Job), ...patch };
      }
      return j;
    });
    return hit ? next : old;
  });
  qc.setQueryData<JobDetail>(["job", id], (old) => (old ? { ...old, ...patch } : old));
}

function pickPatch(data: Record<string, unknown>): JobPatch {
  const out: Record<string, unknown> = {};
  for (const f of PATCH_FIELDS) if (f in data) out[f] = data[f];
  return out as JobPatch;
}

export interface LiveHandlers {
  invalidate: (queryKey?: Key) => void;
  setOnline: (online: boolean) => void;
  notify: (title: string, body?: string) => void;
  /** Akış (yeniden) bağlandı. */
  onHello: () => void;
}

const OS_NOTIFY = new Set(["warning", "error", "critical", "success"]);

export function createEventHandler(qc: QueryClient, h: LiveHandlers): (e: CoreEvent) => void {
  const { invalidate } = h;
  // İşin son görülen durumu: aynı durumla gelen job.updated (ajan nabzı, "ajan bekleniyor") ilerleme gibi yamanır.
  const seen = new Map<number, string>();

  const jobDone = (kind: string, id: number) => {
    for (const key of doneKeys(kind)) invalidate(key);
    if (QUIET_REPO_JOBS.test(kind)) quietLocalRepo(qc);
    if (kind === "gsc.refresh") {
      // Saatlik "yeni gün geldi mi?" — yalnız gerçekten veri çektiyse Trafik yenilenir (çoğu saatte çekmez).
      void get<JobDetail>(`/api/jobs/${id}`)
        .then((j) => {
          const checked = (j.result as { checked?: unknown[] } | null)?.checked;
          if (checked && checked.length > 0) for (const key of [["traffic"], ["projectGsc"], ["gscComparison"]]) invalidate(key);
        })
        .catch(() => undefined);
    }
  };

  const onJob = (t: string, data: Record<string, unknown>) => {
    const id = Number(data.id);
    if (t === "job.progress") {
      patchJob(qc, id, pickPatch(data));
      return;
    }
    const status = String(data.status ?? "");
    const kind = String(data.kind ?? "");
    const prev = seen.get(id);
    if (seen.size > 2000) seen.clear();
    seen.set(id, status);
    if (t === "job.updated" && prev === status) {
      patchJob(qc, id, pickPatch(data));
      return;
    }
    invalidate(["jobs"]);
    invalidate(["job", id]);
    if (t !== "job.updated") return;
    if (INDEXING_JOBS.test(kind)) invalidate(["indexing"]);
    if (CRAWL_JOBS.test(kind)) invalidate(["setup"]);
    if (JOB_DONE.has(status)) jobDone(kind, id);
  };

  return (e: CoreEvent) => {
    const t = e.type;
    if (t === "hello") {
      h.setOnline(Boolean(e.data.online));
      h.onHello();
      invalidate();
      return;
    }
    if (t === "system.wake") {
      // Bilgisayar uykudan uyandı: geçen süredeki tüm değişiklikler kaçmış olabilir.
      invalidate();
      return;
    }
    if (t.startsWith("job.")) {
      onJob(t, e.data);
    } else if (t.startsWith("notification.")) {
      invalidate(["notifications"]);
      invalidate(["traffic", "events"]);
      if (e.data.kind === "updates.published") invalidate(["updates"]);  // Faz 62: "Güncelle" şeridi hemen
      if (t === "notification.created" && OS_NOTIFY.has(String(e.data.severity)) && e.data.toast !== false) {
        h.notify(String(e.data.title_tr), e.data.body_tr ? String(e.data.body_tr) : undefined);
      }
    } else if (t === "terminal.changed") {
      invalidate(["terminal"]);
      invalidate(["setup", "assistant"]); // kurulum sohbeti de bir terminal oturumudur
    } else if (t.startsWith("coolify.")) {
      invalidate(["coolify"]);
    } else if (t === "localrepo.queue") {
      invalidate(["deployQueue"]);
      if (e.data.pushed) quietLocalRepo(qc);
    } else if (t === "localrepo.pushed") {
      // Push bitti: bekleyen commit sayısı yerel durumdan okunur (fetch gerekmez), deploy takibi sıklaşır.
      quietLocalRepo(qc);
      invalidate(["deployQueue"]);
      invalidate(["coolify"]);
    } else if (t.startsWith("blog.")) {
      invalidate(["blog"]);
    } else if (t.startsWith("project.")) {
      invalidate(["projects"]);
      invalidate(["project"]);
      invalidate(["setup"]);
      invalidate(["search"]);
    } else if (t === "legacy.snapshot") {
      invalidate(["legacy"]);
      invalidate(["projectGsc"]);
      invalidate(["traffic"]);
    } else if (t === "strategy.updated") {
      invalidate(["strategies"]);
      invalidate(["rules"]);
      invalidate(["setup"]);
      invalidate(["search"]);
    } else if (t === "review.updated") {
      invalidate(["review"]);
    } else if (t === "rules.updated") {
      invalidate(["rules"]);
      invalidate(["strategies"]);
      invalidate(["setup"]);
      invalidate(["health"]);
    } else if (t === "appstore.synced") {
      invalidate(["apps"]);
    } else if (t === "crawl.finished") {
      for (const key of CRAWL_FINISHED_KEYS) invalidate(key);
    } else if (t === "alert.changed") {
      invalidate(["crawl"]);
      invalidate(["blog"]);
      invalidate(["health"]);
    } else if (t.startsWith("tasks.") || t === "task.comments") {
      invalidate(["tasks"]);
      invalidate(["team"]);
    } else if (t === "findings.updated") {
      invalidate(["findings"]);
      invalidate(["dashboard"]);
    } else if (t === "backup.created") {
      invalidate(["backups"]);
    } else if (t === "backup.verified") {
      // Haftalık geri yükleme denemesi: yedek listesi ve sağlık kontrolü ("Yedek doğrulaması") yenilenir.
      invalidate(["backups"]);
      invalidate(["health"]);
    } else if (t === "network.changed") {
      h.setOnline(Boolean(e.data.online));
      invalidate(["health"]);
    }
  };
}
