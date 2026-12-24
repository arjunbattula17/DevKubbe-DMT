// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndeksleme → Dizine Ekleme (Faz 64): "Google'a bugün ne gönderildi, sırada ne var?"
 * Üstte bugünün özeti (kalan hak, gönderilen, sıradaki gönderim, onay bekleyen parti), altında gönderim partileri
 * (satıra tıkla → parti ayrıntısı, onay/ret). Parti hazırlama penceredir; 14 günlük geçmiş, Bing/Yandex hakları ve
 * Google hakkının nasıl işlediği (Faz 63: hesap başına ~11/gün, kotada 3 saat bekle) katlanır bölümlerdedir. */
import { Plus } from "lucide-react";
import { useState } from "react";
import { useDecideBatch, useIndexBatch, useIndexBatches, useIndexingQuota, usePrepareBatch } from "@/api/hooks";
import type { GoogleQuotaNextAttempt, IndexBatchStatus, IndexEngine, IndexingGoogleQuota } from "@/api/types";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Field, Input, Segmented, Select, StatCard, Table, Td, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { ayniGun, saat, sayi, tarihSaat } from "@/lib/format";
import { useActivity } from "./activity";
import { QuotaGauge } from "./IndexingHud";
import { ClickRow, Fold, ListSkeleton, More, Note, StatGrid, StatSkeleton } from "./parts";

const t = tr.indexing;
const q = t.quota;

const BATCH_TONE: Record<IndexBatchStatus, Tone> = {
  pending_approval: "warn", approved: "info", running: "info", done: "ok", rejected: "neutral", failed: "bad",
};

const RESULT_TONE: Record<string, Tone> = {
  gonderildi: "ok", dizinde: "ok", kuyrukta: "info", kota: "warn", atlandi: "neutral", reddedildi: "bad", hata: "bad", yetki: "bad",
};

type EngineFilter = IndexEngine | "all";

const when = (iso: string) => (ayniGun(iso, new Date().toISOString()) ? saat(iso) : tarihSaat(iso));

/** Sıradaki gönderimin kısa adı (kart değeri) ve açıklaması (kart notu). */
function nextAttempt(next: GoogleQuotaNextAttempt): { short: string; line: string; check: string | null } {
  const n = q.daily.next;
  const at = next.at ? when(next.at) : null;
  const line = next.kind === "running" ? n.running
    : next.kind === "off" ? n.off
    : next.kind === "retry" && at ? n.retry(at)
    : next.kind === "wait" && at ? n.wait(at)
    : next.kind === "full" && at ? n.full(at)
    : n.send;
  const check = next.check_at && next.kind !== "running" && next.kind !== "off" ? n.check(when(next.check_at)) : null;
  return { short: q.daily.short[next.kind] ?? n.send, line, check };
}

function TodaySummary({ google, waiting }: { google: IndexingGoogleQuota; waiting: number | undefined }) {
  const next = nextAttempt(google.next_attempt);
  const panel = google.gsc_panel_copy_at !== null || google.gsc_panel_used > 0; // Google hakkı eski araçla ortak
  return (
    <StatGrid>
      <StatCard label={q.remainingToday} value={q.ofLimit(google.remaining, google.limit)} tone={google.remaining <= 0 ? "warn" : undefined}
        hint={google.kota_at ? <span className="text-warn">{q.daily.kotaAt(when(google.kota_at))}</span> : panel ? q.accountWidePanel : q.accountWide} />
      <StatCard label={q.sentToday} value={sayi(google.pcc_used + google.gsc_panel_used)}
        hint={panel ? <span title={q.panelCopy(tarihSaat(google.gsc_panel_copy_at))}>{q.sentSplit(google.pcc_used, google.gsc_panel_used)}</span> : undefined} />
      <StatCard label={q.nextTitle} value={<span className="text-lg">{next.short}</span>}
        hint={<><span className="block">{next.line}</span>{next.check && <span className="block">{next.check}</span>}</>} />
      <StatCard label={q.waitingTitle} value={waiting === undefined ? undefined : sayi(waiting)} tone={waiting ? "warn" : undefined}
        hint={waiting ? q.waitingHint : undefined} />
    </StatGrid>
  );
}

function PrepareDialog({ open, projectId, projectName, hasProperty, onClose, onPrepared }: {
  open: boolean;
  projectId: number | null;
  projectName: string;
  hasProperty: boolean;
  onClose: () => void;
  onPrepared: (id: number) => void;
}) {
  const prepare = usePrepareBatch();
  const [engine, setEngine] = useState<IndexEngine>("google");
  const [limit, setLimit] = useState("");
  const p = t.prepare;
  const reason = engine !== "google" && !projectId ? t.reasons.needSite
    : engine === "google" && projectId && !hasProperty ? t.reasons.needProperty : null;
  const close = () => { prepare.reset(); onClose(); };
  return (
    <Dialog
      open={open}
      onClose={close}
      title={p.title}
      footer={
        <>
          <Button variant="ghost" onClick={close}>{p.cancel}</Button>
          <Button
            variant="primary"
            disabled={reason !== null}
            title={reason ?? undefined}
            busy={prepare.isPending}
            onClick={() => prepare.mutate(
              { engine, project_ids: projectId ? [projectId] : null, limit: limit ? Number(limit) : null },
              { onSuccess: (b) => { prepare.reset(); onPrepared(b.id); } },
            )}
          >
            {p.button}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted">{p.scope}</span>
          <Badge tone="accent">{projectId ? projectName : p.allProjects}</Badge>
        </div>
        <p className="text-sm text-muted">{p.intro}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={p.engine} hint={engine !== "google" ? p.singleProject : undefined}>
            <Select value={engine} onChange={(e) => setEngine(e.target.value as IndexEngine)}>
              <option value="google">{t.engines.google}</option>
              <option value="bing">{t.engines.bing}</option>
              <option value="yandex">{t.engines.yandex}</option>
            </Select>
          </Field>
          <Field label={p.limit}>
            <Input type="number" min={1} max={500} value={limit} onChange={(e) => setLimit(e.target.value)} />
          </Field>
        </div>
        {reason && <Note tone="warn">{reason}</Note>}
        <More label={p.rulesTitle}><p>{p.rules}</p></More>
        <ErrorNote error={prepare.error} />
      </div>
    </Dialog>
  );
}

export function BatchDialog({ batchId, onClose }: { batchId: number | null; onClose: () => void }) {
  const query = useIndexBatch(batchId);
  const decide = useDecideBatch();
  const { track } = useActivity();
  // Gönderim partileri (/api/indexing/*) yalnız yöneticiye açık; diğer roller partiyi yalnız görür.
  const can = useCan();
  const b = query.data;
  const b2 = t.batches;
  const counts = b?.summary.results ?? {};
  return (
    <Dialog
      open={batchId !== null}
      onClose={onClose}
      wide
      title={b ? b2.dialogTitle(b.id, b.engine_tr) : tr.common.dash}
      footer={
        <>
          {b?.status === "pending_approval" && can.admin && (
            <>
              <Button variant="ghost" busy={decide.isPending} onClick={() => decide.mutate({ id: b.id, approve: false })}>{b2.reject}</Button>
              <Button variant="primary" busy={decide.isPending} onClick={() => decide.mutate({ id: b.id, approve: true }, { onSuccess: (r) => track(r.job_id) })}>{b2.approve}</Button>
            </>
          )}
          <Button onClick={onClose}>{tr.common.close}</Button>
        </>
      }
    >
      <ErrorNote error={query.error ?? decide.error} />
      {query.isLoading ? <ListSkeleton rows={3} /> : b && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone={BATCH_TONE[b.status]}>{b.status_tr}</Badge>
            <span className="text-muted">{b.project_name ?? b2.manyProjects}</span>
            <span className="text-muted">{tarihSaat(b.created_at)}</span>
          </div>
          {b.status === "pending_approval" && b.target !== null && <p className="text-sm">{b2.approveHint(b.target)}</p>}
          {(b.status === "approved" || b.status === "running") && <p className="text-sm text-info">{b2.running}</p>}
          {b.error_tr && <p className="text-sm text-bad">{b.error_tr}</p>}
          {b.summary.note_tr && <p className="text-sm text-warn">{b.summary.note_tr}</p>}
          {(b.summary.warnings ?? []).length > 0 && (
            <div className="rounded-lg border border-line p-2 text-xs">
              <div className="mb-1 font-medium">{b2.warnings}</div>
              <ul className="list-disc space-y-0.5 pl-4">{(b.summary.warnings ?? []).map((w) => <li key={w}>{w}</li>)}</ul>
            </div>
          )}
          {b.status === "done" && (
            <p className="text-sm">{b2.results(counts.gonderildi ?? 0, counts.dizinde ?? 0, (counts.hata ?? 0) + (counts.yetki ?? 0) + (counts.reddedildi ?? 0))}</p>
          )}
          <Table head={[b2.itemColumns.url, b2.itemColumns.project, b2.itemColumns.reason, b2.itemColumns.result, b2.itemColumns.message]}>
            {(b.items ?? []).map((it) => (
              <tr key={it.id}>
                <Td className="max-w-[22rem] break-all font-mono text-xs">{it.url}</Td>
                <Td className="text-xs">{it.project_name ?? tr.common.dash}</Td>
                <Td className="text-xs">{it.reason_tr ?? tr.common.dash}</Td>
                <Td>{it.result ? <Badge tone={RESULT_TONE[it.result] ?? "neutral"}>{it.result_tr ?? it.result}</Badge> : tr.common.dash}</Td>
                <Td className="text-xs text-muted">{it.message ?? ""}</Td>
              </tr>
            ))}
          </Table>
        </div>
      )}
    </Dialog>
  );
}

function BatchesCard({ projectId, projectName, onOpen, onPrepare }: {
  projectId: number | null;
  projectName: string;
  onOpen: (id: number) => void;
  onPrepare: () => void;
}) {
  const [engine, setEngine] = useState<EngineFilter>("all");
  const list = useIndexBatches(engine === "all" ? "" : engine, projectId ?? undefined);
  const can = useCan();
  const col = t.batches.columns;
  return (
    <Card
      title={
        <span className="flex items-baseline gap-2">
          {t.batches.title}
          {projectId && <span className="text-xs font-normal text-muted">{projectName}</span>}
        </span>
      }
      actions={
        <>
          <Segmented<EngineFilter> label={t.batches.engineFilter} size="sm" value={engine} onChange={setEngine}
            options={{ all: t.batches.allEngines, google: t.engines.google, bing: t.engines.bing, yandex: t.engines.yandex }} />
          {can.admin && <Button variant="primary" size="sm" icon={<Plus className="size-4" />} onClick={onPrepare}>{t.prepare.open}</Button>}
        </>
      }
    >
      <ErrorNote error={list.error} />
      {list.isLoading ? <ListSkeleton /> : !list.data || list.data.length === 0 ? (
        <EmptyState title={t.batches.empty} hint={t.batches.emptyHint} />
      ) : (
        <Table head={[col.id, col.engine, col.project, col.status, col.urls, col.sent, col.created, ""]} numeric={[4, 5]}>
          {list.data.map((b) => (
            <ClickRow key={b.id} testId={`batch-row-${b.id}`} onOpen={() => onOpen(b.id)}>
              <Td className="tabular text-muted">{b.id}</Td>
              <Td className="text-xs">{b.engine_tr}</Td>
              <Td className="text-xs">{b.project_name ?? t.batches.manyProjects}</Td>
              <Td><Badge tone={BATCH_TONE[b.status]}>{b.status_tr}</Badge></Td>
              <Td className="tabular text-right">{sayi(b.url_count)}</Td>
              <Td className="tabular text-right">{sayi(b.sent_count)}</Td>
              <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(b.created_at)}</Td>
            </ClickRow>
          ))}
        </Table>
      )}
    </Card>
  );
}

function HistoryFold({ google }: { google: IndexingGoogleQuota }) {
  const d = q.daily;
  const kotaDays = google.history.filter((h) => h.kota).length;
  return (
    <Fold title={d.historyTitle} hint={google.history.length ? d.historyHint(kotaDays) : undefined}>
      {google.history.length === 0 ? <p className="text-sm text-muted">{d.historyEmpty}</p> : (
        <Table head={[d.columns.day, d.columns.sent, d.columns.kota]} numeric={[1]}>
          {google.history.map((row) => (
            <tr key={row.day}>
              <Td className="text-xs">{row.day}</Td>
              <Td className="tabular text-right">{sayi(row.sent)}</Td>
              <Td><Badge tone={row.kota ? "warn" : "neutral"}>{row.kota ? d.kotaYes : d.kotaNo}</Badge></Td>
            </tr>
          ))}
        </Table>
      )}
    </Fold>
  );
}

export function RequestsTab({ projectId, projectName, hasProperty }: { projectId: number | null; projectName: string; hasProperty: boolean }) {
  const [batchId, setBatchId] = useState<number | null>(null);
  const [preparing, setPreparing] = useState(false);
  const quota = useIndexingQuota();
  // Partiler kartıyla aynı sorgu (süzgeçsiz): onay bekleyen sayısı buradan.
  const batches = useIndexBatches("", projectId ?? undefined);
  const waiting = batches.data?.filter((b) => b.status === "pending_approval").length;
  const g = quota.data?.google;
  const engines = quota.data?.engines ?? [];
  return (
    <div className="space-y-5">
      <ErrorNote error={quota.error} />
      {quota.isLoading || !g ? (quota.isLoading ? <StatSkeleton /> : null) : (
        <>
          <QuotaGauge google={g} waiting={waiting} />
          <TodaySummary google={g} waiting={waiting} />
        </>
      )}
      <BatchesCard projectId={projectId} projectName={projectName} onOpen={setBatchId} onPrepare={() => setPreparing(true)} />
      <div className="space-y-3">
        {g && <HistoryFold google={g} />}
        <Fold title={q.enginesTitle} hint={engines.length ? q.enginesHint(engines.length) : undefined}>
          {engines.length === 0 ? <p className="text-sm text-muted">{q.enginesEmpty}</p> : (
            <Table head={[q.columns.engine, q.columns.site, q.columns.project, q.columns.remote, q.columns.pcc]} numeric={[3, 4]}>
              {engines.map((e) => (
                <tr key={`${e.engine}:${e.site}`}>
                  <Td className="text-xs">{t.engines[e.engine]}</Td>
                  <Td className="break-all font-mono text-xs">{e.site}</Td>
                  <Td className="text-xs">{e.project_name ?? tr.common.dash}</Td>
                  <Td className="tabular text-right">{sayi(e.daily_quota)}</Td>
                  <Td className="tabular text-right">{q.pccOf(e.pcc_used_today, e.pcc_cap)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Fold>
        <Fold title={q.howTitle}>
          <div className="space-y-2 text-sm text-muted">
            <p>{q.daily.measured}</p>
            {g?.gsc_panel_copy_at && <p>{q.shared}</p>}
            {g && <p>{q.pacific(g.pacific_date)}</p>}
            {g?.gsc_panel_copy_at && <p>{q.panelCopy(tarihSaat(g.gsc_panel_copy_at))}</p>}
          </div>
        </Fold>
      </div>
      <PrepareDialog open={preparing} projectId={projectId} projectName={projectName} hasProperty={hasProperty}
        onClose={() => setPreparing(false)} onPrepared={(id) => { setPreparing(false); setBatchId(id); }} />
      <BatchDialog batchId={batchId} onClose={() => setBatchId(null)} />
    </div>
  );
}
