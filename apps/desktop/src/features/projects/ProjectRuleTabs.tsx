// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Proje ayrıntısında kural sonuçlarına dayanan parçalar: Genel Bakış'taki hazırlık kartı, SEO sekmesi (kategori
 * sayıları + en sık sorunlar) ve Claude sekmesi (Claude ile yürütülebilecek açık görevler). Kural hiç çalışmadıysa
 * sayı yerine "çalışmadı" gösterilir; hiçbir kategori kendiliğinden "uygun" sayılmaz (kural 6). */
import { ArrowRight } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { useEngineOff, useFindingClusters, useProjectStrategies, useReadiness, useStrategySetup, useTasks } from "@/api/hooks";
import type { ActionChannel, ReadinessCounts, TaskStatus } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, OffNote, Spinner, Table, Td } from "@/components/ui";
import { FindingSeverityBadge, RulesNotReady } from "@/features/findings/shared";
import { ClaudePackageButton, TaskRiskBadge, TaskStatusBadge } from "@/features/tasks/shared";
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";
import { LOCALE } from "@/i18n/lang";

const pd = tr.projectDetail;
const CLAUDE_CHANNELS: ActionChannel[] = ["code_change", "content_change"];
const CLOSED: TaskStatus[] = ["completed", "failed", "rejected", "ignored"];

function categoryLabel(key: string) {
  return tr.labels.category[key] ?? key;
}

/** Projenin kategori sayıları; null → bu projede kural hiç çalışmadı. */
function useProjectReadiness(projectId: number) {
  const q = useReadiness(projectId);
  const row = q.data?.projects.find((p) => p.project_id === projectId);
  const entries = row ? (Object.entries(row.categories) as [string, ReadinessCounts][]) : null;
  return { q, entries: entries && entries.length > 0 ? entries.sort((a, b) => categoryLabel(a[0]).localeCompare(categoryLabel(b[0]), LOCALE)) : null };
}

/** Kural sonucu yoksa nedeni: hiç etkin strateji yok (hazır kurulum sunulur), bu projeye atanmamış ya da kural
 * taraması bekleniyor. Strateji bilgisi gelmeden neden söylenmez. */
function NotRunYet({ projectId }: { projectId: number }) {
  const setup = useStrategySetup();
  const applied = useProjectStrategies(projectId);
  const navigate = useNavigate();
  if (setup.error || applied.error) return <ErrorNote error={setup.error ?? applied.error} />;
  if (!setup.data || !applied.data) return <Spinner />;
  if (setup.data.active_assignments === 0) return <RulesNotReady noStrategy />;
  if (applied.data.length === 0) {
    return (
      <EmptyState
        title={pd.readinessEmpty}
        hint={pd.readinessNoStrategy}
        action={<Button size="sm" onClick={() => navigate("/stratejiler")}>{tr.findings.noStrategy.goStrategies}</Button>}
      />
    );
  }
  return <RulesNotReady noStrategy={false} />;
}

export function ReadinessCard({ projectId, className }: { projectId: number; className?: string }) {
  const { q, entries } = useProjectReadiness(projectId);
  return (
    <Card title={pd.readiness} className={className}>
      <p className="text-sm text-muted">{pd.readinessNote}</p>
      <ErrorNote error={q.error} />
      {q.isLoading ? <Spinner /> : !entries ? <NotRunYet projectId={projectId} /> : (
        <div className="mt-3 flex flex-wrap gap-2">
          {entries.map(([cat, c]) => (
            <span key={cat} className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-1.5 text-sm">
              <span className="font-medium">{categoryLabel(cat)}</span>
              <Badge tone={c.fail > 0 ? "bad" : c.warn > 0 ? "warn" : "ok"}>{pd.readinessChip(c.pass, c.fail, c.warn)}</Badge>
            </span>
          ))}
        </div>
      )}
    </Card>
  );
}

export function SeoTab({ projectId, onOpenFindings }: { projectId: number; onOpenFindings: () => void }) {
  const { q, entries } = useProjectReadiness(projectId);
  const clusters = useFindingClusters(projectId);
  const top = (clusters.data ?? []).slice(0, 15);
  const col = pd.readinessColumns;
  const s = pd.seo;
  return (
    <div className="space-y-4">
      <Card title={s.categoriesTitle}>
        <ErrorNote error={q.error} />
        {q.isLoading ? <Spinner /> : !entries ? <NotRunYet projectId={projectId} /> : (
          <>
            <Table head={[col.category, col.pass, col.fail, col.warn, col.other]}>
              {entries.map(([cat, c]) => (
                <tr key={cat}>
                  <Td className="font-medium">{categoryLabel(cat)}</Td>
                  <Td className="tabular text-ok">{sayi(c.pass)}</Td>
                  <Td className={c.fail > 0 ? "tabular font-medium text-bad" : "tabular text-muted"}>{sayi(c.fail)}</Td>
                  <Td className={c.warn > 0 ? "tabular font-medium text-warn" : "tabular text-muted"}>{sayi(c.warn)}</Td>
                  <Td className="tabular text-muted">{sayi(c.other)}</Td>
                </tr>
              ))}
            </Table>
            <p className="mt-2 text-xs text-muted">{pd.readinessOtherHint}</p>
          </>
        )}
      </Card>
      {/* Kural hiç çalışmadıysa açıklama yukarıdaki kartta bir kez yazılır; en sık sorunlar kartı gösterilmez. */}
      {(entries || top.length > 0) && (
        <Card
          title={s.topIssuesTitle}
          actions={<Button size="sm" variant="ghost" onClick={onOpenFindings}>{s.allFindings}</Button>}
        >
          <ErrorNote error={clusters.error} />
          {clusters.isLoading ? <Spinner /> : top.length === 0 ? <EmptyState title={s.topIssuesEmpty} /> : (
            <Table head={[s.columns.rule, s.columns.category, s.columns.severity, s.columns.count, s.columns.message]}>
              {top.map((c) => (
                <tr key={c.cluster_key}>
                  <Td className="font-mono text-xs">{c.rule_key}</Td>
                  <Td className="text-xs">{categoryLabel(c.category)}</Td>
                  <Td><FindingSeverityBadge severity={c.severity} /></Td>
                  <Td className="tabular">{sayi(c.count)}</Td>
                  <Td className="max-w-md truncate text-xs" title={c.sample_message}>{c.sample_message}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      )}
    </div>
  );
}

export function ClaudeTab({ projectId }: { projectId: number }) {
  const tasks = useTasks({ projectId, limit: 300 });
  const cloningOff = useEngineOff("cloning");
  const rows = (tasks.data ?? []).filter((t) => CLAUDE_CHANNELS.includes(t.action_channel) && !CLOSED.includes(t.status));
  const c = pd.claudeTab;
  return (
    <Card
      title={c.title}
      actions={
        <Link to="/claude" className="flex items-center gap-1 text-sm text-accent hover:underline">
          {c.openCenter}
          <ArrowRight className="size-3.5" />
        </Link>
      }
    >
      <p className="text-sm text-muted">{c.intro}</p>
      {cloningOff && <OffNote className="mt-3">{c.cloningOff}</OffNote>}
      <ErrorNote error={tasks.error} />
      <div className="mt-3">
        {tasks.isLoading ? <Spinner /> : rows.length === 0 ? <EmptyState title={c.empty} /> : (
          <Table head={[c.columns.title, c.columns.risk, c.columns.status, c.columns.channel, c.columns.package]}>
            {rows.map((t) => (
              <tr key={t.id}>
                <Td className="max-w-md truncate" title={t.title_tr}>{t.title_tr}</Td>
                <Td><TaskRiskBadge risk={t.risk} /></Td>
                <Td><TaskStatusBadge status={t.status} /></Td>
                <Td className="text-xs">{t.action_channel_tr}</Td>
                <Td className="text-right"><ClaudePackageButton taskId={t.id} /></Td>
              </tr>
            ))}
          </Table>
        )}
      </div>
    </Card>
  );
}
