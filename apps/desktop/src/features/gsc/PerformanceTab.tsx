// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Trafik > Performans (gsc-panel panelinin ana görünümü + widget'ın Performans sekmesi): son gün şeridi, KPI'lar,
 * toplam grafik ve sıralanabilir site tablosu. Satıra tıklayınca site ayrıntısı aynı sayfada açılır.
 * Faz 30: tablonun üstünden sütun seçimi ve sırası ("Sütunlar") ile sıralama; dizin sütunu "X sayfada Y dizinde".
 */
import { ArrowDownWideNarrow, ArrowUpNarrowWide, ChevronDown, ChevronUp, Columns3, Download, RotateCcw } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import type { TrafficEngine, TrafficLastDay, TrafficOverview, TrafficSite } from "@/api/types";
import { LineChart } from "@/components/LineChart";
import { Button, Card, EmptyState, Input, Select, Table, Td } from "@/components/ui";
import { downloadText, toCsv } from "@/lib/download";
import { gun, once, ondalik, sayi, tarihSaat, yuzde } from "@/lib/format";
import { tr } from "@/i18n/tr";
import { useMotion } from "@/lib/motion";
import { type IndexScope, inspectedAtText, knownCounts, readAtText, reportCounts, scopeTitle, sitemapCounts } from "./IndexScopes";
import {
  COLOR,
  Delta,
  ENGINE_COLOR,
  ENGINES,
  EngineDot,
  engineValues,
  Kpi,
  ShareBar,
  Sparkline,
  Stack,
  t,
  useStoredJson,
  WarningBadges,
  warningScore,
} from "./shared";
import { CtrBars, RankTrack, SiteLights, TrafficFlow } from "./TrafficHud";
import { LOCALE } from "@/i18n/lang";

type Data = Extract<TrafficOverview, { empty: false }>;
type SortKey = "site" | "clicks" | "impressions" | "ctr" | "position" | "index" | "pages" | "sitemap" | "warnings";
interface Sort {
  key: SortKey;
  dir: 1 | -1;
}

const SORT_KEYS: readonly SortKey[] = ["site", "clicks", "impressions", "ctr", "position", "index", "pages", "sitemap", "warnings"];
const isSort = (v: unknown): v is Sort =>
  typeof v === "object" && v !== null && SORT_KEYS.includes((v as Sort).key) && ((v as Sort).dir === 1 || (v as Sort).dir === -1);
/** Yeni sıralama sütununun ilk yönü: site adı ve pozisyon küçükten büyüğe, sayılar büyükten küçüğe. */
const firstDir = (key: SortKey): 1 | -1 => (key === "site" || key === "position" ? 1 : -1);

type ColKey = "site" | "clicks" | "share" | "impressions" | "ctr" | "position" | "trend" | "index" | "pages" | "sitemap" | "warnings";
/** Tablo sütunlarının sırası ve gizlenenler (tarayıcıda saklanır). */
export interface ColPrefs {
  order: ColKey[];
  hidden: ColKey[];
}

const COL_KEYS: readonly ColKey[] = ["site", "clicks", "share", "impressions", "ctr", "position", "trend", "index", "pages", "sitemap", "warnings"];
const DEFAULT_COLS: ColPrefs = { order: [...COL_KEYS], hidden: [] };
const isColKey = (v: unknown): v is ColKey => typeof v === "string" && (COL_KEYS as readonly string[]).includes(v);
const isColPrefs = (v: unknown): v is ColPrefs =>
  typeof v === "object" && v !== null && Array.isArray((v as ColPrefs).order) && Array.isArray((v as ColPrefs).hidden);

/** Kayıtlı sütun tercihi: bilinmeyen sütun atılır, sonradan eklenen sütun sona gelir; Site hep ilk ve görünür. */
export function normalizeCols(p: ColPrefs): ColPrefs {
  const known = [...new Set(p.order.filter(isColKey))].filter((k) => k !== "site");
  return {
    order: ["site", ...known, ...COL_KEYS.filter((k) => k !== "site" && !known.includes(k))],
    hidden: [...new Set(p.hidden.filter(isColKey))].filter((k) => k !== "site"),
  };
}

/** Sitenin motordaki dizin sayısı (gsc-panel `dizinSayisi`). Google: sitemap sayfalarının URL Denetimi sonucu
 * (Faz 30); denetim yoksa Search Console raporu, o da yoksa bütün denetlenen adresler. Diğer motorlar: motorun kendi
 * sayısı. Hiç ölçülmediyse null (sıfır değil). */
export function indexCount(s: TrafficSite, e: TrafficEngine): number | null {
  if (e === "google" && s.site_pages?.inspected) return s.site_pages.indexed;
  const report = s.engines[e]?.report?.in_index;
  if (report !== null && report !== undefined) return report;
  if (e === "google" && s.index?.inspected) return s.index.indexed;
  return null;
}

function sortValue(s: TrafficSite, key: SortKey, single: TrafficEngine | null): number | string {
  switch (key) {
    case "site":
      return s.name.toLocaleLowerCase("tr");
    case "clicks":
      return s.current.clicks;
    case "impressions":
      return s.current.impressions;
    case "ctr":
      return s.current.ctr ?? -1;
    case "position":
      return s.current.position ?? 999;
    case "index":
      return single ? (indexCount(s, single) ?? -1) : ENGINES.reduce((a, e) => a + (s.engines[e] ? (indexCount(s, e) ?? 0) : 0), 0);
    case "pages":
      return s.pages_with_impressions ?? -1;
    case "sitemap":
      return s.sitemap?.submitted ?? -1;
    case "warnings":
      return warningScore(s.warnings);
  }
}

const round = (v: number, digits: number) => Math.round(v * 10 ** digits) / 10 ** digits;

function exportCsv(data: Data, rows: TrafficSite[]) {
  const c = t.csv.columns;
  const head = [
    c.site,
    c.domain,
    c.property,
    c.engines,
    c.clicks,
    c.prevClicks,
    c.impressions,
    c.prevImpressions,
    c.ctr,
    c.position,
    c.sitePages,
    c.indexed,
    c.indexedBing,
    c.indexedYandex,
    c.pages,
    c.sitemapUrls,
    c.warnings,
  ];
  const body = rows.map((s) => [
    s.name,
    s.domain,
    s.property,
    ENGINES.filter((e) => s.engines[e]).map((e) => t.engines[e]).join(", "),
    s.current.clicks,
    s.previous.clicks,
    s.current.impressions,
    s.previous.impressions,
    s.current.ctr === null ? null : round(s.current.ctr * 100, 2),
    s.current.position === null ? null : round(s.current.position, 1),
    s.site_pages?.total ?? null,
    ...ENGINES.map((e) => (s.engines[e] ? indexCount(s, e) : null)),
    s.pages_with_impressions,
    s.sitemap?.submitted ?? null,
    s.warnings.map((w) => w.text).join(" | "),
  ]);
  downloadText(t.csv.filename(`${data.window.start}_${data.window.end}`), "text/csv;charset=utf-8", toCsv([head, ...body]));
}

function LastDayStrip({ ld }: { ld: TrafficLastDay }) {
  const item = (text: string, now: number, prev: number, record: boolean) => (
    <span className="trf-ticker-item">
      <span className="tabular font-semibold">{text}</span>
      <Delta now={now} prev={prev} />
      {record && <span className="text-warn" title={t.lastDay.recordHint}>{t.lastDay.record}</span>}
    </span>
  );
  return (
    <div className="trf-ticker">
      <i className="trf-ticker-dot" aria-hidden />
      <span className="trf-ticker-title">{t.lastDay.title(gun(ld.date))}</span>
      {item(t.lastDay.clicks(sayi(ld.clicks)), ld.clicks, ld.prev_clicks, ld.record_clicks)}
      {item(t.lastDay.impressions(sayi(ld.impressions)), ld.impressions, ld.prev_impressions, ld.record_impressions)}
      <span className="trf-ticker-note">{t.lastDay.vsPrev}</span>
    </div>
  );
}

/** Google'daki sayının hangi kümeden geldiği (indexCount ile aynı sıra): sitemap (resmî) → Search Console raporu →
 * bilinen adresler. Faz 55: hücre başlığı kümeyi, sayıları ve tarihi yazar. */
function googleScope(s: TrafficSite): IndexScope | null {
  if (s.site_pages?.inspected) return "sitemap";
  const r = s.engines.google?.report;
  if (r && r.in_index !== null && r.in_index !== undefined) return "report";
  return s.index?.inspected ? "known" : null;
}

function indexTitle(s: TrafficSite, e: TrafficEngine): string {
  if (e !== "google") return t.table.engineIndexTitle(t.engines[e]);
  const scope = googleScope(s);
  const p = s.site_pages;
  const r = s.engines.google?.report;
  if (scope === "sitemap" && p) return scopeTitle("sitemap", sitemapCounts(p), inspectedAtText(p.last_inspected_at));
  if (scope === "report" && r) return scopeTitle("report", reportCounts(r), readAtText(r.fetched_at));
  if (scope === "known" && s.index) return scopeTitle("known", knownCounts(s.index), inspectedAtText(s.index.last_inspected_at));
  return t.table.engineIndex(t.engines[e]);
}

/** Dizin hücresi: motorun dizindeki sayfa sayısı; altında sitenin sitemap'teki sayfa sayısı ("1.482 sayfada"). */
function IndexCell({ s, single }: { s: TrafficSite; single: TrafficEngine | null }) {
  const p = s.site_pages;
  const onPages = p ? t.table.onPages(sayi(p.total)) : null;
  if (!single) {
    // Tümü: her motorun dizin sayısı alt alta, en altta sayfa sayısı.
    return (
      <div className="flex flex-col items-end gap-0.5">
        {ENGINES.filter((e) => s.engines[e]).map((e) => (
          <span key={e} className="tabular inline-flex items-center gap-1.5" title={indexTitle(s, e)}>
            <EngineDot engine={e} />
            {sayi(indexCount(s, e))}
          </span>
        ))}
        {onPages && <span className="whitespace-nowrap text-xs text-muted">{onPages}</span>}
      </div>
    );
  }
  if (single !== "google") {
    const r = s.engines[single]?.report;
    const state = r?.excluded !== null && r?.excluded !== undefined ? t.table.excluded(sayi(r.excluded)) : r ? t.table.readAt(once(r.fetched_at)) : t.table.notRead;
    return <Stack main={<span title={indexTitle(s, single)}>{sayi(r?.in_index)}</span>} sub={[onPages, state].filter(Boolean).join(" · ")} />;
  }
  if (p?.inspected) {
    const left = p.total - p.inspected;
    return (
      <Stack
        main={<span title={indexTitle(s, "google")}>{sayi(p.indexed)}</span>}
        sub={[onPages, p.total ? yuzde(p.indexed / p.total) : null, left > 0 ? t.table.notInspected(sayi(left)) : null].filter(Boolean).join(" · ")}
      />
    );
  }
  // Sitemap sayısı yoksa yedek küme (Search Console raporu ya da bilinen adresler) adıyla yazılır (Faz 55).
  const ix = s.index;
  const scope = googleScope(s);
  const scopeName = scope ? tr.traffic.indexScope[scope].short : null;
  return (
    <Stack
      main={<span title={indexTitle(s, "google")}>{sayi(indexCount(s, "google"))}</span>}
      sub={[scopeName, ix?.inspected ? t.table.inspected(sayi(ix.inspected), sayi(ix.total)) : ix?.total ? t.table.waitingUrls(sayi(ix.total)) : (onPages ?? t.table.noScan)].filter(Boolean).join(" · ")}
    />
  );
}

/** Üstteki sıralama: sütun seçimi + yön düğmesi. Başlığa tıklamakla aynı sırayı değiştirir. */
function SortControl({ sort, labels, onChange }: { sort: Sort; labels: Record<SortKey, string>; onChange: (s: Sort) => void }) {
  const asc = sort.dir === 1;
  return (
    <div className="flex items-center gap-1.5">
      <label className="flex items-center gap-1.5 whitespace-nowrap text-ui text-muted">
        {t.table.sortLabel}
        <Select
          className="w-auto"
          aria-label={t.table.sortField}
          value={sort.key}
          onChange={(e) => {
            const key = SORT_KEYS.find((k) => k === e.target.value);
            if (key) onChange({ key, dir: firstDir(key) });
          }}
        >
          {SORT_KEYS.map((k) => (
            <option key={k} value={k}>
              {labels[k]}
            </option>
          ))}
        </Select>
      </label>
      <Button
        icon={asc ? <ArrowUpNarrowWide className="size-4" /> : <ArrowDownWideNarrow className="size-4" />}
        title={asc ? t.table.dirHint.asc : t.table.dirHint.desc}
        onClick={() => onChange({ ...sort, dir: asc ? -1 : 1 })}
      >
        {asc ? t.table.dir.asc : t.table.dir.desc}
      </Button>
    </div>
  );
}

const ICON_BUTTON = "rounded p-1 text-muted hover:bg-panel hover:text-ink disabled:cursor-not-allowed disabled:opacity-30";

/** "Sütunlar" açılır kutusu: işaretli sütunlar görünür, oklarla sırası değişir; Site sütunu sabittir. */
function ColumnMenu({ prefs, labels, onChange }: { prefs: ColPrefs; labels: Partial<Record<ColKey, string>>; onChange: (p: ColPrefs) => void }) {
  const m = t.table.columnsMenu;
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  // Yalnız bu görünümde var olan sütunlar listelenir (ör. "Motor payı" yalnız birden çok motorda).
  const shown = prefs.order.filter((k) => k !== "site" && labels[k] !== undefined);
  const toggle = (k: ColKey) =>
    onChange({ ...prefs, hidden: prefs.hidden.includes(k) ? prefs.hidden.filter((h) => h !== k) : [...prefs.hidden, k] });
  // Listede komşu olan iki sütun yer değiştirir (arada bu görünümde olmayan sütun varsa o yerinde kalır).
  const move = (k: ColKey, dir: -1 | 1) => {
    const other = shown[shown.indexOf(k) + dir];
    if (!other) return;
    const a = prefs.order.indexOf(k);
    const b = prefs.order.indexOf(other);
    const order = [...prefs.order];
    order[a] = other;
    order[b] = k;
    onChange({ ...prefs, order });
  };

  return (
    <div ref={box} className="relative">
      <Button icon={<Columns3 className="size-4" />} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {m.button}
        <ChevronDown className="size-3.5" />
      </Button>
      {open && (
        <div role="dialog" aria-label={m.title} className="absolute left-0 top-full z-30 mt-1 w-72 rounded-lg border border-line bg-panel p-2 shadow-lg">
          <p className="px-1 pb-1.5 text-xs text-muted">{m.hint}</p>
          <ul>
            {shown.map((k, i) => {
              const label = labels[k] ?? k;
              return (
                <li key={k} className="flex items-center gap-0.5 rounded-md px-1 hover:bg-panel-2">
                  <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 py-1 text-ui">
                    <input type="checkbox" checked={!prefs.hidden.includes(k)} onChange={() => toggle(k)} />
                    <span className="truncate">{label}</span>
                  </label>
                  <button type="button" className={ICON_BUTTON} aria-label={m.earlier(label)} title={m.earlier(label)} disabled={i === 0} onClick={() => move(k, -1)}>
                    <ChevronUp className="size-3.5" />
                  </button>
                  <button type="button" className={ICON_BUTTON} aria-label={m.later(label)} title={m.later(label)} disabled={i === shown.length - 1} onClick={() => move(k, 1)}>
                    <ChevronDown className="size-3.5" />
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="mt-1.5 flex items-center justify-between gap-2 border-t border-line pt-1.5">
            <span className="text-xs text-muted">{m.siteFixed}</span>
            <Button size="sm" variant="ghost" icon={<RotateCcw className="size-3.5" />} onClick={() => onChange(DEFAULT_COLS)}>
              {m.reset}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

interface ColDef {
  label: string;
  hint?: string;
  numeric?: boolean;
  sort?: SortKey;
  className?: string;
  cell: (s: TrafficSite) => ReactNode;
}

export function PerformanceTab({ data, onOpenSite }: { data: TrafficOverview; onOpenSite: (projectId: number) => void }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [onlyWarnings, setOnlyWarnings] = useState(false);
  const [sort, setSort] = useStoredJson<Sort>("pcc.trafik.sira", { key: "clicks", dir: -1 }, isSort);
  const [storedCols, setStoredCols] = useStoredJson<ColPrefs>("pcc.trafik.sutunlar", DEFAULT_COLS, isColPrefs);
  const { reduced } = useMotion();

  if (data.empty) {
    const none = data.site_count === 0;
    return (
      <Card>
        <EmptyState
          title={none ? t.empty.noSites : t.empty.title}
          hint={none ? t.empty.noSitesHint : t.empty.hint}
          action={none ? <Button onClick={() => navigate("/indeksleme?tab=connections")}>{t.empty.connect}</Button> : undefined}
        />
      </Card>
    );
  }

  const multi = data.engines.length > 1;
  const single = multi ? null : (data.engines[0] ?? null);
  const { current: cur, previous: prev } = data.total;
  const urgent = data.sites.filter((s) => s.warnings.some((w) => w.level !== "warning")).length;
  const withWarnings = data.sites.filter((s) => s.warnings.length > 0).length;
  const q = query.trim().toLocaleLowerCase("tr");
  const rows = data.sites
    .filter((s) => !q || s.name.toLocaleLowerCase("tr").includes(q) || (s.domain ?? "").toLowerCase().includes(q) || (s.property ?? "").toLowerCase().includes(q))
    .filter((s) => !onlyWarnings || s.warnings.length > 0)
    .sort((a, b) => {
      const x = sortValue(a, sort.key, single);
      const y = sortValue(b, sort.key, single);
      const c = typeof x === "string" && typeof y === "string" ? x.localeCompare(y, LOCALE) : x < y ? -1 : x > y ? 1 : 0;
      return c * sort.dir;
    });

  const col = t.table.columns;
  const indexLabel = single === "yandex" ? col.inSearch : col.index;
  // Sütunlar (sırası kullanıcının tercihinden gelir); bu görünümde olmayan sütun tanımlanmaz.
  const defs: Partial<Record<ColKey, ColDef>> = {
    site: {
      label: col.site,
      sort: "site",
      className: "min-w-44",
      cell: (s) => (
        <>
          <div className="font-medium">{s.name}</div>
          <div className="text-xs text-muted">{multi ? ENGINES.filter((e) => s.engines[e]).map((e) => t.engines[e]).join(" · ") : t.kind[s.kind]}</div>
        </>
      ),
    },
    clicks: {
      label: col.clicks,
      sort: "clicks",
      numeric: true,
      cell: (s) => <Stack main={<span className="font-medium">{sayi(s.current.clicks)}</span>} sub={<Delta now={s.current.clicks} prev={s.previous.clicks} />} />,
    },
    ...(multi
      ? {
          share: {
            label: col.share,
            hint: t.table.hints.share,
            className: "min-w-28",
            cell: (s: TrafficSite) => <ShareBar values={engineValues(s.engines, "clicks")} metric={t.chart.clicks} />,
          },
        }
      : {}),
    impressions: {
      label: col.impressions,
      sort: "impressions",
      numeric: true,
      cell: (s) => <Stack main={sayi(s.current.impressions)} sub={<Delta now={s.current.impressions} prev={s.previous.impressions} />} />,
    },
    ctr: {
      label: col.ctr,
      sort: "ctr",
      numeric: true,
      cell: (s) => <Stack main={yuzde(s.current.ctr)} sub={<Delta now={s.current.ctr} prev={s.previous.ctr} mode="points" />} />,
    },
    position: {
      label: col.position,
      sort: "position",
      numeric: true,
      hint: single && single !== "google" ? t.table.hints.positionOther : multi ? t.table.hints.positionAll : undefined,
      cell: (s) => <Stack main={ondalik(s.current.position)} sub={<Delta now={s.current.position} prev={s.previous.position} mode="diff" inverse />} />,
    },
    trend: {
      label: col.trend,
      cell: (s) => (
        <Sparkline
          label={`${t.chart.impressions} · ${t.chart.clicks}`}
          series={[
            { values: s.impressions_series, color: COLOR.impressions },
            { values: s.series, color: COLOR.clicks },
          ]}
        />
      ),
    },
    index: {
      label: indexLabel,
      sort: "index",
      numeric: true,
      hint: single === "google" ? t.table.hints.indexGoogle : single ? t.table.hints.indexEngine : t.table.hints.indexAll,
      cell: (s) => <IndexCell s={s} single={single} />,
    },
    pages: {
      label: col.pages,
      sort: "pages",
      numeric: true,
      hint: single === "yandex" ? t.table.hints.pagesYandex : t.table.hints.pages,
      className: "tabular text-right",
      cell: (s) => sayi(s.pages_with_impressions),
    },
    sitemap: {
      label: col.sitemap,
      sort: "sitemap",
      numeric: true,
      cell: (s) => {
        const sm = s.sitemap;
        return !sm || !sm.count ? (
          <div className="text-right text-muted">{t.table.none}</div>
        ) : (
          <Stack
            main={t.table.sitemapUrls(sayi(sm.submitted))}
            sub={[sm.count > 1 ? t.table.sitemapFiles(sm.count) : null, t.table.readAt(once(sm.last_downloaded))].filter(Boolean).join(" · ")}
          />
        );
      },
    },
    warnings: { label: col.warnings, sort: "warnings", className: "min-w-56", cell: (s) => <WarningBadges warnings={s.warnings} max={2} /> },
  };
  const cols = normalizeCols(storedCols);
  const visible = cols.order.flatMap((k) => {
    const d = defs[k];
    return d && !cols.hidden.includes(k) ? [{ key: k, ...d }] : [];
  });
  const labels: Partial<Record<ColKey, string>> = {};
  for (const k of COL_KEYS) {
    const d = defs[k];
    if (d) labels[k] = d.label;
  }
  const sortLabels: Record<SortKey, string> = {
    site: col.site,
    clicks: col.clicks,
    impressions: col.impressions,
    ctr: col.ctr,
    position: col.position,
    index: indexLabel,
    pages: col.pages,
    sitemap: col.sitemap,
    warnings: col.warnings,
  };

  const toggle = (key: SortKey) => setSort({ key, dir: sort.key === key ? (sort.dir === 1 ? -1 : 1) : firstDir(key) });
  const head = visible.map((c) =>
    c.sort ? (
      <button key={c.key} type="button" className="inline-flex items-center gap-1 hover:text-ink" title={c.hint ?? t.table.sortBy(c.label)} onClick={() => c.sort && toggle(c.sort)}>
        {c.label}
        {sort.key === c.sort && <span aria-hidden>{sort.dir === 1 ? "↑" : "↓"}</span>}
      </button>
    ) : (
      <span key={c.key} title={c.hint}>{c.label}</span>
    ),
  );
  const numeric = visible.flatMap((c, i) => (c.numeric ? [i] : []));
  const positionHint = single && single !== "google" ? t.kpi.noPosition : t.kpi.positionNote;

  return (
    <div className="trf-perf space-y-5">
      <LastDayStrip ld={data.total.last_day} />
      <div className="trf-kpis grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Kpi className="trf-kpi trf-kpi-clicks" label={t.kpi.clicks} value={sayi(cur.clicks)} delta={<Delta now={cur.clicks} prev={prev.clicks} />} previous={sayi(prev.clicks)}>
          <div className="space-y-2">
            <Sparkline series={[{ values: data.total.series, color: COLOR.clicks }]} width={180} height={36} label={t.chart.clicks} />
            {multi && <ShareBar values={engineValues(data.total.engines, "clicks")} metric={t.chart.clicks} withText />}
          </div>
        </Kpi>
        <Kpi className="trf-kpi trf-kpi-impressions" label={t.kpi.impressions} value={sayi(cur.impressions)} delta={<Delta now={cur.impressions} prev={prev.impressions} />} previous={sayi(prev.impressions)}>
          <div className="space-y-2">
            <Sparkline series={[{ values: data.total.impressions_series, color: COLOR.impressions }]} width={180} height={36} label={t.chart.impressions} />
            {multi && <ShareBar values={engineValues(data.total.engines, "impressions")} metric={t.chart.impressions} withText />}
          </div>
        </Kpi>
        <Kpi className="trf-kpi trf-kpi-ctr" label={t.kpi.ctr} value={yuzde(cur.ctr)} delta={<Delta now={cur.ctr} prev={prev.ctr} mode="points" />} previous={yuzde(prev.ctr)}>
          <CtrBars now={cur.ctr} prev={prev.ctr} />
        </Kpi>
        <Kpi
          className="trf-kpi trf-kpi-position"
          label={t.kpi.position}
          value={ondalik(cur.position)}
          delta={<Delta now={cur.position} prev={prev.position} mode="diff" inverse />}
          previous={ondalik(prev.position)}
          hint={positionHint}
        >
          <RankTrack now={cur.position} prev={prev.position} />
        </Kpi>
        <Kpi className="trf-kpi trf-kpi-urgent" label={t.kpi.urgent} value={t.kpi.urgentValue(urgent, data.sites.length)} tone={urgent ? "bad" : undefined} hint={t.kpi.urgentHint(withWarnings)}>
          <SiteLights sites={data.sites} />
        </Kpi>
      </div>

      <TrafficFlow data={data} reduced={reduced} onOpenSite={onOpenSite} />

      <div className={multi ? "grid gap-5 xl:grid-cols-2" : undefined}>
        <Card className="trf-scope" title={t.chart.total}>
          <LineChart
            dates={data.dates}
            height={180}
            series={[
              { label: t.chart.clicks, color: COLOR.clicks, values: data.total.series },
              { label: t.chart.impressions, color: COLOR.impressions, values: data.total.impressions_series },
            ]}
          />
        </Card>
        {multi && (
          <Card className="trf-scope" title={t.chart.byEngine}>
            <LineChart
              dates={data.dates}
              height={180}
              shared
              series={ENGINES.flatMap((e) => {
                const series = data.total.engines[e]?.series;
                return series ? [{ label: t.engines[e], color: ENGINE_COLOR[e], values: series }] : [];
              })}
            />
          </Card>
        )}
      </div>

      <Card
        className="trf-grid"
        title={t.table.title}
        actions={<Button size="sm" icon={<Download className="size-3.5" />} onClick={() => exportCsv(data, rows)}>{t.actions.csv}</Button>}
      >
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Input type="search" className="w-56" placeholder={t.table.search} aria-label={t.table.search} value={query} onChange={(e) => setQuery(e.target.value)} />
          <SortControl sort={sort} labels={sortLabels} onChange={setSort} />
          <ColumnMenu prefs={cols} labels={labels} onChange={(p) => setStoredCols(normalizeCols(p))} />
          <label className="flex items-center gap-1.5 whitespace-nowrap text-ui">
            <input type="checkbox" checked={onlyWarnings} onChange={(e) => setOnlyWarnings(e.target.checked)} />
            {t.table.onlyWarnings}
          </label>
        </div>
        <Table head={head} numeric={numeric} empty={rows.length === 0 ? <p className="px-3 py-6 text-center text-sm text-muted">{t.table.noMatch}</p> : undefined}>
          {rows.map((s) => (
            <tr
              key={s.project_id}
              tabIndex={0}
              className="cursor-pointer hover:bg-panel-2 focus:bg-panel-2 focus:outline-none"
              title={s.last_sync_at ? t.table.lastSync(tarihSaat(s.last_sync_at)) : undefined}
              onClick={() => onOpenSite(s.project_id)}
              onKeyDown={(e) => {
                if (e.key === "Enter") onOpenSite(s.project_id);
              }}
            >
              {visible.map((c) => (
                <Td key={c.key} className={c.className}>
                  {c.cell(s)}
                </Td>
              ))}
            </tr>
          ))}
        </Table>
        <p className="mt-2 text-xs text-muted">{t.table.footnote}</p>
      </Card>
    </div>
  );
}
