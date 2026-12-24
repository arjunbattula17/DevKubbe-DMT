// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndeksleme sayfasının HUD parçaları (Faz 66 tasarım dili; yalnız görünüm, veri ve davranış aynı).
 * - `IndexFunnel`: dizine giriş hunisi. Sitemap'teki sayfalar → (denetlenen | bekleyen) → (dizinde | dizinde değil).
 *   Blok yükseklikleri gerçek sayılarla orantılı; denetim yoksa huni çizilmez, sakin bir boş durum kalır (kural 6).
 *   Akan ışın yalnız sayısı olan bantta; bekleyen bant henüz Google'a sorulmadığı için durağan ve kesiklidir.
 * - `QuotaGauge`: Google'ın günlük istek hakkı yay göstergesi. Her dilim bir istek: DevKubbe'nin ve gsc-panel'in
 *   kullandığı, kalan; Google "kota" dediyse kalan dilimler kırmızı taralı (kalan tahmini kullanılamıyor). Yanında
 *   gönderim sırası lambası ve onay bekleyen partiler. Yalnız `/api/indexing/quota` ve parti listesinin sayıları.
 * Fikir: Search Console "Sayfa dizine ekleme" kapsam raporu ve tarama bütçesi/indeks hunisi panoları; kod bu proje
 * için yazıldı. Stiller `indexing-hud.css` (`idx-` öneki). */
import type { IndexingGoogleQuota } from "@/api/types";
import { tr } from "@/i18n/tr";
import { sayi, yuzde } from "@/lib/format";

const h = tr.indexing.hud;

export type FunnelCounts = { indexed: number; notIndexed: number; unknown: number; pending: number; total: number };

const W = 1000;
const H = 210;
const CY = H / 2;
const MAX_H = 170;
const BAR = 26;
const GAP = 10;
const AX = 40;
const BX = 450;
const CX = 860;

type Seg = { y: number; h: number };

/** Kaynak bölütün sağ kenarından hedef bölütün sol kenarına eğri bant. */
function band(x0: number, a: Seg, x1: number, b: Seg): string {
  const m = (x0 + x1) / 2;
  return `M ${x0} ${a.y} C ${m} ${a.y}, ${m} ${b.y}, ${x1} ${b.y} L ${x1} ${b.y + b.h} C ${m} ${b.y + b.h}, ${m} ${a.y + a.h}, ${x0} ${a.y + a.h} Z`;
}

/** Bandın ortasından geçen çizgi (akan ışın için). */
function spine(x0: number, a: Seg, x1: number, b: Seg): string {
  const m = (x0 + x1) / 2;
  const ya = a.y + a.h / 2;
  const yb = b.y + b.h / 2;
  return `M ${x0} ${ya} C ${m} ${ya}, ${m} ${yb}, ${x1} ${yb}`;
}

type StageKey = keyof typeof h.stages;

function Stage({ k, value, pct, extra, delay }: { k: StageKey; value: number; pct: string | null; extra?: string | null; delay: number }) {
  return (
    <li className="idx-stage" data-stage={k} data-zero={value === 0} style={{ animationDelay: `${delay}ms` }}>
      <i className="idx-stage-swatch" aria-hidden />
      <span className="idx-stage-text">{h.stage(h.stages[k], sayi(value), pct)}</span>
      <span className="idx-stage-hint">{extra ?? h.stageHint[k]}</span>
    </li>
  );
}

export function IndexFunnel({ counts, hint }: { counts: FunnelCounts | null; hint: string }) {
  if (!counts || counts.total <= 0) {
    return (
      <section className="idx-funnel hud-panel" data-idle="true" aria-label={h.funnelTitle}>
        <header className="idx-panel-head">
          <span className="idx-panel-title">{h.funnelTitle}</span>
          <span className="idx-panel-hint">{h.funnelIdle}</span>
        </header>
        <div className="idx-funnel-idle" aria-hidden>
          <i />
          <i />
          <i />
        </div>
      </section>
    );
  }
  const { indexed, notIndexed, unknown, pending, total } = counts;
  const inspected = indexed + notIndexed;
  const k = MAX_H / total;
  // Sıfır olmayan değer en az 2 birim görünür; sıfır hiç çizilmez.
  const hgt = (n: number) => (n > 0 ? Math.max(2, n * k) : 0);
  const hI = hgt(inspected);
  const hP = hgt(pending);
  const hIdx = hgt(indexed);
  const hN = hgt(notIndexed);

  const aTop = CY - (hI + hP) / 2;
  const aIns: Seg = { y: aTop, h: hI };
  const aPen: Seg = { y: aTop + hI, h: hP };
  const bGap = hI > 0 && hP > 0 ? GAP : 0;
  const bTop = CY - (hI + hP + bGap) / 2;
  const bIns: Seg = { y: bTop, h: hI };
  const bPen: Seg = { y: bTop + hI + bGap, h: hP };
  const cGap = hIdx > 0 && hN > 0 ? GAP : 0;
  const cTop = Math.max(6, bIns.y + hI / 2 - (hIdx + hN + cGap) / 2);
  const cIdx: Seg = { y: cTop, h: hIdx };
  const cNot: Seg = { y: cTop + hIdx + cGap, h: hN };
  // Denetlenen bölütün içinde dizinde / dizinde değil payları (bantların kaynağı).
  const bIdx: Seg = { y: bIns.y, h: inspected ? (hI * indexed) / inspected : 0 };
  const bNot: Seg = { y: bIns.y + bIdx.h, h: hI - bIdx.h };

  const pctOf = (n: number) => yuzde(n / total);
  const parts = [
    h.stage(h.stages.sitemap, sayi(total), null),
    h.stage(h.stages.inspected, sayi(inspected), pctOf(inspected)),
    h.stage(h.stages.indexed, sayi(indexed), pctOf(indexed)),
    h.stage(h.stages.notIndexed, sayi(notIndexed), pctOf(notIndexed)),
    h.stage(h.stages.pending, sayi(pending), pctOf(pending)),
  ].join(", ");

  return (
    <section className="idx-funnel hud-panel" aria-label={h.funnelTitle}>
      <header className="idx-panel-head">
        <span className="idx-panel-title">{h.funnelTitle}</span>
        <span className="idx-panel-hint">{hint}</span>
      </header>
      <svg className="idx-funnel-svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid meet" role="img" aria-label={h.funnelLabel(parts)}>
        <defs>
          <linearGradient id="idx-g-ins" x1="0" x2="1" y1="0" y2="0">
            <stop offset="0%" stopColor="#19f0ff" stopOpacity="0.30" />
            <stop offset="100%" stopColor="#19f0ff" stopOpacity="0.16" />
          </linearGradient>
          <linearGradient id="idx-g-idx" x1="0" x2="1" y1="0" y2="0">
            <stop offset="0%" stopColor="#19f0ff" stopOpacity="0.18" />
            <stop offset="100%" stopColor="#3dffc5" stopOpacity="0.38" />
          </linearGradient>
          <linearGradient id="idx-g-not" x1="0" x2="1" y1="0" y2="0">
            <stop offset="0%" stopColor="#19f0ff" stopOpacity="0.14" />
            <stop offset="100%" stopColor="#ffc23d" stopOpacity="0.38" />
          </linearGradient>
          <pattern id="idx-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="8" height="8" fill="rgb(139 144 153 / 0.06)" />
            <line x1="0" y1="0" x2="0" y2="8" stroke="rgb(139 144 153 / 0.35)" strokeWidth="2" />
          </pattern>
        </defs>

        {/* sütun kılavuzları */}
        {[AX, BX, CX].map((x) => <line key={x} className="idx-guide" x1={x + BAR / 2} x2={x + BAR / 2} y1={4} y2={H - 4} />)}

        {/* A → B */}
        {hI > 0 && <path className="idx-band" data-band="inspected" d={band(AX + BAR, aIns, BX, bIns)} fill="url(#idx-g-ins)" />}
        {hP > 0 && <path className="idx-band" data-band="pending" d={band(AX + BAR, aPen, BX, bPen)} fill="url(#idx-hatch)" />}
        {hI > 0 && <path className="idx-stream" data-band="inspected" d={spine(AX + BAR, aIns, BX, bIns)} />}
        {/* B → C */}
        {hIdx > 0 && <path className="idx-band" data-band="indexed" d={band(BX + BAR, bIdx, CX, cIdx)} fill="url(#idx-g-idx)" />}
        {hN > 0 && <path className="idx-band" data-band="notIndexed" d={band(BX + BAR, bNot, CX, cNot)} fill="url(#idx-g-not)" />}
        {hIdx > 0 && <path className="idx-stream" data-band="indexed" d={spine(BX + BAR, bIdx, CX, cIdx)} />}
        {hN > 0 && <path className="idx-stream" data-band="notIndexed" d={spine(BX + BAR, bNot, CX, cNot)} />}

        {/* bloklar */}
        <rect className="idx-block" data-stage="sitemap" x={AX} y={aTop} width={BAR} height={hI + hP} />
        {hI > 0 && <rect className="idx-block" data-stage="inspected" x={BX} y={bIns.y} width={BAR} height={hI} />}
        {hP > 0 && <rect className="idx-block" data-stage="pending" x={BX} y={bPen.y} width={BAR} height={hP} />}
        {hIdx > 0 && <rect className="idx-block" data-stage="indexed" x={CX} y={cIdx.y} width={BAR} height={hIdx} />}
        {hN > 0 && <rect className="idx-block" data-stage="notIndexed" x={CX} y={cNot.y} width={BAR} height={hN} />}
        {/* bekleyen bant B'de biter: henüz sorulmadı */}
        {hP > 0 && <line className="idx-wait-mark" x1={BX + BAR + 6} x2={BX + BAR + 40} y1={bPen.y + hP / 2} y2={bPen.y + hP / 2} />}
      </svg>
      <ol className="idx-stages">
        <Stage k="sitemap" value={total} pct={null} delay={0} />
        <Stage k="inspected" value={inspected} pct={pctOf(inspected)} delay={60} />
        <Stage k="indexed" value={indexed} pct={pctOf(indexed)} delay={120} />
        <Stage k="notIndexed" value={notIndexed} pct={pctOf(notIndexed)} delay={180} extra={unknown > 0 ? h.unknownPart(sayi(unknown)) : null} />
        <Stage k="pending" value={pending} pct={pctOf(pending)} delay={240} />
      </ol>
    </section>
  );
}

/* ---- Google günlük istek hakkı ---- */

const R = 74;
const RC = 100;
const SWEEP = 240;
const START = -120;
const MAX_CELLS = 60;

type Cell = "pcc" | "panel" | "free" | "blocked";

function polar(deg: number, r: number): [number, number] {
  const a = ((deg - 90) * Math.PI) / 180;
  return [RC + r * Math.cos(a), RC + r * Math.sin(a)];
}

function arc(a0: number, a1: number, r: number): string {
  const [x0, y0] = polar(a0, r);
  const [x1, y1] = polar(a1, r);
  return `M ${x0.toFixed(2)} ${y0.toFixed(2)} A ${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`;
}

/** Dilim dizisi: her dilim bir istek (çok büyük hakta dilim başına birden çok istek). */
export function quotaCells(g: Pick<IndexingGoogleQuota, "limit" | "pcc_used" | "gsc_panel_used" | "kota_at">): Cell[] {
  const used = g.pcc_used + g.gsc_panel_used;
  const units = Math.max(g.limit, used);
  if (units <= 0) return [];
  const per = Math.ceil(units / MAX_CELLS);
  const n = Math.ceil(units / per);
  const pcc = Math.round(g.pcc_used / per);
  const panel = Math.round(used / per) - pcc;
  return Array.from({ length: n }, (_, i): Cell => (i < pcc ? "pcc" : i < pcc + panel ? "panel" : g.kota_at ? "blocked" : "free"));
}

export function QuotaGauge({ google, waiting }: { google: IndexingGoogleQuota; waiting: number | undefined }) {
  const used = google.pcc_used + google.gsc_panel_used;
  const cells = quotaCells(google);
  const step = cells.length ? SWEEP / cells.length : SWEEP;
  const gap = Math.min(2.2, step * 0.25);
  const kind = google.next_attempt.kind;
  const free = google.kota_at ? "blocked" : "free";
  const pips = Math.min(waiting ?? 0, 12);
  return (
    <section className="idx-quota hud-panel" data-kota={Boolean(google.kota_at)} aria-label={h.quotaTitle}>
      <header className="idx-panel-head">
        <span className="idx-panel-title">{h.quotaTitle}</span>
        <span className="idx-panel-hint">{h.quotaHint(google.pacific_date)}</span>
      </header>
      <div className="idx-quota-body">
        <svg className="idx-gauge" viewBox="0 0 200 180" role="img" aria-label={h.quotaLabel(used, google.limit, google.remaining)}>
          <path className="idx-gauge-track" d={arc(START, START + SWEEP, R + 12)} />
          {cells.map((c, i) => {
            const a0 = START + i * step + gap / 2;
            return (
              <path key={i} className="idx-cell" data-cell={c} d={arc(a0, a0 + step - gap, R)} style={{ animationDelay: `${Math.min(i * 18, 360)}ms` }} />
            );
          })}
          <text className="idx-gauge-value" x={RC} y={RC + 2} textAnchor="middle">{h.used(used)}</text>
          <text className="idx-gauge-sub" x={RC} y={RC + 20} textAnchor="middle">{h.limit(google.limit)}</text>
        </svg>
        <div className="idx-quota-side">
          <ul className="idx-legend">
            <li data-cell="pcc"><i aria-hidden />{h.legendItem(h.legend.pcc, google.pcc_used)}</li>
            {(google.gsc_panel_copy_at !== null || google.gsc_panel_used > 0) && (
              <li data-cell="panel"><i aria-hidden />{h.legendItem(h.legend.panel, google.gsc_panel_used)}</li>
            )}
            <li data-cell={free}><i aria-hidden />{google.kota_at ? h.legend.blocked : h.legendItem(h.legend.free, google.remaining)}</li>
          </ul>
          <div className="idx-lane" data-kind={kind}>
            <span className="idx-lane-label">{h.queue}</span>
            <span className="idx-lamp" data-kind={kind} title={tr.indexing.quota.daily.short[kind]} aria-hidden />
            {waiting !== undefined && (
              <>
                <span className="idx-pips" aria-hidden>
                  {Array.from({ length: pips }, (_, i) => <i key={i} style={{ animationDelay: `${i * 50}ms` }} />)}
                </span>
                <span className="idx-lane-text">{waiting ? h.waiting(waiting) : h.waitingNone}</span>
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
