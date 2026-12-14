// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Hazırlık taslakları (Blog Merkezi'nde ayrı sekme): sitenin blog sistemi dışında (ayrı klasörde) bekleyen
 * yazılar ve mükerrerlik denetimi. Yalnız okunur; yayına alma yok (yayın günü siteye özgü entegrasyon gerekir). */
import { ExternalLink } from "lucide-react";
import { useMemo, useState } from "react";
import type { BlogStaging, BlogStagingItem, BlogStagingKind } from "@/api/types";
import { Badge, EmptyState, Table, Td, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi } from "@/lib/format";
import { type ChipTone, FilterChip } from "./parts";

const s = tr.blog.staging;

export const STAGING_TONE: Record<BlogStagingKind, Tone> = { new: "ok", similar: "warn", same_slug: "bad" };

type StagingFilter = "all" | BlogStagingKind | "unchecked";
const FILTERS: { key: StagingFilter; tone: ChipTone }[] = [
  { key: "all", tone: "ink" },
  { key: "new", tone: "ok" },
  { key: "similar", tone: "warn" },
  { key: "same_slug", tone: "bad" },
  { key: "unchecked", tone: "info" },
];

const kindOf = (x: BlogStagingItem): StagingFilter => x.check?.kind ?? "unchecked";

function StagingRow({ x }: { x: BlogStagingItem }) {
  const match = x.check?.matches[0];
  const warn = x.check && x.check.kind !== "new";
  const rest = (x.check?.matches.length ?? 0) - 1;
  return (
    <tr className="hud-blog-row hover:bg-panel-2/60" data-state={x.check ? STAGING_TONE[x.check.kind] : "info"}>
      <Td>
        <div className="font-medium">{x.title}</div>
        <div className="font-mono text-caption text-muted" title={`${s.files}: ${x.files.join(", ")}`}>{x.slug}</div>
        {x.keyword && <div className="text-caption text-muted">{`${s.keyword}: ${x.keyword}`}</div>}
      </Td>
      <Td>
        {x.check ? <Badge tone={STAGING_TONE[x.check.kind]}>{s.kind[x.check.kind]}</Badge>
          : <Badge tone="info" title={s.uncheckedHint}>{s.uncheckedBadge}</Badge>}
      </Td>
      <Td className="max-w-md">
        {match ? (
          <div className={cn("text-xs", !warn && "text-muted")}>
            {match.url ? (
              <a href={match.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">
                <span className="truncate">{match.title ?? match.path}</span>
                <ExternalLink className="size-3 shrink-0" />
              </a>
            ) : <span>{match.title ?? match.path}</span>}
            <div className="font-mono text-caption text-muted">{match.path}</div>
            <div className="text-caption text-muted">
              {[match.kind ? s.matchKind[match.kind] : null, s.score(match.score), rest > 0 ? s.related(rest) : null]
                .filter(Boolean).join(" · ")}
            </div>
          </div>
        ) : <span className="text-muted">{tr.common.dash}</span>}
      </Td>
      <Td className="whitespace-nowrap text-xs uppercase">{x.langs.length ? x.langs.join(", ") : "tr"}</Td>
      <Td className="text-right tabular-nums">{x.word_count === null ? tr.common.dash : sayi(x.word_count)}</Td>
    </tr>
  );
}

export function StagingSection({ data }: { data: BlogStaging }) {
  const [filter, setFilter] = useState<StagingFilter>("all");
  const visible = useMemo(() => data.items.filter((x) => filter === "all" || kindOf(x) === filter), [data.items, filter]);
  const counts = data.counts;
  return (
    <div className="hud-bstaging space-y-3">
      <p className="text-sm text-muted" title={s.hintLong}>{s.hint(data.dirs.join(", "))}</p>
      {data.error && <p className="hud-berr rounded-lg bg-bad-soft px-3 py-2 text-sm text-bad">{data.error}</p>}
      {counts && (
        <>
          <div className="hud-bchips flex flex-wrap items-center gap-1.5">
            {FILTERS.filter((f) => f.key === "all" || counts[f.key] > 0).map((f) => (
              <FilterChip key={f.key} label={s.tiles[f.key]} n={counts[f.key]} tone={f.tone} active={filter === f.key}
                onClick={() => setFilter(filter === f.key ? "all" : f.key)} />
            ))}
          </div>
          {(counts.similar > 0 || counts.same_slug > 0) && <p className="text-xs text-muted">{s.similarHint}</p>}
          {visible.length ? (
            <Table numeric={[4]} head={[s.columns.title, s.columns.check, s.columns.match, s.columns.langs, s.columns.words]}>
              {visible.map((x) => <StagingRow key={x.slug} x={x} />)}
            </Table>
          ) : <section className="hud-panel"><EmptyState title={s.empty} /></section>}
        </>
      )}
    </div>
  );
}
