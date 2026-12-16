// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Genel Bakış — "Komuta Merkezi" (Faz 66, HUD tasarımı). Ortada 3B ana çekirdek (beyin): her proje yörüngede bir
 * düğümdür ve beyne veri akıtır. Çevresinde gerçek verili paneller: veri telemetrisi, çekirdek sağlığı, proje ağı,
 * yapılacaklar ve olay akışı. Ölçülmeyen değer "—" kalır, çubuk/oran yalnız ölçülmüş iki sayıdan çizilir (kural 6).
 */
import {
  AlertTriangle, ArrowRight, CircleCheck, Clock, Crosshair, GitBranch, Info, Minus, Plus, SlidersHorizontal, Sparkles,
} from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { useCore } from "@/api/core";
import {
  useAlerts, useBackups, useCrawlOverview, useDashboardOverview, useHealth, useJobCounts, useLegacy, useNotifications,
  useOverview, useProjectLogos, useProjects, useReadiness, useStrategyQuickSetup, useTrafficOverview,
} from "@/api/hooks";
import type { HealthCheck, NotificationItem, Project, ReadinessCounts } from "@/api/types";
import { QueryFreshness } from "@/components/Freshness";
import { Button } from "@/components/ui";
import { hostOf } from "@/features/auth/AuthGate";
import { useAuth } from "@/features/auth/context";
import { NightlyNowButton } from "@/features/crawl/NightlyNowButton";
import { QuickSetupDialog } from "@/features/strategies/QuickSetupDialog";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, sayi } from "@/lib/format";
import { sceneTierFor, useMotion } from "@/lib/motion";
import { BrainView, type BrainControls, type BrainNode, type BrainState, type FocusRect } from "./hud/BrainView";
import { Dock } from "./hud/Dock";
import { layoutVars, usePanelLayout } from "./hud/panelLayout";
import { OpsPills, OpsRows, RecentCommits, useLiveOps } from "./LiveOps";
import type { NodeTone } from "./hud/brainScene";
import { MapView } from "./map/MapView";
import { BriefingView } from "./briefing/BriefingView";
import { useHomeView, ViewSwitch, type HomeView } from "./map/ViewSwitch";
import { LOCALE } from "@/i18n/lang";

const d = tr.dashboard;
const h = tr.hud;

// Faz 64: "Güncellendi: X önce · ↻" göstergesi en eski sorguyu gösterir, düğme hepsini yeniler.
const STATE_KEYS = [["projects"], ["crawl", "overview"], ["jobs", "counts"], ["dashboard", "overview"], ["overview", "geo"], ["overview", "security"], ["health"],
  ["crawl", "uptime"], ["coolify"], ["git", "recent"]];
const INTRO_KEY = "pcc.hud.giris";

type Tone = "ok" | "warn" | "bad" | undefined;

/** Panel giriş animasyonu oturum başına bir kez (her sayfa dönüşünde değil). */
function useIntro(): boolean {
  const [intro] = useState(() => {
    try {
      return window.sessionStorage.getItem(INTRO_KEY) !== "1";
    } catch {
      return false;
    }
  });
  useEffect(() => {
    try {
      window.sessionStorage.setItem(INTRO_KEY, "1");
    } catch {
      // Oturum deposu kapalıysa animasyon her açılışta oynar; zararsız.
    }
  }, []);
  return intro;
}

function LocalClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(t);
  }, []);
  return <span className="hud-pill hud-mono">{now.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</span>;
}

function TmRow({ label, value, sub, tone, ratio }: { label: string; value: string; sub?: ReactNode; tone?: Tone; ratio?: number }) {
  return (
    <li className="hud-tm" data-tone={tone}>
      <div className="hud-tm-head">
        <span className="hud-tm-label">{label}</span>
        <span className="hud-tm-value hud-mono">{value}</span>
      </div>
      {ratio !== undefined && (
        <div className="hud-tm-bar">
          <i style={{ transform: `scaleX(${Math.min(1, Math.max(0.02, ratio)).toFixed(3)})` }} />
        </div>
      )}
      {sub && <div className="hud-tm-sub">{sub}</div>}
    </li>
  );
}

/** Çekirdek sağlığı: ölçülen kontrollerin (sağlıklı/uyarı/hata) içinde sağlıklı olanların oranı (¾ daire gösterge).
 * Henüz ayarlanmamış ya da fazı gelmemiş kontrol orana girmez; ne sağlıklı ne sorunlu sayılır (kural 6). */
function HealthGauge({ checks }: { checks: HealthCheck[] | undefined }) {
  const measured = (checks ?? []).filter((c) => c.status === "ok" || c.status === "warning" || c.status === "error");
  const total = measured.length;
  const unmeasured = (checks?.length ?? 0) - total;
  const ok = measured.filter((c) => c.status === "ok").length;
  const level: keyof typeof h.levels = !checks || total === 0 ? "unknown"
    : checks.some((c) => c.status === "error") ? "bad"
      : checks.some((c) => c.status === "warning") ? "warn" : "ok";
  const ratio = total ? ok / total : 0;
  const r = 48;
  const circ = 2 * Math.PI * r;
  const problems = (checks ?? []).filter((c) => c.status === "error" || c.status === "warning");
  return (
    <div className="hud-gauge" data-level={level}>
      <svg viewBox="0 0 120 120" aria-hidden>
        <circle className="hud-gauge-track" cx="60" cy="60" r={r} />
        <circle className="hud-gauge-arc" cx="60" cy="60" r={r} style={{ strokeDasharray: circ, strokeDashoffset: circ * (1 - ratio * 0.75) }} />
      </svg>
      <div className="hud-gauge-read">
        <span className="hud-gauge-k">{h.healthIndex}</span>
        <span className="hud-gauge-v hud-mono">{total ? `${Math.round(ratio * 100)}%` : tr.common.dash}</span>
        <span className="hud-gauge-lvl">{h.levels[level]}</span>
        {total > 0 && <span className="hud-gauge-sub">{h.healthChecks(ok, total)}</span>}
        {unmeasured > 0 && <span className="hud-gauge-sub">{h.healthUnmeasured(unmeasured)}</span>}
      </div>
      {problems.length > 0 && (
        <ul className="hud-gauge-problems">
          {problems.map((c) => (
            <li key={c.key} data-tone={c.status === "error" ? "bad" : "warn"}>
              <Link to="/sistem" title={c.detail_tr}>{c.label_tr}</Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function projectTone(alerts: number, rulesFail: number, pages: number): NodeTone {
  if (alerts > 0) return "bad";
  if (rulesFail > 0) return "warn";
  return pages > 0 ? "ok" : "idle";
}

/** Proje ağı satırı. Tıklama sütunu üst bileşenin tek trafik isteğinden gelir (proje başına istek yok); trafik verisi
 * olmayan projede "—". */
function NetRow({ p, tone, pages, clicks, alerts, rules }: {
  p: Project; tone: NodeTone; pages?: number; clicks: string; alerts?: number; rules?: ReadinessCounts;
}) {
  return (
    <li>
      <Link to={`/projeler/${p.id}`} className={cn("hud-net-row", `hud-tone-${tone}`)} title={`${p.primary_domain ?? p.name} · ${h.tones[tone]}`}>
        <span className="hud-net-name">
          <i aria-hidden className="hud-node-chip" />
          <span className="truncate">{p.name}</span>
        </span>
        <span className="hud-mono">{pages !== undefined && pages > 0 ? sayi(pages) : tr.common.dash}</span>
        <span className="hud-mono">{clicks}</span>
        <span className={cn("hud-mono", alerts ? "hud-bad" : undefined)}>{alerts !== undefined ? sayi(alerts) : tr.common.dash}</span>
        <span className={cn("hud-mono", rules?.fail ? "hud-warn" : undefined)}>{rules ? sayi(rules.fail) : tr.common.dash}</span>
      </Link>
    </li>
  );
}

const SEV_TONE: Record<NotificationItem["severity"], Tone> = { info: undefined, success: "ok", warning: "warn", error: "bad", critical: "bad" };

function EventStream({ items, loading, failed }: { items: NotificationItem[]; loading: boolean; failed: boolean }) {
  // Bildirimler okunamadıysa ya da henüz gelmediyse "olay yok" denmez (kural 6).
  if (!items.length && failed) return <p className="hud-empty" data-tone="bad">{h.eventsFailed}</p>;
  if (!items.length && loading) return <p className="hud-empty">{tr.common.loading}</p>;
  if (!items.length) return <p className="hud-empty">{h.eventsEmpty}</p>;
  return (
    <ol className="hud-events">
      {items.map((n) => (
        <li key={n.id} className="hud-ev" data-tone={SEV_TONE[n.severity]}>
          <time className="hud-mono" dateTime={n.ts}>{once(n.ts)}</time>
          <b>{tr.status.severity[n.severity] ?? n.severity}</b>
          <span title={n.body_tr ?? undefined}>{n.title_tr}</span>
        </li>
      ))}
    </ol>
  );
}

interface Todo { tone: "warn" | "info" | "bad"; text: string; to?: string }

/** Yapılacaklar. Yeşil "bekleyen iş yok" yalnız dayandığı sorguların hepsi gelince (`ready`); biri hata verdiyse
 * liste eksiktir ve bu yazılır, yüklenirken "yükleniyor" (kural 6). */
function TodoList({ todo, ready, failed }: { todo: Todo[]; ready: boolean; failed: boolean }) {
  const unknown = failed && (
    <p className="hud-empty" data-tone="bad">
      <AlertTriangle className="size-3.5 shrink-0" />
      {d.todoUnknown}
    </p>
  );
  if (!todo.length) {
    if (unknown) return unknown;
    if (!ready) return <p className="hud-empty">{tr.common.loading}</p>;
    return (
      <p className="hud-empty hud-empty-ok">
        <CircleCheck className="size-3.5 shrink-0" />
        {d.todoEmpty}
      </p>
    );
  }
  return (
    <>
    <ul className="hud-todo">
      {todo.map((t, i) => {
        const icon = t.tone === "info" ? <Info className="size-3.5 shrink-0" /> : <AlertTriangle className="size-3.5 shrink-0" />;
        return (
          <li key={`${i}:${t.text}`} data-tone={t.tone}>
            {t.to ? (
              <Link to={t.to}>
                {icon}
                <span>{t.text}</span>
                <ArrowRight className="size-3 shrink-0 opacity-60" />
              </Link>
            ) : (
              <div>
                {icon}
                <span>{t.text}</span>
              </div>
            )}
          </li>
        );
      })}
    </ul>
    {unknown}
    </>
  );
}

/** Hazır stratejiler taslakta ve atanmamışsa: tek onayla etkinleştir + tüm projelere ata. */
function StrategySetupBanner({ setup }: { setup: ReturnType<typeof useStrategyQuickSetup> }) {
  const [open, setOpen] = useState(false);
  const s = d.setup;
  const res = setup.data;
  return (
    <div className="hud-banner" data-tone="info">
      <Sparkles className="size-4 shrink-0" />
      <div className="min-w-0 flex-1 space-y-1">
        {/* Beyni kapatmasın diye tek satır; açıklama üzerine gelince. */}
        <p className="truncate font-medium" title={s.body}>{s.title}</p>
        {res && <p className="hud-ok">{s.done(res.activated.length, res.assigned.length, res.findings_scans)}</p>}
        {res && res.problems.length > 0 && (
          <div className="hud-warn">
            <p className="font-medium">{s.problems}</p>
            <ul className="list-inside list-disc text-xs">{res.problems.map((p) => <li key={p}>{p}</li>)}</ul>
          </div>
        )}
      </div>
      {!res && <Button variant="primary" size="sm" onClick={() => setOpen(true)}>{s.button}</Button>}
      <QuickSetupDialog open={open} onClose={() => setOpen(false)} setup={setup} />
    </div>
  );
}

/** Tam tarama gecikti: tarama kendiliğinden başlatılmaz, kullanıcıya sorulur. */
function CrawlOverdueBanner({ hours, nightlyEnabled }: { hours: number | null; nightlyEnabled: boolean }) {
  const navigate = useNavigate();
  return (
    <div className="hud-banner" data-tone="warn">
      <Clock className="size-4 shrink-0" />
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium" title={nightlyEnabled ? d.overdue.body : d.overdue.bodyOff}>
          {hours === null ? d.overdue.never : d.overdue.title(Math.round(hours))}
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {!nightlyEnabled && (
          <Button size="sm" icon={<SlidersHorizontal className="size-4" />} onClick={() => navigate("/ayarlar/tarama")}>{d.overdue.openSettings}</Button>
        )}
        <NightlyNowButton />
      </div>
    </div>
  );
}

function CorePill() {
  const { core, live } = useCore();
  const ready = core.state === "ready";
  const remote = ready && core.endpoint.kind !== "local";
  const host = ready ? (core.endpoint.kind === "web" ? window.location.host : hostOf(core.endpoint.baseUrl)) : "";
  const tone: Tone = !ready ? "bad" : live ? "ok" : "warn";
  return (
    <span className="hud-pill" data-tone={tone} title={live ? undefined : tr.topbar.liveDownHint}>
      <i aria-hidden className="hud-dot" />
      {!ready ? h.coreDown : remote ? h.server(host) : h.local}
      {ready && !live && <span className="hud-warn">{` · ${h.liveDown}`}</span>}
    </span>
  );
}

/** Harita/Genel Bakış seçimi burada tutulur; her görünüm ayrı bir alt bileşende tam sökülüp takılır (aksi halde
 * Genel Bakış'ın `boxRef`/`stageRef`/`topbarRef` ölçüm etkileri yalnız ilk bağlanmada kurulur ve Harita'dan geri
 * dönüşte yeniden ölçüm yapmaz — görünüm bozuk kalır). */
export function DashboardPage() {
  const [view, setView] = useHomeView();
  if (view === "brifing") return <BriefingView view={view} onViewChange={setView} />;
  if (view !== "beyin") return <MapView view={view} onViewChange={setView} />;
  return <DashboardHome view={view} onViewChange={setView} />;
}

function DashboardHome({ view, onViewChange }: { view: HomeView; onViewChange: (v: HomeView) => void }) {
  const { server } = useAuth();
  const projects = useProjects();
  const logoRows = useProjectLogos().data;
  const logos = useMemo(() => (logoRows ?? []).map((l) => `data:${l.mime};base64,${l.data}`), [logoRows]);
  const health = useHealth();
  const counts = useJobCounts();
  const backups = useBackups();
  const legacy = useLegacy();
  const crawl = useCrawlOverview();
  const alerts = useAlerts();
  const overview = useDashboardOverview();
  const readiness = useReadiness();
  const geo = useOverview("geo");
  const security = useOverview("security");
  const quickSetup = useStrategyQuickSetup();
  const notes = useNotifications();
  // Proje ağının tıklama sütunu: Harita görünümüyle aynı güncel trafik verisi, tek istekle (son 28 gün, tüm motorlar).
  const traffic = useTrafficOverview(28, "all");
  const ops = useLiveOps();
  const { reduced, quality, cycle: cycleQuality } = useMotion();
  const qualityLabel = tr.hud.quality[quality] ?? quality;
  const [paused, setPaused] = useState(false);
  // 3B sahne kurulmadıysa (Kapalı, WebGL yok) yakınlaştırma, duraklatma ve sürükleme ipucu gösterilmez: işe yaramazlar.
  const [sceneState, setSceneState] = useState<BrainState>("loading");
  const sceneReady = sceneState === "ready";
  const intro = useIntro();
  const panels = usePanelLayout();

  // Boşluk tuşu sahneyi duraklatır (yazı alanında ya da düğmedeyken değil; sahne yokken dinlenmez).
  useEffect(() => {
    if (!sceneReady) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.code !== "Space" || e.repeat) return;
      const el = e.target as HTMLElement | null;
      if (el && (el.closest("input, textarea, select, button, a, [contenteditable='true']") || el.isContentEditable)) return;
      e.preventDefault();
      setPaused((p) => !p);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sceneReady]);

  const list = useMemo(() => projects.data ?? [], [projects.data]);
  const trafficData = traffic.data;
  const siteByProject = useMemo(
    () => new Map((!trafficData || trafficData.empty ? [] : trafficData.sites).map((s) => [s.project_id, s])),
    [trafficData],
  );
  const c = counts.data ?? {};
  const o = overview.data;
  const rulesRan = o?.rules_ran ?? false;
  const noStrategy = o ? o.strategy_setup.active_assignments === 0 : false;
  const rulesHint = noStrategy ? d.noStrategy : d.rulesNotRun;

  // Proje × kategori sayılarını proje başına toplar (kural ihlali var mı).
  const rulesByProject = useMemo(() => {
    const m = new Map<number, ReadinessCounts>();
    for (const row of readiness.data?.projects ?? []) {
      const total = { pass: 0, fail: 0, warn: 0, other: 0 };
      for (const cat of Object.values(row.categories)) {
        total.pass += cat.pass; total.fail += cat.fail; total.warn += cat.warn; total.other += cat.other;
      }
      m.set(row.project_id, total);
    }
    return m;
  }, [readiness.data]);
  const crawlById = useMemo(() => new Map((crawl.data?.projects ?? []).map((p) => [p.id, p])), [crawl.data]);

  const geoRows = geo.data?.rows ?? [];
  const geoScanned = geoRows.filter((r) => r.scanned_at !== null);
  const secRows = security.data?.rows ?? [];
  const secScanned = secRows.filter((r) => r.scanned_at !== null);
  const openAlerts = useMemo(() => alerts.data ?? [], [alerts.data]);

  const todo: Todo[] = [];
  if (projects.isSuccess && list.length === 0) {
    // Keşif yerel klasörleri tarar; sunucuda projeler elle eklenir ya da taşıma paketiyle gelir.
    todo.push(server
      ? { tone: "info", text: d.todo.addProjectsServer, to: "/projeler" }
      : { tone: "info", text: d.todo.runSetup, to: "/kurulum" });
  }
  if (o && o.critical_findings > 0) todo.push({ tone: "bad", text: d.todo.criticalFindings(o.critical_findings), to: "/bulgular" });
  if (backups.isSuccess && backups.data.length === 0) todo.push({ tone: "warn", text: d.todo.noBackup, to: "/yedekler" });
  // Eski GSC kopyası yalnız gsc-panel bu bilgisayarda varsa alınabilir; sunucuda kopya ajandan gelir ve sağlık kontrolü
  // bunu ayrıca bildirir. gsc-panel'i olmayan kurulumda yapılamayacak bir iş önerilmez.
  if (!server && legacy.isSuccess && legacy.data.source_exists && !legacy.data.latest)
    todo.push({ tone: "warn", text: d.todo.noLegacy, to: "/ayarlar/indeksleme" });
  if ((c.failed ?? 0) > 0) todo.push({ tone: "bad", text: d.todo.failedJobs(c.failed ?? 0), to: "/isler" });
  // Açık site alarmları (eski sayfadaki "Site alarmları" kartı): her biri kendi projesine bağlanır.
  for (const a of openAlerts)
    todo.push({ tone: a.severity === "warning" ? "warn" : "bad", text: `${a.project_name}: ${a.title_tr}`, to: `/projeler/${a.project_id}` });
  // Yedek, eski GSC verisi ve site alarmlarının kendi maddeleri var; sağlık uyarısı olarak ikinci kez eklenmez.
  const covered = new Set(["backup", "legacy_gsc", "site_alerts"]);
  for (const ch of health.data?.checks ?? []) {
    if ((ch.status === "warning" || ch.status === "error") && !covered.has(ch.key))
      todo.push({ tone: ch.status === "error" ? "bad" : "warn", text: d.todo.healthWarn(ch.label_tr, ch.detail_tr), to: "/sistem" });
  }
  // Liste yalnız gelmiş verilerden dolar: bu sorgulardan biri gelmeden "bekleyen iş yok" denmez, hata verdiyse liste
  // eksik sayılır (kural 6). Yedek ve eski GSC durumu yalnız kendi maddesini ekler; hataları yeşil durumu engellemez
  // (yedek listesi sunucuda yalnız yöneticiye açıktır, düzenleyicide hep 403 döner).
  const todoQs = [projects, overview, counts, alerts, health];
  const todoFailed = todoQs.some((q) => q.isError);
  const todoReady = todoQs.every((q) => q.isSuccess);

  // Yörüngedeki düğümler: yalnız eklenen projeler (repo bağlı olanda dal simgesi). Yalnız veri değişince yeniden
  // kurulur. Ölçülmeyen sayı "—" ve düğüm soluk; renk yalnız ölçülmüş sorundan.
  const maxPages = Math.max(1, ...list.map((p) => crawlById.get(p.id)?.ok ?? 0));
  const running = c.running ?? 0;
  const queued = (c.queued ?? 0) + (c.retrying ?? 0);
  const nodes = useMemo<BrainNode[]>(
    () =>
      list.map((p) => {
        const cp = crawlById.get(p.id);
        const pages = cp?.ok ?? 0;
        const tone = projectTone(cp?.open_alerts ?? 0, rulesByProject.get(p.id)?.fail ?? 0, pages);
        const repo = Boolean(p.repo_path || p.local_repo_path);
        return {
          key: `p:${p.id}`, name: p.name, tone, weight: pages / maxPages, to: `/projeler/${p.id}`,
          value: pages > 0 ? sayi(pages) : tr.common.dash,
          badge: repo ? <GitBranch aria-hidden className="hud-node-repo size-3" /> : undefined,
          title: `${h.nodeTitle(p.name)} · ${h.tones[tone]}${repo ? ` · ${h.repoLinked}` : ""}`,
        };
      }),
    [list, crawlById, rulesByProject, maxPages],
  );

  // Sahne pencerenin tamamını kaplar; paneller ve çekirdek `main` alanına yerleşir (ölçülür).
  const boxRef = useRef<HTMLDivElement>(null);
  const controls = useRef<BrainControls>(null);
  const [rect, setRect] = useState<FocusRect | null>(null);
  useLayoutEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const measure = () => {
      const r = box.getBoundingClientRect();
      setRect((prev) =>
        prev && prev.x === r.left && prev.y === r.top && prev.w === r.width && prev.h === r.height ? prev : { x: r.left, y: r.top, w: r.width, h: r.height },
      );
    };
    measure();
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    ro?.observe(box);
    window.addEventListener("resize", measure);
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, []);
  // Üst bant dar pencerede iki satıra inebilir: yan paneller ve açıklama bandın altından başlasın (--hud-top).
  const stageRef = useRef<HTMLDivElement>(null);
  const topbarRef = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const bar = topbarRef.current;
    const stage = stageRef.current;
    if (!bar || !stage || typeof ResizeObserver === "undefined") return;
    const apply = () => stage.style.setProperty("--hud-top", `${Math.max(62, Math.round(bar.offsetTop + bar.offsetHeight + 8))}px`);
    apply();
    const ro = new ResizeObserver(apply);
    ro.observe(bar);
    return () => ro.disconnect();
  }, []);
  // Panel boyutları/kapalı şeritler sahnenin CSS değişkenleridir (açıklama, yakınlaştırma ve alt bant bunlara göre kayar).
  const stageStyle = {
    ...(rect && rect.w > 0 ? { left: rect.x, top: rect.y, width: rect.w, height: rect.h, right: "auto", bottom: "auto" } : {}),
    ...layoutVars(panels.layout),
  } as CSSProperties;
  // Görsel uyarı yükü yalnız ölçülmüş sorunlardan: kritik bulgu / alarm / başarısız iş.
  const alertLevel = (o && o.critical_findings > 0 ? 0.5 : 0) + Math.min(0.3, openAlerts.length * 0.1) + ((c.failed ?? 0) > 0 ? 0.2 : 0);

  const pagesMeasured = crawl.data?.measured ?? false;
  const withRepo = list.filter((p) => p.repo_path || p.local_repo_path).length;
  const withGsc = list.filter((p) => p.gsc_property).length;
  const n = list.length;
  const lastRun = crawl.data?.last_run;

  return (
    <>
    {/* Ölçü kutusu: `main` alanının penceredeki yeri; paneller ve çekirdek buraya yerleşir. */}
    <div ref={boxRef} className="hud-home-box" aria-hidden />
    <div className={cn("hud-home dark", intro && "hud-intro")} data-paused={paused ? "true" : undefined}>
      <h1 className="sr-only">{d.title}</h1>
      <BrainView
        ref={controls}
        nodes={nodes}
        alert={Math.min(1, alertLevel)}
        reduced={reduced}
        tier={sceneTierFor(quality)}
        paused={paused}
        focus={rect}
        logos={logos}
        onState={setSceneState}
        core={
          <>
            <span className="hud-core-title">{h.coreTitle}</span>
            <span className="hud-core-stats hud-mono">{h.coreStats(projects.isSuccess ? sayi(n) : tr.common.dash, pagesMeasured ? sayi(crawl.data?.totals.ok) : tr.common.dash)}</span>
          </>
        }
      />
      <div ref={stageRef} className="hud-stage" style={stageStyle}>
        {/* Renk açıklaması (sol üst) ve görünüm düğmeleri (sağ üst), Atalay's Terminal'deki harita gibi. */}
        <div className="hud-legend" aria-label={h.legendTitle}>
          {(["ok", "warn", "bad", "idle"] as const).map((t) => (
            <span key={t} className={`hud-tone-${t}`}>
              <i aria-hidden className="hud-node-chip" />
              {h.tones[t]}
            </span>
          ))}
          <span className="hud-legend-kind">
            <GitBranch aria-hidden className="hud-node-repo size-3" />
            {h.repoLinked}
          </span>
          {sceneReady && <span className="hud-legend-hint">{h.dragHint}</span>}
        </div>
        {sceneReady && (
          <div className="hud-zoom">
            <button type="button" className="hud-zoom-btn" title={h.zoomIn} aria-label={h.zoomIn} onClick={() => controls.current?.zoomBy(1.18)}>
              <Plus className="size-3.5" />
            </button>
            <button type="button" className="hud-zoom-btn" title={h.zoomOut} aria-label={h.zoomOut} onClick={() => controls.current?.zoomBy(1 / 1.18)}>
              <Minus className="size-3.5" />
            </button>
            <button type="button" className="hud-zoom-btn" title={h.resetView} aria-label={h.resetView} onClick={() => controls.current?.resetView()}>
              <Crosshair className="size-3.5" />
            </button>
          </div>
        )}

        <header ref={topbarRef} className="hud-panel hud-topbar" style={{ "--hud-delay": "0ms" } as CSSProperties}>
          <div className="hud-brand">
            <span className="hud-glyph" aria-hidden>{h.glyph}</span>
            <span>{h.brand}</span>
            <em>{h.brandSub}</em>
          </div>
          <div className="hud-status">
            <CorePill />
            <OpsPills pills={ops.pills} />
            <span className="hud-pill hud-mono" title={crawl.data?.next_nightly_tr ? tr.crawl.dashboard.nextNightly(crawl.data.next_nightly_tr) : undefined}>
              {lastRun ? h.lastCrawl(once(lastRun.started_at).toLocaleUpperCase(LOCALE)) : h.noCrawl}
            </span>
            {counts.isSuccess && <span className="hud-pill hud-mono" data-tone={(c.failed ?? 0) > 0 ? "bad" : undefined}>{h.jobs(running, queued)}</span>}
            <LocalClock />
            <span className="hud-pill hud-fresh"><QueryFreshness queryKeys={STATE_KEYS} /></span>
            <button type="button" className="hud-btn" data-quality={quality} title={h.qualityCycleHint(qualityLabel)} onClick={cycleQuality}>
              {h.qualityTag(qualityLabel)}
            </button>
            {sceneReady && (
              <button type="button" className="hud-btn" aria-pressed={paused} title={h.pauseHint} onClick={() => setPaused((p) => !p)}>
                {paused ? h.resume : h.pause}
              </button>
            )}
            <ViewSwitch view={view} onChange={onViewChange} />
          </div>
        </header>

        <Dock
          dock="left"
          className="hud-left"
          title={h.ops.title}
          aside={<span className="hud-live"><i aria-hidden className="hud-dot" />{h.ops.sub}</span>}
          delay={80}
          label={h.ops.title}
          state={panels.layout.left}
          onToggle={() => panels.toggle("left")}
          onResize={(size) => panels.update("left", { size })}
          stageRef={stageRef}
        >
          <OpsRows rows={ops.rows} />
          <h2 className="hud-h2 hud-h2-sub">
            <span>{h.ops.commits}</span>
            <Link to="/ekip" className="hud-link">{h.seeAll}</Link>
          </h2>
          <RecentCommits data={ops.commits} loaded={ops.commitsLoaded} />
          <h2 className="hud-h2 hud-h2-sub">
            <span>{h.telemetry}</span>
            <small>{h.telemetrySub}</small>
          </h2>
          <ul className="hud-telemetry">
            <TmRow label={h.rows.projects} value={projects.isSuccess ? sayi(n) : tr.common.dash} />
            <TmRow label={h.rows.withRepo} value={projects.isSuccess ? h.ofTotal(withRepo, n) : tr.common.dash} ratio={n ? withRepo / n : undefined} />
            <TmRow label={h.rows.withGsc} value={projects.isSuccess ? h.ofTotal(withGsc, n) : tr.common.dash} ratio={n ? withGsc / n : undefined} />
            <TmRow
              label={h.rows.pages}
              value={pagesMeasured ? sayi(crawl.data?.totals.ok) : tr.common.dash}
              sub={pagesMeasured ? tr.crawl.dashboard.measuredHint(sayi(crawl.data?.checked)) : tr.common.notMeasured}
            />
            <TmRow label={h.rows.blogs} value={pagesMeasured ? sayi(crawl.data?.totals.blog) : tr.common.dash} sub={pagesMeasured ? tr.crawl.dashboard.blogsHint : undefined} />
            <TmRow
              label={h.rows.openFindings}
              value={o && rulesRan ? sayi(o.open_findings) : tr.common.dash}
              sub={o && !rulesRan ? rulesHint : o ? d.highHint(sayi(o.high_findings)) : undefined}
              tone={o && rulesRan && o.high_findings > 0 ? "warn" : undefined}
            />
            <TmRow
              label={h.rows.critical}
              value={o && rulesRan ? sayi(o.critical_findings) : tr.common.dash}
              sub={o && !rulesRan ? rulesHint : undefined}
              tone={o && o.critical_findings > 0 ? "bad" : undefined}
            />
            <TmRow label={h.rows.openTasks} value={o ? sayi(o.open_tasks) : tr.common.dash} />
            <TmRow label={h.rows.pending} value={o && !noStrategy ? sayi(o.pending_checks) : tr.common.dash} sub={o && noStrategy ? d.noStrategy : undefined} />
            <TmRow
              label={h.rows.jobs}
              value={counts.isSuccess ? sayi(running + queued) : tr.common.dash}
              sub={counts.isSuccess ? `${d.jobsRunning(running)} · ${d.jobsQueued(queued)}${(c.failed ?? 0) > 0 ? ` · ${d.jobsFailed(c.failed ?? 0)}` : ""}` : undefined}
              tone={(c.failed ?? 0) > 0 ? "bad" : undefined}
            />
            <TmRow
              label={h.rows.geo}
              value={geoScanned.length > 0 ? sayi(geoScanned.filter((r) => (r.robots_blocked ?? 0) > 0 || (r.probe_blocked ?? 0) > 0).length) : tr.common.dash}
              sub={geo.data ? (geoScanned.length > 0 ? d.scannedHint(geoScanned.length, geoRows.length) : d.geoNotScanned) : undefined}
            />
            <TmRow
              label={h.rows.security}
              value={secScanned.length > 0 ? sayi(secScanned.filter((r) => (r.exposed ?? 0) > 0 || (r.cors_reflected ?? 0) > 0).length) : tr.common.dash}
              sub={security.data ? (secScanned.length > 0 ? d.scannedHint(secScanned.length, secRows.length) : d.securityNotScanned) : undefined}
            />
          </ul>
        </Dock>

        <Dock
          dock="right"
          className="hud-right"
          title={h.health}
          aside={<Link to="/sistem" className="hud-link">{h.seeAll}</Link>}
          delay={160}
          label={h.health}
          state={panels.layout.right}
          onToggle={() => panels.toggle("right")}
          onResize={(size) => panels.update("right", { size })}
          stageRef={stageRef}
        >
          <HealthGauge checks={health.data?.checks} />
          <h2 className="hud-h2 hud-h2-sub">
            <span>{h.network}</span>
            <small>{h.networkSub(n)}</small>
          </h2>
          {n === 0 ? (
            projects.isError ? (
              <p className="hud-empty" data-tone="bad">{h.networkFailed}</p>
            ) : (
              <p className="hud-empty">{projects.isSuccess ? d.noProjects : tr.common.loading}</p>
            )
          ) : (
            <>
              <div className="hud-net-head" aria-hidden>
                <span>{h.cols.project}</span>
                <span>{h.cols.pages}</span>
                <span title={h.clicksHint}>{h.cols.clicks}</span>
                <span>{h.cols.alerts}</span>
                <span>{h.cols.rules}</span>
              </div>
              <ul className="hud-net">
                {list.map((p) => {
                  const cp = crawlById.get(p.id);
                  const rules = rulesByProject.get(p.id);
                  const site = siteByProject.get(p.id);
                  return (
                    <NetRow
                      key={p.id}
                      p={p}
                      tone={projectTone(cp?.open_alerts ?? 0, rules?.fail ?? 0, cp?.ok ?? 0)}
                      pages={cp?.ok}
                      clicks={site ? sayi(site.current.clicks) : tr.common.dash}
                      alerts={cp?.open_alerts}
                      rules={rules}
                    />
                  );
                })}
              </ul>
            </>
          )}
          <p className="hud-foot">{d.scoresDisclaimer}</p>
        </Dock>

        <Dock
          dock="bottom"
          className="hud-bottom"
          title={h.dock.bottomTitle}
          delay={240}
          label={h.dock.bottomLabel}
          state={panels.layout.bottom}
          onToggle={() => panels.toggle("bottom")}
          onResize={(size) => panels.update("bottom", { size })}
          stageRef={stageRef}
        >
          <div className="hud-bottom-grid">
          {/* Kurulum / gecikme uyarıları beyni kapatmasın diye alt bantta, iki sütunun üstünde. */}
          {((o?.strategy_setup.quick_setup_available || quickSetup.data) || crawl.data?.freshness.overdue) && (
            <div className="hud-banners">
              {(o?.strategy_setup.quick_setup_available || quickSetup.data) && <StrategySetupBanner setup={quickSetup} />}
              {crawl.data?.freshness.overdue && (
                <CrawlOverdueBanner hours={crawl.data.freshness.age_hours} nightlyEnabled={crawl.data.freshness.nightly_enabled !== false} />
              )}
            </div>
          )}
          <div className="hud-bottom-col">
            <h2 className="hud-h2">
              <span>{h.todo}</span>
              <small>{todo.length || todoReady ? h.todoSub(todo.length) : tr.common.dash}</small>
            </h2>
            <TodoList todo={todo} ready={todoReady} failed={todoFailed} />
          </div>
          <div className="hud-bottom-col">
            <h2 className="hud-h2">
              <span>{h.events}</span>
              <Link to="/bildirimler" className="hud-link">{h.seeAll}</Link>
            </h2>
            <EventStream items={(notes.data?.items ?? []).slice(0, 6)} loading={notes.isPending} failed={notes.isError} />
          </div>
          </div>
        </Dock>
      </div>
    </div>
    </>
  );
}
