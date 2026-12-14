// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Bulgular ve Görevler (Faz 64): üstte özet şeridi, altında üç sekme — sorun kümeleri (varsayılan), tüm
 * bulgular, görevler. Proje, kapsam, küme ve sekme adreste durur (`?proje=&kapsam=&kume=&sekme=`), böylece
 * sol menü ve diğer sayfalar doğrudan bir görünüme bağlanabilir. */
import { type ReactNode, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { actions, useAction, useFindingSummary, useProjects, useQueueSummary, useStrategySetup } from "@/api/hooks";
import type { FindingStatus, TaskStatus } from "@/api/types";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Page, PageHeader, Select, StatCard, Tabs } from "@/components/ui";
import { CreateTaskFromClusterDialog } from "@/features/tasks/shared";
import { TasksView } from "@/features/tasks/TaskCenterPage";
import { HudMeter } from "@/components/HudSignals";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi } from "@/lib/format";
import { useTabParam } from "@/lib/useTabParam";
import { FindingDetailDialog } from "./FindingDetailDialog";
import { type ClusterRef, ClustersPanel, FindingsListPanel, ScopeBar, SkeletonRows } from "./FindingsPanels";
import { RulesNotReady } from "./shared";
import { FINDING_SCOPES, type FindingScopeKey, scopeParams, WORK_TAB_LABELS, WORK_TABS, type WorkTab } from "./tabs";

const f = tr.findings;
const w = f.work;

/** Özet kartı: tıklanınca ilgili görünüme gider. */
function SummaryTile({ onClick, active, children }: { onClick: () => void; active?: boolean; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn("h-full rounded-xl text-left [&>div]:h-full outline-none transition hover:ring-2 hover:ring-accent/40 focus-visible:ring-2 focus-visible:ring-accent", active && "ring-2 ring-accent/60")}
    >
      {children}
    </button>
  );
}

/** Eski Kontrol Kuyruğu verisi: güncel strateji sürümüyle kontrol edilmemiş sayfalar ve proje başına tarama. */
function PendingChecksDialog({ open, onClose, projectId }: { open: boolean; onClose: () => void; projectId?: number }) {
  const q = useQueueSummary();
  const scan = useAction((pid: number) => actions.post(`/api/projects/${pid}/findings/scan`, {}), [["findings"], ["dashboard"]]);
  const rows = (q.data?.projects ?? []).filter((p) => projectId === undefined || p.project_id === projectId);
  return (
    <Dialog open={open} onClose={onClose} title={w.pendingTitle} footer={<Button onClick={onClose}>{tr.common.close}</Button>}>
      <p className="mb-3 text-xs text-muted">{w.pendingHint}</p>
      <ErrorNote error={scan.error} />
      {scan.isSuccess && <p className="mb-2 text-xs text-ok">{w.scanQueued}</p>}
      {q.isLoading ? <SkeletonRows rows={3} /> : q.error ? <ErrorNote error={q.error} /> : rows.length === 0 ? (
        <EmptyState title={w.pendingEmpty} />
      ) : (
        <ul className="divide-y divide-line">
          {rows.map((p) => (
            <li key={p.project_id} className="flex items-center gap-3 py-2">
              <div className="min-w-0 flex-1">
                <Link to={`/projeler/${p.project_id}`} className="text-sm font-medium hover:underline">{p.project_name}</Link>
                <p className="text-xs text-muted">{w.pendingRow(sayi(p.not_checked_total), sayi(p.outdated_total))}</p>
              </div>
              <Badge tone="warn">{sayi(p.pending_total)}</Badge>
              <Button size="sm" busy={scan.isPending && scan.variables === p.project_id} onClick={() => scan.mutate(p.project_id)}>
                {f.queue.scanProject}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}

const TASK_STATUSES = Object.keys(tr.tasks.status) as TaskStatus[];

export function WorkPage() {
  const [tab, setTab] = useTabParam(WORK_TABS, "kumeler", "sekme");
  const [params, setParams] = useSearchParams();
  const update = (changes: Record<string, string | null>) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      for (const [k, v] of Object.entries(changes)) {
        if (v === null || v === "") next.delete(k);
        else next.set(k, v);
      }
      return next;
    }, { replace: true });

  const projectId = Number(params.get("proje")) || undefined;
  const rawScope = params.get("kapsam");
  const scope: FindingScopeKey = rawScope && (FINDING_SCOPES as readonly string[]).includes(rawScope) ? (rawScope as FindingScopeKey) : "site";
  const includeDuplicates = params.get("yinelenen") === "1";
  const clusterKey = params.get("kume");
  const cluster = clusterKey ? { key: clusterKey, rule: params.get("kural") ?? "" } : null;
  const rawTaskStatus = params.get("durum");
  const taskStatus = rawTaskStatus && (TASK_STATUSES as string[]).includes(rawTaskStatus) ? (rawTaskStatus as TaskStatus) : undefined;

  const [status, setStatus] = useState<FindingStatus | undefined>(undefined);
  const [severity, setSeverity] = useState<string | undefined>(undefined);
  const [openId, setOpenId] = useState<number | null>(null);
  const [taskCluster, setTaskCluster] = useState<ClusterRef | null>(null);
  const [pendingOpen, setPendingOpen] = useState(false);

  const projects = useProjects();
  const setup = useStrategySetup();
  const summary = useFindingSummary(projectId, { ...scopeParams(scope), includeDuplicates });
  const queue = useQueueSummary();

  const noStrategy = setup.data?.active_assignments === 0;
  const s = summary.data;
  // Kural hiç çalışmadıysa ya da strateji yoksa bulgu ve kontrol sayıları "0" değil "Ölçülmedi" (kural 6).
  const findingsMeasured = Boolean(s?.rules_ran) && !noStrategy;
  const pending = !queue.data || !setup.data || noStrategy ? undefined
    : projectId === undefined ? queue.data.pending_total
    : (queue.data.projects.find((p) => p.project_id === projectId)?.pending_total ?? 0);

  const tabItems = WORK_TABS.map((k: WorkTab) => ({
    key: k,
    label: WORK_TAB_LABELS[k],
    badge: k === "gorevler" && s && s.tasks_open > 0 ? <Badge tone="neutral">{sayi(s.tasks_open)}</Badge> : undefined,
  }));

  return (
    <Page>
      <PageHeader
        title={w.title}
        subtitle={w.subtitle}
        actions={
          <Select className="w-auto" aria-label={f.columns.project} value={projectId ?? ""} onChange={(e) => update({ proje: e.target.value || null, kume: null, kural: null })}>
            <option value="">{f.filters.allProjects}</option>
            {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        }
      />

      {summary.isLoading || setup.isLoading ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-busy="true">
          {[0, 1, 2, 3].map((i) => <div key={i} className="h-[92px] animate-pulse rounded-xl bg-panel-2" />)}
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <SummaryTile onClick={() => { setSeverity(undefined); update({ sekme: "bulgular", kume: null, kural: null }); }}>
            <StatCard
              label={w.cards.criticalHigh}
              value={findingsMeasured && s ? sayi(s.critical + s.high) : undefined}
              tone={s && s.critical > 0 ? "bad" : s && s.high > 0 ? "warn" : undefined}
              hint={findingsMeasured && s ? w.cards.criticalHighHint(sayi(s.critical), sayi(s.high), sayi(s.open_total)) : undefined}
            />
          </SummaryTile>
          <SummaryTile onClick={() => update({ sekme: "gorevler", durum: null })}>
            <StatCard label={w.cards.openTasks} value={s ? sayi(s.tasks_open) : undefined} hint={w.cards.openTasksHint} />
          </SummaryTile>
          <SummaryTile active={tab === "gorevler" && taskStatus === "waiting_approval"} onClick={() => update({ sekme: "gorevler", durum: "waiting_approval" })}>
            <StatCard
              label={w.cards.waitingApproval}
              value={s ? sayi(s.tasks_waiting_approval) : undefined}
              tone={s && s.tasks_waiting_approval > 0 ? "warn" : undefined}
              hint={w.cards.waitingApprovalHint}
            />
          </SummaryTile>
          <SummaryTile onClick={() => setPendingOpen(true)}>
            <StatCard label={w.cards.pending} value={pending === undefined ? undefined : sayi(pending)} tone={pending ? "warn" : undefined} hint={w.cards.pendingHint} />
          </SummaryTile>
        </div>
      )}
      {findingsMeasured && s && (
        <HudMeter label={tr.hud.signals.meter.findings} parts={[
          { key: "critical", label: tr.hud.signals.findingParts.critical, value: s.critical, tone: "red" },
          { key: "high", label: tr.hud.signals.findingParts.high, value: s.high, tone: "amber" },
          { key: "other", label: tr.hud.signals.findingParts.other, value: Math.max(0, s.open_total - s.critical - s.high), tone: "cyan" },
        ]} />
      )}

      <Tabs items={tabItems} value={tab} onChange={(k) => (k === "gorevler" ? setTab(k) : update({ sekme: k === "kumeler" ? null : k, durum: null }))} />

      {tab === "gorevler" ? (
        <TasksView key={taskStatus ?? "all"} projectId={projectId} presetStatus={taskStatus} />
      ) : noStrategy ? (
        <Card><RulesNotReady noStrategy /></Card>
      ) : (
        <div className="space-y-4">
          <ScopeBar
            scope={scope}
            onScope={(k) => update({ kapsam: k === "site" ? null : k, kume: null, kural: null })}
            includeDuplicates={includeDuplicates}
            onDuplicates={(v) => update({ yinelenen: v ? "1" : null })}
            duplicatesHidden={s?.duplicates_hidden}
          />
          {tab === "kumeler" ? (
            <ClustersPanel
              projectId={projectId}
              showProject={projectId === undefined}
              scope={scope}
              includeDuplicates={includeDuplicates}
              onViewCluster={(c) => { setStatus(undefined); update({ sekme: "bulgular", kume: c.clusterKey, kural: c.ruleKey }); }}
              onCreateTask={setTaskCluster}
            />
          ) : (
            <FindingsListPanel
              projectId={projectId}
              showProject={projectId === undefined}
              scope={scope}
              includeDuplicates={includeDuplicates}
              cluster={cluster}
              onClearCluster={() => update({ kume: null, kural: null })}
              status={status}
              onStatus={setStatus}
              severity={severity}
              onSeverity={setSeverity}
              onOpen={setOpenId}
            />
          )}
        </div>
      )}

      <FindingDetailDialog id={openId} onClose={() => setOpenId(null)} />
      <CreateTaskFromClusterDialog clusterKey={taskCluster?.clusterKey ?? null} projectId={taskCluster?.projectId} onClose={() => setTaskCluster(null)} />
      <PendingChecksDialog open={pendingOpen} onClose={() => setPendingOpen(false)} projectId={projectId} />
    </Page>
  );
}
