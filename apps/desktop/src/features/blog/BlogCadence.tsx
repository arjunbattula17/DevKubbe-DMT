// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Seçilen sitenin yayın temposu (Faz 66): son 12 ayda ay ay kaç yazı yayın tarihi taşıyor; ileri tarihli taslaklar
 * (planlı) en çok 3 ay ileriye kadar ayrı sütunlarda. Sütun yazının bugünkü durumuna göre dilimlenir (yayında / sorunlu /
 * taslak / diğer). Yalnız tarihi bilinen yazılar sayılır (kaynaktaki yayın tarihi, yoksa canlıda ilk görülme); tarihi
 * olmayan yazı uydurma aya konmaz. Boş ay yalnız ilk dolu aydan sonra sayılır (yeni blog 11 "boş ay" göstermez).
 * Fikir: editoryal takvimlerin "yayın çıktısı" çubuk grafiği ve boşluk tespiti; kod bu proje için yazıldı (yalnız CSS). */
import type { CSSProperties } from "react";
import type { BlogPost } from "@/api/types";
import { tr } from "@/i18n/tr";
import { STATE_TONE } from "./blog";
import { TIME_ZONE } from "@/i18n/lang";

const h = tr.blog.hud;

export interface CadenceMonth {
  key: string; // "2026-11"
  label: string; // "Kas"
  future: boolean;
  current: boolean;
  live: number;
  problem: number;
  draft: number;
  other: number;
  total: number;
  gap: boolean;
}

/** Türkiye takvimine göre ay anahtarları (yerel saat dilimine bağlı değil): `now`'ın ayından `i` ay ötesi. */
const trMonth = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", timeZone: TIME_ZONE });
function monthAt(now: Date, i: number): string {
  const [y, m] = trMonth.format(now).split("-").map(Number) as [number, number];
  const t = y * 12 + (m - 1) + i;
  return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, "0")}`;
}

export function postDate(p: BlogPost): string | null {
  return p.published_at ?? p.live?.first_seen_at ?? null;
}

/** Saf hesap (test edilir): ay sütunları, tarihli yazı sayısı, planlı taslak ve boş ay sayısı. */
export function cadence(posts: BlogPost[], now: Date = new Date()) {
  const cur = monthAt(now, 0);
  const byKey = new Map<string, BlogPost[]>();
  for (const p of posts) {
    const d = postDate(p);
    if (!d || !/^\d{4}-\d{2}/.test(d)) continue;
    const k = d.slice(0, 7);
    byKey.set(k, [...(byKey.get(k) ?? []), p]);
  }
  const keys: string[] = [];
  for (let i = 11; i >= 0; i--) keys.push(monthAt(now, -i));
  // İleri tarihli yazı varsa en çok 3 ay ileri (son dolu aya kadar).
  let ahead = 0;
  for (let i = 1; i <= 3; i++) if (byKey.has(monthAt(now, i))) ahead = i;
  for (let i = 1; i <= ahead; i++) keys.push(monthAt(now, i));

  let started = false;
  let dated = 0;
  let planned = 0;
  let gaps = 0;
  const months: CadenceMonth[] = keys.map((key) => {
    const list = byKey.get(key) ?? [];
    const m: CadenceMonth = {
      key, label: h.months[Number(key.slice(5, 7)) - 1] ?? key, future: key > cur, current: key === cur,
      live: 0, problem: 0, draft: 0, other: 0, total: list.length, gap: false,
    };
    for (const p of list) {
      if (p.status === "draft") m.draft += 1;
      else if (p.state === "live") m.live += 1;
      else if (STATE_TONE[p.state] === "bad") m.problem += 1;
      else m.other += 1;
      if (p.status === "draft" && key > cur) planned += 1;
    }
    dated += list.length;
    if (list.length) started = true;
    else if (started && key <= cur) { m.gap = true; gaps += 1; }
    return m;
  });
  // Bu ay henüz bitmedi: boşsa "boş ay" sayılmaz.
  const last = months.find((m) => m.current);
  if (last?.gap) { last.gap = false; gaps -= 1; }
  return { months, dated, planned, gaps, max: Math.max(0, ...months.map((m) => m.total)) };
}

export function BlogCadence({ posts, now }: { posts: BlogPost[]; now?: Date }) {
  const c = cadence(posts, now);
  if (c.dated === 0) {
    return (
      <div className="blog-cad" data-empty="true">
        <span className="blog-cad-label">{h.cadence}</span>
        <p className="blog-cad-empty">{h.cadenceEmpty}</p>
      </div>
    );
  }
  return (
    <div className="blog-cad">
      <div className="blog-cad-head">
        <span className="blog-cad-label">{h.cadence}</span>
        <small className="hud-mono">{h.cadenceSub(c.dated, c.planned, c.gaps)}</small>
      </div>
      <ol className="blog-cad-bars" role="img" aria-label={h.cadenceLabel}>
        {c.months.map((m, i) => {
          const pct = (n: number) => `${c.max ? (n / c.max) * 100 : 0}%`;
          return (
            <li key={m.key} className="blog-cad-col" data-future={m.future} data-current={m.current} data-gap={m.gap}
              title={h.cadenceBar(`${m.label} ${m.key.slice(0, 4)}`, m.live, m.problem, m.draft, m.other)}
              style={{ "--i": i } as CSSProperties}>
              <span className="blog-cad-stack">
                {m.total > 0 ? (
                  <>
                    <i data-k="other" style={{ height: pct(m.other) }} />
                    <i data-k="draft" style={{ height: pct(m.draft) }} />
                    <i data-k="problem" style={{ height: pct(m.problem) }} />
                    <i data-k="live" style={{ height: pct(m.live) }} />
                  </>
                ) : <i data-k="none" />}
              </span>
              <span className="blog-cad-month" aria-hidden>{m.label}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
