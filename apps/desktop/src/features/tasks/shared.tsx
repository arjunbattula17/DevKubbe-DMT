// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Görev ekranlarının ortak parçaları: rozetler, geçiş tablosu, geçiş/onay diyaloğu, görev oluşturma diyaloğu. */
import { useState } from "react";
import type { ClusterTaskPreview, FindingRisk, FindingSeverity, Task, TaskDetail, TaskStatus } from "@/api/types";
import {
  useClaudeCreatePackage,
  useClusterTaskPreview,
  useCreateTaskFromCluster,
  useCreateTaskFromFinding,
  useTaskApprove,
  useTaskTransition,
} from "@/api/hooks";
import { severityTone } from "@/components/status";
import { Badge, Button, Dialog, ErrorNote, Input, Select, Spinner, Textarea, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";

const STATUS_TONE: Record<TaskStatus, Tone> = {
  new: "bad",
  reviewed: "info",
  planned: "info",
  in_progress: "accent",
  waiting_approval: "warn",
  done: "accent",
  deployed: "accent",
  verifying: "accent",
  verified: "ok",
  monitoring: "ok",
  completed: "ok",
  failed: "bad",
  rejected: "neutral",
  ignored: "neutral",
};

export function TaskStatusBadge({ status }: { status: TaskStatus }) {
  return <Badge tone={STATUS_TONE[status] ?? "neutral"}>{tr.tasks.status[status] ?? status}</Badge>;
}


export function TaskSeverityBadge({ severity }: { severity: FindingSeverity | null }) {
  if (!severity) return null;
  return <Badge tone={severityTone(severity)}>{tr.findings.severity[severity] ?? severity}</Badge>;
}

const SOURCE_TONE: Record<string, Tone> = { finding: "neutral", gsc: "info", manual: "accent" };

/** Görevin kaynağı: bulgudan, GSC "Sorunu çöz"den ya da elle. Eski çekirdek alanı göndermezse küme anahtarından
 * çıkarılır (GSC görevlerinin anahtarı `gsc.` ile başlar). */
export function taskSource(task: Pick<Task, "source" | "cluster_key">): "finding" | "gsc" | "manual" {
  if (task.source) return task.source;
  if (!task.cluster_key) return "manual";
  return task.cluster_key.startsWith("gsc.") ? "gsc" : "finding";
}

export function TaskSourceBadge({ task }: { task: Pick<Task, "source" | "cluster_key"> }) {
  const src = taskSource(task);
  return <Badge tone={SOURCE_TONE[src] ?? "neutral"} title={tr.tasks.sourceTitle}>{tr.tasks.source[src] ?? src}</Badge>;
}

export function TaskRiskBadge({ risk }: { risk: FindingRisk }) {
  return <Badge tone={risk === "C" ? "bad" : risk === "B" ? "warn" : "neutral"}>{tr.findings.risk[risk] ?? risk}</Badge>;
}

/** Sunucudaki geçiş tablosunun ön uç aynası (yalnız hangi düğmeler gösterilsin diye; sunucu yine de doğrular). */
const TRANSITIONS: Record<TaskStatus, TaskStatus[]> = {
  new: ["reviewed", "rejected", "ignored"],
  reviewed: ["planned", "new", "rejected", "ignored"],
  planned: ["waiting_approval", "in_progress", "reviewed", "rejected", "ignored"],
  waiting_approval: ["in_progress", "planned", "rejected"],
  in_progress: ["done", "failed", "planned"],
  done: ["deployed", "failed", "in_progress"],
  deployed: ["verifying", "failed"],
  verifying: ["verified", "failed", "deployed"],
  verified: ["monitoring", "completed"],
  monitoring: ["completed", "failed"],
  completed: [],
  failed: ["new", "planned", "in_progress"],
  rejected: ["new"],
  ignored: ["new"],
};

const NOTE_REQUIRED = new Set<TaskStatus>(["rejected", "ignored", "failed"]);

export function TaskTransitionButtons({ task }: { task: TaskDetail }) {
  const [target, setTarget] = useState<TaskStatus | null>(null);
  const [note, setNote] = useState("");
  const [approvalNote, setApprovalNote] = useState("");
  const transition = useTaskTransition();
  const approve = useTaskApprove();
  const can = useCan();
  const needsApproval = (s: TaskStatus) => s === "in_progress" && task.risk === "C" && !task.approved_at;
  // Risk C onayı yalnız yöneticidedir; düzenleyiciye o geçiş düğmesi gösterilmez.
  const targets = (TRANSITIONS[task.status] ?? []).filter((s) => can.admin || !needsApproval(s));
  const approvalHidden = !can.admin && (TRANSITIONS[task.status] ?? []).some(needsApproval);
  if (targets.length === 0 && !approvalHidden) return null;

  const submit = () => {
    if (!target) return;
    if (needsApproval(target)) {
      approve.mutate({ id: task.id, note_tr: approvalNote }, {
        onSuccess: () => transition.mutate({ id: task.id, status: target, note_tr: note || undefined }, { onSuccess: () => setTarget(null) }),
      });
    } else {
      transition.mutate({ id: task.id, status: target, note_tr: note || undefined }, { onSuccess: () => setTarget(null) });
    }
  };

  return (
    <>
      <div className="flex flex-wrap gap-1.5">
        {targets.map((s) => (
          <Button key={s} size="sm" onClick={() => { setTarget(s); setNote(""); setApprovalNote(""); transition.reset(); approve.reset(); }}>
            {tr.tasks.transitionTo(tr.tasks.status[s] ?? s)}
          </Button>
        ))}
        {approvalHidden && <span className="text-xs text-muted">{tr.tasks.team.approveAdminOnly}</span>}
      </div>
      <Dialog
        open={target !== null}
        onClose={() => setTarget(null)}
        title={target && needsApproval(target) ? tr.tasks.approval.title : tr.tasks.detail.transition}
        footer={
          <>
            <Button variant="ghost" onClick={() => setTarget(null)}>{tr.common.cancel}</Button>
            <Button
              variant="primary"
              busy={transition.isPending || approve.isPending}
              disabled={!!target && NOTE_REQUIRED.has(target) && !note}
              onClick={submit}
            >
              {target && needsApproval(target) ? tr.tasks.approval.submit : tr.common.confirm}
            </Button>
          </>
        }
      >
        {target && needsApproval(target) && (
          <>
            <p className="mb-2 text-sm">{tr.tasks.approval.hint}</p>
            <Textarea value={approvalNote} onChange={(e) => setApprovalNote(e.target.value)} placeholder={tr.tasks.approval.notePlaceholder} rows={3} />
          </>
        )}
        <p className="mb-2 mt-3 text-sm">{target ? tr.tasks.transitionTo(tr.tasks.status[target] ?? target) : ""}</p>
        <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder={tr.tasks.detail.notePlaceholder} rows={3} />
        {target && NOTE_REQUIRED.has(target) && !note && <p className="mt-1 text-xs text-warn">{tr.findings.detail.noteRequired}</p>}
        <div className="mt-2"><ErrorNote error={transition.error ?? approve.error} /></div>
      </Dialog>
    </>
  );
}

export function ClaudePackageButton({ taskId }: { taskId: number }) {
  const [open, setOpen] = useState(false);
  const create = useClaudeCreatePackage();
  const p = tr.tasks.claudePackage;
  const result = create.data?.package;
  const plan = create.data?.clone_plan;
  return (
    <>
      <Button size="sm" onClick={() => { setOpen(true); create.mutate(taskId); }}>{p.button}</Button>
      <Dialog open={open} onClose={() => setOpen(false)} wide title={p.title}>
        <p className="mb-3 text-xs text-muted">{p.hint}</p>
        {create.isPending && <Spinner />}
        {create.error && (
          <ErrorNote error={create.error} />
        )}
        {result && plan && (
          <div className="space-y-3 text-sm">
            <div className="text-xs text-muted">{`${p.policyVersion}: ${result.policy_version}`}</div>
            <div>
              <h4 className="mb-1 text-xs font-semibold text-muted">{p.clonePlan}</h4>
              <div className="rounded border border-line p-2 font-mono text-xs">
                <div>{`${p.clonePath}: ${plan.clone_path}`}</div>
                <div>{`${p.branchName}: ${plan.branch_name}`}</div>
                <div className="text-muted">{p.realCloningOff}</div>
              </div>
            </div>
            <div>
              <h4 className="mb-1 text-xs font-semibold text-muted">{p.securityPolicy}</h4>
              <ul className="list-inside list-disc space-y-0.5 text-xs">
                {result.security_policy_tr.map((line, i) => <li key={i}>{line}</li>)}
              </ul>
            </div>
            <div>
              <h4 className="mb-1 text-xs font-semibold text-muted">{p.acceptanceCriteria}</h4>
              <ul className="list-inside list-disc space-y-0.5 text-xs">
                {result.acceptance_criteria_tr.map((line, i) => <li key={i}>{line}</li>)}
              </ul>
            </div>
            <p className="text-xs text-muted">{result.project_guidance_tr ?? p.noGuidance}</p>
          </div>
        )}
      </Dialog>
    </>
  );
}

function CreateTaskFields({ channel, setChannel, title, setTitle, assignee, setAssignee }: {
  channel: string; setChannel: (v: string) => void;
  title: string; setTitle: (v: string) => void;
  assignee: string; setAssignee: (v: string) => void;
}) {
  return (
    <div className="space-y-2">
      <Select value={channel} onChange={(e) => setChannel(e.target.value)}>
        {Object.entries(tr.tasks.actionChannel).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </Select>
      <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={tr.tasks.titlePlaceholder} />
      <Input value={assignee} onChange={(e) => setAssignee(e.target.value)} placeholder={tr.tasks.assigneeLabel} />
    </div>
  );
}

export function CreateTaskFromFindingDialog({ findingId, onClose, onCreated }: {
  findingId: number | null; onClose: () => void; onCreated?: (task: TaskDetail) => void;
}) {
  const [channel, setChannel] = useState("manual");
  const [title, setTitle] = useState("");
  const [assignee, setAssignee] = useState("");
  const mutate = useCreateTaskFromFinding();
  return (
    <Dialog
      open={findingId !== null}
      onClose={onClose}
      title={tr.tasks.createFromFinding}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{tr.tasks.cancel}</Button>
          <Button
            variant="primary"
            busy={mutate.isPending}
            onClick={() => findingId !== null && mutate.mutate(
              { findingId, actionChannel: channel, titleTr: title || undefined, assignee: assignee || undefined },
              { onSuccess: (t) => { onCreated?.(t); onClose(); } },
            )}
          >
            {tr.tasks.create}
          </Button>
        </>
      }
    >
      <CreateTaskFields channel={channel} setChannel={setChannel} title={title} setTitle={setTitle} assignee={assignee} setAssignee={setAssignee} />
      <div className="mt-2"><ErrorNote error={mutate.error} /></div>
    </Dialog>
  );
}

export function CreateTaskFromClusterDialog({ clusterKey, projectId, onClose, onCreated }: {
  clusterKey: string | null; projectId: number | undefined; onClose: () => void; onCreated?: (task: TaskDetail) => void;
}) {
  const preview = useClusterTaskPreview(clusterKey, projectId);
  const p: ClusterTaskPreview | undefined = preview.data;
  const [channel, setChannel] = useState("manual");
  const [title, setTitle] = useState("");
  const [assignee, setAssignee] = useState("");
  const mutate = useCreateTaskFromCluster();
  const empty = p && p.finding_count === 0;
  return (
    <Dialog
      open={clusterKey !== null}
      onClose={onClose}
      title={tr.tasks.preview.title}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{tr.tasks.cancel}</Button>
          <Button
            variant="primary"
            busy={mutate.isPending}
            disabled={!p || empty}
            onClick={() => clusterKey && projectId !== undefined && mutate.mutate(
              { clusterKey, projectId, actionChannel: channel, titleTr: title || undefined, assignee: assignee || undefined },
              { onSuccess: (t) => { onCreated?.(t); onClose(); } },
            )}
          >
            {tr.tasks.preview.confirm}
          </Button>
        </>
      }
    >
      {preview.isLoading ? <Spinner /> : !p || empty ? (
        <p className="text-sm text-muted">{tr.tasks.preview.empty}</p>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-1.5 text-sm">
            <Badge tone="bad">{tr.tasks.preview.findingCount(p.finding_count)}</Badge>
            <Badge tone="neutral">{tr.tasks.preview.pageCount(p.page_count)}</Badge>
            <span className="text-muted">{tr.tasks.preview.highestRisk}</span>
            <TaskRiskBadge risk={p.highest_risk} />
          </div>
          {p.sample_message_tr && <p className="text-sm">{p.sample_message_tr}</p>}
          <CreateTaskFields channel={channel} setChannel={setChannel} title={title} setTitle={setTitle} assignee={assignee} setAssignee={setAssignee} />
        </div>
      )}
      <div className="mt-2"><ErrorNote error={mutate.error} /></div>
    </Dialog>
  );
}

export function taskBoardColumnTone(statuses: TaskStatus[]): Tone {
  if (statuses.includes("completed")) return "ok";
  if (statuses.includes("failed") || statuses.includes("rejected")) return "bad";
  return "neutral";
}

export type { Task };
