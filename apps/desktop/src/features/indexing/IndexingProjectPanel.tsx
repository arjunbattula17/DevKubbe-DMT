// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Proje bazında indeksleme parçaları: sitenin ve motorların sitemap kayıtları, URL Denetimi listesi.
 * İndeksleme sayfası (Dizin Durumu ve Sitemap'ler sekmelerinin site ayrıntısı) ve Proje Ayrıntısı → İndeksleme
 * aynı parçaları kullanır. Faz 55: dizin sayıları kapsamıyla etiketli (resmî = sitemap'teki sayfalar). */
import { useEffect, useState } from "react";
import { INSPECTION_LIST_LIMIT, useIndexingProject, useIndexingStatus, useInspectUrls, useUrlInspections } from "@/api/hooks";
import type { IndexEngine, IndexingProjectOverview } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, Segmented, Table, Td, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { ScopeTag } from "@/features/gsc/IndexScopes";
import { tr } from "@/i18n/tr";
import { gun, sayi, tarih, tarihSaat } from "@/lib/format";
import { useActivity } from "./activity";
import { ListSkeleton, More, Note } from "./parts";

const t = tr.indexing.project;
const ENGINES: IndexEngine[] = ["google", "bing", "yandex"];

type Verdict = "NOT_PASS" | "PASS" | "all";

function verdictTone(v: string | null): Tone {
  if (v === "PASS") return "ok";
  if (v === "FAIL") return "bad";
  return v ? "warn" : "neutral";
}

/** Sitenin kendi sitemap'leri, motorlara bildirilenler ve (istenirse) motorların dizin sayıları. */
export function SitemapRecords({ data, stats = true }: { data: IndexingProjectOverview; stats?: boolean }) {
  return (
    <div className="space-y-5">
      <section>
        <h3 className="mb-2 text-sm font-medium">{t.own}</h3>
        {data.own_sitemaps.length === 0 ? <p className="text-sm text-muted">{t.ownEmpty}</p> : (
          <Table head={[t.ownColumns.url, t.ownColumns.status, t.ownColumns.urls, t.ownColumns.fetched]} numeric={[2]}>
            {data.own_sitemaps.map((s) => (
              <tr key={s.id}>
                <Td className="break-all font-mono text-xs">{s.url}</Td>
                <Td className="tabular">{s.status ?? tr.common.dash}</Td>
                <Td className="tabular text-right">{sayi(s.url_count)}</Td>
                <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(s.fetched_at)}</Td>
              </tr>
            ))}
          </Table>
        )}
      </section>
      <section>
        <h3 className="mb-2 text-sm font-medium">{t.engineSitemaps}</h3>
        {data.engine_sitemaps.length === 0 ? <p className="text-sm text-muted">{t.engineEmpty}</p> : (
          <Table head={[t.smColumns.engine, t.smColumns.path, t.smColumns.submitted, t.smColumns.downloaded, t.smColumns.urls, t.smColumns.state]} numeric={[4]}>
            {data.engine_sitemaps.map((s) => (
              <tr key={s.id}>
                <Td className="text-xs">{tr.indexing.engines[s.engine]}</Td>
                <Td className="break-all font-mono text-xs">{s.path}</Td>
                <Td className="whitespace-nowrap text-xs text-muted">{tarih(s.last_submitted)}</Td>
                <Td className="whitespace-nowrap text-xs text-muted">{tarih(s.last_downloaded)}</Td>
                <Td className="tabular text-right">{sayi(s.url_count)}</Td>
                <Td>
                  {s.errors > 0 ? <Badge tone="bad">{t.smErrors(s.errors)}</Badge>
                    : s.pending ? <Badge tone="warn">{t.smPending}</Badge> : <Badge tone="ok">{t.smOk}</Badge>}
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </section>
      {stats && (
        <section>
          <h3 className="mb-2 text-sm font-medium">{t.stats}</h3>
          <EngineCounts stats={data.engine_stats} />
        </section>
      )}
    </div>
  );
}

/** Motorların kendi dizin sayıları (Search Console raporu, Bing, Yandex) tek satırda; ölçülmeyen "Ölçülmedi". */
export function EngineCounts({ stats }: { stats: IndexingProjectOverview["engine_stats"] }) {
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted" data-testid="engine-counts">
      {ENGINES.map((e) => {
        const st = stats[e];
        return (
          <span key={e} className="flex flex-wrap items-center gap-1">
            <span className="font-medium text-ink">{tr.indexing.engines[e]}</span>
            {e === "google" && st && <ScopeTag scope="report" short />}
            {!st ? <span>{e === "google" ? t.statsGoogle : t.statsNone}</span> : (
              <span className="tabular">
                {t.statsLine(sayi(st.in_index), st.excluded === null ? null : sayi(st.excluded), gun(st.date))}
              </span>
            )}
          </span>
        );
      })}
    </div>
  );
}

export function SitemapsCard({ projectId }: { projectId: number }) {
  const q = useIndexingProject(projectId);
  return (
    <Card title={t.sitemaps}>
      <ErrorNote error={q.error} />
      {q.isLoading ? <ListSkeleton rows={4} /> : q.data && <SitemapRecords data={q.data} />}
    </Card>
  );
}

/** URL Denetimi sonuçları: varsayılan olarak dizinde olmayanlar (kapsam sütunu nedenini söyler). "Denetle" yeni bir
 * denetim işi başlatır; iş Etkinlik panelinde izlenir. */
export function InspectionList({ projectId }: { projectId: number }) {
  const [verdict, setVerdict] = useState<Verdict>("NOT_PASS");
  const [search, setSearch] = useState("");
  // Sorguya giden arama metni: yazarken her harfte istek atılmaz (Gündem Radarı araması gibi 350 ms bekler).
  const [query, setQuery] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(search), 350);
    return () => window.clearTimeout(timer);
  }, [search]);
  const status = useIndexingStatus();
  const list = useUrlInspections(projectId, verdict === "all" ? "" : verdict, query);
  const inspect = useInspectUrls(projectId);
  const { track } = useActivity();
  // Denetim işi başlatmak (/api/projects/<id>/indexing/inspect) yalnız yöneticide.
  const can = useCan();
  const connected = status.data?.google.connected ?? false;
  return (
    <Card
      title={t.inspection}
      actions={can.admin && (
        <Button variant="primary" size="sm" disabled={!connected} title={!connected ? t.needGoogle : t.inspectHint} busy={inspect.isPending}
          onClick={() => inspect.mutate({ limit: 200 }, { onSuccess: (r) => track(r.job_id) })}>
          {t.inspectButton}
        </Button>
      )}
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Segmented<Verdict> label={t.filterLabel} size="sm" value={verdict} onChange={setVerdict}
            options={{ NOT_PASS: t.filterNotPass, PASS: t.filterPass, all: t.filterAll }} />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t.search} aria-label={t.search} className="h-8 w-auto min-w-0 max-w-xs flex-1" />
        </div>
        {!connected && status.data && <Note tone="warn">{t.needGoogle}</Note>}
        <More label={t.inspectMore}><p>{t.inspectHint}</p></More>
        <ErrorNote error={inspect.error ?? list.error} />
        {list.isLoading ? <ListSkeleton /> : !list.data || list.data.length === 0 ? (
          <EmptyState title={verdict === "NOT_PASS" ? t.emptyNotPass : t.empty} />
        ) : (
          <Table head={[t.columns.url, t.columns.verdict, t.columns.coverage, t.columns.source, t.columns.at]}>
            {list.data.map((r) => (
              <tr key={r.url}>
                <Td className="max-w-[28rem] break-all font-mono text-xs">{r.url}</Td>
                <Td><Badge tone={verdictTone(r.verdict)}>{r.verdict ? (t.verdicts[r.verdict] ?? r.verdict) : tr.common.dash}</Badge></Td>
                <Td className="text-xs">{r.coverage_state ?? tr.common.dash}</Td>
                <Td className="text-xs text-muted">{t.sources[r.source] ?? r.source}</Td>
                <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(r.inspected_at)}</Td>
              </tr>
            ))}
          </Table>
        )}
        {list.data && list.data.length >= INSPECTION_LIST_LIMIT && <Note>{t.listLimited(sayi(INSPECTION_LIST_LIMIT))}</Note>}
      </div>
    </Card>
  );
}

/** URL Denetimi: mülk bağlı değilse nedenini söyler. */
export function InspectionPanel({ projectId }: { projectId: number }) {
  const overview = useIndexingProject(projectId);
  if (overview.isLoading) return <Card title={t.inspection}><ListSkeleton /></Card>;
  if (overview.data && !overview.data.property)
    return <Card title={t.inspection}><EmptyState title={t.noProperty} /></Card>;
  return <InspectionList projectId={projectId} />;
}

/** Proje Ayrıntısı → İndeksleme sekmesi. */
export function IndexingProjectPanel({ projectId }: { projectId: number }) {
  return (
    <div className="space-y-5">
      <SitemapsCard projectId={projectId} />
      <InspectionPanel projectId={projectId} />
    </div>
  );
}
