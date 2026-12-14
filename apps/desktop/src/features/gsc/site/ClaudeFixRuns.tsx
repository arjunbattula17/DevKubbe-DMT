// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 36: "Sorunu çöz" ile başlatılan Claude düzeltme çalışmaları. Claude dosyaları projenin ana
 * klasöründe düzenler; commit/push asla yapmaz (bkz. core/src/pcc/claude/runner.py). Burada yalnız
 * sonucu (diff, değişen dosyalar, uyarılar) gösterip inceleme/onay/geri alma akışını sunuyoruz —
 * "Düzeltmeyi uygula" bu onaydan tamamen ayrı, hâlâ elle tıklanan bir adımdır.
 * `ClaudeFixRunDetail` kendi başına çalışır (inceleme/geri alma durumunu kendi yönetir): Faz 50'de aynı
 * bileşen Yayın Merkezi'nde deploy hatası düzeltmeleri için de kullanılıyor (bkz. CoolifyParts.tsx). */
import { useEffect, useState } from "react";
import { useClaudeFixRun, useClaudeFixRuns, useReviewClaudeFixRun, useRevertClaudeFixRun, useStartClaudeFixRun } from "@/api/hooks";
import type { ClaudeFixRun, ClaudeFixRunStatus } from "@/api/types";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Spinner, Table, Td, Textarea } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { tarihSaat } from "@/lib/format";

const st = tr.searchConsole.reasons;
const cf = st.claudeFix;

function statusTone(status: ClaudeFixRunStatus) {
  if (status === "tamam") return "ok" as const;
  if (status === "hata") return "bad" as const;
  if (status === "iptal") return "neutral" as const;
  return "info" as const;
}

export function ClaudeFixRunDetail({ run, projectId }: { run: ClaudeFixRun; projectId: number }) {
  const [note, setNote] = useState("");
  const [revertOpen, setRevertOpen] = useState(false);
  const review = useReviewClaudeFixRun(projectId);
  const revert = useRevertClaudeFixRun(projectId);
  const canReview = run.status === "tamam" && run.review_state === "bekliyor";
  const canRevert = run.status === "tamam" && (run.review_state === "bekliyor" || run.review_state === "reddedildi");
  return (
    <div className="space-y-3 rounded-md border border-line p-3">
      <ErrorNote error={review.error ?? revert.error} />
      {run.agent_name && <p className="text-xs text-info">{cf.ranOn(run.agent_name, run.started_by ?? null)}</p>}
      {(run.result_tr || run.error_tr) && (
        <p className="text-sm">
          <span className="font-medium">{run.error_tr ? cf.errorLabel : cf.resultLabel}{":"}</span>{" "}
          <span className={run.error_tr ? "text-bad" : "whitespace-pre-line"}>{run.error_tr ?? run.result_tr}</span>
        </p>
      )}
      {run.warnings.length > 0 && (
        <div className="space-y-1">
          <h4 className="text-sm font-medium text-warn">{cf.warnings}</h4>
          <ul className="list-inside list-disc text-xs text-warn">
            {run.warnings.map((w, i) => <li key={i}>{w}</li>)}
          </ul>
        </div>
      )}
      <div className="space-y-1">
        <h4 className="text-sm font-medium">{cf.changedFiles}</h4>
        {run.changed_files.length === 0 ? (
          <p className="text-xs text-muted">{cf.noChangedFiles}</p>
        ) : (
          <Table head={[cf.columns.file, cf.columns.added, cf.columns.deleted, cf.columns.badges]} numeric={[1, 2]}>
            {run.changed_files.map((f) => (
              <tr key={f.path}>
                <Td className="max-w-xs break-all font-mono text-xs">{f.path}</Td>
                <Td className="tabular text-right text-xs text-ok">{f.added ?? tr.common.dash}</Td>
                <Td className="tabular text-right text-xs text-bad">{f.deleted ?? tr.common.dash}</Td>
                <Td className="space-x-1">
                  {f.was_dirty_before && <Badge tone="warn">{cf.badgeDirty}</Badge>}
                  {f.sensitive && <Badge tone="bad">{cf.badgeSensitive}</Badge>}
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </div>
      {run.diff_text && (
        <details className="text-xs">
          <summary className="cursor-pointer text-sm font-medium">{cf.diff}</summary>
          <pre className="mt-2 max-h-96 overflow-auto rounded bg-panel-2 p-2 font-mono text-xs">{run.diff_text}</pre>
        </details>
      )}
      {run.review_state === "onaylandi" && (
        <p className="text-xs text-muted">{run.kind === "deploy" ? cf.nextStepDeploy : run.kind === "calendar" ? tr.calendar.claude.nextStep : cf.nextStep}</p>
      )}
      {run.reviewed_by && <p className="text-xs text-muted">{cf.reviewed(run.reviewed_by)}</p>}
      {canReview && (
        <div className="space-y-2">
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder={cf.reviewNote} rows={2} />
          <div className="flex flex-wrap gap-1.5">
            <Button size="sm" variant="primary" busy={review.isPending} onClick={() => review.mutate({ runId: run.id, approve: true, note_tr: note || undefined }, { onSuccess: () => setNote("") })}>
              {cf.approve}
            </Button>
            <Button size="sm" variant="ghost" busy={review.isPending} onClick={() => review.mutate({ runId: run.id, approve: false, note_tr: note || undefined }, { onSuccess: () => setNote("") })}>
              {cf.reject}
            </Button>
          </div>
        </div>
      )}
      {canRevert && (
        <Button size="sm" variant="ghost" onClick={() => setRevertOpen(true)}>{cf.revert}</Button>
      )}
      <Dialog
        open={revertOpen}
        onClose={() => setRevertOpen(false)}
        title={cf.revertConfirmTitle}
        footer={
          <>
            <Button variant="ghost" onClick={() => setRevertOpen(false)}>{st.cancel}</Button>
            <Button variant="primary" busy={revert.isPending}
              onClick={() => revert.mutate({ runId: run.id }, { onSuccess: () => setRevertOpen(false) })}>
              {cf.revert}
            </Button>
          </>
        }
      >
        <p className="text-sm">{cf.revertConfirmBody}</p>
      </Dialog>
    </div>
  );
}

export function ClaudeFixRuns({ projectId }: { projectId: number }) {
  const runs = useClaudeFixRuns(projectId);
  const [selected, setSelected] = useState<number | null>(null);

  useEffect(() => {
    if (selected === null && runs.data && runs.data.length > 0) setSelected(runs.data[0]!.id);
  }, [runs.data, selected]);

  const detail = useClaudeFixRun(selected);
  const retry = useStartClaudeFixRun(projectId);
  const run = detail.data;

  return (
    <Card title={cf.title} actions={<Button size="sm" variant="ghost" busy={retry.isPending} onClick={() => retry.mutate(undefined)}>{cf.retry}</Button>}>
      <div className="space-y-4">
        <ErrorNote error={runs.error ?? detail.error ?? retry.error} />
        {retry.data?.skipped_tr && <p className="text-sm text-warn">{cf.skipped(retry.data.skipped_tr)}</p>}
        {retry.data?.run_id && <p className="text-sm text-ok">{cf.started}</p>}
        {runs.isLoading ? (
          <Spinner />
        ) : !runs.data || runs.data.length === 0 ? (
          <EmptyState title={cf.empty} />
        ) : (
          <>
            <Table head={[cf.listColumns.run, cf.listColumns.status, cf.listColumns.review, cf.listColumns.time]}>
              {runs.data.map((r) => (
                <tr
                  key={r.id}
                  tabIndex={0}
                  aria-selected={r.id === selected}
                  className={cn("cursor-pointer hover:bg-panel-2 focus:bg-panel-2 focus:outline-none", r.id === selected && "bg-panel-2/60")}
                  onClick={() => setSelected(r.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelected(r.id);
                    }
                  }}
                >
                  <Td className="text-xs">#{r.id}</Td>
                  <Td><Badge tone={statusTone(r.status)}>{cf.status[r.status] ?? r.status}</Badge></Td>
                  <Td><Badge tone={r.review_state === "onaylandi" ? "ok" : r.review_state === "reddedildi" ? "bad" : "neutral"}>{cf.reviewState[r.review_state] ?? r.review_state}</Badge></Td>
                  <Td className="whitespace-nowrap text-xs text-muted">{r.finished_at ? tarihSaat(r.finished_at) : r.started_at ? tarihSaat(r.started_at) : tarihSaat(r.created_at)}</Td>
                </tr>
              ))}
            </Table>

            {detail.isLoading ? <Spinner /> : run ? <ClaudeFixRunDetail run={run} projectId={projectId} /> : null}
          </>
        )}
      </div>
    </Card>
  );
}
