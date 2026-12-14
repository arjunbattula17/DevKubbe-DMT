// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Trafik sayfasının ortak parçaları (gsc-panel `static/ortak.js` karşılıkları): motor adı/rengi, arama motoru
 * araçlarına dış bağlantılar, filtreler (motor ve dönem; adreste ya da tarayıcıda saklanır), önceki döneme göre
 * değişim, küçük grafikler ve uyarı rozetleri.
 */
import { ExternalLink } from "lucide-react";
import { type ReactNode, useCallback, useState } from "react";
import { useSearchParams } from "react-router";
import { useCore } from "@/api/core";
import type { TrafficEngine, TrafficEngineFilter, TrafficWarning } from "@/api/types";
import { Badge, Button, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { gun, ondalik, sayi, yuzde } from "@/lib/format";
import { LOCALE } from "@/i18n/lang";

export const t = tr.traffic;

/** Sabit sıra: filtre değişince renkler kaymaz. */
export const ENGINES: readonly TrafficEngine[] = ["google", "bing", "yandex"];

/** Renk motora bağlıdır; renk tek başına anlam taşımaz, her yerde motor adı da yazar. */
export const ENGINE_COLOR: Record<TrafficEngine, string> = { google: "#8f7dff", bing: "#ffb020", yandex: "#ff6fae" };

/** Metrik renkleri: Search Console'un tonları (tıklama yeşil, gösterim mavi), HUD'un koyu zemininde okunsun diye parlatıldı; önceki dönem gri kesikli çizgi. */
export const COLOR = {
  clicks: "#2fd67a",
  impressions: "#4c9dff",
  ctr: "#1baf7a",
  position: "#eb6834",
  previous: "#8b9099",
  indexed: "#1f9d55",
  excluded: "#8b9099",
  unknown: "#d29b2b",
  pending: "#c9ced6",
} as const;

// ---- filtreler -------------------------------------------------------------------------------------------------

export const PERIODS = ["7", "15", "28", "90", "180"] as const;
export type Period = (typeof PERIODS)[number];
const ENGINE_FILTERS: readonly TrafficEngineFilter[] = ["all", ...ENGINES];

function readStored(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStored(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Depolama kapalıysa seçim yalnız bu oturumda geçerli kalır.
  }
}

/** Adresteki değer (ör. widget'tan gelen bağlantı `?gun=7`) önce gelir, yoksa son seçim, o da yoksa varsayılan.
 * Seçim değişince tarayıcıda saklanır ve adresteki değer bırakılır (adres sade kalır). */
function useStoredParam<K extends string>(param: string, storageKey: string, keys: readonly K[], fallback: K): [K, (v: K) => void] {
  const [params, setParams] = useSearchParams();
  const [stored, setStored] = useState(() => readStored(storageKey));
  const raw = params.get(param) ?? stored;
  const value = raw !== null && (keys as readonly string[]).includes(raw) ? (raw as K) : fallback;
  const set = useCallback(
    (v: K) => {
      writeStored(storageKey, v);
      setStored(v);
      setParams(
        (prev) => {
          if (!prev.has(param)) return prev;
          const next = new URLSearchParams(prev);
          next.delete(param);
          return next;
        },
        { replace: true },
      );
    },
    [param, setParams, storageKey],
  );
  return [value, set];
}

export function useTrafficFilters() {
  const [engine, setEngine] = useStoredParam<TrafficEngineFilter>("motor", "pcc.trafik.motor", ENGINE_FILTERS, "all");
  const [period, setPeriod] = useStoredParam<Period>("gun", "pcc.trafik.gun", PERIODS, "28");
  return { engine, setEngine, period, setPeriod, days: Number(period) };
}

/** Tablo sırası gibi küçük tercihler (adreste değil, yalnız tarayıcıda). */
export function useStoredJson<T>(key: string, fallback: T, valid: (v: unknown) => v is T): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = readStored(key);
      const parsed: unknown = raw === null ? null : JSON.parse(raw);
      return valid(parsed) ? parsed : fallback;
    } catch {
      return fallback;
    }
  });
  const set = useCallback(
    (v: T) => {
      writeStored(key, JSON.stringify(v));
      setValue(v);
    },
    [key],
  );
  return [value, set];
}

// ---- dış bağlantılar -------------------------------------------------------------------------------------------

const gscRoot = (account: number) => `https://search.google.com/u/${Number(account) || 0}/search-console`;

/** Sitenin motordaki aracı (gsc-panel `motorAdres`): performans raporu ya da dizin raporu. `account` Chrome'daki
 * Google hesabı sırasıdır (adresteki /u/N). */
export function engineUrl(engine: TrafficEngine, site: string, kind: "performance" | "index", account = 0): string {
  if (engine === "google") {
    return kind === "index"
      ? `${gscRoot(account)}/index?resource_id=${encodeURIComponent(site)}`
      : `${gscRoot(account)}/performance/search-analytics?resource_id=${encodeURIComponent(site)}`;
  }
  if (engine === "bing") {
    return `https://www.bing.com/webmasters/${kind === "index" ? "indexexplorer" : "searchperf"}?siteUrl=${encodeURIComponent(site)}`;
  }
  return `https://webmaster.yandex.com/site/${encodeURI(site)}/${kind === "index" ? "indexing/searchable/" : "search/statistics/"}`;
}

/** Search Console URL Denetimi (tek adres). */
export const inspectUrl = (property: string, url: string, account = 0) =>
  `${gscRoot(account)}/inspect?resource_id=${encodeURIComponent(property)}&id=${encodeURIComponent(url)}`;

export const isWebUrl = (u: string | null | undefined): u is string => /^https?:\/\//i.test(u ?? "");

/** Adresin site içindeki yolu (`https://site.com/a/b` → `/a/b`). */
export const urlPath = (u: string) => u.replace(/^https?:\/\/[^/]+/i, "") || "/";

/** Dış adres masaüstünde sistem tarayıcısında açılır (WebView içinde değil). */
export function useOpenExternal() {
  const { bridge } = useCore();
  return useCallback((url: string) => {
    if (bridge) void bridge.openUrl(url);
    else window.open(url, "_blank", "noopener");
  }, [bridge]);
}

export function ExternalButton({ href, children, variant = "secondary", title }: {
  href: string;
  children: ReactNode;
  variant?: "secondary" | "ghost";
  title?: string;
}) {
  const open = useOpenExternal();
  return (
    <Button
      size="sm"
      variant={variant}
      title={title ?? href}
      icon={<ExternalLink className="size-3.5" />}
      onClick={(e) => {
        e.stopPropagation();
        open(href);
      }}
    >
      {children}
    </Button>
  );
}

/** Metin bağlantısı (ör. tablodaki sayfa adresi): tıklanınca sistem tarayıcısında açılır, satır tıklamasını tetiklemez. */
export function ExternalText({ href, children, className }: { href: string; children: ReactNode; className?: string }) {
  const open = useOpenExternal();
  return (
    <a
      href={href}
      title={href}
      className={cn("text-accent hover:underline", className)}
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        open(href);
      }}
    >
      {children}
    </a>
  );
}

// ---- değişim ---------------------------------------------------------------------------------------------------

const pct = new Intl.NumberFormat(LOCALE, { style: "percent", maximumFractionDigits: 1 });

/** Önceki döneme göre değişim (gsc-panel `degisim`): oran (tıklama/gösterim), puan (TO, yüzde puanı) ya da fark
 * (pozisyon; `inverse`: küçülmesi iyidir). Ölçülmemiş değer tire gösterir, sıfır sayılmaz. */
export function Delta({ now, prev, mode = "ratio", inverse = false, className }: {
  now: number | null | undefined;
  prev: number | null | undefined;
  mode?: "ratio" | "points" | "diff";
  inverse?: boolean;
  className?: string;
}) {
  const base = cn("tabular whitespace-nowrap text-xs", className);
  if (now === null || now === undefined || prev === null || prev === undefined) return <span className={cn(base, "text-muted")}>{tr.common.dash}</span>;
  let diff: number;
  let text: string;
  if (mode === "ratio") {
    if (!prev) return <span className={cn(base, "text-muted")}>{now ? tr.format.newValue : tr.common.dash}</span>;
    diff = (now - prev) / prev;
    text = pct.format(Math.abs(diff));
  } else if (mode === "points") {
    diff = (now - prev) * 100;
    text = t.delta.points(ondalik(Math.abs(diff)));
  } else {
    diff = now - prev;
    text = ondalik(Math.abs(diff));
  }
  if (Math.abs(diff) < (mode === "ratio" ? 0.005 : 0.05)) return <span className={cn(base, "text-muted")}>{t.delta.zero}</span>;
  const up = diff > 0;
  const good = inverse ? !up : up;
  return (
    <span className={cn(base, "font-medium", good ? "text-ok" : "text-bad")} title={t.delta.title}>
      {`${up ? "▲" : "▼"} ${text}`}
    </span>
  );
}

/** İşaretli sayı: +29, −4, ±0. */
export const signed = (n: number) => `${n > 0 ? t.signed.plus : n < 0 ? t.signed.minus : t.signed.zero}${sayi(Math.abs(n))}`;

// ---- motor ----------------------------------------------------------------------------------------------------

export function EngineDot({ engine }: { engine: TrafficEngine }) {
  return <span aria-hidden className="inline-block size-2 shrink-0 rounded-full" style={{ background: ENGINE_COLOR[engine] }} />;
}

export function EngineLabel({ engine, children }: { engine: TrafficEngine; children?: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <EngineDot engine={engine} />
      {children ?? t.engines[engine]}
    </span>
  );
}

/** Motor başına dönem değeri ({google: 120, bing: 4}); pay çubuğu için. */
export const engineValues = (
  engines: Partial<Record<TrafficEngine, { current: { clicks: number; impressions: number } }>>,
  field: "clicks" | "impressions",
) =>
  Object.fromEntries(
    ENGINES.flatMap((e) => {
      const x = engines[e];
      return x ? [[e, x.current[field]]] : [];
    }),
  ) as Partial<Record<TrafficEngine, number>>;

/** Motorların payı (gsc-panel `payCubugu`): renkli çubuk, istenirse altında motor başına değer ve oran. */
export function ShareBar({ values, metric, withText = false }: { values: Partial<Record<TrafficEngine, number>>; metric: string; withText?: boolean }) {
  const items = ENGINES.filter((e) => values[e] !== undefined);
  const total = items.reduce((a, e) => a + (values[e] ?? 0), 0);
  const share = (e: TrafficEngine) => (total ? (values[e] ?? 0) / total : 0);
  const parts = items.map((e) => t.share(t.engines[e], sayi(values[e] ?? 0), pct.format(share(e)))).join(", ");
  return (
    <div className="space-y-1">
      <div className="flex h-2 w-full min-w-20 overflow-hidden rounded-full bg-panel-2 ring-1 ring-line" role="img" aria-label={t.shareLabel(metric, parts)} title={parts}>
        {items.map((e) => ((values[e] ?? 0) > 0 ? <span key={e} style={{ flexGrow: values[e], background: ENGINE_COLOR[e] }} /> : null))}
      </div>
      {withText && (
        <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-caption text-muted">
          {items.map((e) => (
            <EngineLabel key={e} engine={e}>{t.share(t.engines[e], sayi(values[e] ?? 0), pct.format(share(e)))}</EngineLabel>
          ))}
        </div>
      )}
    </div>
  );
}

// ---- küçük grafik ----------------------------------------------------------------------------------------------

/** Kıvılcım grafik: her çizgi kendi en yüksek değerine göre ölçeklenir (eğilimi gösterir, değeri değil).
 * Üzerine gelince en yakın günün değeri (ve varsa `extra` ile verilen ilişkili ölçütler) ipucunda görünür;
 * `dates` verilirse ipucunun başında o günün tarihi yazar. `fluid`: kapsayıcının genişliğini doldurur (`width` yalnız
 * çizim koordinatıdır; çizgi kalınlığı esnemez). */
export function Sparkline({ series, extra, dates, width = 110, height = 30, label, fluid = false }: {
  series: { values: number[]; color: string; label?: string }[];
  /** Grafikte çizilmez, yalnızca ipucunda o günün değeri olarak gösterilir (örn. tıklama grafiğinde gösterim sayısı). */
  extra?: { values: number[]; color: string; label: string }[];
  /** Serilerle aynı sırada günler (YYYY-MM-DD). */
  dates?: string[];
  width?: number;
  height?: number;
  label?: string;
  fluid?: boolean;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const n = Math.max(0, ...series.map((s) => s.values.length));
  const x = (i: number) => (n < 2 ? 1 : (i / (n - 1)) * (width - 2) + 1);
  const y = (v: number, max: number) => height - 2 - (v / max) * (height - 4);
  const hoverLeft = hover !== null && (x(hover) / width) * 100 > 55;
  return (
    <span
      className={cn("relative shrink-0", fluid ? "block w-full" : "inline-block")}
      onMouseLeave={() => setHover(null)}
      onMouseMove={(e) => {
        if (n < 2) return;
        const rect = e.currentTarget.getBoundingClientRect();
        const f = (e.clientX - rect.left) / rect.width;
        setHover(Math.max(0, Math.min(n - 1, Math.round(f * (n - 1)))));
      }}
    >
      <svg
        width={fluid ? "100%" : width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio={fluid ? "none" : undefined}
        role="img"
        aria-label={label}
        className="block"
      >
        {series.map((s, k) => {
          const sn = s.values.length;
          if (sn < 2) return null;
          const max = Math.max(0, ...s.values) || 1;
          const points = s.values.map((v, i) => `${x(i).toFixed(1)},${y(v, max).toFixed(1)}`).join(" ");
          return <polyline key={k} points={points} fill="none" style={{ stroke: s.color }} strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />;
        })}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={0} y2={height} className="stroke-muted/50" strokeWidth={1} vectorEffect="non-scaling-stroke" />}
      </svg>
      {hover !== null && (
        <div
          className="tabular pointer-events-none absolute top-full z-10 mt-0.5 whitespace-nowrap rounded-md border border-line bg-panel px-1.5 py-1 text-caption shadow"
          style={hoverLeft ? { right: 0 } : { left: 0 }}
        >
          {dates?.[hover] && <div className="font-medium">{gun(dates[hover])}</div>}
          {[...series, ...(extra ?? [])].map((s, k) => (
            <div key={k} className="flex items-center gap-1">
              <span aria-hidden className="inline-block size-1.5 shrink-0 rounded-full" style={{ background: s.color }} />
              {s.label && <span className="text-muted">{s.label}</span>}
              <span className="font-medium">{sayi(s.values[hover] ?? 0)}</span>
            </div>
          ))}
        </div>
      )}
    </span>
  );
}

/** Yatay çubuk listesi (gsc-panel `cubukListe`): ad, oransal çubuk, sayı. */
export function BarList({ items }: { items: { label: string; value: number; prefix?: string }[] }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_minmax(4rem,8rem)_auto] items-center gap-x-3 gap-y-1.5 text-sm">
      {items.map((i, k) => (
        <div key={`${i.label}-${k}`} className="contents">
          <span className="truncate" title={i.label}>{i.prefix ? `${i.prefix} ${i.label}` : i.label}</span>
          <div className="h-2 overflow-hidden rounded-full bg-panel-2">
            <div className="h-full rounded-full bg-accent/70" style={{ width: `${(i.value / max) * 100}%` }} />
          </div>
          <span className="tabular text-right text-xs text-muted">{sayi(i.value)}</span>
        </div>
      ))}
    </div>
  );
}

// ---- uyarılar --------------------------------------------------------------------------------------------------

export const LEVEL_TONE: Record<TrafficWarning["level"], Tone> = { critical: "critical", serious: "bad", warning: "warn" };
export const LEVEL_SCORE: Record<TrafficWarning["level"], number> = { critical: 100, serious: 10, warning: 1 };

/** Uyarıların ağırlığı (gsc-panel `uyariPuani`): kritik 100, ciddi 10, uyarı 1. */
export const warningScore = (warnings: TrafficWarning[]) => warnings.reduce((a, w) => a + LEVEL_SCORE[w.level], 0);

export function WarningBadges({ warnings, max }: { warnings: TrafficWarning[]; max?: number }) {
  if (warnings.length === 0) return <Badge tone="ok">{t.noIssue}</Badge>;
  const shown = max === undefined ? warnings : warnings.slice(0, max);
  const rest = warnings.slice(shown.length);
  return (
    <div className="flex flex-wrap gap-1">
      {shown.map((w, i) => (
        <Badge key={`${w.code}-${i}`} tone={LEVEL_TONE[w.level]} title={`${t.level[w.level]}: ${w.text}`} className="whitespace-normal">
          {w.text}
        </Badge>
      ))}
      {rest.length > 0 && <Badge title={rest.map((w) => w.text).join("\n")}>{t.moreWarnings(rest.length)}</Badge>}
    </div>
  );
}

// ---- sayı kutusu -----------------------------------------------------------------------------------------------

/** KPI kutusu: değer, değişim, önceki değer; istenirse altında kıvılcım grafik ya da pay çubuğu. Ölçülmemiş değer
 * (`value` undefined) "Henüz ölçülmedi" yazar (kural 6). */
export function Kpi({ label, value, delta, previous, hint, tone, children, className }: {
  label: ReactNode;
  value?: ReactNode;
  delta?: ReactNode;
  previous?: string;
  hint?: ReactNode;
  tone?: "bad" | "warn";
  children?: ReactNode;
  className?: string;
}) {
  const measured = value !== undefined;
  return (
    <div className={cn("flex flex-col rounded-xl border border-line bg-panel p-4 shadow-sm", className)}>
      <span className="text-ui text-muted">{label}</span>
      <div className={cn("tabular mt-1.5", measured ? ["text-2xl font-semibold", tone === "bad" && "text-bad", tone === "warn" && "text-warn"] : "text-base font-medium text-muted")}>
        {measured ? value : tr.common.notMeasured}
      </div>
      {(delta || previous) && (
        <div className="mt-1 flex flex-wrap items-baseline gap-x-2 text-xs text-muted">
          {delta}
          {previous && <span>{t.kpi.previous(previous)}</span>}
        </div>
      )}
      {hint && <div className="mt-1 text-xs text-muted">{hint}</div>}
      {children && <div className="mt-3">{children}</div>}
    </div>
  );
}

/** Sayı hücresi (tablolar): sağa yaslı değer, altında küçük açıklama (değişim, kapsam…). */
export function Stack({ main, sub }: { main: ReactNode; sub?: ReactNode }) {
  return (
    <div className="text-right">
      <div className="tabular">{main}</div>
      {sub && <div className="whitespace-nowrap text-xs text-muted">{sub}</div>}
    </div>
  );
}

/** Küçük sayı kutusu (dizin kartları): etiket, büyük sayı, altında açıklama. */
export function Figure({ label, value, hint }: { label: ReactNode; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="text-xs text-muted">{label}</div>
      <div className="tabular mt-0.5 text-xl font-semibold">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-muted">{hint}</div>}
    </div>
  );
}

export const fmt = { sayi, yuzde, poz: ondalik, pct: (v: number) => pct.format(v) };
