// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndeksleme → Dizin Durumu (Faz 64): "sitelerimin sayfaları dizinde mi, kaç tanesi değil ve neden?"
 * Tüm siteler: özet kartları ve site listesi (en çok dizinde olmayan üstte). Satıra tıklayınca site ayrıntısı:
 * sayılar, motorların kendi sayıları, URL Denetimi sonuçları ve nedenlere ("Sorunu çöz", Trafik › Dizin) bağlantı.
 * Faz 55: resmî sayı = sitemap'teki sayfalar · URL Denetimi; "tüm kayıtlar" ayrı ve etiketli. */
import { ArrowUpRight } from "lucide-react";
import { Link } from "react-router";
import { useIndexingProject, useIndexingSites } from "@/api/hooks";
import type { IndexingSiteRow, TrafficSitePages } from "@/api/types";
import { Badge, Card, EmptyState, ErrorNote, Progress, StatCard, Table, Td } from "@/components/ui";
import { inspectedAtText, scopeHint, scopeTitle, sitemapCounts } from "@/features/gsc/IndexScopes";
import { trafficPath } from "@/features/gsc/tabs";
import { tr } from "@/i18n/tr";
import { once, sayi, tarihSaat, yuzde } from "@/lib/format";
import { IndexFunnel } from "./IndexingHud";
import { EngineCounts, InspectionPanel } from "./IndexingProjectPanel";
import { ClickRow, ListSkeleton, SiteBar, StatGrid, StatSkeleton } from "./parts";

const t = tr.indexing;
const x = t.index;

type Counts = { indexed: number; notIndexed: number; unknown: number; pending: number; total: number };

/** Sitemap sayfaları · URL Denetimi; hiç denetim yoksa null (kural 6: "ölçülmedi", 0 değil).
 * `notIndexed` Google'ın bilmediği adresleri de içerir (ikisi de dizinde değil); `unknown` ayrıca söylenir. */
function counts(p: TrafficSitePages | null | undefined): Counts | null {
  if (!p || p.inspected <= 0) return null;
  const c = sitemapCounts(p);
  const unknown = c.unknown ?? 0;
  return { indexed: p.indexed, notIndexed: (c.notIndexed ?? 0) + unknown, unknown, pending: c.pending ?? 0, total: p.total };
}

function sum(rows: IndexingSiteRow[]): (Counts & { sites: number }) | null {
  const all = rows.map((r) => counts(r.sitemap_inspection)).filter((c): c is Counts => c !== null);
  if (!all.length) return null;
  const z = { indexed: 0, notIndexed: 0, unknown: 0, pending: 0, total: 0, sites: all.length };
  for (const c of all) {
    z.indexed += c.indexed;
    z.notIndexed += c.notIndexed;
    z.unknown += c.unknown;
    z.pending += c.pending;
    z.total += c.total;
  }
  return z;
}

const share = (c: Counts) => yuzde(c.total ? c.indexed / c.total : null);

function AllSites({ onOpen }: { onOpen: (id: number) => void }) {
  const sites = useIndexingSites();
  const rows = sites.data ?? [];
  const total = sum(rows);
  const noGsc = rows.filter((r) => !r.has_gsc).length;
  const showBing = rows.some((r) => r.engines.bing);
  const showYandex = rows.some((r) => r.engines.yandex);
  // En çok dizinde olmayan site üstte; ölçülmemiş siteler sonda (sıralama kararlı, kendi sıraları korunur).
  const weight = (r: IndexingSiteRow) => counts(r.sitemap_inspection)?.notIndexed ?? -1;
  const sorted = [...rows].sort((a, b) => weight(b) - weight(a));
  const col = x.columns;
  const head = [col.site, col.indexed, col.notIndexed, col.pending, ...(showBing ? [col.bing] : []), ...(showYandex ? [col.yandex] : []), col.last, ""];
  const numeric = [2, 3, ...(showBing ? [4] : []), ...(showYandex ? [showBing ? 5 : 4] : [])];
  return (
    <div className="space-y-5">
      <ErrorNote error={sites.error} />
      {sites.isLoading ? <StatSkeleton /> : (
        <StatGrid>
          <StatCard label={<span title={scopeHint("sitemap")}>{x.stat.indexed}</span>}
            value={total ? x.ratio(sayi(total.indexed), sayi(total.total)) : undefined}
            hint={total ? x.stat.measuredIn(share(total), total.sites, rows.length) : undefined} />
          <StatCard label={x.stat.notIndexed} value={total ? sayi(total.notIndexed) : undefined}
            tone={total && total.notIndexed > 0 ? "warn" : undefined} hint={x.stat.notIndexedHint} />
          <StatCard label={x.stat.pending} value={total ? sayi(total.pending) : undefined} hint={x.stat.pendingHint} />
          <StatCard label={x.stat.sites} value={sayi(rows.length)} hint={noGsc ? x.stat.noGsc(noGsc) : undefined} />
        </StatGrid>
      )}
      {!sites.isLoading && rows.length > 0 && <IndexFunnel counts={total} hint={total ? t.hud.funnelHintAll(total.sites, rows.length) : ""} />}
      <Card title={x.listTitle} actions={<span className="text-xs text-muted">{x.listHint}</span>}>
        {sites.isLoading ? <ListSkeleton /> : rows.length === 0 ? <EmptyState title={x.empty} /> : (
          <Table head={head} numeric={numeric}>
            {sorted.map((r) => {
              const si = r.sitemap_inspection;
              const c = counts(si);
              return (
                <ClickRow key={r.project_id} testId={`site-row-${r.project_id}`} onOpen={() => onOpen(r.project_id)}>
                  <Td>
                    <div className="whitespace-nowrap font-medium">{r.project_name}</div>
                    {(!r.has_gsc || r.pending_batches > 0) && (
                      <div className="mt-1 flex flex-wrap gap-1">
                        {!r.has_gsc && <Badge tone="warn">{x.noGsc}</Badge>}
                        {r.pending_batches > 0 && <Badge tone="warn">{x.pendingBatches(r.pending_batches)}</Badge>}
                      </div>
                    )}
                  </Td>
                  <Td className="min-w-40 text-xs" title={si && c ? scopeTitle("sitemap", sitemapCounts(si), inspectedAtText(si.last_inspected_at)) : undefined}>
                    {c ? (
                      <>
                        <div className="flex items-baseline gap-2">
                          <span className="tabular text-sm font-medium">{x.ratio(sayi(c.indexed), sayi(c.total))}</span>
                          <span className="text-muted">{share(c)}</span>
                        </div>
                        <div className="mt-1 w-32"><Progress value={c.total ? c.indexed / c.total : null} /></div>
                      </>
                    ) : <span className="text-muted">{x.notMeasured}</span>}
                    {r.inspection && <div className="mt-1 text-muted" title={scopeHint("all")}>{x.allRecords(sayi(r.inspection.indexed), sayi(r.inspection.total))}</div>}
                  </Td>
                  <Td className="text-right">
                    {c ? <span className={c.notIndexed > 0 ? "tabular font-medium text-warn" : "tabular"}>{sayi(c.notIndexed)}</span> : <span className="text-muted">{tr.common.dash}</span>}
                    {c && c.unknown > 0 && <div className="whitespace-nowrap text-xs text-muted">{x.unknown(sayi(c.unknown))}</div>}
                  </Td>
                  <Td className="tabular text-right">{c ? sayi(c.pending) : tr.common.dash}</Td>
                  {showBing && <Td className="tabular text-right">{sayi(r.engines.bing?.in_index)}</Td>}
                  {showYandex && <Td className="tabular text-right">{sayi(r.engines.yandex?.in_index)}</Td>}
                  <Td className="whitespace-nowrap text-xs text-muted">{once(r.inspection?.last_at ?? si?.last_inspected_at ?? r.last_activity_at)}</Td>
                </ClickRow>
              );
            })}
          </Table>
        )}
      </Card>
    </div>
  );
}

function SiteIndex({ projectId, name, onBack }: { projectId: number; name: string; onBack: () => void }) {
  const q = useIndexingProject(projectId);
  const d = q.data;
  const s = d?.inspection ?? null;
  const c = counts(s?.sitemap);
  const pending = c ? c.pending : s ? s.sitemap_never_inspected : undefined;
  return (
    <div className="space-y-5">
      <SiteBar name={name} onBack={onBack} actions={
        <Link to={trafficPath("performans", projectId, "dizin")} title={x.reasonsHint}
          className="inline-flex items-center gap-1 text-sm font-medium text-accent hover:underline">
          {x.reasonsLink}
          <ArrowUpRight className="size-3.5" />
        </Link>
      } />
      <ErrorNote error={q.error} />
      {q.isLoading ? <StatSkeleton /> : (
        <StatGrid>
          <StatCard label={<span title={scopeHint("sitemap")}>{x.stat.indexed}</span>}
            value={c ? x.ratio(sayi(c.indexed), sayi(c.total)) : undefined}
            hint={c ? `${share(c)} · ${inspectedAtText(s?.sitemap?.last_inspected_at)}` : undefined} />
          <StatCard label={x.stat.notIndexed} value={c ? sayi(c.notIndexed) : undefined} tone={c && c.notIndexed > 0 ? "warn" : undefined}
            hint={c && c.unknown > 0 ? x.unknown(sayi(c.unknown)) : x.stat.notIndexedSiteHint} />
          <StatCard label={x.stat.pending} value={pending === undefined ? undefined : sayi(pending)} hint={x.stat.pendingHint} />
          <StatCard label={<span title={scopeHint("all")}>{x.stat.all}</span>}
            value={s ? x.ratio(sayi(s.indexed), sayi(s.total)) : undefined}
            hint={s?.last_inspected_at ? t.project.lastInspected(tarihSaat(s.last_inspected_at)) : undefined} />
        </StatGrid>
      )}
      {!q.isLoading && d && <IndexFunnel counts={c} hint={`${t.hud.funnelHintSite} · ${inspectedAtText(s?.sitemap?.last_inspected_at)}`} />}
      {d && (
        <div className="idx-engines flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl border border-line bg-panel px-4 py-2.5 shadow-sm">
          <span className="text-xs font-medium text-muted">{x.engineTitle}</span>
          <EngineCounts stats={d.engine_stats} />
        </div>
      )}
      <InspectionPanel projectId={projectId} />
    </div>
  );
}

/** Site seçili değilse tüm siteler, seçiliyse o sitenin ayrıntısı. `onSite(null)` tüm sitelere döner. */
export function IndexTab({ projectId, projectName, onSite }: { projectId: number | null; projectName: string; onSite: (id: number | null) => void }) {
  if (projectId) return <SiteIndex projectId={projectId} name={projectName} onBack={() => onSite(null)} />;
  return <AllSites onOpen={onSite} />;
}
