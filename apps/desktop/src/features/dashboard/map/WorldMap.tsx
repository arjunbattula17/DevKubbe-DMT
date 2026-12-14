// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ana sayfa "Harita" görünümünün dünya haritası (Faz 70; GodUI "World Map" tasarımından uyarlandı, kod yeniden
 * yazıldı): noktalı eşdikdörtgen kara ızgarası, merkezden (Türkiye) ziyaretçi ülkelerine eğri ışınlar, ülke
 * pimlerinde dalga halkası. Veri yalnız ölçülmüş Google ülke kırılımıdır (`/api/gsc/countries`); tıklaması olmayan
 * ülkeye ışın/pim çizilmez, haritada konumu bilinmeyen kod yalnız listede kalır (kural 6). Azaltılmış harekette ışınlar
 * çizili durur, dalga halkası yoktur. */
import { Crosshair, Minus, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { TrafficCountryRow } from "@/api/types";
import { tr } from "@/i18n/tr";
import { countryCodeTr } from "@/lib/countries";
import { sayi } from "@/lib/format";
import { CENTERS, LAND, WORLD } from "./worldDots";

const w = tr.hud.map.world;
const HUB = "tur";
const LABELS = 10;

export interface WorldPoint {
  code: string;
  clicks: number;
  prevClicks: number;
  share: number;
  projects: string[];
}

/** Kara noktalarını tek SVG yoluna çevirir (her nokta sıfır uzunlukta yuvarlak uçlu çizgi): binlerce `circle` yerine. */
export function landPath(): string {
  const bin = atob(LAND);
  const parts: string[] = [];
  for (let r = 0; r < WORLD.rows; r++) {
    const y = (r + 0.5) * WORLD.step;
    const off = r % 2 ? WORLD.step / 2 : 0;
    for (let c = 0; c < WORLD.cols; c++) {
      const i = r * WORLD.cols + c;
      if (bin.charCodeAt(i >> 3) & (1 << (i & 7))) parts.push(`M${((c + 0.25) * WORLD.step + off).toFixed(1)} ${y.toFixed(1)}h0`);
    }
  }
  return parts.join("");
}

/** GodUI'deki gibi ikinci dereceden Bezier: denetim noktası orta noktanın üstünde, yay yüksekliği uzaklığın %35'i. */
export function arcPath(a: readonly [number, number], b: readonly [number, number]): string {
  const dist = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const cx = (a[0] + b[0]) / 2;
  const cy = Math.min(a[1], b[1]) - dist * 0.35;
  return `M${a[0]} ${a[1]}Q${cx.toFixed(1)} ${cy.toFixed(1)} ${b[0]} ${b[1]}`;
}

/** API satırlarını harita noktalarına çevirir; proje süzgeci seçiliyse yalnız o projenin tıklamaları sayılır. */
export function toPoints(rows: TrafficCountryRow[], projectId: number | null): WorldPoint[] {
  const pts = rows
    .map((r) => {
      const own = projectId === null ? null : r.projects.find((p) => p.project_id === projectId);
      return {
        code: r.code,
        clicks: projectId === null ? r.clicks : own?.clicks ?? 0,
        prevClicks: projectId === null ? r.prev_clicks : 0,
        share: 0,
        projects: r.projects.map((p) => p.name),
      };
    })
    .filter((p) => p.clicks > 0)
    .sort((a, b) => b.clicks - a.clicks);
  const total = pts.reduce((a, p) => a + p.clicks, 0);
  for (const p of pts) p.share = total > 0 ? p.clicks / total : 0;
  return pts;
}

export interface LabelSpot { x: number; y: number; anchor: "start" | "end" }

/** Etiket yerleşimi: büyükten küçüğe, önce pimin sağına, çakışırsa soluna; ikisi de doluysa etiket çizilmez (pim ve
 * başlıktaki ipucu kalır). Kutular yaklaşık (tek aralıklı yazı: karakter başına ~0.6 em). */
export function placeLabels(items: { code: string; x: number; y: number; r: number; text: string }[], fs: number,
  blocked: { x: number; y: number; w: number; h: number }[] = []): Map<string, LabelSpot> {
  const boxes = [...blocked];
  const out = new Map<string, LabelSpot>();
  const hit = (b: { x: number; y: number; w: number; h: number }) =>
    boxes.some((o) => b.x < o.x + o.w && b.x + b.w > o.x && b.y < o.y + o.h && b.y + b.h > o.y);
  for (const it of items) {
    const w = it.text.length * fs * 0.6;
    const right = { x: it.x + it.r + 3, y: it.y - fs * 0.7, w, h: fs * 1.1 };
    const left = { x: it.x - it.r - 3 - w, y: right.y, w, h: right.h };
    if (!hit(right)) { boxes.push(right); out.set(it.code, { x: right.x, y: it.y + fs * 0.33, anchor: "start" }); }
    else if (!hit(left)) { boxes.push(left); out.set(it.code, { x: it.x - it.r - 3, y: it.y + fs * 0.33, anchor: "end" }); }
  }
  return out;
}

/** Kaydırma sınırı: harita çerçeveden dışarı kaçmasın (ölçek 1'de kayma yok). */
export function clampView(v: { scale: number; x: number; y: number }) {
  const mx = (WORLD.w / 2) * (1 - 1 / v.scale);
  const my = (WORLD.h / 2) * (1 - 1 / v.scale);
  return { scale: v.scale, x: Math.max(-mx, Math.min(mx, v.x)), y: Math.max(-my, Math.min(my, v.y)) };
}

export function WorldMap({ points, reduced, hovered, onHover }: {
  points: WorldPoint[];
  reduced: boolean;
  hovered: string | null;
  onHover: (code: string | null) => void;
}) {
  const land = useMemo(() => landPath(), []);
  const hub = CENTERS[HUB] ?? ([597.8, 112.9] as const);
  const placed = points.filter((p) => CENTERS[p.code]);
  const cycle = Math.max(4.6, 1.6 + placed.length * 0.3);

  const [view, setViewRaw] = useState({ scale: 1, x: 0, y: 0 });
  const setView = (f: (v: typeof view) => typeof view) => setViewRaw((v) => clampView(f(v)));
  const dragRef = useRef<{ x: number; y: number; ox: number; oy: number } | null>(null);
  const zoomBy = (f: number) => setView((v) => { const scale = Math.min(5, Math.max(1, v.scale * f)); return scale === 1 ? { scale, x: 0, y: 0 } : { ...v, scale }; });
  const reset = () => setViewRaw({ scale: 1, x: 0, y: 0 });
  // Tekerlek: React'in onWheel'i pasif (sayfa da kayar); yerel, pasif olmayan dinleyiciyle yalnız harita yakınlaşır.
  const svgRef = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const f = e.deltaY < 0 ? 1.15 : 1 / 1.15;
      // İmlecin altındaki harita noktası yerinde kalsın: p = c + s·(q − c + v) eşitliğinden yeni kaydırma.
      const rect = el.getBoundingClientRect();
      const px = ((e.clientX - rect.left) / rect.width) * WORLD.w;
      const py = ((e.clientY - rect.top) / rect.height) * WORLD.h;
      const cx = WORLD.w / 2;
      const cy = WORLD.h / 2;
      setViewRaw((v) => {
        const scale = Math.min(5, Math.max(1, v.scale * f));
        if (scale === 1) return { scale, x: 0, y: 0 };
        const qx = (px - cx) / v.scale + cx - v.x;
        const qy = (py - cy) / v.scale + cy - v.y;
        return clampView({ scale, x: (px - cx) / scale - qx + cx, y: (py - cy) / scale - qy + cy });
      });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const k = Math.sqrt(view.scale);
  const fs = 9 / k;
  const pinR = (share: number) => (1.8 + 5.5 * Math.sqrt(share)) / k;
  const labels = placeLabels(
    placed.slice(0, LABELS).map((p) => {
      const b = CENTERS[p.code]!;
      return { code: p.code, x: b[0], y: b[1], r: pinR(p.share), text: `${countryCodeTr(p.code)} · ${sayi(p.clicks)}` };
    }),
    fs,
    [{ x: hub[0] - 20 / k, y: hub[1] + 6 / k, w: 40 / k, h: 10 / k }],
  );

  return (
    <div className="hmap-wrap">
      <div className="hmap-zoom">
        <button type="button" className="hud-zoom-btn" title={tr.hud.zoomIn} aria-label={tr.hud.zoomIn} onClick={() => zoomBy(1.25)}><Plus className="size-3.5" /></button>
        <button type="button" className="hud-zoom-btn" title={tr.hud.zoomOut} aria-label={tr.hud.zoomOut} onClick={() => zoomBy(1 / 1.25)}><Minus className="size-3.5" /></button>
        <button type="button" className="hud-zoom-btn" title={tr.hud.resetView} aria-label={tr.hud.resetView} onClick={reset}><Crosshair className="size-3.5" /></button>
      </div>
      <svg
        className="hmap-svg hmap-world"
        viewBox={`0 0 ${WORLD.w} ${WORLD.h}`}
        role="img"
        aria-label={w.title}
        ref={svgRef}
        onPointerDown={(e) => {
          (e.currentTarget as Element).setPointerCapture(e.pointerId);
          dragRef.current = { x: e.clientX, y: e.clientY, ox: view.x, oy: view.y };
        }}
        onPointerMove={(e) => {
          const d = dragRef.current;
          if (!d) return;
          const k = WORLD.w / e.currentTarget.getBoundingClientRect().width;
          setView((v) => ({ ...v, x: d.ox + ((e.clientX - d.x) * k) / v.scale, y: d.oy + ((e.clientY - d.y) * k) / v.scale }));
        }}
        onPointerUp={() => { dragRef.current = null; }}
        onPointerLeave={() => { dragRef.current = null; }}
      >
        <defs>
          {placed.map((p) => {
            const b = CENTERS[p.code];
            if (p.code === HUB || !b) return null;
            return (
              <linearGradient key={p.code} id={`hmap-g-${p.code}`} gradientUnits="userSpaceOnUse" x1={hub[0]} y1={hub[1]} x2={b[0]} y2={b[1]}>
                <stop offset="0%" stopColor="var(--hud-teal)" stopOpacity={0} />
                <stop offset="12%" stopColor="var(--hud-teal)" stopOpacity={1} />
                <stop offset="88%" stopColor="var(--hud-teal)" stopOpacity={1} />
                <stop offset="100%" stopColor="var(--hud-teal)" stopOpacity={0} />
              </linearGradient>
            );
          })}
          <radialGradient id="hmap-hub-glow">
            <stop offset="0%" stopColor="var(--hud-amber)" stopOpacity={0.35} />
            <stop offset="100%" stopColor="var(--hud-amber)" stopOpacity={0} />
          </radialGradient>
        </defs>
        <g transform={`translate(${WORLD.w / 2} ${WORLD.h / 2}) scale(${view.scale}) translate(${-WORLD.w / 2 + view.x} ${-WORLD.h / 2 + view.y})`}>
          <path d={land} className="hmap-land" strokeWidth={2.1 / Math.sqrt(view.scale)} />

          {/* ışınlar: iz (hep soluk görünür) + açılan vuruş (merkezden ülkeye akar, döngüde yeniden çizilir) */}
          {placed.map((p, i) => {
            const b = CENTERS[p.code];
            if (p.code === HUB || !b) return null;
            const d = arcPath(hub, b);
            const width = (0.8 + 3.2 * Math.sqrt(p.share)) / Math.sqrt(view.scale);
            const dim = hovered !== null && hovered !== p.code;
            return (
              <g key={p.code} className="hmap-arc" data-dim={dim || undefined} data-hot={hovered === p.code || undefined}>
                <path d={d} className="hmap-arc-track" strokeWidth={width} />
                <path
                  d={d}
                  pathLength={1}
                  className={reduced ? "hmap-arc-beam" : "hmap-arc-beam hmap-arc-draw"}
                  stroke={`url(#hmap-g-${p.code})`}
                  strokeWidth={width}
                  style={reduced ? undefined : { animationDelay: `${(0.4 + i * 0.3).toFixed(2)}s`, animationDuration: `${cycle.toFixed(2)}s` }}
                />
              </g>
            );
          })}

          {/* merkez */}
          <g className="hmap-hub">
            <title>{w.hubTitle}</title>
            <circle cx={hub[0]} cy={hub[1]} r={18} fill="url(#hmap-hub-glow)" />
            {!reduced && <circle cx={hub[0]} cy={hub[1]} r={4} className="hmap-ripple hmap-ripple-hub" />}
            <circle cx={hub[0]} cy={hub[1]} r={3.6} className="hmap-hub-core" />
            <text x={hub[0]} y={hub[1] + 14 / k} textAnchor="middle" className="hmap-hub-label" fontSize={8 / k}>{w.hub}</text>
          </g>

          {/* ülke pimleri: öz daire hiç oynamaz, arkasında dalga halkası */}
          {placed.map((p, i) => {
            const b = CENTERS[p.code];
            if (!b) return null;
            const r = pinR(p.share);
            const spot = labels.get(p.code);
            const name = countryCodeTr(p.code);
            const title = w.pinTitle(name, sayi(p.clicks), (p.share * 100).toFixed(1));
            const dim = hovered !== null && hovered !== p.code;
            return (
              <g
                key={p.code}
                className="hmap-pin"
                data-dim={dim || undefined}
                data-hot={hovered === p.code || undefined}
                onPointerEnter={() => onHover(p.code)}
                onPointerLeave={() => onHover(null)}
              >
                <title>{p.projects.length ? `${title}\n${w.topProjects(p.projects.slice(0, 4).join(", "))}` : title}</title>
                <circle cx={b[0]} cy={b[1]} r={r + 6} className="hmap-pin-hit" />
                {!reduced && (
                  <circle cx={b[0]} cy={b[1]} r={r} className="hmap-ripple" style={{ animationDelay: `${((i * 0.37) % 1.8).toFixed(2)}s` }} />
                )}
                <circle cx={b[0]} cy={b[1]} r={r} className="hmap-pin-core" />
                {(spot || hovered === p.code) && (
                  <text x={spot ? spot.x : b[0] + r + 3} y={spot ? spot.y : b[1] + fs * 0.33} textAnchor={spot?.anchor ?? "start"}
                    className="hmap-pin-label" data-hot={hovered === p.code || undefined} fontSize={fs}>
                    {`${name} · ${sayi(p.clicks)}`}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
