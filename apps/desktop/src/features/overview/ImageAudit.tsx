// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Görseller sayfasının imza öğesi (Faz 66): görsel denetim konsolu. Solda indirme kapsamı halkası (indirilen / toplam
 * görsel), ortada denetim şeritleri (her sorun türü: sayı, oran çubuğu, kaç projede), altta proje sinyal ızgarası.
 * Yalnız ölçülmüş sayılardan: indirme gerektiren türler (erişilemeyen, büyük, biçim, kopya) yalnız görselleri indirilmiş
 * projelerden toplanır ve oran indirilen görsele bölünür; hiçbir projede ölçülmediyse şerit "Ölçülmedi" ve soluk kalır
 * (kural 6). Alt metin / kullanılmayan oranı tüm görsellere, OG eksikliği sayfa sayısıdır (oran çizilmez).
 * Fikir: Lighthouse / ImageKit görsel denetim raporlarının kategori satırları; kod bu proje için yazıldı (CSS + SVG). */
import type { CSSProperties } from "react";
import type { ImageFilterKind, ImagesOverviewRow } from "@/api/types";
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";
import { LOCALE } from "@/i18n/lang";

const o = tr.overview.images;
const h = tr.overview.images.hud;

type Tone = "red" | "amber" | "magenta" | "cyan" | "teal" | "dim";
type Basis = "fetched" | "total" | "pages";
interface Lane { kind: ImageFilterKind; label: string; tone: Tone; basis: Basis }

const FETCH_LANES: Lane[] = [
  { kind: "missing", label: o.columns.missing, tone: "red", basis: "fetched" },
  { kind: "large", label: o.columns.large, tone: "amber", basis: "fetched" },
  { kind: "wrong_format", label: o.columns.wrongFormat, tone: "magenta", basis: "fetched" },
  { kind: "duplicate", label: o.columns.duplicate, tone: "cyan", basis: "fetched" },
];
const CRAWL_LANES: Lane[] = [
  { kind: "missing_alt", label: o.columns.missingAlt, tone: "amber", basis: "total" },
  { kind: "missing_og", label: o.columns.missingOg, tone: "teal", basis: "pages" },
  { kind: "orphan", label: o.columns.orphan, tone: "dim", basis: "total" },
];
/** Proje durumunu belirleyen türler (kullanılmayan bilgi amaçlı, sorun sayılmaz). */
const ISSUE_KINDS: ImageFilterKind[] = ["large", "wrong_format", "duplicate", "missing_alt", "missing_og"];

export type ImageState = "bad" | "warn" | "ok" | "idle";

/** Proje sinyali: görselleri indirilmemiş ya da bir sayısı ölçülmemişse "idle"; "ok" yalnız tüm sayılar ölçülüp 0 ise. */
export function imageState(r: ImagesOverviewRow): ImageState {
  if (r.fetched === 0) return "idle";
  if ((r.counts.missing ?? 0) > 0) return "bad";
  if (ISSUE_KINDS.some((k) => (r.counts[k] ?? 0) > 0)) return "warn";
  if ([...ISSUE_KINDS, "missing" as const].some((k) => r.counts[k] === null || r.counts[k] === undefined)) return "idle";
  return "ok";
}

interface LaneStat { lane: Lane; measured: boolean; count: number; base: number; projects: number }

export function laneStats(rows: ImagesOverviewRow[], lanes: Lane[]): LaneStat[] {
  return lanes.map((lane) => {
    let measured = false; let count = 0; let base = 0; let projects = 0;
    for (const r of rows) {
      const v = r.counts[lane.kind];
      if (v === null || v === undefined) continue;
      measured = true;
      count += v;
      base += lane.basis === "fetched" ? r.fetched : r.total;
      if (v > 0) projects += 1;
    }
    return { lane, measured, count, base, projects };
  });
}

const pctText = (n: number) => (n > 0 && n < 0.1 ? "<0,1" : n.toLocaleString(LOCALE, { maximumFractionDigits: n < 10 ? 1 : 0 }));

function LaneRow({ s, i }: { s: LaneStat; i: number }) {
  const { lane, measured, count, base, projects } = s;
  const rate = measured && lane.basis !== "pages" && base > 0 ? Math.min(100, (count / base) * 100) : null;
  return (
    <li className="img-hud-lane" data-tone={lane.tone} data-measured={measured} data-zero={measured && count === 0}
      style={{ "--i": i } as CSSProperties}>
      <span className="img-hud-lane-name">{lane.label}</span>
      <span className="img-hud-lane-track" aria-hidden>
        {rate !== null && rate > 0 && <i style={{ width: `${Math.max(rate, 1.5)}%` }} />}
      </span>
      <span className="img-hud-lane-val hud-mono">
        {measured
          ? [sayi(count), lane.basis === "pages" ? h.pagesUnit : rate !== null ? h.rate(pctText(rate)) : null, h.projects(projects)]
              .filter(Boolean).join(" · ")
          : h.notMeasured}
      </span>
    </li>
  );
}

function Ring({ fetched, total }: { fetched: number; total: number }) {
  const ratio = total > 0 ? Math.min(1, fetched / total) : 0;
  const R = 34;
  const C = 2 * Math.PI * R;
  return (
    <div className="img-hud-ring" data-idle={total === 0 || fetched === 0}>
      <svg viewBox="0 0 84 84" aria-hidden>
        <circle className="img-hud-ring-base" cx="42" cy="42" r={R} />
        <circle className="img-hud-ring-ticks" cx="42" cy="42" r={R + 6} />
        {ratio > 0 && (
          <circle className="img-hud-ring-arc" cx="42" cy="42" r={R} strokeDasharray={`${C * ratio} ${C}`}
            style={{ "--len": C } as CSSProperties} transform="rotate(-90 42 42)" />
        )}
      </svg>
      <b className="hud-mono">{total > 0 ? h.rate(pctText(ratio * 100)) : tr.common.dash}</b>
    </div>
  );
}

export function ImageAudit({ rows }: { rows: ImagesOverviewRow[] }) {
  const total = rows.reduce((n, r) => n + r.total, 0);
  const fetched = rows.reduce((n, r) => n + r.fetched, 0);
  const states = rows.map((r) => ({ r, s: imageState(r) }));
  const n = (s: ImageState) => states.filter((x) => x.s === s).length;
  return (
    <section className="img-hud" aria-label={h.label}>
      <div className="img-hud-cov">
        <span className="img-hud-cap">{h.coverage}</span>
        <Ring fetched={fetched} total={total} />
        <small>{total > 0 ? h.coverageSub(fetched, total) : h.coverageIdle}</small>
      </div>
      <div className="img-hud-groups">
        <div className="img-hud-group">
          <span className="img-hud-cap">{h.fetchGroup}</span>
          <ul>{laneStats(rows, FETCH_LANES).map((s, i) => <LaneRow key={s.lane.kind} s={s} i={i} />)}</ul>
        </div>
        <div className="img-hud-group">
          <span className="img-hud-cap">{h.crawlGroup}</span>
          <ul>{laneStats(rows, CRAWL_LANES).map((s, i) => <LaneRow key={s.lane.kind} s={s} i={i + FETCH_LANES.length} />)}</ul>
        </div>
      </div>
      <div className="img-hud-grid">
        <span className="img-hud-cap">{h.grid}</span>
        <ul className="img-hud-cells" role="img" aria-label={`${h.grid}: ${h.gridSub(n("ok"), n("bad") + n("warn"), n("idle"))}`}>
          {states.map(({ r, s }, i) => (
            <li key={r.project_id} data-state={s} title={`${r.name}: ${h.state[s]}`} style={{ "--i": i } as CSSProperties} />
          ))}
        </ul>
        <small className="hud-mono">{h.gridSub(n("ok"), n("bad") + n("warn"), n("idle"))}</small>
      </div>
    </section>
  );
}
