// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Görev ayrıntısının ekip parçaları (Faz 42): atama, süreli üstlenme, görev kodu ve yorumlar (@bahsetme). */
import { useState } from "react";
import {
  useTaskAssign,
  useTaskClaim,
  useTaskComments,
  useTaskCommentAdd,
  useTaskCommentDelete,
  useTaskCommentEdit,
  useTaskRelease,
  useTeamMembers,
} from "@/api/hooks";
import { ApiError } from "@/api/client";
import type { TaskComment, TaskDetail } from "@/api/types";
import { Badge, Button, Dialog, ErrorNote, Select, Spinner, Textarea } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { saat, tarihSaat } from "@/lib/format";

const t = tr.tasks.team;

/** Atanan kişi, üstlen/bırak düğmeleri ve commit için görev kodu. Masaüstünde (sunucu yok) yalnız kod görünür. */
export function TaskTeamPanel({ task }: { task: TaskDetail }) {
  const can = useCan();
  const members = useTeamMembers(task.project_id);
  const assign = useTaskAssign();
  const claim = useTaskClaim();
  const release = useTaskRelease();
  const [conflict, setConflict] = useState<string | null>(null);
  const mineClaim = can.meId !== null && task.assignee_user_id === can.meId;

  const doClaim = (force = false) =>
    claim.mutate({ id: task.id, force }, {
      onSuccess: () => setConflict(null),
      onError: (e) => {
        if (!force && e instanceof ApiError && e.status === 409) setConflict(e.message);
      },
    });

  return (
    <div className="space-y-2">
      {can.server && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted">{t.assignee}</span>
          {can.edit ? (
            <Select
              className="w-56"
              aria-label={t.assignTo}
              value={task.assignee_user_id ?? ""}
              disabled={assign.isPending}
              onChange={(e) => assign.mutate({ id: task.id, userId: e.target.value ? Number(e.target.value) : null })}
            >
              <option value="">{t.nobody}</option>
              {(members.data ?? []).map((m) => <option key={m.id} value={m.id}>{m.display_name || m.username}</option>)}
            </Select>
          ) : (
            <span className="text-sm">{task.assignee ?? t.nobody}</span>
          )}
          {task.claim_active && task.assignee && task.claim_expires_at && (
            <Badge tone={mineClaim ? "accent" : "warn"}>{t.claimedUntil(task.assignee, saat(task.claim_expires_at))}</Badge>
          )}
          {can.edit && !(task.claim_active && mineClaim) && (
            <Button size="sm" busy={claim.isPending} onClick={() => doClaim()}>{t.claim}</Button>
          )}
          {can.edit && task.assignee_user_id != null && (mineClaim || can.admin) && (
            <Button size="sm" variant="ghost" busy={release.isPending} onClick={() => release.mutate(task.id)}>{t.release}</Button>
          )}
        </div>
      )}
      <p className="text-xs text-muted">
        <span className="font-mono">{`${t.code}: ${task.code}`}</span>
        {" · "}
        {t.codeHint(task.code)}
      </p>
      {task.commits.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-semibold text-muted">{t.commits}</h4>
          <ul className="space-y-0.5 text-xs">
            {task.commits.map((c) => (
              <li key={c.sha} className="flex flex-wrap items-center gap-1.5">
                <span className="font-mono text-muted">{c.sha.slice(0, 7)}</span>
                <span className="min-w-0 break-words">{c.subject}</span>
                <span className="text-muted">{`· ${c.author ?? tr.common.dash} · ${tarihSaat(c.committed_at ?? c.detected_at)}`}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <ErrorNote error={assign.error ?? release.error ?? (conflict ? null : claim.error)} />
      <Dialog
        open={conflict !== null}
        onClose={() => setConflict(null)}
        title={t.claimTakeTitle}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConflict(null)}>{tr.common.cancel}</Button>
            <Button variant="primary" busy={claim.isPending} onClick={() => doClaim(true)}>{t.claimTakeConfirm}</Button>
          </>
        }
      >
        <p className="text-sm">{conflict}</p>
        <p className="mt-2 text-xs text-muted">{t.claimTakeHint}</p>
      </Dialog>
    </div>
  );
}

function CommentRow({ c, canEdit, admin }: { c: TaskComment; canEdit: boolean; admin: boolean }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const edit = useTaskCommentEdit();
  const remove = useTaskCommentDelete();
  const who = c.author_display || c.author;
  if (c.deleted) {
    return <li className="text-xs italic text-muted">{t.removed(c.deleted_by)}</li>;
  }
  return (
    <li className="rounded-lg border border-line p-2">
      <div className="mb-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
        <span className="font-medium text-ink">{who}</span>
        <span>{tarihSaat(c.created_at)}</span>
        {c.edited_at && <span>{`(${t.edited})`}</span>}
        {canEdit && c.mine && !editing && (
          <Button size="sm" variant="ghost" onClick={() => { setText(c.body ?? ""); setEditing(true); }}>{t.edit}</Button>
        )}
        {canEdit && (c.mine || admin) && !editing && (
          <Button
            size="sm"
            variant="ghost"
            busy={remove.isPending}
            onClick={() => { if (window.confirm(t.confirmRemove)) remove.mutate(c.id); }}
          >
            {t.remove}
          </Button>
        )}
      </div>
      {editing ? (
        <div className="space-y-1.5">
          <Textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} />
          <div className="flex gap-1.5">
            <Button size="sm" variant="primary" busy={edit.isPending} disabled={!text.trim()}
              onClick={() => edit.mutate({ id: c.id, body: text }, { onSuccess: () => setEditing(false) })}>
              {t.save}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>{tr.common.cancel}</Button>
          </div>
        </div>
      ) : (
        <p className="whitespace-pre-wrap break-words text-sm">{c.body}</p>
      )}
      <ErrorNote error={edit.error ?? remove.error} />
    </li>
  );
}

export function TaskComments({ task }: { task: TaskDetail }) {
  const can = useCan();
  const list = useTaskComments(task.id);
  const members = useTeamMembers(task.project_id);
  const add = useTaskCommentAdd();
  const [body, setBody] = useState("");
  const names = (members.data ?? []).map((m) => `@${m.username}`);
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold text-muted">{t.comments}</h4>
      {list.isLoading ? <Spinner /> : (list.data ?? []).length === 0 ? (
        <p className="text-xs text-muted">{t.noComments}</p>
      ) : (
        <ul className="space-y-1.5">
          {(list.data ?? []).map((c) => <CommentRow key={c.id} c={c} canEdit={can.edit} admin={can.admin} />)}
        </ul>
      )}
      <ErrorNote error={list.error} />
      {can.edit && (
        <div className="mt-2 space-y-1.5">
          <Textarea rows={2} value={body} placeholder={t.commentPlaceholder} maxLength={5000} onChange={(e) => setBody(e.target.value)} />
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="primary" busy={add.isPending} disabled={!body.trim()}
              onClick={() => add.mutate({ taskId: task.id, body }, { onSuccess: () => setBody("") })}>
              {t.send}
            </Button>
            {names.length > 0 && <span className="text-xs text-muted">{`${t.mentionHint} ${names.join(" ")}`}</span>}
          </div>
          <ErrorNote error={add.error} />
        </div>
      )}
    </div>
  );
}
