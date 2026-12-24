// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Ana sayfa "Günlük Brifing" görünümü (2026-12-10): günün işine dönük tek ekran. Sizin işleriniz (Kontrol Takvimi),
 * dikkat isteyenler (site alarmı, başarısız iş, deploy sorunu), onay bekleyenler (Claude, Kontrol Kuyruğu), push
 * bekleyen depolar ve son 7 günün trafik değişimi. Veri yeni bir uç noktadan değil, var olan sorgulardan gelir.
 * Okunamayan kaynak "okunamadı", yüklenen "—" gösterir; ölçülmemiş değer "sorun yok" sayılmaz (kural 6): projesiz
 * kurulumda sayı yerine "İlk adımlarınız" çizilir, ilk taraması bitmemiş sitede "bekleyen bir şey yok" denmez.
 */
import { AlertTriangle, ArrowRight, CalendarClock, CircleCheck, GitBranch, ShieldAlert, TrendingDown, TrendingUp } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import {
  useAlerts, useCalendarSummary, useClaudeApprovals, useCoolifyOverview, useJobCounts, useLocalRepoQuick, useNotifications,
  useProjects, useTrafficOverview,
} from "@/api/hooks";
import type { CalendarItem } from "@/api/types";
import { QueryFreshness } from "@/components/Freshness";
import { HudBackdrop } from "@/components/HudBackdrop";
import { Button } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { ownerOf, userStep } from "@/features/calendar/calendar";
import { problemCount } from "@/features/localrepo/release";
import { FirstSteps } from "@/features/onboarding/FirstStepsPanel";
import { reqTarget } from "@/features/onboarding/requirements";
import { useFirstScan, useFirstSteps } from "@/features/onboarding/useFirstSteps";
import { useReviewQueueCount } from "@/features/queue/api";
import { PageHelp } from "@/features/onboarding/PageHelp";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi } from "@/lib/format";
import { setFirstSteps, useWorkspaceValue } from "@/lib/workspace";
import { ViewSwitch, type HomeView } from "../map/ViewSwitch";
import "./briefing.css";

const b = tr.hud.briefing;
const f = tr.firstSteps;
type Tone = "ok" | "warn" | "bad" | "info";

const FRESH_KEYS = [["calendar", "summary"], ["crawl", "alerts", 0], ["jobs", "counts"], ["claude", "approvals"], ["review", "count"],
  ["localrepoQuick"], ["traffic", "overview", 7, "all"], ["coolify"]];

/** Bir sorgunun durumu: veri, yükleniyor ya da okunamadı. */
interface Q<T> { data: T | undefined; isError: boolean; isPending: boolean }

function Tile({ label, value, tone, to, hint }: { label: string; value: string; tone?: Tone; to: string; hint?: string }) {
  return (
    <Link to={to} className="brf-tile" data-tone={tone}>
      <span className="brf-tile-label">{label}</span>
      <span className="brf-tile-value hud-mono">{value}</span>
      {hint && <span className="brf-tile-hint">{hint}</span>}
    </Link>
  );
}

function Panel({ title, aside, to, children, className }: { title: string; aside?: ReactNode; to?: string; children: ReactNode; className?: string }) {
  return (
    <section className={cn("hud-panel brf-panel", className)} aria-label={title}>
      <h2 className="hud-h2">
        <span>{title}</span>
        {(aside || to) && (
          <small>
            {aside}
            {to && <Link className="brf-more" to={to}>{b.open}<ArrowRight className="size-3" aria-hidden /></Link>}
          </small>
        )}
      </h2>
      {children}
    </section>
  );
}

/** Liste durumu: okunamadı / yükleniyor / boş (yalnız veri gerçekten boş gelince) / satırlar. `unscanned`: boşluk
 * taramadan önceki boşluktur, "bekleyen yok" anlamına gelmez. */
function State({ q, empty, unscanned, children }: { q: Q<unknown>; empty: boolean; unscanned?: boolean; children: ReactNode }) {
  if (q.isError && q.data === undefined) return <p className="hud-empty" data-tone="bad">{b.loadFailed}</p>;
  if (q.data === undefined) return <p className="hud-empty">{tr.common.loading}</p>;
  if (empty && unscanned) return <p className="hud-empty">{f.notScannedText}</p>;
  if (empty) return <p className="hud-empty hud-empty-ok"><CircleCheck className="size-3.5" aria-hidden />{b.nothing}</p>;
  return <>{children}</>;
}

function Row({ tone, to, children, meta }: { tone: Tone; to: string; children: ReactNode; meta?: string }) {
  return (
    <li data-tone={tone}>
      <Link to={to}>
        {tone === "ok" ? <CircleCheck className="size-3.5 shrink-0" aria-hidden /> : <AlertTriangle className="size-3.5 shrink-0" aria-hidden />}
        <span>{children}</span>
        {meta && <em className="brf-meta">{meta}</em>}
      </Link>
    </li>
  );
}

/** Sayı ya da durum: okunamadıysa "!" değil "—" (kart başlığı zaten hatayı söyler), yüklenirken "…". */
const countOf = (q: Q<unknown>, n: number | undefined) => (q.data === undefined ? (q.isError ? tr.common.dash : "…") : sayi(n ?? 0));

/** Projesiz kurulumda liste kapalıysa ya da bittiyse: sayı ve "sorun yok" yerine ne yapılacağı. */
function NoProject() {
  const can = useCan();
  const navigate = useNavigate();
  const mobile = useWorkspaceValue("purposes").includes("mobil");
  return (
    <section className="hud-panel fst" aria-label={f.noProject}>
      <h2 className="pgi-title">{f.noProject}</h2>
      <p className="fst-sub">{can.admin ? f.noProjectText : tr.guide.noProjectForYou}</p>
      <div className="mt-4 flex flex-wrap gap-2">
        {can.admin && <Button variant="primary" onClick={() => navigate(reqTarget("project", { server: can.server }))}>{tr.guide.req.project.action}</Button>}
        {mobile && <Button onClick={() => navigate("/uygulamalar")}>{f.openApps}</Button>}
        <Button variant="ghost" onClick={() => setFirstSteps("acik")}>{f.show}</Button>
      </div>
    </section>
  );
}

export function BriefingView({ view, onViewChange }: { view: HomeView; onViewChange: (v: HomeView) => void }) {
  const { server } = useCan();
  const first = useFirstSteps();
  const projects = useProjects();
  const noProject = projects.data?.length === 0;
  const scan = useFirstScan();
  // Proje listesi ya da ilk tarama bilgisi gelmeden sayı gösterilmez (önce "0" yazıp sonra değişmesin).
  const measuring = scan === "loading";
  const unscanned = !measuring && !["ok", "unknown", "error"].includes(scan);
  const calendar = useCalendarSummary();
  const alerts = useAlerts();
  const jobs = useJobCounts();
  const approvals = useClaudeApprovals();
  const review = useReviewQueueCount();
  const repos = useLocalRepoQuick(true);
  const traffic = useTrafficOverview(7, "all");
  const coolify = useCoolifyOverview();
  const notes = useNotifications();

  // Sizin işleriniz: zamanı gelmiş (gecikmiş/bugün) ve yapacak kişi kullanıcı olan maddeler.
  const due: CalendarItem[] = calendar.data?.due ?? [];
  const mine = due.filter((it) => ownerOf(it) === "kullanici");
  const othersDue = due.length - mine.length;

  const openAlerts = alerts.data ?? [];
  const failedJobs = jobs.data?.failed ?? 0;
  const deployProblems = coolify.data ? problemCount(coolify.data.apps ?? []) : 0;
  const attentionCount = openAlerts.length + failedJobs + deployProblems;
  const attentionQ: Q<unknown> = {
    data: !measuring && alerts.data && jobs.data ? true : undefined,
    isError: alerts.isError || jobs.isError,
    isPending: alerts.isPending || jobs.isPending,
  };

  const pendingApprovals = (approvals.data ?? []).filter((a) => a.decision === null);
  const reviewOpen = review.data?.open ?? 0;
  const approvalQ: Q<unknown> = {
    data: !measuring && approvals.data && review.data ? true : undefined,
    isError: approvals.isError || review.isError,
    isPending: approvals.isPending || review.isPending,
  };

  const repoRows = (repos.data?.repos ?? []).filter((r) => r.ahead > 0 || r.dirty_count > 0);

  const t = traffic.data;
  const now = t && !t.empty ? t.total.current.clicks : null;
  const prev = t && !t.empty ? t.total.previous.clicks : null;
  const change = now !== null && prev ? (now - prev) / prev : null;
  const movers = t && !t.empty
    ? [...t.sites]
      .map((s) => ({ s, diff: s.current.clicks - s.previous.clicks }))
      .filter((m) => m.diff !== 0)
      .sort((a, c) => Math.abs(c.diff) - Math.abs(a.diff))
      .slice(0, 5)
    : [];

  const today = calendar.data?.today;
  // Taramadan beslenen kutu: ilk tarama bitmeden sıfır, "sorun yok" değil "henüz bakılmadı"dır.
  const scanned = (q: Q<unknown>, n: number, busy: Tone): { value: string; tone?: Tone; hint?: string } =>
    q.data && !n && unscanned
      ? { value: tr.common.dash, hint: f.notScanned }
      : { value: countOf(q, n), tone: q.data ? (n ? busy : "ok") : undefined };

  return (
    <div className="hud-page dark brf-page">
      <HudBackdrop />
      <h1 className="sr-only">{b.title}</h1>
      <header className="hud-panel hud-page-top">
        <div className="hud-brand">
          <span className="hud-glyph" aria-hidden>{tr.hud.glyph}</span>
          <span>{tr.hud.brand}</span>
          <em>{b.title}</em>
        </div>
        <PageHelp />
        <div className="hud-status">
          {today && <span className="hud-pill hud-mono">{b.today(today)}</span>}
          <QueryFreshness queryKeys={FRESH_KEYS} />
        </div>
        <div className="hud-page-actions">
          <ViewSwitch view={view} onChange={onViewChange} />
        </div>
      </header>

      {first.visible ? <FirstSteps steps={first.steps} /> : noProject && <NoProject />}
      {!noProject && (<>
      <nav className="brf-tiles" aria-label={b.summary}>
        <Tile label={b.tiles.mine} value={countOf(calendar, mine.length)} to="/takvim"
          tone={calendar.data ? (mine.some((it) => it.late) ? "bad" : mine.length ? "warn" : "ok") : undefined} />
        <Tile label={b.tiles.attention} to="/kontroller" {...scanned(attentionQ, attentionCount, "bad")} />
        <Tile label={b.tiles.approvals} to="/kontrol-kuyrugu" {...scanned(approvalQ, pendingApprovals.length + reviewOpen, "warn")} />
        <Tile label={b.tiles.push} value={countOf(repos, repoRows.length)} to="/yayin"
          tone={repos.data ? (repoRows.length ? "warn" : "ok") : undefined} />
        <Tile label={b.tiles.traffic} to="/trafik"
          value={t === undefined ? (traffic.isError ? tr.common.dash : "…") : t.empty ? tr.common.dash : sayi(now)}
          hint={change === null ? (t && t.empty ? b.noTraffic : undefined) : b.change(change)}
          tone={change === null ? undefined : change < -0.1 ? "bad" : change > 0.05 ? "ok" : "info"} />
        <Tile label={b.tiles.unread} value={countOf(notes, notes.data?.unread)} to="/bildirimler"
          tone={notes.data ? (notes.data.unread ? "info" : "ok") : undefined} />
      </nav>

      <div className="brf-grid">
        <Panel title={b.mine.title} to="/takvim" className="brf-span2"
          aside={othersDue > 0 ? <span>{b.mine.others(othersDue)}</span> : undefined}>
          <State q={calendar} empty={mine.length === 0}>
            <ul className="hud-todo brf-list">
              {mine.slice(0, 8).map((it) => (
                <Row key={it.id} tone={it.late ? "bad" : "warn"} to="/takvim" meta={it.project_name ?? undefined}>
                  <CalendarClock className="mr-1 inline size-3" aria-hidden />
                  {userStep(it) ?? it.title}
                </Row>
              ))}
            </ul>
            {mine.length > 8 && <p className="hud-foot">{b.more(mine.length - 8)}</p>}
          </State>
        </Panel>

        <Panel title={b.attention.title} to="/kontroller">
          <State q={attentionQ} empty={attentionCount === 0} unscanned={unscanned}>
            <ul className="hud-todo brf-list">
              {openAlerts.slice(0, 6).map((a) => (
                <Row key={a.id} tone={a.severity === "warning" ? "warn" : "bad"} to={`/projeler/${a.project_id}`} meta={a.project_name}>
                  {a.title_tr}
                </Row>
              ))}
              {failedJobs > 0 && <Row tone="bad" to="/isler">{b.attention.failedJobs(failedJobs)}</Row>}
              {deployProblems > 0 && <Row tone="bad" to="/yayin">{b.attention.deploy(deployProblems)}</Row>}
            </ul>
          </State>
        </Panel>

        <Panel title={b.approvals.title} to="/kontrol-kuyrugu">
          <State q={approvalQ} empty={pendingApprovals.length + reviewOpen === 0} unscanned={unscanned}>
            <ul className="hud-todo brf-list">
              {pendingApprovals.slice(0, 5).map((a) => (
                <Row key={a.id} tone={a.risk === "C" ? "bad" : "warn"} to="/claude" meta={b.approvals.claude}>
                  <ShieldAlert className="mr-1 inline size-3" aria-hidden />
                  {a.summary_tr}
                </Row>
              ))}
              {reviewOpen > 0 && (
                <Row tone={review.data?.sorunlu ? "bad" : "warn"} to="/kontrol-kuyrugu">
                  {b.approvals.review(reviewOpen, review.data?.sorunlu ?? 0)}
                </Row>
              )}
            </ul>
          </State>
        </Panel>

        <Panel title={b.push.title} to="/yayin" aside={server && repos.data?.mode === "agent" ? <span>{b.push.agent}</span> : undefined}>
          <State q={repos} empty={repoRows.length === 0}>
            <ul className="hud-todo brf-list">
              {repoRows.slice(0, 6).map((r) => (
                <Row key={r.project_id} tone="warn" to="/yayin" meta={r.name}>
                  <GitBranch className="mr-1 inline size-3" aria-hidden />
                  {b.push.row(r.ahead, r.dirty_count)}
                </Row>
              ))}
            </ul>
          </State>
        </Panel>

        <Panel title={b.traffic.title} to="/trafik" aside={<span>{b.traffic.window}</span>}>
          {t === undefined ? (
            <p className="hud-empty" data-tone={traffic.isError ? "bad" : undefined}>{traffic.isError ? b.loadFailed : tr.common.loading}</p>
          ) : t.empty ? (
            <p className="hud-empty">{b.noTraffic}</p>
          ) : (
            <>
              <p className="brf-big hud-mono">
                {sayi(now)}
                {change !== null && (
                  <span data-tone={change < 0 ? "bad" : "ok"}>
                    {change < 0 ? <TrendingDown className="size-4" aria-hidden /> : <TrendingUp className="size-4" aria-hidden />}
                    {b.change(change)}
                  </span>
                )}
              </p>
              {movers.length === 0 ? <p className="hud-empty">{b.traffic.flat}</p> : (
                <ul className="brf-movers">
                  {movers.map(({ s, diff }) => (
                    <li key={s.project_id} data-tone={diff < 0 ? "bad" : "ok"}>
                      <Link to={`/trafik?site=${s.project_id}`}>{s.name}</Link>
                      <span className="hud-mono">{`${diff > 0 ? "+" : ""}${sayi(diff)}`}</span>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </Panel>
      </div>
      </>)}
    </div>
  );
}
