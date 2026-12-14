// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sol sütun: siteler listesi. Her satırda yazı sayısı, yayında/taslak/sorun dağılım çubuğu (Faz 66) ve yalnız dikkat
 * isteyen etiketler (yayın sorunu, push bekliyor, hazırlıkta benzer yazı, kaynak hatası); ayrıntılı uyarılar seçilen
 * sitenin süzgeçlerinde. Kutu işaretlenen siteler toplu olarak yeniden okunup canlı kontrole alınır. Sütun sayfayla
 * birlikte iner (`hud-page-side`). */
import type { CSSProperties } from "react";
import type { BlogOverviewRow } from "@/api/types";
import { Button } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";
import { problemSummary } from "./blog";
import { Notice, SiteListSkeleton } from "./parts";
import { LOCALE } from "@/i18n/lang";

const b = tr.blog;
const h = tr.blog.hud;

/** Dağılım çubuğu: yalnız sayılabilen değerlerden (taslağı görünmeyen sitede taslak dilimi yok). */
function HealthBar({ row }: { row: BlogOverviewRow }) {
  const c = row.counts;
  const draft = row.drafts_visible ? c.draft : 0;
  const total = c.live + draft;
  if (total === 0) return null;
  const problem = Math.min(c.problem, total);
  const pct = (n: number) => `${((n / total) * 100).toFixed(1)}%`;
  return (
    <span className="hud-bhealth" role="img" aria-label={h.health(c.live, draft, c.problem)} title={h.health(c.live, draft, c.problem)}>
      <i data-k="live" style={{ width: pct(Math.max(0, c.live - problem)) }} />
      <i data-k="bad" style={{ width: pct(problem) }} />
      <i data-k="draft" style={{ width: pct(draft) }} />
    </span>
  );
}

function SiteItem({ row, i, active, picked, canPick, onOpen, onPick }: {
  row: BlogOverviewRow; i: number; active: boolean; picked: boolean; canPick: boolean; onOpen: () => void;
  onPick: (v: boolean) => void;
}) {
  const c = row.counts;
  const breakdown = problemSummary(c).map(({ key, n }) => `${sayi(n)} ${b.tiles[key]}`).join(" · ");
  const similar = (row.staging?.similar ?? 0) + (row.staging?.same_slug ?? 0);
  const tone = row.last_error || c.problem > 0 ? "bad" : c.push_pending > 0 || similar > 0 ? "warn" : "ok";
  return (
    <li className="hud-blog-site" data-active={active} data-tone={tone} style={{ "--i": Math.min(i, 16) } as CSSProperties}>
      <input type="checkbox" aria-label={`${b.selectSiteForCheck}: ${row.name}`} title={b.selectSiteForCheck}
        checked={picked} disabled={!canPick} onChange={(e) => onPick(e.target.checked)} />
      <button type="button" onClick={onOpen} aria-current={active ? "true" : undefined} title={breakdown || undefined}>
        <span className="hud-blog-site-head">
          <span className="hud-blog-site-name">{row.name}</span>
          <span className="hud-mono hud-blog-site-count">{b.list.posts(c.all)}</span>
        </span>
        <span className="hud-blog-site-sub">{row.drafts_visible ? b.list.liveDraft(c.live, c.draft) : b.list.liveOnly(c.live)}</span>
        <HealthBar row={row} />
        {(row.last_error || c.problem > 0 || c.push_pending > 0 || similar > 0) && (
          <span className="hud-blog-tags">
            {row.last_error && <span className="hud-btag" data-tone="bad" title={row.last_error}>{tr.common.error}</span>}
            {c.problem > 0 && <span className="hud-btag" data-tone="bad" title={b.tileHint.problem}>{b.list.problem(c.problem)}</span>}
            {c.push_pending > 0 && <span className="hud-btag" data-tone="warn" title={b.tileHint.push_pending}>{b.list.push(c.push_pending)}</span>}
            {similar > 0 && <span className="hud-btag" data-tone="warn" title={b.staging.similarHint}>{b.staging.cardSimilar(similar)}</span>}
          </span>
        )}
      </button>
    </li>
  );
}

export function SiteList({ rows, loading, activeId, picked, canPick, onOpen, onPick, onClearPicked, onCheckPicked, checking, message, onCloseMessage }: {
  rows: BlogOverviewRow[];
  loading: boolean;
  activeId: number | null;
  picked: Set<number>;
  /** Canlı kontrol başlatma yetkisi (izleyici seçemez). */
  canPick: boolean;
  onOpen: (id: number) => void;
  onPick: (id: number, v: boolean) => void;
  onClearPicked: () => void;
  onCheckPicked: () => void;
  checking: boolean;
  message: string | null;
  onCloseMessage: () => void;
}) {
  return (
    <aside aria-label={b.sites} className="hud-page-side">
      <section className="hud-panel">
        <h2 className="hud-h2">
          <span>{b.sites.toLocaleUpperCase(LOCALE)}</span>
          {!loading && <small>{h.sitesSub(rows.length)}</small>}
        </h2>
        {loading ? <SiteListSkeleton /> : (
          <ul className="hud-blog-sites">
            {rows.map((row, i) => (
              <SiteItem key={row.project_id} row={row} i={i} active={row.project_id === activeId} picked={picked.has(row.project_id)} canPick={canPick}
                onOpen={() => onOpen(row.project_id)} onPick={(v) => onPick(row.project_id, v)} />
            ))}
          </ul>
        )}
        {(picked.size > 0 || message) && (
          <footer className="hud-blog-sites-foot">
            {picked.size > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <Button size="sm" variant="primary" busy={checking} onClick={onCheckPicked}>{b.checkSelectedSites(picked.size)}</Button>
                <Button size="sm" variant="ghost" onClick={onClearPicked}>{b.clearSelection}</Button>
              </div>
            )}
            {message && <Notice onClose={onCloseMessage}>{message}</Notice>}
          </footer>
        )}
      </section>
    </aside>
  );
}
