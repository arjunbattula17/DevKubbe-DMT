// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik sayfasının Performans dışındaki sekmelerinin HUD parçaları (Faz 66 dili; yalnız görünüm, veri ve davranış aynı).
 * - `IndexFunnel` (Dizin): sayfa → denetlendi → dizinde hunisi; resmî sitemap sayısı varsa o, yoksa bilinen adresler.
 *   Denetlenmeyen pay "dizinde değil" sayılmaz, ayrı sızıntı olarak yazılır (kural 6). Veri yoksa çizilmez.
 * - `QuotaBar` (Dizin > gönderim): bugünkü hak kullanımının şeridi (sayı yanında yazılı; yalnız görsel).
 * - `EventPulse` (Bildirimler): son 14 günün bildirim sayısı, önem derecesine göre yığılı sütunlar; bildirim yoksa düz çizgi.
 * - `ArrivalClock` (Veri gelişi): 24 saatlik şerit üzerinde gerçek geliş anları (Türkiye saati), olağan aralık bandı ve
 *   şu anın çizgisi. Kayıt yoksa çizilmez.
 * Fikir: indeks kapsama hunileri, olay yoğunluk ısı şeritleri ve "ne zaman geliyor" zaman çizelgeleri; kod bu proje
 * için yazıldı. Stiller `traffic-hud.css` (`trf-` öneki). */
import type { CSSProperties } from "react";
import type { TrafficArrival, TrafficEngine, TrafficEvent, TrafficIndexOverview } from "@/api/types";
import { kacGunOnce, sayi, tarih } from "@/lib/format";
import { ENGINE_COLOR, fmt, t } from "./shared";
import { LOCALE, TIME_ZONE } from "@/i18n/lang";

const h = t.hud;

// ---- Dizin hunisi ------------------------------------------------------------------------------------------------

interface FunnelCounts { total: number; inspected: number; indexed: number; notIndexed: number; unknown: number }

export function funnelCounts(d: TrafficIndexOverview): { scope: "sitemap" | "known"; c: FunnelCounts } | null {
  if (!d.engines.includes("google")) return null;
  const sm = d.sitemap_totals ?? null;
  if (sm && sm.inspected > 0) {
    return { scope: "sitemap", c: { total: sm.total, inspected: sm.inspected, indexed: sm.indexed, unknown: sm.unknown, notIndexed: Math.max(0, sm.inspected - sm.indexed - sm.unknown) } };
  }
  const x = d.totals;
  if (x.total > 0 && x.inspected > 0) {
    return { scope: "known", c: { total: x.total, inspected: x.inspected, indexed: x.indexed, unknown: x.unknown, notIndexed: x.not_indexed } };
  }
  return null;
}

export function IndexFunnel({ d }: { d: TrafficIndexOverview }) {
  const f = funnelCounts(d);
  if (!f) return null;
  const { c } = f;
  const fh = h.funnel;
  const share = (v: number) => fmt.pct(c.total ? v / c.total : 0);
  const stages = [
    { key: "total", label: fh.stage.total, value: c.total },
    { key: "inspected", label: fh.stage.inspected, value: c.inspected },
    { key: "indexed", label: fh.stage.indexed, value: c.indexed },
  ] as const;
  const leaks = [
    { key: "pending", label: fh.leak.pending, value: c.total - c.inspected, after: 0 },
    { key: "not", label: fh.leak.not, value: c.notIndexed, after: 1 },
    { key: "unknown", label: fh.leak.unknown, value: c.unknown, after: 1 },
  ];
  const texts = stages.map((s) => fh.stageValue(s.label, sayi(s.value), share(s.value)));
  return (
    <section className="trf-funnel hud-panel" aria-label={fh.label(texts.join(", "))}>
      <header className="trf-flow-head">
        <span className="trf-flow-title">{fh.title}</span>
        <span className="trf-flow-hint">{f.scope === "sitemap" ? fh.hintSitemap : fh.hintKnown}</span>
      </header>
      <ol className="trf-funnel-stages">
        {stages.map((s, i) => (
          <li key={s.key} className="trf-funnel-stage" data-stage={s.key} style={{ animationDelay: `${i * 90}ms` }}>
            <span className="trf-funnel-bar" aria-hidden>
              <i style={{ width: `${Math.max(c.total ? (s.value / c.total) * 100 : 0, s.value > 0 ? 1.5 : 0)}%` }} />
            </span>
            <span className="trf-funnel-text">{texts[i]}</span>
            <span className="trf-funnel-leaks">
              {leaks.filter((l) => l.after === i && l.value > 0).map((l) => (
                <span key={l.key} className="trf-funnel-leak" data-leak={l.key}>{fh.leakValue(l.label, sayi(l.value))}</span>
              ))}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Günlük hak kullanımı şeridi: sayı yanında yazılı, bu yalnız görsel tekrar. */
export function QuotaBar({ used, limit }: { used: number; limit: number }) {
  if (!limit) return null;
  const k = Math.min(1, used / limit);
  return (
    <span className="trf-quota" data-full={k >= 1} title={h.quota(sayi(used), sayi(limit))} aria-hidden>
      <i style={{ width: `${k * 100}%` }} />
    </span>
  );
}

// ---- Bildirim nabzı ----------------------------------------------------------------------------------------------

type Sev = "bad" | "warn" | "ok";
const sevOf = (s: TrafficEvent["severity"]): Sev => (s === "error" || s === "critical" ? "bad" : s === "warning" ? "warn" : "ok");
export const PULSE_DAYS = 14;

/** Son 14 Türkiye gününün bildirim sayısı (en eski solda); daha eski bildirim sayılmaz. */
export function pulseBuckets(events: TrafficEvent[], now: Date = new Date()): { bad: number; warn: number; ok: number; ts: string | null }[] {
  const out = Array.from({ length: PULSE_DAYS }, () => ({ bad: 0, warn: 0, ok: 0, ts: null as string | null }));
  for (const e of events) {
    const ago = kacGunOnce(e.ts, now);
    if (ago === null || ago < 0 || ago >= PULSE_DAYS) continue;
    const b = out[PULSE_DAYS - 1 - ago];
    if (!b) continue;
    b[sevOf(e.severity)] += 1;
    b.ts ??= e.ts;
  }
  return out;
}

export function EventPulse({ events, now }: { events: TrafficEvent[]; now?: Date }) {
  const p = h.pulse;
  const buckets = pulseBuckets(events, now);
  const total = buckets.reduce((a, b) => a + b.bad + b.warn + b.ok, 0);
  const unread = events.filter((e) => !e.read_at).length;
  const max = Math.max(1, ...buckets.map((b) => b.bad + b.warn + b.ok));
  return (
    <div className="trf-pulse" data-empty={total === 0}>
      <div className="trf-pulse-head">
        <span className="trf-ticker-title">{p.title}</span>
        <span className="trf-pulse-caption">{p.caption(PULSE_DAYS, total, unread)}</span>
      </div>
      <div className="trf-pulse-cols" aria-hidden>
        {buckets.map((b, i) => {
          const n = b.bad + b.warn + b.ok;
          return (
            <span key={i} className="trf-pulse-col" title={b.ts ? p.day(tarih(b.ts), n) : undefined} style={{ animationDelay: `${i * 25}ms` }}>
              {n > 0 && (
                <span className="trf-pulse-stack" style={{ height: `${Math.max(10, (n / max) * 100)}%` }}>
                  {(["bad", "warn", "ok"] as const).map((s) => (b[s] > 0 ? <i key={s} data-s={s} style={{ flexGrow: b[s] }} /> : null))}
                </span>
              )}
            </span>
          );
        })}
      </div>
      <div className="trf-pulse-axis" aria-hidden>
        <span>{p.axisStart(PULSE_DAYS - 1)}</span>
        <span className="trf-pulse-legend">
          {(["bad", "warn", "ok"] as const).map((s) => <span key={s} data-s={s}><i />{p.legend[s]}</span>)}
        </span>
        <span>{p.axisEnd}</span>
      </div>
    </div>
  );
}

// ---- Veri geliş saati --------------------------------------------------------------------------------------------

const hm = new Intl.DateTimeFormat(LOCALE, { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: TIME_ZONE });

/** Türkiye saatine göre günün dakikası (0–1439); geçersizse null. */
export function minuteOfDay(iso: string | Date): number | null {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  if (Number.isNaN(d.getTime())) return null;
  const parts = hm.formatToParts(d);
  const v = Number(parts.find((x) => x.type === "hour")?.value) * 60 + Number(parts.find((x) => x.type === "minute")?.value);
  return Number.isNaN(v) ? null : v % 1440;
}

/** Olağan geliş aralığı: noktalar arasındaki en büyük boşluğun tümleyeni (gelisAraligi ile aynı yöntem). */
export function arrivalBand(mins: number[]): { start: number; end: number } | null {
  const d = [...mins].sort((a, b) => a - b);
  const first = d[0];
  if (first === undefined) return null;
  let gap = -1;
  let start = first;
  let end = d[d.length - 1] ?? first;
  d.forEach((x, i) => {
    const next = d[i + 1] ?? first + 1440;
    if (next - x > gap) {
      gap = next - x;
      end = x;
      start = next % 1440;
    }
  });
  return { start, end };
}

const pctOfDay = (m: number) => `${(m / 1440) * 100}%`;
const hhmm = (m: number) => `${String(Math.floor(m / 60) % 24).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;

export function ArrivalClock({ items, engines, now = new Date() }: { items: TrafficArrival[]; engines: TrafficEngine[]; now?: Date }) {
  const c = h.clock;
  const rows = engines.flatMap((e) => {
    const list = items.filter((x) => x.engine === e);
    const mins = list.map((x) => minuteOfDay(x.detected_at));
    const valid = mins.filter((m): m is number => m !== null);
    if (valid.length === 0) return [];
    // En yeni en parlak: liste en yeni önce gelir.
    const dots = mins.flatMap((m, i) => (m === null ? [] : [{ id: list[i]?.id ?? i, m, fresh: 1 - i / Math.max(1, list.length) }]));
    return [{ engine: e, dots, band: arrivalBand(valid) }];
  });
  if (rows.length === 0) return null;
  const nowMin = minuteOfDay(now);
  return (
    <section className="trf-clock hud-panel">
      <header className="trf-flow-head">
        <span className="trf-flow-title">{c.title}</span>
        <span className="trf-flow-hint">{c.hint}</span>
      </header>
      <div className="trf-clock-rows">
        {rows.map((r) => {
          const b = r.band;
          const wraps = b ? b.end < b.start : false;
          const range = b ? `${hhmm(b.start)} – ${hhmm(b.end)}` : "";
          return (
            <div key={r.engine} className="trf-clock-row" style={{ "--eng": ENGINE_COLOR[r.engine] } as CSSProperties}>
              <span className="trf-clock-engine">{c.engine(t.engines[r.engine], r.dots.length)}</span>
              <span className="trf-clock-track" role="img" aria-label={c.label(t.engines[r.engine], range)}>
                {b && !wraps && <i className="trf-clock-band" style={{ left: pctOfDay(b.start), width: pctOfDay(Math.max(b.end - b.start, 6)) }} />}
                {b && wraps && (
                  <>
                    <i className="trf-clock-band" style={{ left: pctOfDay(b.start), width: pctOfDay(1440 - b.start) }} />
                    <i className="trf-clock-band" style={{ left: 0, width: pctOfDay(b.end) }} />
                  </>
                )}
                {r.dots.map((d, i) => (
                  <i key={d.id} className="trf-clock-dot" style={{ left: pctOfDay(d.m), opacity: 0.3 + 0.7 * d.fresh, animationDelay: `${Math.min(i, 20) * 30}ms` }} />
                ))}
                {nowMin !== null && <i className="trf-clock-now" style={{ left: pctOfDay(nowMin) }} title={c.now} />}
              </span>
            </div>
          );
        })}
      </div>
      <div className="trf-clock-scale" aria-hidden>
        {[0, 6, 12, 18, 24].map((x) => <span key={x}>{`${String(x).padStart(2, "0")}:00`}</span>)}
      </div>
    </section>
  );
}
