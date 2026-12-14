// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Görevler: pano ve liste görünümü, tek satır süzgeçler, görev ayrıntısı diyaloğu. Bulgular ve Görevler
 * sayfasının "Görevler" sekmesinde (proje sayfanın üstünden seçilir) ve proje ayrıntısındaki "Görevler"
 * sekmesinde tek proje için (fixedProjectId) kullanılır. */
import { Navigate } from "react-router";
import { useState } from "react";
import { useTaskBoard, useTaskDetail, useTasks, useTeamMembers } from "@/api/hooks";
import type { Task, TaskStatus } from "@/api/types";
import { Badge, Card, Dialog, EmptyState, ErrorNote, Segmented, Select, Spinner, Table, Td } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { FindingDetailDialog } from "@/features/findings/FindingDetailDialog";
import { FindingSeverityBadge } from "@/features/findings/shared";
import { tr } from "@/i18n/tr";
import { sayi, tarihSaat } from "@/lib/format";
import { ClaudePackageButton, TaskRiskBadge, TaskSeverityBadge, TaskSourceBadge, TaskStatusBadge, TaskTransitionButtons } from "./shared";
import { TaskComments, TaskTeamPanel } from "./team";

const t = tr.tasks;

function TaskDetailDialog({ id, onClose }: { id: number | null; onClose: () => void }) {
  const detail = useTaskDetail(id);
  const d = detail.data;
  const can = useCan();
  const [findingId, setFindingId] = useState<number | null>(null);
  return (
    <Dialog open={id !== null} onClose={onClose} wide title={t.detail.title}>
      {detail.error ? <ErrorNote error={detail.error} /> : !d ? <Spinner /> : (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-1.5">
            <TaskSeverityBadge severity={d.severity} />
            <TaskRiskBadge risk={d.risk} />
            <TaskStatusBadge status={d.status} />
            <TaskSourceBadge task={d} />
            <Badge tone="neutral">{d.action_channel_tr}</Badge>
          </div>
          <p className="font-medium">{d.title_tr}</p>
          {d.description_tr && <p className="max-h-48 overflow-auto whitespace-pre-wrap text-muted">{d.description_tr}</p>}
          <div className="grid gap-1 text-xs text-muted">
            <span>{`${t.columns.project} · ${d.project_name}`}</span>
            {d.assignee && <span>{`${t.columns.assignee} · ${d.assignee}`}</span>}
            {d.created_by && <span>{`${t.columns.createdBy} · ${d.created_by}`}</span>}
            {d.approved_at && <span>{`${t.approval.title} · ${tarihSaat(d.approved_at)} (${d.approved_by ?? "—"})`}</span>}
          </div>
          <div>
            <h4 className="mb-1 text-xs font-semibold text-muted">{t.detail.findings}</h4>
            {d.findings.length === 0 ? (
              <p className="text-xs text-muted">{t.detail.noFindings}</p>
            ) : (
              <ul className="max-h-56 space-y-0.5 overflow-auto text-xs">
                {d.findings.map((fi) => (
                  <li key={fi.id}>
                    <button
                      type="button"
                      className="flex w-full items-center gap-1.5 rounded-md px-1.5 py-1 text-left hover:bg-panel-2"
                      onClick={() => setFindingId(fi.id)}
                    >
                      <FindingSeverityBadge severity={fi.severity} />
                      <span className="font-mono">{fi.rule_key}</span>
                      <span className="min-w-0 flex-1 truncate text-muted">{fi.message_tr}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <TaskTeamPanel task={d} />
          {can.edit ? (
            <>
              <div>
                <h4 className="mb-1 text-xs font-semibold text-muted">{t.detail.transition}</h4>
                <TaskTransitionButtons task={d} />
              </div>
              <div>
                <ClaudePackageButton taskId={d.id} />
              </div>
            </>
          ) : (
            <p className="text-xs text-muted">{t.team.readOnly}</p>
          )}
          <TaskComments task={d} />
          <div>
            <h4 className="mb-1 text-xs font-semibold text-muted">{t.detail.history}</h4>
            <ul className="space-y-1 text-xs">
              {d.history.map((h, i) => (
                <li key={i} className="flex flex-wrap items-center gap-1.5">
                  <span className="text-muted">{tarihSaat(h.created_at)}</span>
                  <span>{`${h.from_status_tr ?? "—"} → ${h.to_status_tr}`}</span>
                  {h.note_tr && <span className="text-muted">{`(${h.note_tr})`}</span>}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
      <FindingDetailDialog id={findingId} onClose={() => setFindingId(null)} />
    </Dialog>
  );
}

function TaskCard({ task, showProject, onOpen }: { task: Task; showProject: boolean; onOpen: () => void }) {
  const meta = [showProject ? task.project_name : null, task.assignee].filter(Boolean).join(" · ");
  return (
    <li>
      <button type="button" className="w-full rounded-lg border border-line bg-panel p-2 text-left text-xs shadow-sm hover:border-accent/50" onClick={onOpen}>
        <p className="mb-1.5 line-clamp-2 font-medium">{task.title_tr}</p>
        <div className="flex flex-wrap items-center gap-1">
          <TaskSourceBadge task={task} />
          <TaskRiskBadge risk={task.risk} />
          <TaskSeverityBadge severity={task.severity} />
        </div>
        {meta && <p className="mt-1.5 truncate text-muted">{meta}</p>}
      </button>
    </li>
  );
}

function BoardSkeleton() {
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-5" aria-busy="true">
      {[0, 1, 2, 3, 4].map((i) => <div key={i} className="h-48 animate-pulse rounded-xl bg-panel-2" />)}
    </div>
  );
}

export function TasksView({ fixedProjectId, projectId: chosenProjectId, presetStatus }: {
  /** Proje ayrıntısında: proje sabit, proje adı gösterilmez. */
  fixedProjectId?: number;
  /** Bulgular ve Görevler'de sayfanın üstünden seçilen proje (yoksa tüm projeler). */
  projectId?: number;
  /** Özet kartından gelince (ör. onay bekleyenler) liste bu durumla açılır. */
  presetStatus?: TaskStatus;
}) {
  const [view, setView] = useState<"board" | "list">(presetStatus ? "list" : "board");
  const projectId = fixedProjectId ?? chosenProjectId;
  const showProject = projectId === undefined;
  const [status, setStatus] = useState<TaskStatus | undefined>(presetStatus);
  const [risk, setRisk] = useState<string | undefined>(undefined);
  const [channel, setChannel] = useState<string | undefined>(undefined);
  const [openId, setOpenId] = useState<number | null>(null);
  const [who, setWho] = useState("");
  const can = useCan();
  const members = useTeamMembers(projectId);
  const whoFilter = who === "unassigned" ? { unassigned: true }
    : who === "mine" ? { assigneeUserId: can.meId ?? undefined }
    : who ? { assigneeUserId: Number(who) } : {};
  const board = useTaskBoard(projectId, whoFilter);
  const list = useTasks({ projectId, status, risk, actionChannel: channel, limit: 300, ...whoFilter });
  const columns = board.data?.columns ?? [];
  const boardTotal = columns.reduce((n, c) => n + c.count, 0);
  const listFiltered = Boolean(status || risk || channel || who);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Segmented value={view} options={{ board: t.board, list: t.list }} onChange={setView} />
        {can.server && (
          <Select className="w-auto" aria-label={t.filters.person} value={who} onChange={(e) => setWho(e.target.value)}>
            <option value="">{t.filters.everyone}</option>
            <option value="mine">{t.filters.mine}</option>
            <option value="unassigned">{t.filters.unassigned}</option>
            {(members.data ?? []).map((m) => <option key={m.id} value={m.id}>{m.display_name || m.username}</option>)}
          </Select>
        )}
        {view === "list" && (
          <>
            <Select className="w-auto" aria-label={t.columns.status} value={status ?? ""} onChange={(e) => setStatus((e.target.value || undefined) as TaskStatus | undefined)}>
              <option value="">{t.filters.allStatus}</option>
              {Object.entries(t.status).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
            <Select className="w-auto" aria-label={t.columns.risk} value={risk ?? ""} onChange={(e) => setRisk(e.target.value || undefined)}>
              <option value="">{t.filters.allRisk}</option>
              {["A", "B", "C"].map((r) => <option key={r} value={r}>{tr.findings.risk[r] ?? r}</option>)}
            </Select>
            <Select className="w-auto" aria-label={t.columns.channel} value={channel ?? ""} onChange={(e) => setChannel(e.target.value || undefined)}>
              <option value="">{t.filters.allChannel}</option>
              {Object.entries(t.actionChannel).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
          </>
        )}
      </div>

      {view === "board" ? (
        board.isLoading ? <BoardSkeleton /> : board.error ? <ErrorNote error={board.error} /> : boardTotal === 0 ? (
          <Card><EmptyState title={who ? t.emptyFiltered : t.empty} hint={who ? undefined : t.emptyHint} /></Card>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-5">
            {columns.map((col) => (
              <section key={col.label} aria-label={col.label} className="flex min-w-0 flex-col rounded-xl border border-line bg-panel-2 p-2">
                <header className="mb-2 flex items-center justify-between gap-2 px-1">
                  <h3 className="text-xs font-semibold">{col.label}</h3>
                  <Badge tone="neutral">{sayi(col.count)}</Badge>
                </header>
                {col.tasks.length === 0 ? (
                  <p className="px-1 py-2 text-xs text-muted">{t.emptyColumn}</p>
                ) : (
                  <ul className="max-h-[65vh] space-y-2 overflow-auto">
                    {col.tasks.map((task) => <TaskCard key={task.id} task={task} showProject={showProject} onOpen={() => setOpenId(task.id)} />)}
                  </ul>
                )}
              </section>
            ))}
          </div>
        )
      ) : (
        <Card>
          {list.isLoading ? <Spinner /> : list.error ? <ErrorNote error={list.error} /> : (list.data ?? []).length === 0 ? (
            <EmptyState title={listFiltered ? t.emptyFiltered : t.empty} hint={listFiltered ? undefined : t.emptyHint} />
          ) : (
            <Table head={[t.columns.title, t.columns.source, ...(showProject ? [t.columns.project] : []), t.columns.status, t.columns.risk, t.columns.severity, t.columns.assignee, t.columns.findings, t.columns.created]}>
              {(list.data ?? []).map((task) => (
                <tr key={task.id} className="cursor-pointer hover:bg-panel-2" onClick={() => setOpenId(task.id)}>
                  <Td className="max-w-sm">
                    <span className="line-clamp-2 block" title={task.title_tr}>{task.title_tr}</span>
                    <span className="text-xs text-muted">{task.action_channel_tr}</span>
                  </Td>
                  <Td><TaskSourceBadge task={task} /></Td>
                  {showProject && <Td className="whitespace-nowrap text-xs">{task.project_name}</Td>}
                  <Td><TaskStatusBadge status={task.status} /></Td>
                  <Td><TaskRiskBadge risk={task.risk} /></Td>
                  <Td><TaskSeverityBadge severity={task.severity} /></Td>
                  <Td className="text-xs">{task.assignee ?? tr.common.dash}</Td>
                  <Td className="tabular">{sayi(task.finding_count)}</Td>
                  <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(task.created_at)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      )}

      <TaskDetailDialog id={openId} onClose={() => setOpenId(null)} />
    </div>
  );
}

/** Eski `/gorevler` rotası: Görevler artık Bulgular ve Görevler sayfasının bir sekmesi. */
export function TaskCenterPage() {
  return <Navigate to="/bulgular?sekme=gorevler" replace />;
}
