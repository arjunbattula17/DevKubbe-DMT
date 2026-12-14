// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik sayfasının HUD parçaları (Faz 66 tasarım dili; yalnız görünüm, veri ve davranış aynı).
 * - `TrafficFlow`: arama motorları → toplam tıklama çekirdeği → siteler. Şerit kalınlığı gerçek tıklamayla
 *   orantılı; tıklaması olmayan yol çizilmez, akmaz (kural 6: süs animasyonu durum uydurmaz). Parçacıklar yalnız
 *   tam harekette (SVG animateMotion); azaltılmış harekette şeritler durağan kalır.
 * - `CtrBars`, `RankTrack`, `SiteLights`: KPI kutularındaki küçük göstergeler (sayılar kutunun kendisinde yazılı,
 *   bunlar yalnız görsel tekrar: aria-hidden).
 * Fikir: Sankey akış şemaları + bilim kurgu HUD telemetri panelleri; kod bu proje için yazıldı. Stiller
 * `traffic-hud.css` (`trf-` öneki). */
import { useEffect, useRef, useState } from "react";
import type { TrafficEngine, TrafficOverview, TrafficSite } from "@/api/types";
import { sayi } from "@/lib/format";
import { ENGINE_COLOR, t } from "./shared";

type Data = Extract<TrafficOverview, { empty: false }>;
const h = t.hud;

/** Değer değişince eskisinden yeniye sayar; ilk çizimde doğrudan gerçek değer. */
function useTicker(value: number, reduced: boolean): number {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    const start = from.current;
    from.current = value;
    if (start === value) return;
    if (reduced || typeof requestAnimationFrame === "undefined") {
      const id = setTimeout(() => setShown(value), 0);
      return () => clearTimeout(id);
    }
    const t0 = performance.now();
    let raf = 0;
    const step = (now: number) => {
      const k = Math.min(1, (now - t0) / 900);
      setShown(Math.round(start + (value - start) * (1 - (1 - k) ** 3)));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, reduced]);
  return shown;
}

const W = 1000;
const HUB_X = 500;
const HUB_R = 58;
const ENGINE_X = 214;
const SITE_X = 752;
const MAX_ROWS = 7;
const MAX_STROKE = 46;

type Tone = "bad" | "warn" | "ok";
const siteTone = (s: TrafficSite): Tone =>
  s.warnings.some((w) => w.level !== "warning") ? "bad" : s.warnings.length ? "warn" : "ok";

function trend(s: TrafficSite): "up" | "down" | "flat" {
  const a = s.current.clicks;
  const b = s.previous.clicks;
  if (a === b || (b > 0 && Math.abs(a - b) / b < 0.005)) return "flat";
  return a > b ? "up" : "down";
}
const TREND_GLYPH = { up: "▲", down: "▼", flat: "■" } as const;
const TREND_TEXT = { up: h.trendUp, down: h.trendDown, flat: h.trendFlat } as const;

/** Şerit boyunca akan parçacıklar: sayı payla orantılı (1–4), yalnız tıklama varsa ve tam harekette. */
function Particles({ d, share, color, reduced, delay = 0 }: { d: string; share: number; color: string; reduced: boolean; delay?: number }) {
  if (reduced || share <= 0) return null;
  const n = Math.max(1, Math.min(4, Math.round(share * 8)));
  const dur = 2.4;
  return (
    <>
      {Array.from({ length: n }, (_, i) => (
        <circle key={i} className="trf-dot" r={2.6} fill={color}>
          <animateMotion dur={`${dur}s`} repeatCount="indefinite" begin={`${(-(i * dur) / n - delay).toFixed(2)}s`} path={d} />
        </circle>
      ))}
    </>
  );
}

export function TrafficFlow({ data, reduced, onOpenSite }: { data: Data; reduced: boolean; onOpenSite: (projectId: number) => void }) {
  const total = data.total.current.clicks;
  const hub = useTicker(total, reduced);
  const engines = data.engines.filter((e): e is TrafficEngine => Boolean(data.total.engines[e]));
  const sorted = [...data.sites].sort((a, b) => b.current.clicks - a.current.clicks);
  const top = sorted.slice(0, MAX_ROWS);
  const rest = sorted.slice(MAX_ROWS);
  const restClicks = rest.reduce((a, s) => a + s.current.clicks, 0);
  const rows = top.length + (rest.length ? 1 : 0);
  const H = Math.max(240, rows * 38 + 36);
  const cy = H / 2;
  const rowH = (H - 28) / Math.max(1, rows);
  const rowY = (i: number) => 14 + (i + 0.5) * rowH;
  const share = (c: number) => (total > 0 ? c / total : 0);
  const stroke = (c: number, cap: number) => (c > 0 ? Math.max(1.6, Math.min(cap, share(c) * MAX_STROKE)) : 0);
  const siteCap = Math.max(4, rowH - 10);

  const enginePath = (y: number) => `M ${ENGINE_X} ${y} C ${ENGINE_X + 120} ${y}, ${HUB_X - 150} ${cy}, ${HUB_X - HUB_R} ${cy}`;
  const sitePath = (y: number) => `M ${HUB_X + HUB_R} ${cy} C ${HUB_X + 150} ${cy}, ${SITE_X - 110} ${y}, ${SITE_X} ${y}`;

  const parts = [
    ...engines.map((e) => h.node(t.engines[e], sayi(data.total.engines[e]?.current.clicks ?? 0))),
    ...top.map((s) => h.node(s.name, sayi(s.current.clicks))),
  ].join(", ");

  return (
    <section className="trf-flow hud-panel" aria-label={h.flowTitle}>
      <header className="trf-flow-head">
        <span className="trf-flow-title">{h.flowTitle}</span>
        <span className="trf-flow-hint">{total > 0 ? h.flowHint : h.noClicks}</span>
      </header>
      <svg className="trf-flow-svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid meet" role="img" aria-label={h.flowLabel(parts)}>
        <defs>
          <radialGradient id="trf-hub-fill" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="rgb(25 240 255 / 0.35)" />
            <stop offset="70%" stopColor="rgb(25 240 255 / 0.06)" />
            <stop offset="100%" stopColor="rgb(25 240 255 / 0)" />
          </radialGradient>
          <linearGradient id="trf-out" x1="0" x2="1" y1="0" y2="0">
            <stop offset="0%" stopColor="#19f0ff" stopOpacity="0.55" />
            <stop offset="100%" stopColor="#3dffc5" stopOpacity="0.35" />
          </linearGradient>
        </defs>

        {/* motorlar → çekirdek */}
        {engines.map((e, j) => {
          const c = data.total.engines[e]?.current.clicks ?? 0;
          const y = (H * (j + 0.5)) / engines.length;
          const d = enginePath(y);
          const w = stroke(c, MAX_STROKE);
          const color = ENGINE_COLOR[e];
          const nodeH = Math.min((H / engines.length) * 0.7, Math.max(16, share(c) * H * 0.55));
          return (
            <g key={e} className="trf-engine" style={{ animationDelay: `${j * 80}ms` }}>
              {w > 0 && (
                <>
                  <path className="trf-ribbon" d={d} stroke={color} strokeWidth={w} />
                  <path className="trf-stream" d={d} stroke={color} strokeWidth={Math.min(3, Math.max(1, w * 0.3))} />
                </>
              )}
              <Particles d={d} share={share(c)} color={color} reduced={reduced} />
              <rect className="trf-engine-node" x={ENGINE_X - 10} y={y - nodeH / 2} width={10} height={nodeH} fill={color} />
              <text className="trf-engine-label" x={ENGINE_X - 18} y={y + 4} textAnchor="end">
                {h.node(t.engines[e], sayi(c))}
              </text>
            </g>
          );
        })}

        {/* çekirdek → siteler */}
        {top.map((s, i) => {
          const c = s.current.clicks;
          const y = rowY(i);
          const d = sitePath(y);
          const w = stroke(c, siteCap);
          const tone = siteTone(s);
          const dir = trend(s);
          const open = () => onOpenSite(s.project_id);
          return (
            <g
              key={s.project_id}
              className="trf-site"
              data-tone={tone}
              data-zero={c === 0}
              style={{ animationDelay: `${120 + i * 60}ms` }}
              role="button"
              tabIndex={0}
              aria-label={h.openSite(s.name)}
              onClick={open}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  open();
                }
              }}
            >
              {w > 0 && (
                <>
                  <path className="trf-ribbon trf-ribbon-out" d={d} strokeWidth={w} />
                  <path className="trf-stream trf-stream-out" d={d} strokeWidth={Math.min(3, Math.max(1, w * 0.3))} />
                </>
              )}
              <Particles d={d} share={share(c)} color="#3dffc5" reduced={reduced} delay={1.2} />
              <rect className="trf-site-node" x={SITE_X} y={y - rowH * 0.34} width={6} height={rowH * 0.68} />
              <rect className="trf-site-hit" x={SITE_X - 4} y={y - rowH / 2} width={W - SITE_X + 4} height={rowH} />
              <text className="trf-site-label" x={SITE_X + 16} y={y + 4}>
                {h.node(s.name, sayi(c))}
                <tspan className="trf-trend" data-dir={dir} dx={8}>
                  {TREND_GLYPH[dir]}
                </tspan>
              </text>
              <title>{TREND_TEXT[dir]}</title>
            </g>
          );
        })}
        {rest.length > 0 && (
          <g className="trf-site trf-site-rest" data-zero={restClicks === 0}>
            {restClicks > 0 && <path className="trf-ribbon trf-ribbon-out" d={sitePath(rowY(top.length))} strokeWidth={stroke(restClicks, siteCap)} />}
            <rect className="trf-site-node" x={SITE_X} y={rowY(top.length) - rowH * 0.34} width={6} height={rowH * 0.68} />
            <text className="trf-site-label" x={SITE_X + 16} y={rowY(top.length) + 4}>
              {h.others(rest.length, sayi(restClicks))}
            </text>
          </g>
        )}

        {/* çekirdek */}
        <g className="trf-hub" data-zero={total === 0}>
          <circle cx={HUB_X} cy={cy} r={HUB_R + 26} fill="url(#trf-hub-fill)" />
          <circle className="trf-hub-pulse" cx={HUB_X} cy={cy} r={HUB_R} />
          <circle className="trf-hub-ring" cx={HUB_X} cy={cy} r={HUB_R + 10} />
          <circle className="trf-hub-ring trf-hub-ring-2" cx={HUB_X} cy={cy} r={HUB_R + 17} />
          <circle className="trf-hub-core" cx={HUB_X} cy={cy} r={HUB_R} />
          <text className="trf-hub-value" x={HUB_X} y={cy + 6} textAnchor="middle">
            {sayi(hub)}
          </text>
          <text className="trf-hub-label" x={HUB_X} y={cy + 24} textAnchor="middle">
            {h.hubLabel}
          </text>
          <text className="trf-hub-label trf-hub-period" x={HUB_X} y={cy - 22} textAnchor="middle">
            {h.hubPeriod(data.dates.length)}
          </text>
        </g>
      </svg>
    </section>
  );
}

/** TO göstergesi: şimdiki ve önceki dönem yan yana çubuk (ikisinin büyüğüne göre). */
export function CtrBars({ now, prev }: { now: number | null; prev: number | null }) {
  if (now === null) return null;
  const max = Math.max(now, prev ?? 0) || 1;
  return (
    <div className="trf-ctr" aria-hidden>
      <div className="trf-ctr-row">
        <span>{h.ctrNow}</span>
        <i style={{ width: `${(now / max) * 100}%` }} />
      </div>
      {prev !== null && (
        <div className="trf-ctr-row" data-prev="true">
          <span>{h.ctrPrev}</span>
          <i style={{ width: `${(prev / max) * 100}%` }} />
        </div>
      )}
    </div>
  );
}

/** Pozisyon cetveli: 1 (sol) → 50+ (sağ), logaritmik; şimdiki işaret parlak, önceki soluk. */
export function RankTrack({ now, prev }: { now: number | null; prev: number | null }) {
  if (now === null) return null;
  const at = (p: number) => `${Math.min(100, (Math.log(Math.max(1, p)) / Math.log(50)) * 100).toFixed(1)}%`;
  return (
    <div className="trf-rank" aria-hidden>
      <div className="trf-rank-track">
        {prev !== null && <i className="trf-rank-prev" style={{ left: at(prev) }} />}
        <i className="trf-rank-now" style={{ left: at(now) }} />
      </div>
      <div className="trf-rank-scale">
        <span>{h.rankBest}</span>
        <span>{h.rankWorst}</span>
      </div>
    </div>
  );
}

const MAX_LIGHTS = 40;

/** Site ışıkları: her ışık bir site (acil kırmızı, uyarılı sarı, sorunsuz yeşil). */
export function SiteLights({ sites }: { sites: readonly TrafficSite[] }) {
  const tones = sites.map(siteTone).sort((a, b) => ["bad", "warn", "ok"].indexOf(a) - ["bad", "warn", "ok"].indexOf(b));
  const count = (k: Tone) => tones.filter((x) => x === k).length;
  return (
    <div className="trf-lights" title={h.lights(count("bad"), count("warn"), count("ok"))} aria-hidden>
      {tones.slice(0, MAX_LIGHTS).map((tone, i) => (
        <i key={i} data-tone={tone} style={{ animationDelay: `${i * 40}ms` }} />
      ))}
    </div>
  );
}
