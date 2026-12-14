// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Değişiklikler HUD parçası (Faz 66 tasarım dili; yalnız görünüm, veri ve davranış aynı).
 * `ChangeStream`: son 7 günün gün sütunları (tür başına renkli yığın) ve son 24 saatin saat şeridi. Yalnız listede
 * yüklenmiş gerçek kayıtlardan çizilir ve listedeki süzgeçlere uyar. Liste sayfalı olduğundan, en eski yüklenen
 * kayıttan daha eski aralık "yüklenmedi" (taralı) gösterilir, asla "0" değil (kural 6). Gün sütununa tıklamak o günün
 * kayıtlarına kaydırır.
 * Fikir: site izleme araçlarındaki renk kodlu değişim grafiği (eklendi/kaldırıldı/yönlendi/değişti) + HUD telemetri
 * şeridi; kod bu proje için yazıldı. Stiller `changes-hud.css` (`chg-` öneki). */
import type { ChangeKind, PageChange } from "@/api/types";
import { tr } from "@/i18n/tr";
import { LOCALE, TIME_ZONE } from "@/i18n/lang";

const c = tr.crawl.changes;
const h = c.hud;
const KINDS: ChangeKind[] = ["new", "changed", "removed", "redirected", "returned"];
const DAY = 86_400_000;
const HOUR = 3_600_000;
const DAY_KEY = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: TIME_ZONE });
const DAY_SHORT = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short", timeZone: TIME_ZONE });

/** Gün sütununun kimliği: listede gün grubunun `id`'si `chg-day-<key>` olur. */
export const dayAnchor = (key: string) => `chg-day-${key}`;

interface DayCol {
  key: string;
  label: string;
  counts: Record<string, number>;
  total: number;
  state: "loaded" | "partial" | "missing";
}

export function buildStream(rows: readonly PageChange[], hasMore: boolean, now: Date = new Date()) {
  const nowMs = now.getTime();
  const times = rows.map((r) => new Date(r.detected_at).getTime()).filter((x) => !Number.isNaN(x));
  const oldest = times.length ? Math.min(...times) : null;
  // Daha eski kayıt sunucuda bekliyorsa yalnız en eski yüklenen ana kadar kesin bilgi var.
  const coveredFrom = hasMore ? (oldest ?? nowMs) : -Infinity;
  const oldestKey = hasMore && oldest !== null ? DAY_KEY.format(new Date(oldest)) : null;

  const days: DayCol[] = [];
  for (let i = 6; i >= 0; i--) {
    const d = new Date(nowMs - i * DAY);
    const key = DAY_KEY.format(d);
    const state: DayCol["state"] = !hasMore ? "loaded" : oldestKey === null || key < oldestKey ? "missing" : key === oldestKey ? "partial" : "loaded";
    days.push({ key, label: DAY_SHORT.format(d), counts: {}, total: 0, state });
  }
  const byKey = new Map(days.map((d) => [d.key, d]));
  // Tümüyle en eski yüklenen kayıttan önceki saat "yüklenmedi"dir; kısmen kapsanan saat bilinen kayıtlarıyla çizilir.
  const hours = Array.from({ length: 24 }, (_, ago) => ({ ago, n: 0, missing: nowMs - ago * HOUR < coveredFrom }));
  const kindTotals: Record<string, number> = {};

  for (const r of rows) {
    const t = new Date(r.detected_at).getTime();
    if (Number.isNaN(t)) continue;
    const day = byKey.get(DAY_KEY.format(new Date(t)));
    if (day) {
      day.counts[r.kind] = (day.counts[r.kind] ?? 0) + 1;
      day.total += 1;
      kindTotals[r.kind] = (kindTotals[r.kind] ?? 0) + 1;
    }
    const ago = Math.floor((nowMs - t) / HOUR);
    if (ago >= 0 && ago < 24) hours[ago]!.n += 1;
  }
  return { days, hours, kindTotals };
}

export function ChangeStream({ rows, hasMore, onJump }: { rows: readonly PageChange[]; hasMore: boolean; onJump: (dayKey: string) => void }) {
  const { days, hours, kindTotals } = buildStream(rows, hasMore);
  const maxDay = Math.max(1, ...days.map((d) => d.total));
  const maxHour = Math.max(1, ...hours.map((x) => x.n));
  const weekTotal = days.reduce((n, d) => n + d.total, 0);
  const anyMissing = days.some((d) => d.state !== "loaded");
  const idle = weekTotal === 0;
  const label = h.label(days.map((d) => (d.state === "missing" ? h.notLoaded(d.label) : h.dayCol(d.label, d.total))).join(", "));

  return (
    <section className="chg-stream hud-panel" aria-label={h.title} data-idle={idle}>
      <header className="chg-stream-head">
        <span className="chg-stream-title">{h.title}</span>
        <span className="chg-stream-hint">{idle && !anyMissing ? h.idle : h.hint}</span>
        <span className="chg-stream-total hud-mono">{h.total(weekTotal)}</span>
      </header>

      <div className="chg-stream-body">
        <div className="chg-week">
          <span className="chg-axis">{h.week}</span>
          <div className="chg-week-cols" role="group" aria-label={label}>
            {days.map((d, i) => {
              const title = d.state === "missing" ? h.notLoaded(d.label) : d.total ? h.jump(d.label, d.total) : h.dayColEmpty(d.label);
              const isToday = i === days.length - 1;
              const body = (
                <>
                  <span className="chg-col-bar" aria-hidden>
                    {d.state !== "missing" && KINDS.filter((k) => d.counts[k]).map((k) => (
                      <i key={k} data-kind={k} style={{ height: `${((d.counts[k]! / maxDay) * 100).toFixed(1)}%` }} />
                    ))}
                  </span>
                  <span className="chg-col-n hud-mono" aria-hidden>{d.state === "missing" ? tr.common.dash : d.total}</span>
                  <span className="chg-col-day" aria-hidden>{d.label}</span>
                </>
              );
              return d.total > 0 && d.state !== "missing" ? (
                <button key={d.key} type="button" className="chg-col" data-state={d.state} data-today={isToday}
                  style={{ animationDelay: `${i * 45}ms` }} title={title} aria-label={title} onClick={() => onJump(d.key)}>
                  {body}
                </button>
              ) : (
                <span key={d.key} className="chg-col" data-state={d.state} data-today={isToday} data-zero="true"
                  style={{ animationDelay: `${i * 45}ms` }} title={title} role="img" aria-label={title}>
                  {body}
                </span>
              );
            })}
          </div>
        </div>

        <div className="chg-day24">
          <span className="chg-axis">{h.day}</span>
          <div className="chg-hours" aria-hidden>
            {[...hours].reverse().map((x) => (
              <i key={x.ago} data-missing={x.missing} data-on={x.n > 0} title={x.missing ? undefined : h.hourCol(x.n, x.ago)}
                style={{ transform: `scaleY(${x.n > 0 ? Math.max(0.12, x.n / maxHour).toFixed(3) : "0.06"})` }} />
            ))}
          </div>
          <div className="chg-hours-scale" aria-hidden>
            <span>{h.dayStart}</span>
            <span>{h.dayEnd}</span>
          </div>
          <ul className="chg-legend">
            {KINDS.map((k) => (
              <li key={k} data-kind={k} data-zero={!kindTotals[k]}>
                <i aria-hidden />
                {h.kind(tr.crawl.changeKind[k] ?? k, kindTotals[k] ?? 0)}
              </li>
            ))}
          </ul>
        </div>
      </div>
      {anyMissing && <p className="chg-stream-note">{h.notLoadedNote}</p>}
    </section>
  );
}
