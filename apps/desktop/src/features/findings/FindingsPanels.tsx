// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Bulgu görünümlerinin parçaları: kapsam çubuğu, sorun kümeleri, tüm bulgular tablosu, boş durum, iskelet.
 * Hem Bulgular ve Görevler sayfası (adres durumuyla) hem proje ayrıntısındaki Bulgular sekmesi (yerel durumla)
 * kullanır. */
import { CircleCheck, Layers, X } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { useFindingClusters, useFindings, usePageTypeName, useReadiness, useStrategySetup } from "@/api/hooks";
import type { FindingStatus } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, RowOpen, Segmented, Select, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { adresYolu, sayi, tarihSaat } from "@/lib/format";
import { FindingSeverityBadge, FindingStatusBadge, RulesNotReady } from "./shared";
import { type FindingScopeKey, scopeParams } from "./tabs";

const f = tr.findings;
const LIST_LIMIT = 300;

export function SkeletonRows({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-2" aria-busy="true">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="h-12 animate-pulse rounded-lg bg-panel-2" />)}
    </div>
  );
}

/** Boş liste: strateji yoksa ya da kurallar bu kapsamda hiç çalışmadıysa "bulgu yok" denmez (kural 6). */
export function NoFindings({ projectId, filtered }: { projectId?: number; filtered: boolean }) {
  const setup = useStrategySetup();
  const readiness = useReadiness(projectId);
  if (!setup.data || !readiness.data) return <SkeletonRows rows={2} />;
  if (setup.data.active_assignments === 0) return <RulesNotReady noStrategy />;
  const evaluated = readiness.data.projects.some((p) => Object.values(p.categories).some((c) => c.pass + c.fail + c.warn + c.other > 0));
  if (!evaluated) return <RulesNotReady noStrategy={false} />;
  return filtered ? <EmptyState title={f.emptyFiltered} /> : <EmptyState icon={<CircleCheck className="size-8 text-ok" />} title={f.empty} hint={f.emptyHint} />;
}

/** Kapsam seçimi + blog yazıları için Blog Merkezi bağlantısı + gizlenen yinelenen SEO bulguları notu. */
export function ScopeBar({ scope, onScope, includeDuplicates, onDuplicates, duplicatesHidden, extra }: {
  scope: FindingScopeKey;
  onScope: (s: FindingScopeKey) => void;
  includeDuplicates: boolean;
  onDuplicates: (v: boolean) => void;
  /** Özet şeridinden; ölçülmediyse undefined. */
  duplicatesHidden?: number;
  extra?: ReactNode;
}) {
  const showDupNote = includeDuplicates || (duplicatesHidden ?? 0) > 0;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted" title={f.scopeHint}>{f.scope.label}</span>
        <Segmented label={f.scope.label} value={scope} options={{ site: f.scope.site, blog: f.scope.blog, all: f.scope.all }} onChange={onScope} />
        {extra}
      </div>
      {(scope !== "site" || showDupNote) && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-panel-2 px-3 py-2 text-xs text-muted">
          {scope !== "site" && (
            <span className="flex items-center gap-1.5">
              {f.scopeBlogNote}
              <Link to="/blog" className="font-medium text-accent hover:underline">{f.goBlog}</Link>
            </span>
          )}
          {showDupNote && (
            <span className="flex items-center gap-1.5">
              {includeDuplicates ? f.duplicatesShown : f.duplicatesHidden(sayi(duplicatesHidden ?? 0))}
              <button type="button" className="font-medium text-accent hover:underline" onClick={() => onDuplicates(!includeDuplicates)}>
                {includeDuplicates ? f.hideDuplicates : f.showDuplicates}
              </button>
            </span>
          )}
        </div>
      )}
    </div>
  );
}

export interface ClusterRef {
  clusterKey: string;
  ruleKey: string;
  projectId: number;
}

/** Sorun kümeleri: aynı proje + kural + sayfa tipindeki açık bulgular tek satır. */
export function ClustersPanel({ projectId, showProject, scope, includeDuplicates, onViewCluster, onCreateTask }: {
  projectId?: number;
  showProject: boolean;
  scope: FindingScopeKey;
  includeDuplicates: boolean;
  onViewCluster: (c: ClusterRef) => void;
  onCreateTask: (c: ClusterRef) => void;
}) {
  const clusters = useFindingClusters(projectId, { ...scopeParams(scope), includeDuplicates });
  const pageTypeName = usePageTypeName();
  const rows = clusters.data ?? [];
  return (
    <Card title={<span title={f.clustersHint}>{clusters.data && rows.length > 0 ? f.clusterTotal(sayi(rows.length)) : f.workTabs.kumeler}</span>}>
      {clusters.isLoading ? <SkeletonRows /> : clusters.error ? <ErrorNote error={clusters.error} /> : rows.length === 0 ? (
        <NoFindings projectId={projectId} filtered={scope !== "all"} />
      ) : (
        <ul className="-my-2 divide-y divide-line">
          {rows.map((c) => {
            const ref = { clusterKey: c.cluster_key, ruleKey: c.rule_key, projectId: c.project_id };
            const pages = c.page_count ?? c.count;
            return (
              <li key={c.cluster_key} className="flex flex-wrap items-center gap-3 py-3">
                <div className="w-20 shrink-0"><FindingSeverityBadge severity={c.severity} /></div>
                <div className="min-w-0 flex-[1_1_18rem]">
                  <p className="line-clamp-2 text-sm font-medium" title={c.sample_message}>{c.sample_message}</p>
                  <p className="mt-0.5 truncate text-xs text-muted">
                    {[c.rule_key, c.page_type ? pageTypeName(c.page_type) : f.cluster.noPageType, ...(showProject ? [c.project_name] : [])].join(" · ")}
                  </p>
                </div>
                <Badge tone="neutral" title={f.cluster.findings(sayi(c.count))}>{f.cluster.pages(sayi(pages))}</Badge>
                <div className="flex shrink-0 items-center gap-1.5">
                  <Button size="sm" variant="ghost" icon={<Layers className="size-4" />} onClick={() => onViewCluster(ref)}>{f.viewCluster}</Button>
                  <Button size="sm" onClick={() => onCreateTask(ref)}>{f.cluster.createTask}</Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

/** Tüm bulgular: önem, mesaj, sayfa yolu (sayfa ayrıntısına bağlantı), durum, öncelik; satır ayrıntıyı açar. */
export function FindingsListPanel({ projectId, showProject, scope, includeDuplicates, cluster, onClearCluster, status, onStatus, severity, onSeverity, onOpen }: {
  projectId?: number;
  showProject: boolean;
  scope: FindingScopeKey;
  includeDuplicates: boolean;
  cluster: { key: string; rule: string } | null;
  onClearCluster: () => void;
  status?: FindingStatus;
  onStatus: (s: FindingStatus | undefined) => void;
  severity?: string;
  onSeverity: (s: string | undefined) => void;
  onOpen: (id: number) => void;
}) {
  const list = useFindings({
    projectId, status, severity, clusterKey: cluster?.key, limit: LIST_LIMIT, ...scopeParams(scope), includeDuplicates,
  });
  const rows = list.data ?? [];
  const filters = (
    <div className="flex flex-wrap items-center gap-2">
      {cluster && (
        <Badge tone="accent">
          {f.clusterFilter(cluster.rule)}
          <button type="button" aria-label={f.clearCluster} title={f.clearCluster} className="ml-0.5 hover:text-ink" onClick={onClearCluster}>
            <X className="size-3" />
          </button>
        </Badge>
      )}
      <Select className="w-auto" aria-label={f.columns.status} value={status ?? ""} onChange={(e) => onStatus((e.target.value || undefined) as FindingStatus | undefined)}>
        <option value="">{f.filters.allStatus}</option>
        {Object.entries(f.status).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </Select>
      <Select className="w-auto" aria-label={f.columns.severity} value={severity ?? ""} onChange={(e) => onSeverity(e.target.value || undefined)}>
        <option value="">{f.filters.allSeverity}</option>
        {Object.entries(f.severity).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </Select>
    </div>
  );
  return (
    <Card title={list.data && rows.length > 0 ? (rows.length >= LIST_LIMIT ? f.listCapped(sayi(rows.length)) : f.listTotal(sayi(rows.length))) : f.workTabs.bulgular} actions={filters}>
      {list.isLoading ? <SkeletonRows /> : list.error ? <ErrorNote error={list.error} /> : rows.length === 0 ? (
        <NoFindings projectId={projectId} filtered={Boolean(status || severity || cluster || scope !== "all")} />
      ) : (
        <Table head={[f.columns.severity, f.columns.message, f.columns.page, ...(showProject ? [f.columns.project] : []), f.columns.status, f.columns.priority, f.columns.opened]} numeric={[showProject ? 5 : 4]}>
          {rows.map((fi) => (
            <tr key={fi.id} className="cursor-pointer hover:bg-panel-2" onClick={() => onOpen(fi.id)}>
              <Td><FindingSeverityBadge severity={fi.severity} /></Td>
              <Td className="max-w-md">
                <RowOpen className="block" title={fi.message_tr} onOpen={() => onOpen(fi.id)}><span className="line-clamp-2 block">{fi.message_tr}</span></RowOpen>
                <span className="font-mono text-xs text-muted">{fi.rule_key}</span>
              </Td>
              <Td className="max-w-56">
                {fi.page_id !== null && fi.page_url ? (
                  <Link to={`/sayfalar/${fi.page_id}`} className="block truncate text-xs text-accent hover:underline" title={fi.page_url} onClick={(e) => e.stopPropagation()}>
                    {adresYolu(fi.page_url)}
                  </Link>
                ) : <span className="text-xs text-muted">{tr.common.dash}</span>}
              </Td>
              {showProject && <Td className="whitespace-nowrap text-xs">{fi.project_name}</Td>}
              <Td><FindingStatusBadge status={fi.status} /></Td>
              <Td className="tabular text-right">{fi.priority_score.toFixed(1)}</Td>
              <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(fi.opened_at)}</Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}
