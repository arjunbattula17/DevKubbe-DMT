// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ana sayfa "Proje Haritası" (Faz 68b): ziyaretçi haritasının (WorldMap) görsel dili, ülkeler yerine projeler. Her
 * proje noktalı ızgarada bir kara parçası, alanı tıklamayla orantılı (`projectIslands`); trafik ortadaki tek kaynaktan
 * çıkar, her projeye tıklama payı kalınlığında eğri ışınla akar. Kaynak halkası motor paylarını gösterir. Ölçülmeyen ya
 * da tıklaması 0 olan projeye ışın çizilmez, adası soluk kalır (kural 6). Azaltılmış harekette ışınlar çizili durur,
 * dalga halkası yoktur. */
import { Crosshair, Minus, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { TrafficEngine } from "@/api/types";
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";
import { engineTotals, flowShare, type MapCell } from "./mapModel";
import { islandDots, layoutIslands, placeIslandLabels } from "./projectIslands";
import { arcPath, clampView } from "./WorldMap";
import { WORLD } from "./worldDots";

const h = tr.hud.map;
const p = tr.hud.map.projects;
const BOX = { w: WORLD.w, h: WORLD.h };
const HUB = { x: WORLD.w / 2, y: WORLD.h / 2 } as const;
const ENGINE_COLOR: Record<TrafficEngine, string> = { google: "#8f7dff", bing: "#ffb020", yandex: "#ff6fae" };
const ENGINES: readonly TrafficEngine[] = ["google", "bing", "yandex"];

/** Kaynak halkası: motor payları dilim olarak (yalnız ölçülmüş tıklama). */
function HubRing({ totals, r }: { totals: Record<TrafficEngine, number>; r: number }) {
  const sum = ENGINES.reduce((a, e) => a + totals[e], 0);
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <g transform={`rotate(-90 ${HUB.x} ${HUB.y})`}>
      <circle cx={HUB.x} cy={HUB.y} r={r} fill="none" stroke="rgb(255 255 255 / 0.12)" strokeWidth={1.6} />
      {sum > 0 && ENGINES.map((e) => {
        const len = (totals[e] / sum) * c;
        if (len <= 0) return null;
        const seg = (
          <circle key={e} cx={HUB.x} cy={HUB.y} r={r} fill="none" stroke={ENGINE_COLOR[e]} strokeWidth={1.6}
            strokeDasharray={`${Math.max(0, len - 0.8)} ${c}`} strokeDashoffset={-offset} />
        );
        offset += len;
        return seg;
      })}
    </g>
  );
}

export function ProjectWorld({ cells, engine, reduced, hovered, onHover, onOpen }: {
  cells: MapCell[];
  engine: TrafficEngine | "all";
  reduced: boolean;
  hovered: string | null;
  onHover: (key: string | null) => void;
  onOpen: (projectId: number) => void;
}) {
  const islands = useMemo(() => layoutIslands(cells.map((c) => ({ key: c.key, area: c.area })), BOX, HUB), [cells]);
  const dots = useMemo(() => islandDots(islands, BOX, WORLD.step), [islands]);
  const byKey = useMemo(() => new Map(islands.map((i) => [i.key, i])), [islands]);
  const shares = useMemo(() => flowShare(cells), [cells]);
  const totals = useMemo(() => {
    const t = engineTotals(cells);
    if (engine !== "all") for (const e of ENGINES) if (e !== engine) t[e] = 0;
    return t;
  }, [cells, engine]);
  const totalClicks = cells.reduce((a, c) => a + (c.clicks ?? 0), 0);
  const flows = cells.filter((c) => (shares.get(c.key) ?? 0) > 0 && byKey.has(c.key));
  const cycle = Math.max(4.6, 1.6 + flows.length * 0.3);

  // Yakınlaştırma/kaydırma: WorldMap ile aynı davranış (imlece doğru, çerçeve dışına kaçmaz).
  const [view, setViewRaw] = useState({ scale: 1, x: 0, y: 0 });
  const setView = (f: (v: typeof view) => typeof view) => setViewRaw((v) => clampView(f(v)));
  const dragRef = useRef<{ x: number; y: number; ox: number; oy: number; moved: boolean } | null>(null);
  const zoomBy = (f: number) => setView((v) => { const scale = Math.min(5, Math.max(1, v.scale * f)); return scale === 1 ? { scale, x: 0, y: 0 } : { ...v, scale }; });
  const reset = () => setViewRaw({ scale: 1, x: 0, y: 0 });
  const svgRef = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const f = e.deltaY < 0 ? 1.15 : 1 / 1.15;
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

  if (!cells.length) return <p className="hud-empty">{h.noProjects}</p>;

  const k = Math.sqrt(view.scale);
  const hub: readonly [number, number] = [HUB.x, HUB.y];
  const fontOf = (r: number) => Math.max(7, Math.min(15, r / 4.2)) / k;
  const outsideText = (c: MapCell) => `${c.name} · ${c.measured ? sayi(c.clicks ?? 0) : tr.common.dash}`;
  const labels = placeIslandLabels(
    cells.flatMap((c) => {
      const isl = byKey.get(c.key);
      return isl ? [{ key: c.key, cx: isl.cx, cy: isl.cy, r: isl.r, nameLen: c.name.length, fs: fontOf(isl.r), outsideLen: outsideText(c).length }] : [];
    }),
    [{ x: HUB.x - 40 / k, y: HUB.y + 12 / k, w: 80 / k, h: 22 / k }],
  );
  const open = (projectId: number) => { if (!dragRef.current?.moved) onOpen(projectId); };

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
        aria-label={p.title}
        ref={svgRef}
        onPointerDown={(e) => {
          dragRef.current = { x: e.clientX, y: e.clientY, ox: view.x, oy: view.y, moved: false };
        }}
        onPointerMove={(e) => {
          const d = dragRef.current;
          if (!d) return;
          if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 4) return;
          if (!d.moved) { d.moved = true; (e.currentTarget as Element).setPointerCapture(e.pointerId); }
          const kk = WORLD.w / e.currentTarget.getBoundingClientRect().width;
          setView((v) => ({ ...v, x: d.ox + ((e.clientX - d.x) * kk) / v.scale, y: d.oy + ((e.clientY - d.y) * kk) / v.scale }));
        }}
        onPointerUp={() => { setTimeout(() => { dragRef.current = null; }, 0); }}
        onPointerLeave={() => { dragRef.current = null; }}
      >
        <defs>
          {flows.map((c) => {
            const b = byKey.get(c.key)!;
            return (
              <linearGradient key={c.key} id={`hmap-pg-${c.projectId}`} gradientUnits="userSpaceOnUse" x1={HUB.x} y1={HUB.y} x2={b.cx} y2={b.cy}>
                <stop offset="0%" stopColor="var(--hud-teal)" stopOpacity={0} />
                <stop offset="12%" stopColor="var(--hud-teal)" stopOpacity={1} />
                <stop offset="88%" stopColor="var(--hud-teal)" stopOpacity={1} />
                <stop offset="100%" stopColor="var(--hud-teal)" stopOpacity={0} />
              </linearGradient>
            );
          })}
          <radialGradient id="hmap-phub-glow">
            <stop offset="0%" stopColor="var(--hud-amber)" stopOpacity={0.35} />
            <stop offset="100%" stopColor="var(--hud-amber)" stopOpacity={0} />
          </radialGradient>
        </defs>
        <g transform={`translate(${WORLD.w / 2} ${WORLD.h / 2}) scale(${view.scale}) translate(${-WORLD.w / 2 + view.x} ${-WORLD.h / 2 + view.y})`}>
          {/* deniz: aynı ızgaranın adaya düşmeyen noktaları, çok soluk */}
          <path d={dots.sea} className="hmap-sea" strokeWidth={2.1 / k} />

          {/* proje kara parçaları */}
          {cells.map((c) => {
            const d = dots.byKey.get(c.key);
            const isl = byKey.get(c.key);
            if (!d || !isl) return null;
            const share = shares.get(c.key) ?? 0;
            const title = [
              c.measured ? p.islandTitle(c.name, sayi(c.clicks ?? 0), (share * 100).toFixed(1)) : `${c.name} · ${h.notMeasured}`,
              c.siteDown ? h.siteDown : null,
              c.deployFailed ? h.deployFailed : c.deploying ? h.deploying : null,
              c.pushWaiting ? h.pushWaiting : null,
            ].filter(Boolean).join("\n");
            return (
              <g
                key={c.key}
                className="hmap-island"
                data-tone={c.tone}
                data-dim={(hovered !== null && hovered !== c.key) || undefined}
                data-hot={hovered === c.key || undefined}
                tabIndex={0}
                role="button"
                aria-label={title}
                onPointerEnter={() => onHover(c.key)}
                onPointerLeave={() => onHover(null)}
                onFocus={() => onHover(c.key)}
                onBlur={() => onHover(null)}
                onClick={() => open(c.projectId)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") onOpen(c.projectId); }}
              >
                <title>{title}</title>
                {/* tek noktalık küçük ada da fareyle yakalanabilsin */}
                <circle cx={isl.cx} cy={isl.cy} r={Math.max(isl.r, 7 / k)} className="hmap-pin-hit" />
                <path d={d.d} className="hmap-island-dots" strokeWidth={2.3 / k} />
              </g>
            );
          })}

          {/* ışınlar: tek kaynak → proje (iz + akan vuruş, WorldMap ile aynı) */}
          {flows.map((c, i) => {
            const b = byKey.get(c.key)!;
            const share = shares.get(c.key)!;
            const d = arcPath(hub, [b.cx, b.cy]);
            const width = (0.8 + 7 * share) / k;
            return (
              <g key={c.key} className="hmap-arc" data-dim={(hovered !== null && hovered !== c.key) || undefined} data-hot={hovered === c.key || undefined}>
                <path d={d} className="hmap-arc-track" strokeWidth={width} />
                <path
                  d={d}
                  pathLength={1}
                  className={reduced ? "hmap-arc-beam" : "hmap-arc-beam hmap-arc-draw"}
                  stroke={`url(#hmap-pg-${c.projectId})`}
                  strokeWidth={width}
                  style={reduced ? undefined : { animationDelay: `${(0.4 + i * 0.3).toFixed(2)}s`, animationDuration: `${cycle.toFixed(2)}s` }}
                />
              </g>
            );
          })}

          {/* başkent pimi + ad (adanın üstünde), tıklama altında */}
          {cells.map((c, i) => {
            const isl = byKey.get(c.key);
            if (!isl) return null;
            const share = shares.get(c.key) ?? 0;
            const pinR = (1.6 + 4 * Math.sqrt(share)) / k;
            const fs = fontOf(isl.r);
            const spot = labels.get(c.key);
            const hot = hovered === c.key;
            const value = c.measured ? `${sayi(c.clicks ?? 0)} ${c.trend === "up" ? "▲" : c.trend === "down" ? "▼" : "■"}` : tr.common.dash;
            return (
              <g key={c.key} className="hmap-pin hmap-ppin" data-tone={c.tone} data-dim={(hovered !== null && !hot) || undefined} data-hot={hot || undefined}>
                {!reduced && c.measured && share > 0 && (
                  <circle cx={isl.cx} cy={isl.cy} r={pinR} className="hmap-ripple" style={{ animationDelay: `${((i * 0.37) % 1.8).toFixed(2)}s` }} />
                )}
                <circle cx={isl.cx} cy={isl.cy} r={pinR} className="hmap-pin-core" />
                {spot?.mode === "inside" ? (
                  <>
                    <text x={isl.cx} y={isl.cy - pinR - fs * 0.5} textAnchor="middle" className="hmap-pin-label hmap-island-name" data-hot={hot || undefined} fontSize={fs}>{c.name}</text>
                    <text x={isl.cx} y={isl.cy + pinR + fs * 1.05} textAnchor="middle" className="hmap-pin-label hmap-island-value" fontSize={fs * 0.8}>{value}</text>
                  </>
                ) : spot?.mode === "outside" ? (
                  <text x={spot.x} y={spot.y} textAnchor={spot.anchor} className="hmap-pin-label" data-hot={hot || undefined} fontSize={fs}>
                    {outsideText(c)}
                  </text>
                ) : null}
                {(c.deploying || c.deployFailed || c.pushWaiting) && (
                  <circle cx={isl.cx + isl.r * 0.62} cy={isl.cy - isl.r * 0.62} r={3 / k}
                    className={c.deployFailed ? "hmap-badge-bad" : c.deploying ? "hmap-badge-deploy" : "hmap-badge-push"} />
                )}
              </g>
            );
          })}

          {/* tek kaynak */}
          <g className="hmap-hub">
            <title>{p.hubTitle}</title>
            <circle cx={HUB.x} cy={HUB.y} r={22} fill="url(#hmap-phub-glow)" />
            <HubRing totals={totals} r={9} />
            {!reduced && <circle cx={HUB.x} cy={HUB.y} r={4} className="hmap-ripple hmap-ripple-hub" />}
            <circle cx={HUB.x} cy={HUB.y} r={4} className="hmap-hub-core" />
            <text x={HUB.x} y={HUB.y + 21 / k} textAnchor="middle" className="hmap-hub-label" fontSize={7.5 / k}>
              {engine === "all" ? p.hub : p.hubEngine(tr.traffic.engines[engine])}
            </text>
            <text x={HUB.x} y={HUB.y + 31 / k} textAnchor="middle" className="hmap-pin-label" fontSize={8 / k}>{p.hubTotal(sayi(totalClicks))}</text>
          </g>
        </g>
      </svg>
    </div>
  );
}
