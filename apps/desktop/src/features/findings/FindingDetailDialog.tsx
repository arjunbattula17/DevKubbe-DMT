// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Bulgu ayrıntısı penceresi: önem/risk/durum, mesaj, sayfa bağlantısı, ölçülen/kanıt, durum geçişi, geçmiş.
 * Bulgu listesi, sorun kümeleri ve görev ayrıntısındaki bağlı bulgular aynı pencereyi açar. */
import { useState } from "react";
import { Link } from "react-router";
import { useFindingDetail } from "@/api/hooks";
import { Button, Dialog, ErrorNote, Spinner } from "@/components/ui";
import { CreateTaskFromFindingDialog } from "@/features/tasks/shared";
import { tr } from "@/i18n/tr";
import { tarihSaat } from "@/lib/format";
import { FindingRiskBadge, FindingSeverityBadge, FindingStatusBadge, FindingTransitionButtons } from "./shared";

const f = tr.findings;

export function FindingDetailDialog({ id, onClose }: { id: number | null; onClose: () => void }) {
  const detail = useFindingDetail(id);
  const d = detail.data;
  const [creatingTask, setCreatingTask] = useState(false);
  return (
    <Dialog
      open={id !== null}
      onClose={onClose}
      wide
      title={f.detail.title}
      footer={
        <>
          {d && d.task_id === null && (
            <Button variant="secondary" onClick={() => setCreatingTask(true)}>{tr.tasks.createFromFinding}</Button>
          )}
          <Button onClick={onClose}>{tr.common.close}</Button>
        </>
      }
    >
      {detail.error ? <ErrorNote error={detail.error} /> : !d ? <Spinner /> : (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-1.5">
            <FindingSeverityBadge severity={d.severity} />
            <FindingRiskBadge risk={d.risk} />
            <FindingStatusBadge status={d.status} />
          </div>
          <p className="font-medium">{d.message_tr}</p>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
            <dt className="text-muted">{f.detail.page}</dt>
            <dd className="min-w-0 break-all">
              {d.page_id !== null && d.page_url ? (
                <Link to={`/sayfalar/${d.page_id}`} className="text-accent hover:underline">{d.page_url}</Link>
              ) : f.detail.noPage}
            </dd>
            <dt className="text-muted">{f.detail.rule}</dt>
            <dd className="font-mono">{d.rule_key}</dd>
            <dt className="text-muted">{f.columns.project}</dt>
            <dd>{d.project_name}</dd>
            <dt className="text-muted">{f.columns.priority}</dt>
            <dd title={f.detail.priorityFormula}>{d.priority_score.toFixed(2)}</dd>
            <dt className="text-muted">{f.columns.opened}</dt>
            <dd>{tarihSaat(d.opened_at)}</dd>
          </dl>
          <CreateTaskFromFindingDialog findingId={creatingTask ? d.id : null} onClose={() => setCreatingTask(false)} />
          {Object.keys(d.measured).length > 0 && (
            <div>
              <h4 className="mb-1 text-xs font-semibold text-muted">{f.detail.measured}</h4>
              <pre className="max-h-40 overflow-auto rounded-lg bg-panel-2 p-2 text-xs">{JSON.stringify(d.measured, null, 2)}</pre>
            </div>
          )}
          {d.evidence && Object.keys(d.evidence).length > 0 && (
            <div>
              <h4 className="mb-1 text-xs font-semibold text-muted">{f.detail.evidence}</h4>
              <pre className="max-h-40 overflow-auto rounded-lg bg-panel-2 p-2 text-xs">{JSON.stringify(d.evidence, null, 2)}</pre>
            </div>
          )}
          <div>
            <h4 className="mb-1 text-xs font-semibold text-muted">{f.detail.transition}</h4>
            <FindingTransitionButtons finding={d} />
          </div>
          <div>
            <h4 className="mb-1 text-xs font-semibold text-muted">{f.detail.history}</h4>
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
    </Dialog>
  );
}
