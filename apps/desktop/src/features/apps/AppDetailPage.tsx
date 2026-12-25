// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulama ayrıntısı (Faz 48): inceleme/yayın durumu ve geçmişi, indirmeler, mağaza sayfası, yorumlar, kararlılık.
 * Ölçülmemiş her değer "—" ya da "Ölçülmedi"dir (kural 6); veri resmi hesaptan gelir, PCC mağazaya yazmaz.
 * Faz 48b: Android'de Genel bakış'ta Play Console'dan (Chrome, salt-okunur) okunan inceleme/politika kartı. */
import { ArrowLeft, Link2Off, Lock, RefreshCw, Search, Trash2 } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  useApp,
  useAppMetrics,
  useAppReviews,
  useRemoveApp,
  useStartAppAnalytics,
  useSyncApp,
  useUpdateApp,
} from "@/api/hooks";
import type { AppDetail, AppEvent, AppRelease } from "@/api/types";
import { LineChart, type Series } from "@/components/LineChart";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, OffNote, Segmented, Spinner, StatCard, Table, Td } from "@/components/ui";
import { HudBackdrop } from "@/components/HudBackdrop";
import { useCan } from "@/features/auth/context";
import { PageHelp } from "@/features/onboarding/PageHelp";
import { tr } from "@/i18n/tr";
import { degisim, once, sayi, tarih, tarihSaat } from "@/lib/format";
import { useTabParam } from "@/lib/useTabParam";
import { ConsoleCard } from "./ConsoleCard";
import { CoveragePanel, IdentityPanel, KpiStrip, RenameTitle } from "./DetailPanels";
import { COLORS, PlatformBadge, ReleaseBadge, TONE } from "./shared";
import "./apps-hud.css";
import { LOCALE } from "@/i18n/lang";

const s = tr.apps.detail;
const h = tr.apps.hud;
const TABS = ["overview", "releases", "installs", "reviews", "vitals", "sync"] as const;
/** Yalnız mağaza hesabı bağlıyken veri gelen sekmeler (hesapsızda kilit işareti). */
const NEEDS_ACCOUNT = new Set<string>(["releases", "installs", "reviews", "vitals", "sync"]);
const RANGES = { "30": s.range(30), "90": s.range(90), "365": s.range(365) };
const pct2 = new Intl.NumberFormat(LOCALE, { style: "percent", maximumFractionDigits: 2 });
const oran = (n: number | null | undefined) => (n === null || n === undefined ? tr.common.dash : pct2.format(n));

function Header({ app }: { app: AppDetail }) {
  const can = useCan();
  const navigate = useNavigate();
  const sync = useSyncApp();
  const remove = useRemoveApp();
  const update = useUpdateApp();
  return (
    <>
      <header className="hud-panel hud-page-top">
        <div className="min-w-0">
          <Link to="/uygulamalar" className="app-back">
            <ArrowLeft className="size-3" />
            {s.back}
          </Link>
          <h1 className="app-detail-title">
            <RenameTitle key={app.label ?? ""} app={app} />
            <PlatformBadge platform={app.platform} />
          </h1>
          {app.account_label && <div className="app-detail-sub"><span>{s.account(app.account_label)}</span></div>}
        </div>
        <PageHelp />
        <div className="hud-page-actions">
            {can.edit && app.account_id !== null && (
              <Button size="sm" variant="primary" icon={<RefreshCw className="size-4" />} busy={sync.isPending} onClick={() => sync.mutate(app.id)}>
                {s.syncNow}
              </Button>
            )}
            {can.admin && app.account_id !== null && (
              <Button size="sm" variant="ghost" icon={<Link2Off className="size-4" />} busy={update.isPending} onClick={() => update.mutate({ id: app.id, unlink: true })}>
                {s.unlink}
              </Button>
            )}
            {can.edit && (
              <Button
                variant="ghost"
                aria-label={s.remove}
                title={s.remove}
                busy={remove.isPending}
                onClick={() => {
                  if (window.confirm(s.confirmRemove(app.name))) remove.mutate(app.id, { onSuccess: () => navigate("/uygulamalar") });
                }}
              >
                <Trash2 className="size-4" />
              </Button>
            )}
        </div>
      </header>
      {sync.isSuccess && <p className="app-msg">{s.syncQueued}</p>}
      {(sync.error ?? remove.error ?? update.error) && (
        <div className="mt-2"><ErrorNote error={sync.error ?? remove.error ?? update.error} /></div>
      )}
    </>
  );
}

function EventRow({ e }: { e: AppEvent }) {
  return (
    <tr>
      <Td className="whitespace-nowrap text-xs">{tarihSaat(e.at)}</Td>
      <Td>{s.eventKind[e.kind]}</Td>
      <Td className="tabular">{[e.version, e.track_tr].filter(Boolean).join(" · ") || tr.common.dash}</Td>
      <Td>
        <div className="flex flex-wrap items-center gap-1.5">
          {e.from_tr && <span className="text-xs text-muted line-through">{e.from_tr}</span>}
          <Badge tone={TONE[e.to_tr.tone]}>{e.to_tr.state_tr}</Badge>
        </div>
      </Td>
    </tr>
  );
}

function EventsTable({ events, limit }: { events: AppEvent[]; limit?: number }) {
  const rows = limit ? events.slice(0, limit) : events;
  return (
    <Table
      head={[s.releaseCols.at, s.releaseCols.kind, s.releaseCols.version, s.releaseCols.state]}
      empty={rows.length === 0 ? <EmptyState title={s.noEvents} /> : undefined}
    >
      {rows.map((e, i) => <EventRow key={`${e.at}-${i}`} e={e} />)}
    </Table>
  );
}

function Overview({ app }: { app: AppDetail }) {
  const p = app.public;
  const change = degisim(app.installs_change?.current, app.installs_change?.previous);
  const weekHint = [
    app.installs_7d && s.kpi.daysMeasured(app.installs_7d.days_measured),
    change && s.kpi.weekChange(change.metin),
  ].filter(Boolean).join(" · ");
  return (
    <div className="space-y-4">
      <KpiStrip
        items={[
          { label: s.kpi.installsTotal, platform: app.platform, value: app.installs_total ? sayi(app.installs_total.total) : undefined,
            hint: app.installs_total ? tr.apps.since(tarih(app.installs_total.since)) : undefined },
          { label: s.kpi.installs7, platform: app.platform, value: app.installs_7d ? sayi(app.installs_7d.total) : undefined,
            hint: weekHint || undefined },
          { label: s.kpi.installs28, platform: app.platform, value: app.installs_28d ? sayi(app.installs_28d.total) : undefined,
            hint: app.installs_28d ? s.kpi.daysMeasured(app.installs_28d.days_measured) : undefined },
          { label: app.platform === "android" ? s.kpi.visitorsAndroid : s.kpi.visitorsIos,
            value: app.visitors_28d ? sayi(app.visitors_28d.total) : undefined,
            hint: app.visitors_28d ? s.kpi.daysMeasured(app.visitors_28d.days_measured) : undefined },
          ...(app.platform === "android" && app.active_devices !== undefined
            ? [{ label: s.kpi.activeDevices, value: app.active_devices ? sayi(app.active_devices.value) : undefined,
                 hint: app.active_devices ? s.kpi.measuredOn(tarih(app.active_devices.day)) : undefined }]
            : []),
          { label: s.kpi.rating, value: p?.rating != null ? p.rating.toFixed(1) : undefined,
            hint: p?.rating_count != null ? s.kpi.ratingHint(sayi(p.rating_count)) : undefined },
          { label: s.kpi.reviews, value: app.reviews ? sayi(app.reviews.total) : undefined,
            hint: app.reviews ? s.kpi.reviewsHint(app.reviews.new_7d) : undefined,
            tone: app.reviews && app.reviews.low_7d > 0 ? "warn" : undefined },
        ]}
      />
      {app.console && <ConsoleCard appId={app.id} c={app.console} />}
      <Card title={s.recentEvents}>
        <EventsTable events={app.events} limit={10} />
      </Card>
    </div>
  );
}

function ReleaseTable({ title, rows }: { title: string; rows: AppRelease[] }) {
  if (rows.length === 0) return null;
  return (
    <Card title={title}>
      <Table head={[s.releaseCols.version, s.releaseCols.track, s.releaseCols.state, s.releaseCols.at, s.releaseCols.seen]}>
        {rows.map((r) => (
          <tr key={r.id} className={r.present ? undefined : "opacity-60"}>
            <Td className="tabular font-medium">{r.version ?? (r.version_codes?.join(", ") || tr.common.dash)}</Td>
            <Td>{r.track_tr ?? tr.common.dash}</Td>
            <Td>
              <div className="flex flex-wrap items-center gap-1.5">
                <ReleaseBadge release={r} />
                {r.user_fraction != null && r.user_fraction < 1 && (
                  <span className="text-xs text-muted">{s.rollout(String(Math.round(r.user_fraction * 1000) / 10))}</span>
                )}
                {!r.present && <span className="text-xs text-muted">{s.notPresent}</span>}
              </div>
            </Td>
            <Td className="whitespace-nowrap text-xs">{r.state_at ? tarihSaat(r.state_at) : tr.common.dash}</Td>
            <Td className="whitespace-nowrap text-xs text-muted">{once(r.last_seen_at)}</Td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function Releases({ app }: { app: AppDetail }) {
  const by = (k: AppRelease["kind"]) => app.releases.filter((r) => r.kind === k);
  return (
    <div className="space-y-4">
      {app.releases.length === 0 && <EmptyState title={app.account_id ? s.noStatus : tr.apps.noAccount} hint={app.account_id ? undefined : s.noAccountNote} />}
      <ReleaseTable title={s.tracksTitle} rows={by("track")} />
      <ReleaseTable title={s.releasesTitle} rows={by("version")} />
      <ReleaseTable title={s.submissionsTitle} rows={by("submission")} />
      <ReleaseTable title={s.buildsTitle} rows={by("build")} />
      <Card title={s.historyTitle}>
        <EventsTable events={app.events} />
      </Card>
    </div>
  );
}

function Chart({ title, dates, series, format, note }: {
  title: string;
  dates: string[];
  series: Series[];
  format?: (n: number) => string;
  note?: ReactNode;
}) {
  const has = series.some((x) => x.values.some((v) => v !== null));
  return (
    <Card title={title}>
      {has ? <LineChart dates={dates} series={series} height={220} shared format={format} /> : <EmptyState title={s.noData} />}
      {note && <p className="mt-2 text-xs text-muted">{note}</p>}
    </Card>
  );
}

function useSeries(id: number, days: number) {
  const m = useAppMetrics(id, days);
  const make = (metric: string, color: string, dashed = false): Series | null => {
    const values = m.data?.series[metric];
    return values ? { label: s.series[metric] ?? metric, color, values, dashed } : null;
  };
  return { m, make };
}

function RangeSwitch({ value, onChange }: { value: string; onChange: (v: "30" | "90" | "365") => void }) {
  return <Segmented value={value as "30" | "90" | "365"} options={RANGES} onChange={onChange} size="sm" />;
}

function Installs({ app }: { app: AppDetail }) {
  const [range, setRange] = useState<"30" | "90" | "365">("90");
  const { m, make } = useSeries(app.id, Number(range));
  const start = useStartAppAnalytics();
  const can = useCan();
  if (m.isLoading) return <Spinner />;
  if (m.error) return <ErrorNote error={m.error} />;
  const dates = m.data?.dates ?? [];
  const pick = (xs: (Series | null)[]) => xs.filter((x): x is Series => x !== null);
  const installs = pick([
    make("installs", COLORS.primary),
    make("redownloads", COLORS.tertiary),
    make("updates", COLORS.quaternary, true),
    make("uninstalls", COLORS.secondary, true),
  ]);
  const store = pick([
    make("store_visitors", COLORS.primary),
    make("store_acquisitions", COLORS.tertiary),
    make("impressions", COLORS.quaternary),
    make("page_views", COLORS.primary),
  ]);
  return (
    <div className="space-y-4">
      <RangeSwitch value={range} onChange={setRange} />
      <Chart title={s.chartInstalls} dates={dates} series={installs} note={s.installsNote[app.platform]} />
      <Chart title={s.chartStore} dates={dates} series={store} />
      {app.platform === "ios" && app.analytics_not_started && (
        <Card title={s.analyticsTitle}>
          <p className="text-sm text-muted">{s.analyticsNotStarted}</p>
          {can.admin && (
            <div className="mt-3 flex items-center gap-3">
              <Button variant="primary" busy={start.isPending} disabled={start.isSuccess} onClick={() => start.mutate(app.id)}>
                {s.analyticsStart}
              </Button>
              {start.isSuccess && <span className="text-sm text-ok">{s.analyticsStarted}</span>}
            </div>
          )}
          <div className="mt-2"><ErrorNote error={start.error} /></div>
        </Card>
      )}
    </div>
  );
}

function Stars({ n }: { n: number | null }) {
  if (n === null) return <span className="text-muted">{tr.common.dash}</span>;
  return <Badge tone={n <= 2 ? "bad" : n === 3 ? "warn" : "ok"}>{tr.apps.stars(n)}</Badge>;
}

function Reviews({ app }: { app: AppDetail }) {
  const [rating, setRating] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const [unanswered, setUnanswered] = useState(false);
  const [limit, setLimit] = useState(1);
  const pages = Array.from({ length: limit }, (_, i) => i * 50);
  const first = useAppReviews(app.id, { rating, q, unanswered, offset: 0 });
  const dist = first.data?.by_rating ?? {};
  const total = Object.values(dist).reduce((a, b) => a + b, 0);
  const resetPages = () => setLimit(1);
  return (
    <div className="space-y-4">
      {app.platform === "android" && <OffNote>{s.reviewsNoteAndroid}</OffNote>}
      {total > 0 && (
        <div className="flex flex-wrap gap-2">
          {[5, 4, 3, 2, 1].map((n) => (
            <button
              key={n}
              type="button"
              aria-pressed={rating === n}
              onClick={() => { setRating(rating === n ? null : n); resetPages(); }}
              className={`rounded-lg border px-3 py-1.5 text-sm ${rating === n ? "border-accent bg-accent-soft" : "border-line bg-panel hover:bg-panel-2"}`}
            >
              <span className="font-medium">{tr.apps.stars(n)}</span>
              <span className="ml-2 tabular text-muted">{sayi(dist[String(n)] ?? 0)}</span>
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
          <Input type="search" className="w-72 pl-8" placeholder={s.searchReviews} aria-label={s.searchReviews} value={q}
                 onChange={(e) => { setQ(e.target.value); resetPages(); }} />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={unanswered} onChange={(e) => { setUnanswered(e.target.checked); resetPages(); }} />
          {s.unanswered}
        </label>
      </div>
      {first.isLoading ? <Spinner /> : first.error ? <ErrorNote error={first.error} /> : (first.data?.total ?? 0) === 0 ? (
        <EmptyState title={app.account_id ? s.noReviews : tr.apps.noAccount} hint={app.account_id ? undefined : s.noAccountNote} />
      ) : (
        <div className="space-y-3">
          {pages.map((offset) => <ReviewPage key={offset} appId={app.id} filter={{ rating, q, unanswered, offset }} />)}
          {(first.data?.total ?? 0) > limit * 50 && (
            <Button onClick={() => setLimit((n) => n + 1)}>{s.more}</Button>
          )}
        </div>
      )}
    </div>
  );
}

function ReviewPage({ appId, filter }: { appId: number; filter: { rating: number | null; q: string; unanswered: boolean; offset: number } }) {
  const r = useAppReviews(appId, filter);
  if (r.isLoading) return <Spinner />;
  if (r.error) return <ErrorNote error={r.error} />;
  return (
    <>
      {(r.data?.items ?? []).map((v) => (
        <div key={v.id} className="rounded-xl border border-line bg-panel p-4 shadow-sm">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Stars n={v.rating} />
            {v.title && <span className="font-medium">{v.title}</span>}
            <span className="text-muted">{[v.author, v.territory, v.created_at ? tarih(v.created_at) : null].filter(Boolean).join(" · ")}</span>
          </div>
          {v.body && <p className="mt-2 whitespace-pre-line text-sm">{v.body}</p>}
          <div className="mt-1.5 text-xs text-muted">
            {[v.app_version ? s.reviewMeta.version(v.app_version) : null, v.device ? s.reviewMeta.device(v.device) : null].filter(Boolean).join(" · ")}
          </div>
          {v.reply_body && (
            <div className="mt-3 rounded-lg border-l-2 border-accent bg-panel-2 px-3 py-2 text-sm">
              <div className="text-xs font-medium text-muted">
                {s.reply}
                {v.reply_at && <span className="ml-2 font-normal">{tarih(v.reply_at)}</span>}
              </div>
              <p className="mt-1 whitespace-pre-line">{v.reply_body}</p>
            </div>
          )}
        </div>
      ))}
    </>
  );
}

function Vitals({ app }: { app: AppDetail }) {
  const [range, setRange] = useState<"30" | "90" | "365">("90");
  const { m, make } = useSeries(app.id, Number(range));
  if (app.platform === "ios") return <OffNote>{s.vitalsIosNote}</OffNote>;
  if (m.isLoading) return <Spinner />;
  if (m.error) return <ErrorNote error={m.error} />;
  const series = [make("user_crash_rate", COLORS.secondary), make("user_anr_rate", COLORS.quaternary)].filter((x): x is Series => x !== null);
  const crash = app.latest.user_crash_rate;
  const anr = app.latest.user_anr_rate;
  const devices = app.latest.active_devices;
  return (
    <div className="space-y-4">
      {!crash && !anr && <OffNote>{s.vitalsNoData}</OffNote>}
      <div className="grid gap-3 sm:grid-cols-3">
        <StatCard label={s.crash} value={crash ? oran(crash.value) : undefined} hint={crash ? tarih(crash.day) : undefined}
                  tone={crash && crash.value >= 0.0109 ? "bad" : undefined} />
        <StatCard label={s.anr} value={anr ? oran(anr.value) : undefined} hint={anr ? tarih(anr.day) : undefined}
                  tone={anr && anr.value >= 0.0047 ? "bad" : undefined} />
        <StatCard label={s.activeDevices} value={devices ? sayi(devices.value) : undefined} hint={devices ? tarih(devices.day) : undefined} />
      </div>
      <RangeSwitch value={range} onChange={setRange} />
      <Chart title={s.chartVitals} dates={m.data?.dates ?? []} series={series} format={(n) => oran(n)} note={s.vitalsNote} />
    </div>
  );
}

function SyncStatus({ app }: { app: AppDetail }) {
  if (!app.account_id) return <OffNote>{s.noAccountNote}</OffNote>;
  return (
    <Table head={[s.syncCols.section, s.syncCols.ok, s.syncCols.attempt, s.syncCols.error]}>
      {app.sections.map((x) => (
        <tr key={x.section}>
          <Td className="font-medium">{s.sectionNames[x.section] ?? x.section}</Td>
          <Td className="whitespace-nowrap text-xs">{x.last_ok_at ? tarihSaat(x.last_ok_at) : s.never}</Td>
          <Td className="whitespace-nowrap text-xs">{x.last_attempt_at ? tarihSaat(x.last_attempt_at) : s.never}</Td>
          <Td>
            {x.failing ? (
              <span className="text-sm text-bad">{x.last_error}</span>
            ) : x.last_ok_at ? (
              <Badge tone="ok">{s.syncOk}</Badge>
            ) : x.last_error ? (
              <span className="text-sm text-warn">{x.last_error}</span>
            ) : (
              <span className="text-muted">{tr.common.dash}</span>
            )}
          </Td>
        </tr>
      ))}
    </Table>
  );
}

export function AppDetailPage() {
  const id = Number(useParams().id ?? 0);
  const app = useApp(id);
  const [tab, setTab] = useTabParam(TABS, "overview");
  if (app.isLoading) return <div className="hud-page dark hud-apps"><section className="hud-panel"><Spinner /></section></div>;
  if (app.error || !app.data) return <div className="hud-page dark hud-apps"><section className="hud-panel"><ErrorNote error={app.error} /></section></div>;
  const a = app.data;
  const failing = a.sync?.failing.length ?? 0;
  return (
    <div className="hud-page dark hud-apps">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      <Header app={a} />
      <div className="app-stack">
        <div className="app-detail-grid">
          <IdentityPanel app={a} />
          <CoveragePanel app={a} />
        </div>
        <section className="hud-panel">
          <div className="app-tabs" role="group" aria-label={h.tabs}>
            {TABS.filter((k) => k !== "vitals" || a.platform === "android").map((k) => {
              const badge = k === "sync" ? failing : k === "reviews" ? (a.reviews?.low_7d ?? 0) : 0;
              const locked = !a.account_id && NEEDS_ACCOUNT.has(k);
              return (
                <button key={k} type="button" className="hud-btn" data-locked={locked} aria-pressed={tab === k} title={locked ? h.d.needsAccount : undefined} onClick={() => setTab(k)}>
                  {locked && <Lock className="size-3" aria-label={h.d.needsAccount} />}
                  {s.tabs[k]}
                  {badge > 0 && <Badge tone="warn">{sayi(badge)}</Badge>}
                </button>
              );
            })}
          </div>
          {/* Sekme değişince içerik yumuşak girer (anahtar). */}
          <div key={tab} className="app-pane app-stack">
            {tab === "overview" && <Overview app={a} />}
            {tab === "releases" && <Releases app={a} />}
            {tab === "installs" && <Installs app={a} />}
            {tab === "reviews" && <Reviews app={a} />}
            {tab === "vitals" && <Vitals app={a} />}
            {tab === "sync" && <SyncStatus app={a} />}
          </div>
        </section>
      </div>
    </div>
  );
}
