// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Hafif SVG çizgi grafiği (gsc-panel/static/ortak.js'teki elle çizilen grafiklerin React karşılığı).
 * SVG sabit yükseklikte genişliğe yayılır (preserveAspectRatio=none); yazılar HTML'dedir, böylece
 * geniş ekranda etiketler büyümez. Ölçülmemiş gün (null) çizgide boşluk bırakır, sıfır sayılmaz.
 */
import { useMemo, useState } from "react";
import { tr } from "@/i18n/tr";
import { gun, sayi } from "@/lib/format";

export interface Series {
  label: string;
  color: string;
  values: (number | null)[];
  /** Çizginin kendi günleri (ör. önceki dönem): ipucunda değerin yanında yazılır. */
  dates?: string[];
  /** Kesikli çizgi (ör. önceki dönem). */
  dashed?: boolean;
}

const W = 1000;
const H = 100;

const known = (values: (number | null)[]) => values.filter((v): v is number => v !== null && Number.isFinite(v));

export interface ChartMarker {
  date: string;
  label: string;
}

export function LineChart({ dates, series, height = 200, shared = false, invert = false, format = sayi, markers }: {
  dates: string[];
  series: Series[];
  height?: number;
  /** Bütün çizgiler aynı ölçekte (ör. bu dönem / önceki dönem karşılaştırması). */
  shared?: boolean;
  /** Küçük değer yukarıda (ör. ortalama pozisyon: 1 en iyisi). */
  invert?: boolean;
  format?: (n: number) => string;
  /** Belirli günleri dikey kesikli çizgiyle işaretler (ör. deploy tarihleri). */
  markers?: ChartMarker[];
}) {
  const [hover, setHover] = useState<number | null>(null);
  const n = dates.length;

  const paths = useMemo(() => {
    const all = known(series.flatMap((s) => s.values));
    return series.map((s) => {
      const vals = shared ? all : known(s.values);
      const max = Math.max(0, ...vals);
      const min = vals.length ? Math.min(...vals) : 0;
      // Ters ölçekte (pozisyon) aralık en küçük–en büyük değerdir; düz ölçek sıfırdan başlar.
      const lo = invert ? min : 0;
      const span = (invert ? max - min : max) || 1;
      let pen = false;
      const d = s.values
        .map((v, i) => {
          if (v === null || !Number.isFinite(v)) {
            pen = false;
            return "";
          }
          const x = n <= 1 ? 0 : (i / (n - 1)) * W;
          const f = (v - lo) / span;
          const y = 4 + (invert ? f : 1 - f) * (H - 8);
          const cmd = pen ? "L" : "M";
          pen = true;
          return `${cmd}${x.toFixed(2)},${y.toFixed(2)}`;
        })
        .filter(Boolean)
        .join(" ");
      return { ...s, d };
    });
  }, [series, n, shared, invert]);

  if (n === 0) return null;
  const ticks = Array.from(new Set([0, Math.floor((n - 1) / 2), n - 1]));
  const hoverPct = hover === null || n <= 1 ? 0 : (hover / (n - 1)) * 100;
  const show = (v: number | null | undefined) => (v === null || v === undefined || !Number.isFinite(v) ? tr.common.dash : format(v));

  return (
    <div>
      <div
        className="relative"
        style={{ height }}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const f = (e.clientX - rect.left) / rect.width;
          setHover(Math.max(0, Math.min(n - 1, Math.round(f * (n - 1)))));
        }}
      >
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="absolute inset-0 h-full w-full">
          {[0.25, 0.5, 0.75].map((f) => (
            <line key={f} x1={0} x2={W} y1={f * H} y2={f * H} className="stroke-field-line" strokeDasharray="4 6" vectorEffect="non-scaling-stroke" shapeRendering="crispEdges" />
          ))}
          {paths.map((p) => (
            // Renk stil olarak verilir: tema değişkeni (var(--pcc-*)) SVG niteliğinde her tarayıcıda çözülmez.
            <path
              key={p.label}
              d={p.d}
              fill="none"
              style={{ stroke: p.color }}
              strokeWidth={2}
              strokeDasharray={p.dashed ? "6 5" : undefined}
              strokeLinejoin="round"
              vectorEffect="non-scaling-stroke"
            />
          ))}
          {markers?.map((m) => {
            const i = dates.indexOf(m.date);
            if (i < 0) return null;
            const x = n <= 1 ? 0 : (i / (n - 1)) * W;
            return (
              <line key={m.date} x1={x} x2={x} y1={0} y2={H} className="stroke-accent/60" strokeWidth={1} strokeDasharray="3 3" vectorEffect="non-scaling-stroke">
                <title>{m.label}</title>
              </line>
            );
          })}
        </svg>
        {hover !== null && (
          <>
            <div className="pointer-events-none absolute inset-y-0 w-px bg-muted/60" style={{ left: `${hoverPct}%` }} />
            <div
              className="pointer-events-none absolute top-1 z-10 rounded-md border border-line bg-panel px-2.5 py-1.5 text-xs shadow"
              style={hoverPct > 60 ? { right: `${100 - hoverPct + 1}%` } : { left: `${hoverPct + 1}%` }}
            >
              <div className="font-medium">{gun(dates[hover] ?? "")}</div>
              {series.map((s) => (
                <div key={s.label} className="tabular flex items-center gap-1.5 whitespace-nowrap">
                  <span className="inline-block size-2 rounded-full" style={{ background: s.color }} />
                  <span className="text-muted">{s.dates?.[hover] ? `${s.label} (${gun(s.dates[hover])})` : s.label}</span>
                  <span className="ml-auto pl-2 font-medium">{show(s.values[hover])}</span>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
      <div className="relative mt-1 h-4 text-caption text-muted">
        {ticks.map((i) => (
          <span
            key={i}
            className="absolute"
            style={i === 0 ? { left: 0 } : i === n - 1 ? { right: 0 } : { left: `${(i / (n - 1)) * 100}%`, transform: "translateX(-50%)" }}
          >
            {gun(dates[i] ?? "")}
          </span>
        ))}
      </div>
      {/* Y ekseni yok: ölçek her çizginin en yüksek (ters ölçekte en iyi) değeriyle açıklanır. */}
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
        {series.map((s) => {
          const vals = known(s.values);
          return (
            <span key={s.label} className="flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-4 rounded" style={{ background: s.color }} />
              {s.label}
              {vals.length > 0 && (
                <span className="tabular">{`(${invert ? tr.common.chartBest(format(Math.min(...vals))) : tr.common.chartPeak(format(Math.max(...vals)))})`}</span>
              )}
            </span>
          );
        })}
        {series.length > 1 && !shared && <span className="ml-auto">{tr.common.chartScaleNote}</span>}
      </div>
    </div>
  );
}
