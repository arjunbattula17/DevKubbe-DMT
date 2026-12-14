// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Proje sayfa envanteri: durum, tip ve işaret filtreleri; satır → sayfa ayrıntısı. */
import { FileSearch } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { type PageFilters, usePages, usePageTypes } from "@/api/hooks";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, Select, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, sayi } from "@/lib/format";
import { PageStateBadge, StartCrawlButton } from "./shared";

/** "Tüm durumlar (9.839)": sayaçlar gelmeden sayı yazılmaz. */
function withTotal(label: string, counts: Record<string, number> | undefined) {
  return counts ? `${label} (${sayi(Object.values(counts).reduce((a, b) => a + b, 0))})` : label;
}

const LIMIT = 100;

export function PagesTab({ projectId, projectName, fixedType }: { projectId: number; projectName: string; fixedType?: string }) {
  const [f, setF] = useState<PageFilters>({ sort: "url", pageType: fixedType, state: fixedType ? "ok" : undefined });
  const [offset, setOffset] = useState(0);
  const pages = usePages(projectId, { ...f, limit: LIMIT, offset });
  const types = usePageTypes(projectId);
  const set = (patch: Partial<PageFilters>) => {
    setF({ ...f, ...patch });
    setOffset(0);
  };
  const p = tr.crawl.pages;
  const col = p.columns;
  const data = pages.data;
  const typeName = (key: string | null) => types.data?.find((t) => t.key === key)?.name_tr ?? key ?? p.noType;
  const hasFilter = Boolean(f.q || f.flag || (f.state && !fixedType));

  if (pages.isLoading) return <Spinner />;
  if (pages.error) return <ErrorNote error={pages.error} />;
  if (data && data.project_total === 0 && !hasFilter) {
    return (
      <Card>
        <EmptyState icon={<FileSearch className="size-8" />} title={p.notCrawled} hint={p.notCrawledHint}
          action={<StartCrawlButton projectId={projectId} projectName={projectName} />} />
      </Card>
    );
  }

  return (
    <Card>
      {/* Tarama düğmesi sağ üstte sabit; süzgeçler solda satır kırar (düğme tek başına alt satıra düşüyordu). */}
      <div className="mb-3 flex items-start gap-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <div className="min-w-48 flex-1"><Input placeholder={p.search} value={f.q ?? ""} onChange={(e) => set({ q: e.target.value })} /></div>
          <div className="w-48"><Select value={f.state ?? ""} onChange={(e) => set({ state: e.target.value || undefined })}>
            <option value="">{withTotal(p.allStates, data?.states)}</option>
            {Object.entries(data?.states ?? {}).map(([k, n]) => (
              <option key={k} value={k}>{`${tr.crawl.pageState[k] ?? k} (${sayi(n)})`}</option>
            ))}
          </Select></div>
          {!fixedType && (
            <div className="w-56"><Select value={f.pageType ?? ""} onChange={(e) => set({ pageType: e.target.value || undefined })}>
              <option value="">{withTotal(p.allTypes, data?.types)}</option>
              {Object.entries(data?.types ?? {}).filter(([k]) => k).map(([k, n]) => (
                <option key={k} value={k}>{`${typeName(k)} (${sayi(n)})`}</option>
              ))}
            </Select></div>
          )}
          <div className="w-52"><Select value={f.flag ?? ""} onChange={(e) => set({ flag: e.target.value || undefined })}>
            <option value="">{fixedType ? p.allFlagsPosts : p.allFlags}</option>
            {Object.entries(tr.crawl.flags).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select></div>
          <div className="w-44"><Select value={f.sort ?? "url"} onChange={(e) => set({ sort: e.target.value })}>
            {Object.entries(tr.crawl.sorts).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select></div>
        </div>
        <StartCrawlButton projectId={projectId} projectName={projectName} />
      </div>
      {/* Bloglar sekmesinde tip sütunu yok: hepsi blog yazısı. */}
      <Table head={[col.url, ...(fixedType ? [] : [col.type]), col.state, col.sitemap, col.inlinks, col.words, col.checked]}
        empty={data && data.items.length === 0 ? <EmptyState title={fixedType && !hasFilter ? p.emptyPosts : p.empty} /> : undefined}>
        {(data?.items ?? []).map((row) => (
          <tr key={row.id} className="hover:bg-panel-2">
            <Td className="max-w-[28rem]">
              <Link to={`/sayfalar/${row.id}`} className="block truncate font-mono text-xs text-accent hover:underline" title={row.url}>
                {row.path}
              </Link>
              {row.title && <div className="truncate text-xs text-muted" title={row.title}>{row.title}</div>}
              {row.excluded_reason && <div className="text-xs text-muted">{p.excludedBy(row.excluded_reason)}</div>}
              {row.last_error && <div className="text-xs text-warn">{p.lastError(row.last_error)}</div>}
            </Td>
            {!fixedType && <Td className="whitespace-nowrap text-xs">{typeName(row.page_type)}</Td>}
            <Td>
              <div className="flex flex-wrap gap-1">
                <PageStateBadge state={row.state} status={row.state === "ok" ? null : row.last_status} />
                {row.noindex && <Badge tone="warn" title={p.noindexHint}>{p.noindex}</Badge>}
              </div>
            </Td>
            <Td>
              {row.in_sitemap || row.in_gsc ? (
                <div className="flex flex-wrap gap-1">
                  {row.in_sitemap ? <Badge tone="ok">{p.inSitemap}</Badge> : null}
                  {row.in_gsc ? <Badge tone="info">{p.inGsc}</Badge> : null}
                </div>
              ) : <span className="text-muted">{tr.common.dash}</span>}
            </Td>
            <Td className={cn("tabular", row.state === "ok" && row.inlinks === 0 && "font-semibold text-warn")}>{sayi(row.inlinks)}</Td>
            <Td className="tabular">{sayi(row.word_count)}</Td>
            <Td className="whitespace-nowrap text-xs text-muted">{once(row.last_checked_at)}</Td>
          </tr>
        ))}
      </Table>
      {data && data.total > LIMIT && (
        <div className="mt-3 flex items-center justify-between gap-2 text-sm">
          <span className="text-muted">{(fixedType ? p.totalPosts : p.total)(data.items.length, data.total)}</span>
          <span className="flex gap-2">
            <Button size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - LIMIT))}>{p.prev}</Button>
            <Button size="sm" disabled={offset + LIMIT >= data.total} onClick={() => setOffset(offset + LIMIT)}>{p.next}</Button>
          </span>
        </div>
      )}
    </Card>
  );
}
