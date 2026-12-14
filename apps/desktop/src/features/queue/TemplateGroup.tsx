// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kontrol Kuyruğu şablon grubu (Faz 74): aynı klasördeki sayfalar aynı tasarımı paylaşır. Grup satırında içerik
 *  türleri ve temsilcileri, tek tıkla "Temsilcileri Claude'a incelet", eksik UI testlerini çalıştırma ve
 *  "Grubu tamamla" (önizleme → onay) bulunur. Kapanma her zaman kullanıcının onayıyladır. */
import { Bot, ChevronDown, ChevronRight, CircleCheck, Layers, MonitorPlay } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Dialog, ErrorNote, Spinner } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { type ReviewTemplate, useReviewBulkUiTest, useReviewInspect, useReviewTemplateComplete } from "./api";

const t = tr.queue.template;

export interface TemplateOutcome {
  ok: string | null;
  warn: string[];
}

const STATE_TONE = { checked: "ok", problem: "bad", waiting: "warn" } as const;

export function TemplateHeaderRow({ group, canEdit, expanded, hiddenCount, onToggle, onOutcome }: {
  group: ReviewTemplate;
  canEdit: boolean;
  expanded: boolean;
  hiddenCount: number;
  onToggle: () => void;
  onOutcome: (o: TemplateOutcome) => void;
}) {
  const inspect = useReviewInspect();
  const uitest = useReviewBulkUiTest();
  const [completeOpen, setCompleteOpen] = useState(false);
  const q = tr.queue;
  const uitestIds = group.uitest_ids.length ? group.uitest_ids : group.open_ids;
  return (
    <tr className="bg-panel-2/60" data-template={group.key}>
      <td colSpan={6} className="px-3 py-2.5">
        <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
          <div className="min-w-0 flex-1 space-y-1">
            <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
              <Layers className="size-4 text-info" aria-hidden />
              <span className="font-mono text-xs">{t.title(group.key)}</span>
              <Badge>{t.pages(group.open, group.done)}</Badge>
            </p>
            <ul className="flex flex-wrap gap-1.5 text-xs">
              {group.variants.map((v) => (
                <li key={v.key}>
                  <Badge tone={STATE_TONE[v.rep_state]}>
                    {t.variant(v.label_tr, v.count)}
                  </Badge>
                  <span className="ml-1 text-muted">{t.repLine(v.rep_path, t.repState[v.rep_state] ?? v.rep_state)}</span>
                </li>
              ))}
            </ul>
            <p className="text-xs text-muted">{t.hint}</p>
          </div>
          {canEdit && (
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="primary" icon={<Bot className="size-3.5" />} busy={inspect.isPending}
                disabled={group.inspect_ids.length === 0} title={group.inspect_ids.length === 0 ? t.inspectNone : undefined}
                onClick={() => inspect.mutate(group.inspect_ids, {
                  onSuccess: (r) => onOutcome({
                    ok: r.started.length ? q.inspectResult.started(r.started.length) : null,
                    warn: r.skipped.map((s) => q.inspectResult.skippedLine(s.project_name ?? tr.common.dash, s.text_tr)),
                  }),
                })}>
                {t.inspect(group.inspect_ids.length)}
              </Button>
              <Button size="sm" icon={<MonitorPlay className="size-3.5" />} busy={uitest.isPending}
                onClick={() => uitest.mutate(uitestIds, { onSuccess: (r) => onOutcome({ ok: q.bulk.uitestQueued(r.jobs.length), warn: [] }) })}>
                {group.uitest_ids.length ? t.uitest(group.uitest_ids.length) : t.uitestAll}
              </Button>
              <Button size="sm" icon={<CircleCheck className="size-3.5" />} disabled={group.ready_ids.length === 0}
                onClick={() => setCompleteOpen(true)}>
                {t.complete(group.ready_ids.length)}
              </Button>
            </div>
          )}
        </div>
        <ErrorNote error={inspect.error ?? uitest.error} />
        {hiddenCount > 0 || expanded ? (
          <button type="button" className="mt-1.5 inline-flex items-center gap-1 text-xs text-accent hover:underline" onClick={onToggle}>
            {expanded ? <ChevronDown className="size-3.5" aria-hidden /> : <ChevronRight className="size-3.5" aria-hidden />}
            {expanded ? t.showReps : t.showAll(group.open)}
          </button>
        ) : null}
        {completeOpen && (
          <TemplateCompleteDialog group={group} onClose={() => setCompleteOpen(false)}
            onDone={(n) => { setCompleteOpen(false); onOutcome({ ok: t.closed(n), warn: [] }); }} />
        )}
      </td>
    </tr>
  );
}

function TemplateCompleteDialog({ group, onClose, onDone }: { group: ReviewTemplate; onClose: () => void; onDone: (closed: number) => void }) {
  const preview = useReviewTemplateComplete();
  const run = useReviewTemplateComplete();
  const { mutate } = preview;
  useEffect(() => {
    mutate({ project_id: group.project_id, key: group.key, confirm: false });
  }, [mutate, group.project_id, group.key]);
  const data = preview.data;
  return (
    <Dialog open onClose={onClose} wide title={t.dialogTitle(group.key)}
      footer={
        <>
          <Button onClick={onClose}>{t.cancel}</Button>
          <Button variant="primary" busy={run.isPending} disabled={!data || data.ready.length === 0}
            onClick={() => run.mutate({ project_id: group.project_id, key: group.key, confirm: true }, { onSuccess: (r) => onDone(r.closed.length) })}>
            {t.confirm}
          </Button>
        </>
      }>
      {preview.isPending || !data ? (preview.error ? <ErrorNote error={preview.error} /> : <Spinner />) : (
        <div className="space-y-3 text-sm">
          {data.ready.length === 0 ? <p className="text-warn">{t.dialogNone}</p> : (
            <div>
              <p className="font-medium text-ok">{t.dialogReady(data.ready.length)}</p>
              <ul className="mt-1 max-h-48 overflow-y-auto font-mono text-xs">
                {data.ready.map((r) => <li key={r.id}>{r.path}</li>)}
              </ul>
            </div>
          )}
          {data.blocked.length > 0 && (
            <div>
              <p className="font-medium text-warn">{t.dialogBlocked(data.blocked.length)}</p>
              <ul className="mt-1 max-h-48 space-y-0.5 overflow-y-auto text-xs">
                {data.blocked.map((b) => <li key={b.id}><span className="font-mono">{b.path}</span>{` — ${b.text_tr}`}</li>)}
              </ul>
            </div>
          )}
          <p className="text-xs text-muted">{t.dialogNote}</p>
          <ErrorNote error={run.error} />
        </div>
      )}
    </Dialog>
  );
}
