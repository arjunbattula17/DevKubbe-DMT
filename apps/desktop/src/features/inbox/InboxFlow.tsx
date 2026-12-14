// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Gelen Mesajlar akış şeması (Faz 66): bağlı siteler → ışın → depo halkası.
 * Fikir magicui "Animated Beam" (çoklu girişten tek hedefe); kod bu proje için yazıldı, kütüphane yok.
 * Işın yalnız CSS (stroke-dashoffset), yollar ResizeObserver ile yeniden hesaplanır (her karede değil).
 * Renk ve sayılar yalnız ölçülmüş veriden: hatalı kaynak kırmızı ve akmaz, hiç okunmamış kaynak sarı (kural 6);
 * paket animasyonu yalnız bir sitenin mesaj sayısı gerçekten arttığında oynar. */
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { InboxOverview, InboxProject, InboxStatus } from "@/api/types";
import { tr } from "@/i18n/tr";
import { once, sayi } from "@/lib/format";
import { useMotion } from "@/lib/motion";
import { LOCALE } from "@/i18n/lang";

const t = tr.inbox;
const h = tr.inbox.hud;
const MAX_NODES = 7;

type NodeState = "ok" | "bad" | "warn";
const nodeState = (p: InboxProject): NodeState => (p.last_error ? "bad" : p.last_ok_at ? "ok" : "warn");

/** Halkadaki sıra ve renkler (CSS değişkenleri hud.css'te). */
export const STORE_ORDER: InboxStatus[] = ["yeni", "okundu", "yanitlandi", "kapandi", "spam"];

type Arrival = { key: string; id: number; n: number };

export function InboxFlow({ overview, projectId, onProject, status, onStatus }: {
  overview: InboxOverview;
  projectId: number | null;
  onProject: (id: number | null) => void;
  status: string;
  onStatus: (s: InboxStatus) => void;
}) {
  const { reduced } = useMotion();
  const projects = overview.projects;
  const connected = useMemo(() => projects.filter((p) => p.connected && p.enabled), [projects]);
  const shown = useMemo(
    () => [...connected].sort((a, b) => b.new_count - a.new_count || b.message_count - a.message_count || a.name.localeCompare(b.name, LOCALE)).slice(0, MAX_NODES),
    [connected],
  );

  // -- ışın yolları: düğümün sağ kenarından depo halkasının sol kenarına kübik eğri
  const wrap = useRef<HTMLDivElement>(null);
  const core = useRef<HTMLDivElement>(null);
  const nodes = useRef(new Map<number, HTMLElement>());
  const [paths, setPaths] = useState<Record<number, string>>({});
  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const calc = () => {
      const box = el.getBoundingClientRect();
      const c = core.current?.getBoundingClientRect();
      if (!c) return;
      const ex = c.left - box.left + 4;
      const ey = c.top - box.top + c.height / 2;
      const next: Record<number, string> = {};
      for (const [id, n] of nodes.current) {
        const r = n.getBoundingClientRect();
        const sx = r.right - box.left;
        const sy = r.top - box.top + r.height / 2;
        const mx = sx + (ex - sx) * 0.55;
        next[id] = `M ${sx.toFixed(1)} ${sy.toFixed(1)} C ${mx.toFixed(1)} ${sy.toFixed(1)}, ${mx.toFixed(1)} ${ey.toFixed(1)}, ${ex.toFixed(1)} ${ey.toFixed(1)}`;
      }
      setPaths(next);
    };
    // İlk ölçüm de gözlemciden gelir (observe hemen bir kez çağırır). Gözlemci yoksa (jsdom) ışın çizilmez.
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(calc);
    ro.observe(el);
    // Sayfa açılış animasyonu bitince Layout `resize` gönderir (animasyonda ölçü küçültülmüş kutudan gelir).
    window.addEventListener("resize", calc);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", calc);
    };
  }, [shown]);

  // -- gelen mesaj: bir sitenin mesaj sayısı arttıysa o ışında paket akar, depo atar
  const prev = useRef<Map<number, number> | null>(null);
  const [arrivals, setArrivals] = useState<Arrival[]>([]);
  useEffect(() => {
    const before = prev.current;
    prev.current = new Map(projects.map((p) => [p.id, p.message_count]));
    if (!before) return;
    const fresh = projects
      .filter((p) => before.has(p.id) && (before.get(p.id) ?? 0) < p.message_count)
      .map((p) => ({ key: `${p.id}:${p.message_count}`, id: p.id, n: p.message_count - (before.get(p.id) ?? 0) }));
    if (fresh.length === 0) return;
    const keys = new Set(fresh.map((f) => f.key));
    const raf = requestAnimationFrame(() => setArrivals((a) => [...a, ...fresh]));
    window.setTimeout(() => setArrivals((a) => a.filter((x) => !keys.has(x.key))), 2000);
    return () => cancelAnimationFrame(raf);
  }, [projects]);
  const lastArrival = arrivals.at(-1);
  const arrivedTotal = arrivals.reduce((s, a) => s + a.n, 0);

  return (
    <section className="hud-panel hud-flow-panel" aria-label={h.flow}>
      <h2 className="hud-h2">
        <span>{h.flow}</span>
        <small>
          {h.flowSub}
          {" · "}
          {h.connected} <b className="hud-mono">{t.stats.connectedValue(connected.length, projects.length)}</b>
        </small>
      </h2>
      <div ref={wrap} className="hud-flow">
        <svg className="hud-flow-svg" aria-hidden>
          {shown.map((p, i) => {
            const d = paths[p.id];
            if (!d) return null;
            const st = nodeState(p);
            return (
              <g key={p.id} data-state={st} data-dim={projectId !== null && projectId !== p.id}>
                <path d={d} className="hud-beam-base" />
                {st !== "bad" && <path d={d} pathLength={100} className="hud-beam" style={{ animationDelay: `${(i * 0.37).toFixed(2)}s` }} />}
              </g>
            );
          })}
          {!reduced &&
            arrivals.map((a) =>
              paths[a.id] ? (
                <circle key={a.key} r={4} className="hud-packet">
                  <animateMotion dur="1.1s" path={paths[a.id]} fill="freeze" calcMode="spline" keyTimes="0;1" keySplines="0.45 0 0.2 1" />
                </circle>
              ) : null,
            )}
        </svg>

        <ul className="hud-flow-nodes">
          {shown.length === 0 && <li className="hud-empty">{h.noSources}</li>}
          {shown.map((p) => {
            const st = nodeState(p);
            return (
              <li key={p.id}>
                <button
                  type="button"
                  ref={(el) => {
                    if (el) nodes.current.set(p.id, el);
                    else nodes.current.delete(p.id);
                  }}
                  className="hud-flow-node"
                  data-state={st}
                  aria-pressed={projectId === p.id}
                  title={`${h.nodeState[st]}${p.last_error ? `: ${p.last_error}` : ""} · ${once(p.last_run_at)}`}
                  onClick={() => onProject(projectId === p.id ? null : p.id)}
                >
                  <i className="hud-flow-dot" aria-hidden />
                  <span className="hud-flow-name">{p.name}</span>
                  {p.new_count > 0 ? <em>{h.nodeNew(p.new_count)}</em> : <small>{h.nodeTotal(p.message_count)}</small>}
                </button>
              </li>
            );
          })}
          {connected.length > shown.length && <li className="hud-page-note">{h.moreSources(connected.length - shown.length)}</li>}
        </ul>

        <div className="hud-flow-store">
          <div ref={core} className="hud-store-core">
            <StoreRing counts={overview.counts} />
            {lastArrival && !reduced && <span key={lastArrival.key} className="hud-store-pulse" aria-hidden />}
            {lastArrival && <span key={`n-${lastArrival.key}`} className="hud-store-arrived hud-mono" role="status">{h.arrived(arrivedTotal)}</span>}
          </div>
          <StoreLegend counts={overview.counts} status={status} onStatus={onStatus} />
        </div>
      </div>
    </section>
  );
}

/** Depo halkası: dış halka durum dağılımı (gerçek sayılar), içte "işlendi" oranına kadar dolan dalgalı sıvı. */
function StoreRing({ counts }: { counts: InboxOverview["counts"] }) {
  const clip = `hud-store-${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const by = counts.by_status;
  const total = counts.total;
  const R = 44;
  const C = 2 * Math.PI * R;
  let acc = 0;
  const segments = by && total > 0
    ? STORE_ORDER.map((s) => {
        const len = (by[s] / total) * C;
        const seg = { s, len, off: acc };
        acc += len;
        return seg;
      }).filter((x) => x.len > 0)
    : [];
  // İşlenme oranı yalnız dağılım biliniyorsa; bilinmiyorsa sıvı yok (uydurma oran çizilmez).
  const ratio = by && total > 0 ? (by.yanitlandi + by.kapandi) / total : null;
  const level = ratio === null ? 94 : 93 - ratio * 66;
  return (
    <>
      <svg viewBox="0 0 120 120" className="hud-store-svg" aria-hidden>
        <defs>
          <clipPath id={clip}>
            <circle cx={60} cy={60} r={33} />
          </clipPath>
        </defs>
        <g className="hud-store-spin">
          <circle cx={60} cy={60} r={56} className="hud-store-ticks" />
        </g>
        <circle cx={60} cy={60} r={R} className="hud-store-track" />
        {segments.map((seg) => (
          <circle
            key={seg.s}
            cx={60}
            cy={60}
            r={R}
            className="hud-store-seg"
            data-status={seg.s}
            strokeDasharray={`${Math.max(seg.len - 1.2, 0.6).toFixed(2)} ${C.toFixed(2)}`}
            strokeDashoffset={(-seg.off).toFixed(2)}
            transform="rotate(-90 60 60)"
          />
        ))}
        <circle cx={60} cy={60} r={34} className="hud-store-inner" />
        {ratio !== null && (
          <g clipPath={`url(#${clip})`}>
            <g style={{ transform: `translateY(${level.toFixed(1)}px)` }} className="hud-store-level">
              <path className="hud-store-wave" d="M -60 0 Q -52.5 -3 -45 0 T -30 0 T -15 0 T 0 0 T 15 0 T 30 0 T 45 0 T 60 0 T 75 0 T 90 0 T 105 0 T 120 0 T 135 0 T 150 0 T 165 0 T 180 0 V 120 H -60 Z" />
            </g>
          </g>
        )}
      </svg>
      <div className="hud-store-center">
        <b className="hud-mono">{sayi(total)}</b>
        <span>{h.stored}</span>
        {ratio !== null && <small className="hud-mono" title={h.processedHint}>{h.processed(Math.round(ratio * 100))}</small>}
      </div>
    </>
  );
}

/** Lejant: durum sayıları; "Okundu" dışındakiler süzgeç düğmesi (durum süzgecinde "okundu" seçeneği yok). */
function StoreLegend({ counts, status, onStatus }: { counts: InboxOverview["counts"]; status: string; onStatus: (s: InboxStatus) => void }) {
  const by = counts.by_status;
  if (!by) return <p className="hud-page-note">{h.noBreakdown}</p>;
  return (
    <ul className="hud-store-legend">
      {STORE_ORDER.map((s) => (
        <li key={s} data-status={s}>
          {s === "okundu" ? (
            <span className="hud-store-key">
              <i aria-hidden />
              {t.statusLabels[s]}
              <b className="hud-mono">{sayi(by[s])}</b>
            </span>
          ) : (
            <button type="button" className="hud-store-key" aria-pressed={status === s} onClick={() => onStatus(s)}>
              <i aria-hidden />
              {t.statusLabels[s]}
              <b className="hud-mono">{sayi(by[s])}</b>
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}
