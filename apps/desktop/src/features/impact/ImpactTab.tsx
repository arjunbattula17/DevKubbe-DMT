// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Etki Ölçümü (Faz 15): tamamlanan bir görevin ardından önce/sonra 28 günlük pencere, site geneli
 * trend kontrol grubu olarak kullanılır. Yeni dış ağ isteği yoktur — zaten ingest edilmiş GSC verisi
 * ve görev tamamlanma tarihi üzerinde SQL. Dil her zaman "değişiklik sonrası"dır; nedensellik iddiası yok. */
import { Plus } from "lucide-react";
import { useState } from "react";
import {
  useAddImpactCalendarNote, useImpactCalendar, useImpactMeasurableTasks, useImpactMeasure,
} from "@/api/hooks";
import type { ImpactTotals } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Input, Select, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { gunYil, tarihSaat } from "@/lib/format";

const s = tr.impactTab;

function deltaTone(v: number | null | undefined): "ok" | "warn" | "neutral" {
  if (v === null || v === undefined) return "neutral";
  return v >= 0 ? "ok" : "warn";
}

function fmtDelta(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return `${v >= 0 ? "+" : ""}${v}%`;
}

function TotalsRow({ label, before, after, delta }: { label: string; before: ImpactTotals; after: ImpactTotals; delta: number | null }) {
  return (
    <tr>
      <Td className="font-medium">{label}</Td>
      <Td className="text-xs">{before.clicks}</Td>
      <Td className="text-xs">{after.clicks}</Td>
      <Td><Badge tone={deltaTone(delta)}>{fmtDelta(delta)}</Badge></Td>
      <Td className="text-xs text-muted">{before.days}/{after.days}</Td>
    </tr>
  );
}

function CalendarCard({ projectId }: { projectId: number }) {
  const notes = useImpactCalendar(projectId);
  const add = useAddImpactCalendarNote(projectId);
  const [kind, setKind] = useState("manual");
  const [dateStart, setDateStart] = useState("");
  const [title, setTitle] = useState("");
  const c = s.calendar;
  return (
    <Card title={c.title}>
      {notes.isLoading ? <Spinner /> : !notes.data?.length ? <EmptyState title={c.empty} /> : (
        <Table head={[c.kind, c.date, c.note]}>
          {notes.data.map((n) => (
            <tr key={`${n.source}-${n.id ?? n.date_start}-${n.kind}-${n.title_tr}`}>
              <Td className="text-xs">{n.kind_tr}</Td>
              <Td className="whitespace-nowrap text-xs">{gunYil(n.date_start)}{n.date_end && n.date_end !== n.date_start ? ` – ${gunYil(n.date_end)}` : ""}</Td>
              <Td className="text-xs text-muted">{n.title_tr}{n.note_tr ? ` — ${n.note_tr}` : ""}</Td>
            </tr>
          ))}
        </Table>
      )}
      <div className="mt-4 border-t border-line pt-4">
        <h3 className="mb-2 text-sm font-medium">{c.addTitle}</h3>
        <div className="flex flex-wrap items-end gap-2">
          <Field label={c.kind}>
            <Select className="w-auto" value={kind} onChange={(e) => setKind(e.target.value)}>
              {Object.entries(c.kinds).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </Select>
          </Field>
          <Field label={c.date}>
            <Input type="date" className="w-auto" value={dateStart} onChange={(e) => setDateStart(e.target.value)} />
          </Field>
          <div className="min-w-64 flex-1">
            <Field label={c.titleLabel}>
              <Input placeholder={c.titlePlaceholder} value={title} onChange={(e) => setTitle(e.target.value)} />
            </Field>
          </div>
          <Button icon={<Plus className="size-4" />} busy={add.isPending}
                  disabled={!dateStart || !title.trim()}
                  onClick={() => add.mutate({ kind, date_start: dateStart, title_tr: title }, { onSuccess: () => setTitle("") })}>
            {c.add}
          </Button>
        </div>
      </div>
      <ErrorNote error={add.error} />
    </Card>
  );
}

export function ImpactTab({ projectId }: { projectId: number }) {
  const tasks = useImpactMeasurableTasks(projectId);
  const [taskId, setTaskId] = useState<number | null>(null);
  const measure = useImpactMeasure(taskId);

  return (
    <div className="space-y-4">
      <Card title={s.title}>
        <p className="mb-3 text-sm text-muted">{s.intro}</p>
        {tasks.isLoading ? <Spinner /> : !tasks.data?.length ? <EmptyState title={s.noTasks} /> : (
          <Field label={s.taskLabel}>
            <Select value={taskId ?? ""} onChange={(e) => setTaskId(e.target.value ? Number(e.target.value) : null)}>
              <option value="">{s.taskPlaceholder}</option>
              {tasks.data.map((t) => (
                <option key={t.id} value={t.id}>{t.title_tr} — {tarihSaat(t.completed_at)}</option>
              ))}
            </Select>
          </Field>
        )}
        <ErrorNote error={measure.error} />
      </Card>

      {taskId && measure.isLoading && <Spinner />}
      {taskId && measure.data && !measure.data.measurable && (
        <Card title={s.notMeasurable}>
          <p className="text-sm text-muted">{measure.data.reason_tr}</p>
        </Card>
      )}
      {taskId && measure.data?.measurable && measure.data.page && measure.data.site_control && (
        <Card title={measure.data.task_title_tr}>
          <p className="mb-1 text-xs text-muted">{s.anchor(measure.data.anchor_pacific_date ?? "")}</p>
          <p className="mb-3 text-xs text-muted">{s.windowDays(measure.data.window_days ?? 0)}</p>
          {measure.data.partial_window_tr && <p className="mb-3 text-xs text-warn">{measure.data.partial_window_tr}</p>}
          <p className="mb-2 text-sm font-medium">{s.pageSection}</p>
          <Table head={["", s.before, s.after, s.delta, s.days]}>
            <TotalsRow label={s.clicks} before={measure.data.page.before} after={measure.data.page.after}
                       delta={measure.data.page.clicks_delta_pct} />
          </Table>
          <p className="mt-4 mb-2 text-sm font-medium">{s.siteSection}</p>
          <Table head={["", s.before, s.after, s.delta, s.days]}>
            <TotalsRow label={s.clicks} before={measure.data.site_control.before} after={measure.data.site_control.after}
                       delta={measure.data.site_control.clicks_delta_pct} />
          </Table>
          <p className="mt-4 text-sm">
            {s.relativeDelta}{": "}<Badge tone={deltaTone(measure.data.relative_clicks_delta_pct)}>
              {fmtDelta(measure.data.relative_clicks_delta_pct)}
            </Badge>
          </p>
          <p className="mt-3 text-xs text-muted">{measure.data.language_note_tr}</p>
        </Card>
      )}

      <CalendarCard projectId={projectId} />
    </div>
  );
}
