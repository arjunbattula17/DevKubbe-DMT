// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Widget'ın Performans ve Dizin sekmeleri (gsc-panel `static/widget.js` karşılıkları): dar pencereye göre kartlar.
 * Karta tıklayınca tam pencere açılır ve Trafik sayfasında o sitenin ayrıntısı gelir (Dizin'den gelince dizin
 * bölümüne iner). Ölçülmemiş sayı "henüz okunmadı" yazar, sıfır sayılmaz (kural 6).
 */
import { ChevronRight, Send } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useState } from "react";
import { useTrafficIndex, useTrafficIndexNow } from "@/api/hooks";
import type {
  TrafficEngine,
  TrafficEngineFilter,
  TrafficIndexOverview,
  TrafficIndexSite,
  TrafficOverview,
  TrafficSite,
  TrafficWarning,
} from "@/api/types";
import { Badge, Button, EmptyState, ErrorNote, Segmented, Spinner } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { degisim, gun, sayi, tarihSaat } from "@/lib/format";
import { type IndexScope, inspectedAtText, knownCounts, readAtText, reportCounts, type ScopeCounts, ScopeTag, scopeTitle, sitemapCounts } from "./IndexScopes";
import { WeekChange } from "./IndexTab";
import {
  COLOR,
  EngineLabel,
  engineValues,
  fmt,
  LEVEL_SCORE,
  LEVEL_TONE,
  type Period,
  PERIODS,
  ShareBar,
  Sparkline,
  t,
  useStoredJson,
  warningScore,
} from "./shared";
import { trafficPath } from "./tabs";
import { LOCALE } from "@/i18n/lang";

const w = tr.widget;
const it = t.indexTab;

const CARD = "cursor-pointer rounded-lg border border-line bg-panel p-2 hover:bg-panel-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const BOX = "rounded-lg border border-line bg-panel-2 p-2";
/** Motor satırı: motor | sayı | 7 günlük değişim ya da açıklama. */
const ENGINE_ROW = "grid grid-cols-[4.5rem_minmax(3.5rem,auto)_minmax(0,1fr)] items-baseline gap-x-2 py-0.5 text-xs";
/** Metrik satırları: ad | değer | değişim | eğilim. Kapalıyken grafik sağda dar (3.75rem); açıkken değişim metni
 * dar pencerede grafiğin üstüne binmesin diye grafik iki satırın altında tam genişlikte durur. */
const METRIC_GRID = "grid items-center gap-x-1.5 gap-y-0.5";
const metricGridCols = (open: boolean) => (open ? "grid-cols-[3.5rem_4.5rem_minmax(0,1fr)]" : "grid-cols-[3.5rem_4.5rem_minmax(0,1fr)_3.75rem]");

const compact = new Intl.NumberFormat(LOCALE, { notation: "compact", maximumFractionDigits: 1 });
/** Son gün değerleri 1 milyona kadar tam yazılır; dönem toplamları dar sütuna sığsın diye kısaltılır ("45,6 B"). */
const tam = (n: number) => (Math.abs(n) >= 1_000_000 ? compact.format(n) : sayi(n));
const kisa = (n: number) => (Math.abs(n) >= 100_000 ? compact.format(n) : sayi(n));

const activate = (fn: () => void) => (e: KeyboardEvent) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    fn();
  }
};

// ---- Performans ------------------------------------------------------------------------------------------------

type Data = Extract<TrafficOverview, { empty: false }>;

const SORT_KEYS = ["clicks", "drop", "warnings"] as const;
type SortKey = (typeof SORT_KEYS)[number];
const isSortKey = (v: unknown): v is SortKey => typeof v === "string" && (SORT_KEYS as readonly string[]).includes(v);
const isIdList = (v: unknown): v is number[] => Array.isArray(v) && v.every((x) => typeof x === "number");
const isBool = (v: unknown): v is boolean => typeof v === "boolean";

/** gsc-panel `SIRALAR`: dönem tıklaması; son günde en çok tıklama kaybeden; en ciddi uyarı. */
const SORTS: Record<SortKey, (a: TrafficSite, b: TrafficSite) => number> = {
  clicks: (a, b) => b.current.clicks - a.current.clicks || b.last_day.clicks - a.last_day.clicks,
  drop: (a, b) => a.last_day.clicks - a.last_day.prev_clicks - (b.last_day.clicks - b.last_day.prev_clicks),
  warnings: (a, b) => warningScore(b.warnings) - warningScore(a.warnings) || b.current.clicks - a.current.clicks,
};

/** Değişim (gsc-panel `degisimAdet`): oran ve adet, "▲ %12 (+662)". */
function Change({ now, prev, hint }: { now: number; prev: number; hint: string }) {
  const base = "tabular whitespace-nowrap text-xs";
  if (now === prev) return <span className={cn(base, "text-muted")} title={hint}>{t.delta.zero}</span>;
  const d = degisim(now, prev);
  if (!d) return <span className={cn(base, "text-muted")}>{tr.common.dash}</span>;
  return (
    <span className={cn(base, d.yon === "down" ? "text-bad" : "text-ok")} title={hint}>
      {d.yon === "new" ? `▲ ${d.metin}` : d.metin}
    </span>
  );
}

/** Kapalı Toplam şeridinde yalnız ok ve adet (gsc-panel `farkAdet`). */
function Diff({ now, prev }: { now: number; prev: number }) {
  const d = now - prev;
  if (!d) return <span className="text-muted">{t.delta.zero}</span>;
  return <span className={d > 0 ? "text-ok" : "text-bad"}>{`${d > 0 ? "▲" : "▼"} ${kisa(Math.abs(d))}`}</span>;
}

const Key = ({ color }: { color: string }) => <span aria-hidden className="inline-block h-0.5 w-2.5 shrink-0 self-center rounded" style={{ background: color }} />;

interface Metric {
  label: string;
  color: string;
  day: number;
  dayPrev: number;
  record: boolean;
  total: number;
  totalPrev: number;
  /** Serilerle aynı sırada dönemin günleri (ipucunda tarih). */
  dates: string[];
  series: number[];
  /** Diğer ölçütün aynı günlük serisi: grafikte çizilmez, yalnızca ipucunda gösterilir. */
  otherLabel: string;
  otherColor: string;
  otherSeries: number[];
}

/** Site ya da toplam: son gün, dönem ve önceki dönem sayıları, günlük seriler. */
function metricsOf(x: Pick<TrafficSite, "last_day" | "current" | "previous" | "series" | "impressions_series">, dates: string[]): Metric[] {
  const ld = x.last_day;
  return [
    {
      label: t.chart.clicks,
      color: COLOR.clicks,
      day: ld.clicks,
      dayPrev: ld.prev_clicks,
      record: ld.record_clicks,
      total: x.current.clicks,
      totalPrev: x.previous.clicks,
      dates,
      series: x.series,
      otherLabel: t.chart.impressions,
      otherColor: COLOR.impressions,
      otherSeries: x.impressions_series,
    },
    {
      label: t.chart.impressions,
      color: COLOR.impressions,
      day: ld.impressions,
      dayPrev: ld.prev_impressions,
      record: ld.record_impressions,
      total: x.current.impressions,
      totalPrev: x.previous.impressions,
      dates,
      series: x.impressions_series,
      otherLabel: t.chart.clicks,
      otherColor: COLOR.clicks,
      otherSeries: x.series,
    },
  ];
}

/** Bir metriğin satırları (gsc-panel `metrikBlogu`): üstte son gün (bir önceki güne göre), açıksa altta dönem
 * toplamı (önceki eşit döneme göre) ve tam genişlikte eğilim grafiği. */
function MetricRows({ m, period, open, big = false }: { m: Metric; period: string; open: boolean; big?: boolean }) {
  const p = w.performans;
  const chart = (
    <Sparkline
      series={[{ values: m.series, color: m.color, label: m.label }]}
      extra={[{ values: m.otherSeries, color: m.otherColor, label: m.otherLabel }]}
      dates={m.dates}
      width={open ? 240 : 60}
      height={open ? (big ? 40 : 32) : 20}
      label={m.label}
      fluid={open}
    />
  );
  return (
    <>
      <span className="truncate text-xs text-muted">{m.label}</span>
      <span className={cn("tabular whitespace-nowrap text-right font-semibold", big ? "text-base" : "text-sm")}>
        {m.record && (
          <span className="mr-0.5 text-warn" title={p.recordHint(m.label)}>
            {t.lastDay.record}
          </span>
        )}
        {tam(m.day)}
      </span>
      <Change now={m.day} prev={m.dayPrev} hint={p.dayHint(m.label)} />
      {open ? (
        <>
          <span className="truncate text-xs text-muted">{period}</span>
          <span className="tabular whitespace-nowrap text-right text-xs">{kisa(m.total)}</span>
          <Change now={m.total} prev={m.totalPrev} hint={p.periodHint(m.label, period)} />
          <span className="col-span-full mb-1 mt-0.5">{chart}</span>
        </>
      ) : (
        <span className="flex justify-end">{chart}</span>
      )}
    </>
  );
}

function TotalStrip({ data, period, open, onToggle }: { data: Data; period: string; open: boolean; onToggle: () => void }) {
  const p = w.performans;
  const ld = data.total.last_day;
  return (
    <section className={BOX} aria-label={p.totalLabel}>
      <button type="button" aria-expanded={open} title={open ? p.hideTotal : p.showTotal} onClick={onToggle} className="flex w-full items-center gap-1.5 text-left">
        <ChevronRight className={cn("size-3.5 shrink-0 text-muted transition-transform", open && "rotate-90")} />
        <span className="text-sm font-semibold">{p.total}</span>
        {open ? (
          <span className="ml-auto text-xs text-muted">{p.lastDay(gun(ld.date))}</span>
        ) : (
          <span className="tabular ml-auto flex items-baseline gap-1.5 text-xs" title={p.lastDayHint(gun(ld.date))}>
            <Key color={COLOR.clicks} />
            <strong>{tam(ld.clicks)}</strong>
            <Diff now={ld.clicks} prev={ld.prev_clicks} />
            <Key color={COLOR.impressions} />
            <strong>{kisa(ld.impressions)}</strong>
            <Diff now={ld.impressions} prev={ld.prev_impressions} />
          </span>
        )}
      </button>
      {open && (
        <div className="mt-2 space-y-2">
          {data.engines.length > 1 && <ShareBar values={engineValues(data.total.engines, "clicks")} metric={`${t.chart.clicks} · ${period}`} withText />}
          <div className={cn(METRIC_GRID, metricGridCols(true))}>
            {metricsOf(data.total, data.dates).map((m) => (
              <MetricRows key={m.label} m={m} period={period} open big />
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

function SiteCard({ s, dates, multi, period, open, onToggle, onOpen }: {
  s: TrafficSite;
  dates: string[];
  multi: boolean;
  period: string;
  open: boolean;
  onToggle: () => void;
  onOpen: () => void;
}) {
  const p = w.performans;
  const worst = s.warnings.reduce<TrafficWarning | null>((a, x) => (!a || LEVEL_SCORE[x.level] > LEVEL_SCORE[a.level] ? x : a), null);
  return (
    <li>
      <div role="button" tabIndex={0} aria-label={p.open(s.name)} className={CARD} onClick={onOpen} onKeyDown={activate(onOpen)}>
        <div className="mb-1 flex items-center gap-1">
          <button
            type="button"
            aria-expanded={open}
            title={open ? p.hidePeriod(period) : p.showPeriod(period)}
            aria-label={open ? p.hidePeriod(period) : p.showPeriod(period)}
            className="rounded p-0.5 text-muted hover:bg-panel hover:text-ink"
            onClick={(e) => {
              e.stopPropagation();
              onToggle();
            }}
            onKeyDown={(e) => e.stopPropagation()}
          >
            <ChevronRight className={cn("size-3.5 transition-transform", open && "rotate-90")} />
          </button>
          <span className="min-w-0 flex-1 truncate text-sm font-medium" title={s.domain ?? s.property ?? undefined}>{s.name}</span>
          {open && worst && (
            <Badge tone={LEVEL_TONE[worst.level]} title={s.warnings.map((x) => `• ${x.text}`).join("\n")}>
              {p.warnings(s.warnings.length)}
            </Badge>
          )}
        </div>
        {multi && (
          <div className="mb-1">
            <ShareBar values={engineValues(s.engines, "clicks")} metric={`${t.chart.clicks} · ${period}`} />
          </div>
        )}
        <div className={cn(METRIC_GRID, metricGridCols(open))}>
          {metricsOf(s, dates).map((m) => (
            <MetricRows key={m.label} m={m} period={period} open={open} />
          ))}
        </div>
      </div>
    </li>
  );
}

export function WidgetPerformance({ data, period, onPeriod, open }: {
  data: TrafficOverview;
  period: Period;
  onPeriod: (p: Period) => void;
  open: (path: string) => void;
}) {
  const p = w.performans;
  const [sort, setSort] = useStoredJson<SortKey>("pcc.widget.sira", "clicks", isSortKey);
  const [openIds, setOpenIds] = useStoredJson<number[]>("pcc.widget.acik", [], isIdList);
  const [totalOpen, setTotalOpen] = useStoredJson<boolean>("pcc.widget.toplam", false, isBool);
  const periodName = t.periods[period];

  const filters = (
    <div className="flex items-center justify-between gap-2">
      <Segmented size="sm" label={t.periodFilter} value={period} options={Object.fromEntries(PERIODS.map((x) => [x, <span title={t.periods[x]} aria-label={t.periods[x]}>{p.periodsShort[x]}</span>])) as Record<Period, ReactNode>} onChange={onPeriod} />
      <select
        aria-label={p.sortLabel}
        title={p.sortHints[sort]}
        value={sort}
        onChange={(e) => {
          const v = e.target.value;
          if (isSortKey(v)) setSort(v);
        }}
        className="h-6.5 min-w-0 rounded-md border border-line bg-panel px-1 text-xs"
      >
        {SORT_KEYS.map((k) => (
          <option key={k} value={k}>{p.sorts[k]}</option>
        ))}
      </select>
    </div>
  );

  if (data.empty) {
    const none = data.site_count === 0;
    return (
      <div className="space-y-2">
        {filters}
        <EmptyState title={none ? t.empty.noSites : t.empty.title} hint={none ? t.empty.noSitesHint : t.empty.hint} />
      </div>
    );
  }

  const multi = data.engines.length > 1;
  const sites = [...data.sites].sort(SORTS[sort]);
  return (
    <div className="space-y-2">
      {filters}
      <TotalStrip data={data} period={periodName} open={totalOpen} onToggle={() => setTotalOpen(!totalOpen)} />
      <ul className="space-y-2">
        {sites.map((s) => (
          <SiteCard
            key={s.project_id}
            s={s}
            dates={data.dates}
            multi={multi}
            period={periodName}
            open={openIds.includes(s.project_id)}
            onToggle={() => setOpenIds(openIds.includes(s.project_id) ? openIds.filter((x) => x !== s.project_id) : [...openIds, s.project_id])}
            onOpen={() => open(trafficPath("performans", s.project_id))}
          />
        ))}
      </ul>
    </div>
  );
}

// ---- Dizin -----------------------------------------------------------------------------------------------------

interface Part {
  key: string;
  label: string;
  value: number;
  color: string;
  hint?: string;
}

const inspectionParts = (x: { indexed: number; not_indexed: number; unknown: number; pending: number }): Part[] => {
  const s = it.summary;
  return [
    { key: "indexed", label: s.indexed, value: x.indexed, color: COLOR.indexed },
    { key: "not", label: s.notIndexed, value: x.not_indexed, color: COLOR.excluded },
    { key: "unknown", label: s.unknown, value: x.unknown, color: COLOR.unknown, hint: s.unknownHint },
    { key: "pending", label: s.pending, value: x.pending, color: COLOR.pending, hint: s.pendingHint },
  ];
};

function StackBar({ parts }: { parts: Part[] }) {
  return (
    <div className="mt-1.5 flex h-2 w-full gap-0.5 overflow-hidden rounded-full bg-panel" role="img" aria-label={parts.map((p) => `${p.label} ${sayi(p.value)}`).join(", ")}>
      {parts.map((p) => (p.value > 0 ? <span key={p.key} style={{ flexGrow: p.value, background: p.color }} title={`${p.hint ?? p.label}: ${sayi(p.value)}`} /> : null))}
    </div>
  );
}

function Num({ label, color, value, sub, hint }: { label: string; color: string; value: string; sub?: ReactNode; hint?: string }) {
  return (
    <div className="flex min-w-0 flex-col justify-end" title={hint}>
      {/* Dar pencerede etiket ("Dizinde değil") kesilmez, iki satıra iner; sayılar aynı hizada kalır. */}
      <div className="flex items-start gap-1 text-caption leading-tight text-muted">
        <span aria-hidden className="mt-0.5 inline-block size-2 shrink-0 rounded-sm" style={{ background: color }} />
        {label}
      </div>
      <div className="tabular text-sm font-semibold">{value}</div>
      {sub}
    </div>
  );
}

function Last7({ added, dropped }: { added: number; dropped: number }) {
  const l7 = t.index.last7;
  if (!added && !dropped) return <span>{l7.none}</span>;
  return (
    <span>
      {`${l7.prefix} `}
      {added > 0 && <span className="text-ok">{l7.added(sayi(added))}</span>}
      {added > 0 && dropped > 0 && " · "}
      {dropped > 0 && <span className="text-bad">{l7.dropped(sayi(dropped))}</span>}
    </span>
  );
}

/** Eksik sayfaları dizine ekleme (gsc-panel `dizineEkleBolumu`): motor başına bekleyen, bugünkü hak ve son çalışma. */
function SubmitBox({ d, admin }: { d: TrafficIndexOverview; admin: boolean }) {
  const s = it.submit;
  const run = useTrafficIndexNow();
  const [created, setCreated] = useState<boolean | null>(null);
  const rows = d.engines.flatMap((e) => {
    const x = d.submit[e];
    return x ? [{ engine: e, x }] : [];
  });
  return (
    <section className={cn(BOX, "space-y-1 text-xs")}>
      <div className="text-sm font-semibold">{s.title}</div>
      {rows.map(({ engine, x }) => {
        const b = x.last_batch;
        return (
          <div key={engine}>
            <div className="flex items-center gap-2">
              <span className="w-16 shrink-0">
                <EngineLabel engine={engine} />
              </span>
              <span className="min-w-0 flex-1 truncate font-medium">{x.pending === null ? s.pendingUnknown : s.pending(sayi(x.pending))}</span>
              <span className="tabular shrink-0 rounded-full bg-panel px-1.5 py-0.5 ring-1 ring-line" title={engine === "google" ? s.todayHintGoogle : s.todayHintEngine(x.sites ?? 0)}>
                {s.today(sayi(x.used), sayi(x.limit))}
              </span>
            </div>
            {b && (
              <div className={cn("truncate pl-18 text-caption", b.status === "failed" ? "text-bad" : "text-muted")} title={b.error_tr ?? undefined}>
                {s.lastBatch(tarihSaat(b.finished_at ?? b.created_at), sayi(b.sent_count), sayi(b.url_count), s.batchStatus[b.status] ?? b.status)}
              </div>
            )}
          </div>
        );
      })}
      {admin && (
        <Button
          size="sm"
          variant="primary"
          className="mt-1 w-full"
          icon={<Send className="size-3.5" />}
          busy={run.isPending}
          title={s.buttonHint}
          onClick={() => run.mutate(undefined, { onSuccess: (r) => setCreated(r.jobs.some((j) => j.created)) })}
        >
          {s.button}
        </Button>
      )}
      <ErrorNote error={run.error} />
      {created !== null && <p className="text-muted">{created ? w.queued : t.actions.alreadyQueued}</p>}
      <p className="text-caption text-muted">{d.submit.auto_approve ? s.auto : s.manual}</p>
    </section>
  );
}

/** Resmî sayının (sitemap'teki sayfalar · URL Denetimi) dört parçası; bilinen adreslerle aynı biçim. */
const sitemapParts = (p: { total: number; inspected: number; indexed: number; unknown?: number }): Part[] =>
  inspectionParts({ indexed: p.indexed, not_indexed: p.inspected - p.indexed - (p.unknown ?? 0), unknown: p.unknown ?? 0, pending: p.total - p.inspected });

/** Ek küme satırı (widget dar): "Search Console raporu: 3.100 dizinde · 4.200 dizinde değil · son okuma: …"; üzerine
 * gelince kümenin tanımı ve neden farklı olduğu. */
function ScopeLine({ scope, counts, date }: { scope: IndexScope; counts: ScopeCounts; date: string }) {
  const sc = t.indexScope;
  return (
    <div className="truncate" title={scopeTitle(scope, counts, date)}>
      {`${sc.line(sc[scope].short, sayi(counts.indexed), sayi(counts.notIndexed))} · ${date}`}
    </div>
  );
}

/** Yalnız Google seçiliyken (Faz 55): başlık sayı resmî olandır (sitemap'teki sayfalar · URL Denetimi); yoksa bilinen
 * adresler. Altında diğer kümeler (bilinen adresler, Search Console raporu) etiketli birer satır. */
function GoogleBox({ d }: { d: TrafficIndexOverview }) {
  const s = it.summary;
  const x = d.totals;
  const sm = d.sitemap_totals ?? null;
  const report = d.engine_totals.google;
  const coverage = x.total > 0 ? fmt.pct(x.inspected / x.total) : null;
  const official = !!sm && sm.inspected > 0;
  const parts = official && sm ? sitemapParts(sm) : inspectionParts(x);
  const date = inspectedAtText(official && sm ? sm.last_inspected_at : x.last_inspected_at);
  return (
    <section className={BOX}>
      <div className="mb-1.5 text-sm font-semibold">
        <ScopeTag scope={official ? "sitemap" : "known"} />
      </div>
      <div className="grid grid-cols-4 gap-1.5">
        {parts.map((p) => (
          <Num key={p.key} label={p.label} color={p.color} value={sayi(p.value)} hint={p.hint} />
        ))}
      </div>
      <StackBar parts={parts} />
      <div className="mt-1 flex flex-wrap justify-between gap-x-3 text-caption text-muted">
        <span>{official && sm ? [s.reportSites(sm.sites, d.sites.filter((site) => site.engines.includes("google")).length), date].join(" · ") : date}</span>
        {!official && coverage && <span>{s.coverage(coverage)}</span>}
      </div>
      {((official && x.total > 0) || report) && (
        <div className="mt-1.5 space-y-0.5 border-t border-line pt-1.5 text-caption text-muted">
          {official && x.total > 0 && <ScopeLine scope="known" counts={knownCounts(x)} date={inspectedAtText(x.last_inspected_at)} />}
          {report && <ScopeLine scope="report" counts={reportCounts(report)} date={readAtText(report.last_read_at)} />}
        </div>
      )}
    </section>
  );
}

/** Birden çok motor ya da yalnız Bing/Yandex: motor başına dizindeki sayfa ve 7 günlük değişim. Google satırı resmî
 * sayıdır (sitemap'teki sayfalar · URL Denetimi); yoksa rapor, o da yoksa bilinen adreslerin tahmini (Faz 55). */
function EnginesBox({ d }: { d: TrafficIndexOverview }) {
  const s = it.summary;
  const sc = t.indexScope;
  const sm = d.sitemap_totals ?? null;
  return (
    <section className={BOX}>
      <div className="mb-1 text-sm font-semibold">{d.engines.length > 1 ? s.engines : t.engineIndex.title(t.engines[d.engines[0] ?? "google"])}</div>
      {d.engines.map((e) => {
        if (e === "google" && sm && sm.inspected > 0) {
          return (
            <div key={e} className={ENGINE_ROW} title={scopeTitle("sitemap", sitemapCounts({ ...sm, source: "pcc" }), inspectedAtText(sm.last_inspected_at))}>
              <EngineLabel engine={e} />
              <span className="tabular text-right text-sm font-semibold">{sayi(sm.indexed)}</span>
              <span className="truncate text-muted">{sc.ofSitemap(sayi(sm.total))}</span>
            </div>
          );
        }
        const x = d.engine_totals[e];
        const estimate = !x && e === "google" && d.totals.inspected > 0;
        const note = x ? (x.excluded !== null ? s.excluded(sayi(x.excluded), e === "yandex") : s.reportSites(x.read, x.sites)) : undefined;
        return (
          <div key={e} className={ENGINE_ROW} title={note}>
            <EngineLabel engine={e} />
            <span className="tabular text-right text-sm font-semibold">{x ? sayi(x.in_index) : estimate ? sayi(d.totals.indexed) : tr.common.dash}</span>
            {x ? <WeekChange value={x.in_index_7} /> : <span className="text-muted">{estimate ? s.estimate : t.engineIndex.notRead}</span>}
          </div>
        );
      })}
    </section>
  );
}

/** Sitenin motordaki dizin sayısı (gsc-panel `cokluDizinKarti` satırı): motorun kendi sayısı; Google'da rapor yoksa
 * URL Denetimi tahmini; hiç ölçülmediyse "henüz okunmadı". */
function EngineCount({ s, engine }: { s: TrafficIndexSite; engine: TrafficEngine }) {
  const r = s.reports[engine];
  const p = s.site_pages;
  let value: string = tr.common.dash;
  let sub: ReactNode = <span className="text-muted">{t.engineIndex.notRead}</span>;
  let title: string | undefined;
  if (engine === "google" && p && p.inspected > 0) {
    // Faz 55: Google'da resmî sayı (sitemap'teki sayfalar · URL Denetimi).
    value = sayi(p.indexed);
    sub = <span className="truncate text-muted">{t.indexScope.ofSitemap(sayi(p.total))}</span>;
    title = scopeTitle("sitemap", sitemapCounts(p), inspectedAtText(p.last_inspected_at));
  } else if (r && r.in_index !== null) {
    value = sayi(r.in_index);
    sub = <WeekChange value={r.in_index_7} />;
    if (engine === "google") title = scopeTitle("report", reportCounts(r), readAtText(r.fetched_at));
  } else if (engine === "google" && s.inspected) {
    value = sayi(s.indexed);
    sub = <span className="text-muted" title={it.summary.estimate}>{w.dizin.estimate}</span>;
    title = scopeTitle("known", knownCounts(s), inspectedAtText(s.last_inspected_at));
  } else if (engine === "google") {
    sub = <span className="text-muted">{s.total ? it.table.noInspection : it.table.noUrls}</span>;
  }
  return (
    <div className={ENGINE_ROW} title={title}>
      <EngineLabel engine={engine} />
      <span className="tabular text-right text-sm font-semibold">{value}</span>
      {sub}
    </div>
  );
}

function IndexCard({ s, engines, onOpen }: { s: TrafficIndexSite; engines: TrafficEngine[]; onOpen: () => void }) {
  const shown = engines.filter((e) => s.engines.includes(e));
  const google = shown.includes("google");
  const reason = s.reasons[0];
  return (
    <li>
      <div role="button" tabIndex={0} aria-label={w.dizin.open(s.name)} className={CARD} onClick={onOpen} onKeyDown={activate(onOpen)}>
        <div className="mb-1 truncate text-sm font-medium" title={s.domain ?? undefined}>{s.name}</div>
        {shown.map((e) => (
          <EngineCount key={e} s={s} engine={e} />
        ))}
        {google && s.site_pages && s.site_pages.inspected > 0 ? <StackBar parts={sitemapParts(s.site_pages)} /> : google && s.total > 0 && <StackBar parts={inspectionParts(s)} />}
        {google && (
          <div className="mt-1 flex flex-wrap justify-between gap-x-2 text-caption text-muted">
            <Last7 added={s.added7} dropped={s.dropped7} />
            <span>{s.pending ? it.table.daysLeft(s.days_left) : s.total ? it.table.allDone : it.table.noUrls}</span>
          </div>
        )}
        {google && reason && (
          <div className="mt-0.5 truncate text-caption text-muted" title={reason.coverage ?? undefined}>
            {w.dizin.reason(reason.coverage ?? tr.common.dash, sayi(reason.n))}
          </div>
        )}
      </div>
    </li>
  );
}

export function WidgetIndex({ engine, admin, open }: { engine: TrafficEngineFilter; admin: boolean; open: (path: string) => void }) {
  const q = useTrafficIndex(engine);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const d = q.data;
  if (!d) return null;
  if (d.engines.length === 0) return <EmptyState title={t.empty.noSites} hint={t.empty.noSitesHint} />;
  const single = d.engines.length === 1 ? d.engines[0] : null;
  return (
    <div className="space-y-2">
      <SubmitBox d={d} admin={admin} />
      {single === "google" ? <GoogleBox d={d} /> : <EnginesBox d={d} />}
      {d.sites.length === 0 ? (
        <p className="text-xs text-muted">{it.table.empty}</p>
      ) : (
        <ul className="space-y-2">
          {d.sites.map((s) => (
            <IndexCard key={s.project_id} s={s} engines={d.engines} onOpen={() => open(trafficPath("performans", s.project_id, "dizin"))} />
          ))}
        </ul>
      )}
      <p className="text-caption text-muted">{d.engines.map((e) => it.notes[e]).join(" ")}</p>
    </div>
  );
}
