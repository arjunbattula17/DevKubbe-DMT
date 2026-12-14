// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Proje sitemap'leri (bozuk XML satır/sütunuyla), robots.txt, üçgenleme; dizine ekleme İndeksleme sayfasında. */
import { AlertTriangle, ArrowRight } from "lucide-react";
import { Link } from "react-router";
import { useRobots, useSitemapTriangulation, useSitemaps } from "@/api/hooks";
import type { SitemapRow } from "@/api/types";
import { Badge, Card, EmptyState, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi, tarihSaat } from "@/lib/format";

const s = tr.crawl.sitemap;

/** Okunmamış, okunamamış ya da boş sitemap "Geçerli" görünmez (boş adres listesini Google hata sayar). */
function SitemapState({ sm, errors }: { sm: SitemapRow; errors: number }) {
  if (sm.status === null) return <Badge>{s.notFetched}</Badge>;
  if (sm.status >= 400) return <Badge tone="bad">{s.unreadable}</Badge>;
  if (errors > 0) return <Badge tone="bad">{s.invalid(errors)}</Badge>;
  if (sm.kind !== "index" && sm.url_count === 0) return <Badge tone="warn" title={s.emptySitemapHint}>{s.emptySitemap}</Badge>;
  return <Badge tone="ok">{s.valid}</Badge>;
}

function TriangulationCard({ projectId }: { projectId: number }) {
  const t = s.triangulation;
  const q = useSitemapTriangulation(projectId);
  const categories = (q.data?.categories ?? []).filter((c) => c.count > 0);
  return (
    <Card title={t.title}>
      <p className="mb-3 text-sm text-muted">{t.intro}</p>
      <ErrorNote error={q.error} />
      {q.isLoading ? <Spinner /> : categories.length === 0 ? <EmptyState title={t.empty} /> : (
        <div className="space-y-4">
          {categories.map((c) => (
            <div key={c.kind} className="rounded-lg border border-line p-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={c.kind === "sitemap_unreachable" ? "bad" : "warn"}>{sayi(c.count)}</Badge>
                <span className="text-sm font-medium">{c.title_tr}</span>
              </div>
              <p className="mt-1 text-xs text-muted">{c.detail_tr}</p>
              {c.sample.length > 0 && (
                <ul className="mt-2 space-y-0.5 text-xs">
                  {c.sample.slice(0, 10).map((p) => (
                    <li key={p.id} className="break-all font-mono">{p.url}</li>
                  ))}
                </ul>
              )}
              {c.truncated && <p className="mt-1 text-xs text-muted">{t.truncatedNote(Math.min(c.sample.length, 10), c.count)}</p>}
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

/** Faz 19: Bing/Yandex'e yalnızca resmî API ile gönderilir (IndexNow kullanılmaz); gönderim İndeksleme sayfasında. */
function IndexingLinkCard() {
  const t = s.indexingLink;
  return (
    <Card title={t.title}>
      <p className="mb-3 text-sm text-muted">{t.body}</p>
      <Link to="/indeksleme?tab=sitemaps" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
        {t.open}
        <ArrowRight className="size-3.5" />
      </Link>
    </Card>
  );
}

export function SitemapTab({ projectId }: { projectId: number }) {
  const sitemaps = useSitemaps(projectId);
  const robots = useRobots(projectId);
  const col = s.columns;
  const latest = robots.data?.latest;
  return (
    <div className="space-y-4">
      <Card title={s.title}>
        <p className="mb-3 text-sm text-muted">{s.intro}</p>
        <ErrorNote error={sitemaps.error} />
        {sitemaps.isLoading ? <Spinner /> : (sitemaps.data ?? []).length === 0 ? <EmptyState title={s.empty} /> : (
          <Table head={[col.url, col.kind, col.source, col.status, col.urls, col.fetched, col.state]}>
            {(sitemaps.data ?? []).map((sm) => {
              const errors = sm.errors.filter((e) => e.severity === "error");
              const warnings = sm.errors.filter((e) => e.severity === "warning");
              return (
                <tr key={sm.id}>
                  <Td className="max-w-[30rem]">
                    <span className={cn("block break-all font-mono text-xs", sm.parent_id && "pl-4")}>{sm.url}</span>
                    {sm.errors.length > 0 && (
                      <ul className="mt-1 space-y-1">
                        {sm.errors.slice(0, 8).map((e, i) => (
                          <li key={i} className={cn("flex items-start gap-1 text-xs", e.severity === "error" ? "text-bad" : "text-warn")}>
                            <AlertTriangle className="mt-0.5 size-3 shrink-0" />
                            <span className="min-w-0 break-words">
                              {[s.line(e.line, e.column), e.message_tr].filter(Boolean).join(" · ")}
                              {e.excerpt && <code className="mt-0.5 block break-all rounded bg-panel-2 px-1 py-0.5 text-caption text-ink">{e.excerpt}</code>}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </Td>
                  <Td className="whitespace-nowrap text-xs">{sm.kind ? s.kind[sm.kind] : tr.common.dash}</Td>
                  <Td className="whitespace-nowrap text-xs">{s.source[sm.source] ?? sm.source}</Td>
                  <Td className={cn("tabular", (sm.status ?? 0) >= 400 && "text-bad")}>{sm.status ?? tr.common.dash}</Td>
                  <Td className="tabular">{sayi(sm.url_count)}</Td>
                  <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(sm.fetched_at)}</Td>
                  <Td>
                    <div className="flex flex-col items-start gap-1">
                      <SitemapState sm={sm} errors={errors.length} />
                      {warnings.length > 0 && <Badge tone="warn">{s.warnings(warnings.length)}</Badge>}
                    </div>
                  </Td>
                </tr>
              );
            })}
          </Table>
        )}
      </Card>

      <Card title={s.robotsTitle}>
        <ErrorNote error={robots.error} />
        {robots.isLoading ? <Spinner /> : !latest ? <p className="text-sm text-muted">{s.robotsEmpty}</p> : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Badge tone={latest.blocks_all ? "bad" : latest.status >= 400 ? "warn" : "ok"}>
                {latest.blocks_all ? tr.crawl.card.robotsBlocksAll : tr.crawl.card.robotsOk(latest.status)}
              </Badge>
              <span className="text-muted">{s.robotsStatus(tarihSaat(latest.fetched_at))}</span>
              {latest.error && <span className="text-warn">{latest.error}</span>}
            </div>
            {latest.sitemaps.length > 0 && (
              <div className="text-xs">
                <span className="text-muted">{s.robotsSitemaps}</span>
                <ul className="mt-1 space-y-0.5">{latest.sitemaps.map((u) => <li key={u} className="break-all font-mono">{u}</li>)}</ul>
              </div>
            )}
            {latest.body && <pre className="max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-panel-2 p-3 font-mono text-xs">{latest.body}</pre>}
            {(robots.data?.history.length ?? 0) > 1 && (
              <div className="text-xs">
                <span className="text-muted">{s.robotsHistory}</span>
                <ul className="mt-1 space-y-0.5">
                  {robots.data?.history.map((h) => (
                    <li key={h.id} className="flex flex-wrap gap-2">
                      <span>{tarihSaat(h.fetched_at)}</span>
                      <span className="text-muted">{`HTTP ${h.status}`}</span>
                      <span className="font-mono text-muted">{h.sha256?.slice(0, 12)}</span>
                      {h.blocks_all ? <Badge tone="bad">{tr.crawl.card.robotsBlocksAll}</Badge> : null}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </Card>

      <TriangulationCard projectId={projectId} />
      <IndexingLinkCard />
    </div>
  );
}
