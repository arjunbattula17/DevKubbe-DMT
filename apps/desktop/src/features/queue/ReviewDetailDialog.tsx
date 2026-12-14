// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kontrol Kuyruğu kaydının ayrıntısı: hücreleri işaretle, not, UI testi (ekran görüntüleriyle), Claude incelemesi. */
import { Bot, ExternalLink, FileText, MonitorPlay } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router";
import { useUiTestScreenshot } from "@/api/hooks";
import { useCore } from "@/api/core";
import { Badge, Button, Dialog, ErrorNote, Spinner, Textarea, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { tarihSaat } from "@/lib/format";
import {
  type ReviewItemDetail,
  type ReviewStatus,
  type ReviewUiTestResult,
  useReviewInspect,
  useReviewItem,
  useReviewSetCells,
  useReviewSetNote,
  useReviewSetStatus,
  useReviewUiTest,
} from "./api";
import { CellsEditor } from "./CellMatrix";

const q = tr.queue;
const d = q.detail;

export const STATUS_TONE: Record<ReviewStatus, Tone> = {
  bekliyor: "warn", inceleniyor: "info", sorunlu: "bad", tamam: "ok", atlandi: "neutral",
};

export function ReviewStatusBadge({ status }: { status: ReviewStatus }) {
  return <Badge tone={STATUS_TONE[status]}>{q.status[status] ?? status}</Badge>;
}

function Section({ title, children, actions }: { title: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  );
}

function Screenshot({ projectId, resultId }: { projectId: number; resultId: number }) {
  const shot = useUiTestScreenshot(projectId, resultId);
  if (shot.isLoading) return <Spinner />;
  if (!shot.data) return <p className="text-xs text-muted">{d.noScreenshot}</p>;
  return (
    <img src={`data:${shot.data.content_type};base64,${shot.data.data_base64}`} alt={d.screenshot}
      className="max-h-96 max-w-full rounded-md border border-line object-contain object-left-top" />
  );
}

function deviceLabel(device: string): string {
  return device === "mobile-landscape" ? d.landscape : q.device[device] ?? device;
}

function UiResultRow({ projectId, r }: { projectId: number; r: ReviewUiTestResult }) {
  const [show, setShow] = useState(false);
  const tone: Tone = r.status === "ok" ? "ok" : r.status === "fail" ? "bad" : "warn";
  return (
    <li className="space-y-2 py-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="w-40 font-medium">{`${q.theme[r.theme] ?? r.theme} · ${deviceLabel(r.device)}`}</span>
        <Badge tone={tone}>{d.uiStatus[r.status] ?? r.status}</Badge>
        {r.has_overflow ? <Badge tone="bad">{d.overflow}</Badge> : null}
        {r.contrast_issues.length > 0 && <Badge tone="warn">{d.contrast(r.contrast_issues.length)}</Badge>}
        {r.console_errors.length > 0 && <Badge tone="warn">{d.console(r.console_errors.length)}</Badge>}
        {r.error_tr && <span className="text-xs text-bad">{r.error_tr}</span>}
        {r.has_screenshot && (
          <Button size="sm" variant="ghost" className="ml-auto" onClick={() => setShow((v) => !v)}>{show ? d.hideShot : d.showShot}</Button>
        )}
      </div>
      {show && <Screenshot projectId={projectId} resultId={r.id} />}
    </li>
  );
}

function UiTestSection({ item, canEdit }: { item: ReviewItemDetail; canEdit: boolean }) {
  const run = useReviewUiTest();
  const ui = item.uitest;
  return (
    <Section
      title={d.uitest}
      actions={canEdit && (
        <Button size="sm" icon={<MonitorPlay className="size-3.5" />} busy={run.isPending} onClick={() => run.mutate(item.id)}>{d.runUitest}</Button>
      )}
    >
      {run.isSuccess && <p className="text-sm text-ok">{d.uitestQueued}</p>}
      <ErrorNote error={run.error} />
      {!ui ? (
        <p className="text-sm text-muted">{d.uitestNone}</p>
      ) : (
        <div className="space-y-1">
          <p className="text-xs text-muted">{`${d.uitestAt(tarihSaat(ui.at))} · ${d.uitestCounts(ui.ok, ui.fail, ui.error)}`}</p>
          {!ui.fresh && <p className="text-xs text-warn">{d.uitestStale}</p>}
          {ui.results && ui.results.length > 0 && (
            <ul className="divide-y divide-line">
              {ui.results.map((r) => <UiResultRow key={r.id} projectId={item.project_id} r={r} />)}
            </ul>
          )}
        </div>
      )}
    </Section>
  );
}

function ClaudeSection({ item, canEdit }: { item: ReviewItemDetail; canEdit: boolean }) {
  const inspect = useReviewInspect();
  const run = item.claude_run;
  const running = run?.status === "kuyrukta" || run?.status === "calisiyor";
  const skipped = inspect.data?.skipped ?? [];
  return (
    <Section
      title={d.claude}
      actions={canEdit && item.open && (
        <Button size="sm" variant="primary" icon={<Bot className="size-3.5" />} busy={inspect.isPending} disabled={running}
          onClick={() => inspect.mutate([item.id])}>
          {d.inspect}
        </Button>
      )}
    >
      <p className="text-xs text-muted">{d.claudeHint}</p>
      <ErrorNote error={inspect.error} />
      {skipped.map((s) => <p key={`${s.project_id}-${s.text_tr}`} className="text-sm text-warn">{s.text_tr}</p>)}
      {inspect.data && inspect.data.started.length > 0 && <p className="text-sm text-ok">{q.inspectResult.started(inspect.data.started.length)}</p>}
      {run ? (
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <span>{d.claudeRun(run.id)}</span>
          <Badge tone={running ? "info" : run.status === "tamam" ? "ok" : run.status === "hata" ? "bad" : "neutral"}>{d.claudeRunStatus[run.status] ?? run.status}</Badge>
          <span className="text-xs text-muted">{tarihSaat(run.finished_at ?? run.created_at)}</span>
          {run.error_tr && <span className="text-xs text-bad">{run.error_tr}</span>}
        </p>
      ) : (
        <p className="text-sm text-muted">{d.claudeNever}</p>
      )}
      {item.claude_note_tr && (
        <div className="rounded-lg border border-line bg-panel-2 px-3 py-2">
          <p className="text-xs font-medium text-muted">{d.claudeNote}</p>
          <p className="whitespace-pre-wrap break-words text-sm">{item.claude_note_tr}</p>
        </div>
      )}
    </Section>
  );
}

function NoteSection({ item, canEdit }: { item: ReviewItemDetail; canEdit: boolean }) {
  const save = useReviewSetNote();
  const [text, setText] = useState(item.note_tr ?? "");
  const dirty = text !== (item.note_tr ?? "");
  return (
    <Section title={d.note}>
      {canEdit ? (
        <>
          <Textarea value={text} placeholder={d.notePlaceholder} maxLength={4000} onChange={(e) => setText(e.target.value)} />
          <div className="flex items-center gap-2">
            <Button size="sm" disabled={!dirty} busy={save.isPending} onClick={() => save.mutate({ id: item.id, note: text })}>{d.saveNote}</Button>
            {save.isSuccess && !dirty && <span className="text-xs text-ok">{d.noteSaved}</span>}
          </div>
          <ErrorNote error={save.error} />
        </>
      ) : (
        <p className="whitespace-pre-wrap text-sm">{item.note_tr ?? tr.common.dash}</p>
      )}
    </Section>
  );
}

function Body({ item }: { item: ReviewItemDetail }) {
  const { edit } = useCan();
  const cells = useReviewSetCells();
  const { bridge } = useCore();
  const open = (url: string) => (bridge ? void bridge.openUrl(url) : window.open(url, "_blank", "noopener"));
  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <ReviewStatusBadge status={item.status} />
          <Badge>{q.source[item.source] ?? item.source}</Badge>
          {item.change_kind && <Badge tone="info">{q.changeKind[item.change_kind] ?? item.change_kind}</Badge>}
          {item.change_count > 1 && <Badge tone="warn">{q.changedTimes(item.change_count)}</Badge>}
          <span className="text-sm text-muted">{item.project_name}</span>
        </div>
        <p className="break-all font-mono text-sm">{item.url}</p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" icon={<ExternalLink className="size-3.5" />} onClick={() => open(item.url)}>{d.openLive}</Button>
          {item.page_id && (
            <Link to={`/sayfalar/${item.page_id}`} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-panel px-2.5 text-ui font-medium hover:bg-panel-2">
              <FileText className="size-3.5" />
              {d.pageDetail}
            </Link>
          )}
        </div>
        <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[10rem_1fr]">
          <dt className="text-muted">{d.reason}</dt>
          <dd>{item.reason_tr}</dd>
          {item.fields_tr && (
            <>
              <dt className="text-muted">{d.fields}</dt>
              <dd>{item.fields_tr}</dd>
            </>
          )}
          <dt className="text-muted">{d.added}</dt>
          <dd>{d.addedBy(tarihSaat(item.created_at), item.created_by ?? tr.common.dash)}</dd>
          {item.last_change_at && item.change_count > 1 && (
            <>
              <dt className="text-muted">{d.lastChange}</dt>
              <dd>{tarihSaat(item.last_change_at)}</dd>
            </>
          )}
          {item.closed_at && (
            <>
              <dt className="text-muted">{d.closed}</dt>
              <dd>{d.addedBy(tarihSaat(item.closed_at), item.closed_by ?? tr.common.dash)}</dd>
            </>
          )}
        </dl>
      </div>

      <Section title={d.matrix}>
        <p className="text-xs text-muted">{d.matrixHint}</p>
        <CellsEditor item={item} canEdit={edit && item.open} busy={cells.isPending} onMark={(c) => cells.mutate({ id: item.id, cells: c })} />
        <ErrorNote error={cells.error} />
      </Section>

      <NoteSection key={item.id} item={item} canEdit={edit} />
      <ClaudeSection item={item} canEdit={edit} />
      <UiTestSection item={item} canEdit={edit} />

      {item.events.length > 0 && (
        <details className="rounded-lg border border-line px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium">{d.events}</summary>
          <ul className="mt-2 space-y-1 text-xs">
            {item.events.map((e) => (
              <li key={e.id} className="flex gap-2">
                <span className="shrink-0 text-muted">{tarihSaat(e.at)}</span>
                <span className="min-w-0 break-words">{e.detail_tr}</span>
                {e.actor && <span className="ml-auto shrink-0 text-muted">{e.actor}</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
      {item.history.length > 0 && (
        <details className="rounded-lg border border-line px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium">{d.history}</summary>
          <ul className="mt-2 space-y-1 text-xs text-muted">
            {item.history.map((h) => <li key={h.id}>{d.historyLine(h.id, q.status[h.status] ?? h.status, tarihSaat(h.closed_at ?? h.created_at))}</li>)}
          </ul>
        </details>
      )}
    </div>
  );
}

export function ReviewDetailDialog({ itemId, onClose }: { itemId: number | null; onClose: () => void }) {
  const item = useReviewItem(itemId);
  const status = useReviewSetStatus();
  const { edit } = useCan();
  const data = item.data;
  const set = (s: ReviewStatus) => data && status.mutate({ id: data.id, status: s });
  return (
    <Dialog
      open={itemId !== null}
      onClose={() => {
        status.reset();
        onClose();
      }}
      wide
      title={data ? <span className="break-all font-mono text-base">{data.path}</span> : d.title}
      footer={
        <>
          {edit && data && (data.open ? (
            <>
              <Button variant="ghost" busy={status.isPending && status.variables?.status === "atlandi"} onClick={() => set("atlandi")}>{d.actions.skip}</Button>
              {data.status !== "sorunlu" && (
                <Button variant="danger" busy={status.isPending && status.variables?.status === "sorunlu"} onClick={() => set("sorunlu")}>{d.actions.problem}</Button>
              )}
              <Button variant="primary" busy={status.isPending && status.variables?.status === "tamam"} onClick={() => set("tamam")}>{d.actions.done}</Button>
            </>
          ) : (
            <Button busy={status.isPending} onClick={() => set("bekliyor")}>{d.actions.reopen}</Button>
          ))}
          <Button onClick={onClose}>{d.close}</Button>
        </>
      }
    >
      {item.isLoading ? <Spinner /> : item.error ? <ErrorNote error={item.error} /> : data && (
        <div className="space-y-3">
          <ErrorNote error={status.error} />
          {status.data?.coverage_tr && <p className="text-sm text-muted">{status.data.coverage_tr}</p>}
          <Body item={data} />
        </div>
      )}
    </Dialog>
  );
}
