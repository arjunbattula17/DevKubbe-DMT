// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Seçilen sitenin yazı tablosu: başlık (ve satırda ayrı sütunu olmayan uyarılar), durum rozeti, tarih ve
 * içerik sayıları. Ölçülmemiş değer "—" gösterilir, 0 sayılmaz. Yalnız taslaklar seçilebilir. */
import type { CSSProperties } from "react";
import type { BlogPost } from "@/api/types";
import { Badge, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, sayi, tarih } from "@/lib/format";
import { STATE_TONE, brokenCount, images, internalLinks, rowIssues, words } from "./blog";

const b = tr.blog;

const Num = ({ n, bad }: { n: number | null; bad?: boolean }) =>
  n === null ? <span className="text-muted" title={b.notMeasured}>{tr.common.dash}</span>
    : <span className={cn("tabular-nums", bad && "font-semibold text-bad")}>{sayi(n)}</span>;

function PostRow({ p, i, selectable, checked, onCheck, onOpen }: {
  p: BlogPost; i: number; selectable: boolean; checked: boolean; onCheck: (v: boolean) => void; onOpen: () => void;
}) {
  const broken = brokenCount(p);
  const issues = rowIssues(p);
  const draft = p.status === "draft";
  return (
    <tr className={cn("hud-blog-row", checked && "bg-accent-soft/40")} data-state={STATE_TONE[p.state]} style={{ "--i": Math.min(i, 16) } as CSSProperties}>
      <Td className="w-8">
        {selectable && <input type="checkbox" aria-label={p.title} checked={checked} onChange={(e) => onCheck(e.target.checked)} />}
      </Td>
      <Td className="min-w-64">
        <button type="button" onClick={onOpen} className="text-left font-medium hover:text-accent hover:underline">{p.title}</button>
        <div className="truncate font-mono text-caption text-muted">{p.url_path ?? p.slug}</div>
        {(issues.length > 0 || p.image?.state === "eklendi") && (
          <div className="mt-1 flex flex-wrap gap-1">
            {issues.map((f) => <Badge key={f} tone="warn" title={b.tileHint[f]}>{b.tiles[f]}</Badge>)}
            {p.image?.state === "eklendi" && <Badge tone="info" title={b.imageAddedHint}>{b.imageAdded}</Badge>}
          </div>
        )}
      </Td>
      <Td><Badge tone={STATE_TONE[p.state]}>{b.state[p.state]}</Badge></Td>
      <Td className="whitespace-nowrap" title={draft && p.published_at ? b.plannedDate : undefined}>
        {tarih(p.published_at ?? p.live?.first_seen_at ?? null)}
      </Td>
      <Td className="text-right"><Num n={words(p)} /></Td>
      <Td className="text-right"><Num n={images(p)} bad={images(p) === 0} /></Td>
      <Td className="text-right"><Num n={internalLinks(p)} /></Td>
      <Td className="text-right">
        <Num n={broken} bad={(broken ?? 0) > 0} />
        {(p.source?.broken_uncertain ?? 0) > 0 && (
          <span className="ml-1 text-caption text-warn" title={b.uncertainHint(p.source?.broken_uncertain ?? 0)}>
            {`+${p.source?.broken_uncertain ?? 0}`}
          </span>
        )}
      </Td>
      <Td className="whitespace-nowrap text-xs text-muted">
        {p.live?.last_checked_at ? once(p.live.last_checked_at)
          : draft ? <span title={b.draftNotChecked}>{tr.common.dash}</span> : b.state.unchecked}
      </Td>
    </tr>
  );
}

export function PostTable({ posts, canPublish, selected, onSelect, onOpen }: {
  posts: BlogPost[];
  canPublish: boolean;
  selected: Set<string>;
  onSelect: (next: Set<string>) => void;
  onOpen: (slug: string) => void;
}) {
  const drafts = posts.filter((p) => p.status === "draft");
  const allPicked = drafts.length > 0 && drafts.every((p) => selected.has(p.slug));
  const toggle = (slug: string, v: boolean) => {
    const next = new Set(selected);
    if (v) next.add(slug);
    else next.delete(slug);
    onSelect(next);
  };
  return (
    <Table numeric={[4, 5, 6, 7]} head={[
      canPublish && drafts.length ? (
        <input type="checkbox" key="all" aria-label={b.selectAll} title={b.selectAll} checked={allPicked}
          onChange={(e) => {
            const next = new Set(selected);
            for (const p of drafts) {
              if (e.target.checked) next.add(p.slug);
              else next.delete(p.slug);
            }
            onSelect(next);
          }} />
      ) : "",
      b.columns.title, b.columns.state, b.columns.date, b.columns.words, b.columns.images, b.columns.links, b.columns.broken,
      b.columns.checked,
    ]}>
      {posts.map((p, i) => (
        <PostRow key={p.slug} p={p} i={i} selectable={canPublish && p.status === "draft"} checked={selected.has(p.slug)}
          onCheck={(v) => toggle(p.slug, v)} onOpen={() => onOpen(p.slug)} />
      ))}
    </Table>
  );
}
