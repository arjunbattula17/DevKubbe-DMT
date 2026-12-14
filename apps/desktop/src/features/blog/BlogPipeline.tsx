// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Blog Merkezi yayın hattı (Faz 66): tüm sitelerin özeti bir üretim hattı olarak — Hazırlık → Taslak → Push
 * bekliyor → Yayında; solda toplam, sağda yayın sorunu. Aşamalar arasındaki bant yalnız kaynağında bekleyen yazı
 * varsa akar (kural 6: süs animasyonu durum uydurmaz). Sayı değişince eski değerden yeniye sayarak geçer ve
 * bir aşamadan diğerine gerçek geçiş olduysa (ör. taslak azaldı, push bekleyen arttı) o banttan paket akar.
 * Fikir: içerik hattı kanban panoları (aşama sütunları); kod bu proje için yazıldı, yalnız CSS + rAF. */
import { type CSSProperties, type ReactNode, useEffect, useRef, useState } from "react";
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";
import { useMotion } from "@/lib/motion";
import type { BlogTotals } from "./blog";

const b = tr.blog;
const sm = tr.blog.summary;
const h = tr.blog.hud;

/** Değer değişince eskisinden yeniye 600 ms'de sayar; ilk çizimde doğrudan gerçek değer (sahte "0'dan sayma" yok). */
function Ticker({ value, reduced }: { value: number; reduced: boolean }) {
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
      const k = Math.min(1, (now - t0) / 600);
      const e = 1 - (1 - k) ** 3;
      setShown(Math.round(start + (value - start) * e));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, reduced]);
  return <>{sayi(shown)}</>;
}

type Tone = "ink" | "info" | "warn" | "ok" | "bad";

function Stage({ label, value, hint, tone, big, reduced, extra }: {
  label: string; value: number | undefined; hint?: string; tone: Tone; big?: boolean; reduced: boolean; extra?: ReactNode;
}) {
  return (
    <div className="hud-bstage" data-tone={tone} data-zero={value === 0} data-big={big}>
      <span className="hud-bstage-label">{label}</span>
      <b className="hud-mono">{value === undefined ? tr.common.dash : <Ticker value={value} reduced={reduced} />}</b>
      {hint && <small>{hint}</small>}
      {extra}
    </div>
  );
}

/** Aşamalar arası bant: kaynakta bekleyen varsa akar; gerçek geçişte paket. */
function Belt({ active, moved, reduced }: { active: boolean; moved: number; reduced: boolean }) {
  return (
    <div className="hud-bbelt" data-active={active} title={active ? h.flowing : h.idle} aria-hidden>
      <i className="hud-bbelt-track" />
      <i className="hud-bbelt-arrow" />
      {moved > 0 && !reduced && <span key={moved} className="hud-bbelt-packet" />}
    </div>
  );
}

export function BlogPipeline({ t, staging, stagingSites }: { t: BlogTotals; staging: number; stagingSites: number }) {
  const { reduced } = useMotion();
  // Gerçek geçiş algılama: bir aşama azalıp sonraki arttıysa o bant "taşıdı" (sayaçla anahtarlanır, her geçişte yeniden oynar).
  const prev = useRef<BlogTotals | null>(null);
  const [moves, setMoves] = useState({ draftToPush: 0, pushToLive: 0, stagingToDraft: 0 });
  const stagingPrev = useRef(staging);
  useEffect(() => {
    const p = prev.current;
    const sp = stagingPrev.current;
    prev.current = t;
    stagingPrev.current = staging;
    if (!p) return;
    const next = {
      draftToPush: t.draft < p.draft && t.push_pending > p.push_pending ? 1 : 0,
      pushToLive: t.push_pending < p.push_pending && t.live > p.live ? 1 : 0,
      stagingToDraft: staging < sp && t.draft > p.draft ? 1 : 0,
    };
    if (!next.draftToPush && !next.pushToLive && !next.stagingToDraft) return;
    const id = requestAnimationFrame(() =>
      setMoves((m) => ({
        draftToPush: m.draftToPush + next.draftToPush,
        pushToLive: m.pushToLive + next.pushToLive,
        stagingToDraft: m.stagingToDraft + next.stagingToDraft,
      })));
    return () => cancelAnimationFrame(id);
  }, [t, staging]);

  const draftValue = t.draft === 0 && t.hiddenDrafts ? undefined : t.draft;
  return (
    <section aria-label={sm.label} className="hud-panel hud-line-panel">
      <h2 className="hud-h2"><span>{h.line}</span><small>{h.lineSub}</small></h2>
      <div className="hud-line" style={{ "--stages": stagingSites > 0 ? 4 : 3 } as CSSProperties}>
        <Stage label={sm.posts} value={t.all} hint={sm.sites(t.sites)} tone="ink" big reduced={reduced} />
        <div className="hud-line-track">
          {stagingSites > 0 && (
            <>
              <Stage label={h.staging} value={staging} hint={h.stagingHint(stagingSites)} tone="info" reduced={reduced} />
              <Belt active={staging > 0} moved={moves.stagingToDraft} reduced={reduced} />
            </>
          )}
          <Stage label={sm.drafts} value={draftValue} hint={t.hiddenDrafts ? sm.draftsHidden(t.hiddenDrafts) : undefined} tone="ink" reduced={reduced} />
          <Belt active={(draftValue ?? 0) > 0} moved={moves.draftToPush} reduced={reduced} />
          <Stage label={sm.pushPending} value={t.push_pending} hint={t.push_pending ? sm.sites(t.pushSites) : sm.none} tone="warn" reduced={reduced} />
          <Belt active={t.push_pending > 0} moved={moves.pushToLive} reduced={reduced} />
          <Stage label={sm.live} value={t.live} tone="ok" reduced={reduced} />
        </div>
        <Stage label={sm.problem} value={t.problem} hint={t.problem ? sm.sites(t.problemSites) : sm.none} tone="bad" reduced={reduced}
          extra={t.problem > 0 ? <i className="hud-bstage-alarm" aria-hidden /> : undefined} />
      </div>
      <p className="sr-only">{b.subtitle}</p>
    </section>
  );
}
