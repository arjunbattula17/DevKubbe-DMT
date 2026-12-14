// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** GEO (Faz 13): AI tarayıcı erişimi (robots + gerçek yanıt), llms.txt bilgi gösterimi, soru-cevap/
 * yazar-tarih/varlık tutarlılığı, AI bot log kaynağı + içe aktarma, AI Görünürlüğü (bu sürümde kapalı).
 * Tüm problar yalnızca projenin kendi host'larına, salt-okunur. Üçüncü taraf API çağrısı yoktur. */
import { useState } from "react";
import {
  useEngineOff, useGeoAiVisibilityConfig, useGeoHistory, useGeoLatest, useGeoLogSource, useGeoLogSummary,
  useImportGeoLogFile, useRunGeoAiVisibility, useRunGeoScan, useSetGeoLogSource,
} from "@/api/hooks";
import { ApiError } from "@/api/client";
import type { GeoBotAccessResult, GeoLatest } from "@/api/types";
import { JobWatch } from "@/components/JobWatch";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, OffNote, Select, Spinner, Table, Td, Textarea } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { sayi, tarihSaat } from "@/lib/format";

const s = tr.geoTab;

function Bool({ v, yes, no }: { v: boolean; yes: string; no: string }) {
  return <Badge tone={v ? "ok" : "neutral"}>{v ? yes : no}</Badge>;
}

/** Bot kimliğiyle ana sayfaya dönen yanıt: 2xx/3xx erişebiliyor, 401/403/406/429 engellendi (çekirdekte
 * `BLOCKED_STATUSES`), yanıt yoksa ulaşılamadı (nedeni ipucunda). */
const BLOCKED = new Set([401, 403, 406, 429]);

function ProbeCell({ r }: { r: GeoBotAccessResult }) {
  const st = r.probe_status;
  if (!st) return <Badge tone="neutral" title={r.probe_blocked ?? undefined}>{s.probeUnreachable}</Badge>;
  if (BLOCKED.has(st)) return <Badge tone="bad">{s.probeBlocked(st)}</Badge>;
  if (st < 400) return <Badge tone="ok">{s.probeOk(st)}</Badge>;
  return <Badge tone="warn">{s.probeOther(st)}</Badge>;
}

const REFRESH = [["geo"], ["overview", "geo"]] as const;

function ScanBody({ scan }: { scan: GeoLatest }) {
  const byHost = new Map<string, typeof scan.bot_access>();
  for (const r of scan.bot_access ?? []) byHost.set(r.host, [...(byHost.get(r.host) ?? []), r]);
  return (
    <div className="space-y-4">
      <p className="text-xs text-muted">{s.probeNote}</p>
      {[...byHost.entries()].map(([host, rows]) => (
        <Card key={host} title={`${s.botAccessTitle} — ${host}`}>
          <Table head={[s.botAccessColumns.bot, s.botAccessColumns.robots, s.botAccessColumns.probe]}>
            {(rows ?? []).map((r) => (
              <tr key={r.bot_name}>
                <Td className="font-mono text-xs">{r.bot_name}</Td>
                <Td><Bool v={r.robots_allowed} yes={s.allowed} no={s.blocked} /></Td>
                <Td><ProbeCell r={r} /></Td>
              </tr>
            ))}
          </Table>
        </Card>
      ))}
      <Card title={s.llmsTxtTitle}>
        <p className="mb-2 text-xs text-muted">{s.llmsTxtNote}</p>
        <Table head={[s.llmsTxtColumns.host, s.llmsTxtColumns.state]}>
          {(scan.llms_txt ?? []).map((r) => (
            <tr key={r.host}>
              <Td className="text-xs font-mono">{r.host}</Td>
              <Td><Bool v={r.present} yes={s.llmsTxtPresent} no={s.llmsTxtMissing} /></Td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title={s.entityTitle}>
        <p className="mb-2 text-xs text-muted">{s.entityNote}</p>
        <Table head={[s.entityColumns.url, s.entityColumns.qa, s.entityColumns.author, s.entityColumns.date,
                      s.entityColumns.org, s.entityColumns.sameAs, s.entityColumns.citation]}>
          {(scan.entity_checks ?? []).map((e) => (
            <tr key={e.url}>
              <Td className="max-w-xs truncate text-xs">{e.url}</Td>
              <Td><Bool v={e.has_qa} yes={s.yes} no={s.no} /></Td>
              <Td><Bool v={e.has_author_schema} yes={s.yes} no={s.no} /></Td>
              <Td><Bool v={e.has_date_schema} yes={s.yes} no={s.no} /></Td>
              <Td><Bool v={e.has_organization_schema} yes={s.yes} no={s.no} /></Td>
              <Td className="text-xs">{e.same_as.length || "—"}</Td>
              <Td><Bool v={e.has_external_citation} yes={s.yes} no={s.no} /></Td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}

function BotLogsCard({ projectId }: { projectId: number }) {
  const source = useGeoLogSource(projectId);
  const setSource = useSetGeoLogSource(projectId);
  const importFile = useImportGeoLogFile(projectId);
  const summary = useGeoLogSummary(projectId);
  const [content, setContent] = useState("");
  const b = s.botLogs;
  return (
    <Card title={b.title}>
      <p className="mb-2 text-sm text-muted">{b.note}</p>
      <div className="mb-3 flex items-center gap-2">
        <span className="text-sm" aria-hidden>{b.sourceLabel}{":"}</span>
        <Select className="w-auto" aria-label={b.sourceLabel} value={source.data?.source_kind ?? "upload"} onChange={(e) => setSource.mutate(e.target.value)}>
          {Object.entries(b.sourceKinds).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </Select>
      </div>
      <Field label={b.importLabel} hint={b.importHint}>
        <Textarea rows={3} className="font-mono" placeholder={b.importPlaceholder} value={content}
                  onChange={(e) => setContent(e.target.value)} />
      </Field>
      <div className="mt-2">
        <Button size="sm" busy={importFile.isPending} disabled={!content.trim()} onClick={() => importFile.mutate(content)}>
          {b.importButton}
        </Button>
      </div>
      <ErrorNote error={importFile.error} />
      {importFile.isSuccess && <p className="mt-2 text-xs text-ok">{b.imported(importFile.data.imported)}</p>}
      <p className="mt-4 text-sm font-medium">{b.summaryTitle}</p>
      {summary.isLoading ? <Spinner /> : summary.error ? <ErrorNote error={summary.error} /> : !summary.data?.by_bot.length ? <EmptyState title={b.summaryEmpty} /> : (
        <Table head={[b.columns.bot, b.columns.hits]}>
          {summary.data.by_bot.map((r) => (
            <tr key={r.bot_name}>
              <Td className="font-mono text-xs">{r.bot_name}</Td>
              <Td className="tabular text-xs">{sayi(r.hits)}</Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

function AiVisibilityCard({ projectId }: { projectId: number }) {
  useGeoAiVisibilityConfig(projectId);
  const run = useRunGeoAiVisibility(projectId);
  const engineOff = useEngineOff("ai_visibility");
  const v = s.aiVisibility;
  const offError = run.error instanceof ApiError && run.error.status === 409;
  return (
    <Card title={v.title}>
      <p className="mb-2 text-sm text-muted">{v.note}</p>
      <Button size="sm" busy={run.isPending} disabled={engineOff} onClick={() => run.mutate(undefined)}>{v.run}</Button>
      {/* Çekirdek bu sürümde bilerek 409 döner (kapalı); başka hata (ağ, 5xx) "kapalı" diye gösterilmez. */}
      {(engineOff || offError) && <OffNote className="mt-3">{v.disabledReason}</OffNote>}
      {run.isError && !offError && <div className="mt-3"><ErrorNote error={run.error} /></div>}
    </Card>
  );
}

export function GeoTab({ projectId }: { projectId: number }) {
  const latest = useGeoLatest(projectId);
  const history = useGeoHistory(projectId);
  const scan = useRunGeoScan(projectId);
  const last = history.data?.[0];
  const busy = scan.isPending || last?.status === "running";
  return (
    <div className="space-y-4">
      <Card title={s.title} actions={<Button size="sm" busy={busy} onClick={() => scan.mutate(undefined)}>{s.scanNow}</Button>}>
        <p className="mb-2 text-sm text-muted">{s.intro}</p>
        <div className="mb-3 space-y-2">
          <JobWatch jobId={scan.data?.job_id ?? null} refresh={REFRESH} queuedText={s.scanQueued} />
          {last?.status === "failed" && !scan.data && (
            <ErrorNote error={new Error(s.lastFailed(tarihSaat(last.started_at), last.note_tr ?? tr.errors.generic))} />
          )}
        </div>
        <ErrorNote error={latest.error ?? scan.error} />
        {latest.isLoading ? <Spinner /> : latest.error ? null : !latest.data?.available ? (
          <EmptyState title={s.noScan} />
        ) : null}
      </Card>
      {latest.data?.available && <ScanBody scan={latest.data} />}
      <BotLogsCard projectId={projectId} />
      <AiVisibilityCard projectId={projectId} />
      <Card title={s.historyTitle}>
        {history.isLoading ? <Spinner /> : history.error ? <ErrorNote error={history.error} /> : !history.data?.length ? <EmptyState title={s.noHistory} /> : (
          <Table head={[s.historyColumns.started, s.historyColumns.status]}>
            {history.data.map((h) => (
              <tr key={h.id}>
                <Td className="whitespace-nowrap text-xs">{tarihSaat(h.started_at)}</Td>
                <Td className="text-xs">{s.scanStatus[h.status] ?? h.status}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}
