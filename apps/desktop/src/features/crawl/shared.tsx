// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Tarayıcı ekranlarının ortak parçaları: durum rozetleri, tarama başlatma onayı, tarama ayrıntısı, alarm listesi. */
import { AlertTriangle, Play, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { actions, useAction, useCrawlRun, useSettings } from "@/api/hooks";
import type { AlertSeverity, CrawlRun, SiteAlert } from "@/api/types";
import { Badge, Button, Dialog, ErrorNote, Spinner, Table, Td, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi, tarihSaat } from "@/lib/format";

const c = tr.crawl;

const STATE_TONE: Record<string, Tone> = {
  new: "neutral", ok: "ok", redirect: "info", removed: "bad", error: "warn", blocked: "warn", excluded: "neutral",
};

export function PageStateBadge({ state, status }: { state: string; status?: number | null }) {
  return (
    <Badge tone={STATE_TONE[state] ?? "neutral"} title={c.pageStateHint[state]}>
      {c.pageState[state] ?? state}
      {status ? <span className="opacity-70">{` ${status}`}</span> : null}
    </Badge>
  );
}

const CHANGE_TONE: Record<string, Tone> = { new: "info", changed: "accent", removed: "bad", returned: "ok", redirected: "warn" };

export function ChangeKindBadge({ kind }: { kind: string }) {
  return <Badge tone={CHANGE_TONE[kind] ?? "neutral"}>{c.changeKind[kind] ?? kind}</Badge>;
}

/** Özet türü rozetinin yanında gösterilir; çekirdeğin "Değişti: …" öneki rozeti tekrarlamasın diye yazılmaz.
 * "Değişti" kaydında özet alan listesinden kurulur: eski kayıtlarda çekirdeğin o günkü alan adları ("title") kalmıştı. */
export function changeSummary(ch: { kind: string; summary_tr: string; fields?: string[] }): string {
  if (ch.kind !== "changed") return ch.summary_tr;
  if (ch.fields && ch.fields.length > 0) {
    const names = ch.fields.map((f) => c.fieldNames[f] ?? f).join(", ");
    return ch.summary_tr.includes(c.minorText) ? `${names} (${c.minorText})` : names;
  }
  const rest = ch.summary_tr.replace(/^Değişti: /, "");
  return rest.charAt(0).toLocaleUpperCase("tr") + rest.slice(1);
}

const RUN_TONE: Record<string, Tone> = {
  running: "info", completed: "ok", partial: "warn", stopped: "bad", failed: "bad", cancelled: "neutral",
};

export function RunStatusBadge({ status }: { status: string }) {
  return <Badge tone={RUN_TONE[status] ?? "neutral"}>{c.runStatus[status] ?? status}</Badge>;
}

const SEVERITY_TONE: Record<AlertSeverity, Tone> = { critical: "critical", error: "bad", warning: "warn" };

export function AlertSeverityBadge({ severity }: { severity: AlertSeverity }) {
  return <Badge tone={SEVERITY_TONE[severity]}>{c.severity[severity] ?? severity}</Badge>;
}

/** Projeyi şimdi tara: ne yapılacağını (yalnızca okuma, hız bütçesi) açıklayan onay penceresiyle. */
export function StartCrawlButton({ projectId, projectName, running }: { projectId: number; projectName: string; running?: boolean }) {
  const [open, setOpen] = useState(false);
  const settings = useSettings();
  const start = useAction(() => actions.post(`/api/projects/${projectId}/crawl`, { mode: "full" }), [["jobs"], ["crawl"]]);
  const interval = Number(settings.data?.["crawl.min_interval_ms"] ?? 1000);
  return (
    <>
      <Button size="sm" icon={<Play className="size-3.5" />} disabled={running} onClick={() => setOpen(true)}>
        {running ? c.card.running : c.card.start}
      </Button>
      {start.isSuccess && <span className="text-xs text-ok">{c.card.queued}</span>}
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={c.card.confirmTitle}
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>{tr.common.cancel}</Button>
            <Button variant="primary" busy={start.isPending} onClick={() => start.mutate(undefined, { onSuccess: () => setOpen(false) })}>
              {c.card.confirmStart}
            </Button>
          </>
        }
      >
        <p className="text-sm leading-relaxed">{c.card.confirmBody(projectName, interval)}</p>
        <div className="mt-3"><ErrorNote error={start.error} /></div>
      </Dialog>
    </>
  );
}

export function RunsTable({ runs, onOpen }: { runs: CrawlRun[]; onOpen: (id: number) => void }) {
  const col = c.runs.columns;
  return (
    <Table head={[col.started, col.kind, col.status, col.pages, col.changes, col.errors, col.duration]}>
      {runs.map((r) => (
        <tr
          key={r.id}
          tabIndex={0}
          className="cursor-pointer hover:bg-panel-2 focus:bg-panel-2 focus:outline-none"
          onClick={() => onOpen(r.id)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              onOpen(r.id);
            }
          }}
        >
          <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(r.started_at)}</Td>
          <Td className="whitespace-nowrap">{c.runKind[r.kind] ?? r.kind}</Td>
          <Td><RunStatusBadge status={r.status} /></Td>
          <Td className="tabular whitespace-nowrap">
            {r.pages_total === null ? tr.common.dash
              : r.pages_total === 0 ? <span className="text-muted">{c.runs.noPages}</span>
              : c.runs.progress(r.pages_done ?? 0, r.pages_total)}
          </Td>
          <Td className="tabular">{sayi(r.important_changes)}</Td>
          <Td className={cn("tabular", r.errors > 0 && "text-warn")}>{sayi(r.errors)}</Td>
          <Td className="tabular whitespace-nowrap text-xs">{r.duration_s !== null ? c.runs.seconds(r.duration_s) : tr.common.dash}</Td>
        </tr>
      ))}
    </Table>
  );
}

/** Tarama ayrıntısı: sunucu yükü (istek, 5xx, 429, gecikme, devre kesici) ve proje bazında sonuçlar. */
export function RunDetailDialog({ runId, onClose }: { runId: number | null; onClose: () => void }) {
  const run = useCrawlRun(runId);
  const d = run.data;
  const r = c.runs;
  const sc = r.serverColumns;
  const pc = r.projectColumns;
  const servers = Object.entries(d?.stats.servers ?? {});
  const projects = Object.entries(d?.stats.projects ?? {});
  return (
    <Dialog open={runId !== null} onClose={onClose} wide title={d ? `${r.detail} · ${c.runKind[d.kind] ?? d.kind}` : r.detail}
      footer={<Button onClick={onClose}>{tr.common.close}</Button>}>
      {run.error ? <ErrorNote error={run.error} /> : !d ? <Spinner /> : (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <RunStatusBadge status={d.status} />
            <span className="text-muted">{tarihSaat(d.started_at)}</span>
            {d.stats.pages_total !== undefined && <span>{r.progress(d.stats.pages_done ?? 0, d.stats.pages_total)}</span>}
            {d.stats.duration_s !== undefined && <span className="text-muted">{r.seconds(d.stats.duration_s)}</span>}
            {d.deadline_at && <span className="text-muted">{r.deadline(tarihSaat(d.deadline_at))}</span>}
          </div>
          {d.note_tr && <p className="text-muted">{d.note_tr}</p>}
          {(d.stats.remaining ?? 0) > 0 && <p className="text-warn">{r.remaining(d.stats.remaining ?? 0)}</p>}
          {d.status === "running" && <p className="text-xs text-muted">{r.liveNote}</p>}

          <div>
            <h3 className="mb-1.5 font-semibold">{r.servers}</h3>
            <Table head={[sc.server, sc.requests, sc.errors5xx, sc.rateLimited, sc.p50, sc.p95, sc.baseline, sc.state]}>
              {servers.map(([key, s]) => (
                <tr key={key}>
                  <Td className="font-mono text-xs">{key}</Td>
                  <Td className="tabular">{sayi(s.requests)}</Td>
                  <Td className={cn("tabular", s.errors_5xx > 0 && "font-semibold text-bad")}>{sayi(s.errors_5xx)}</Td>
                  <Td className={cn("tabular", s.rate_limited > 0 && "font-semibold text-bad")}>{sayi(s.rate_limited)}</Td>
                  <Td className="tabular whitespace-nowrap">{s.latency_p50_ms !== null ? r.ms(s.latency_p50_ms) : tr.common.dash}</Td>
                  <Td className="tabular whitespace-nowrap">{s.latency_p95_ms !== null ? r.ms(s.latency_p95_ms) : tr.common.dash}</Td>
                  <Td className="tabular whitespace-nowrap">{s.baseline_ms !== null ? r.ms(Math.round(s.baseline_ms)) : tr.common.dash}</Td>
                  <Td>
                    {s.stopped ? <Badge tone="bad">{r.serverStopped}</Badge> : s.trips > 0 ? <Badge tone="warn">{r.trips(s.trips)}</Badge> : <Badge tone="ok">{r.serverOk}</Badge>}
                  </Td>
                </tr>
              ))}
            </Table>
            {servers.some(([, s]) => s.events.length > 0) && (
              <div className="mt-2">
                <h4 className="text-xs font-semibold text-muted">{r.events}</h4>
                <ul className="mt-1 space-y-1 text-xs">
                  {servers.flatMap(([key, s]) => s.events.map((e) => (
                    <li key={`${key}-${e.at}`} className="flex items-start gap-1.5">
                      <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warn" />
                      <span>{`${tarihSaat(new Date(e.at * 1000).toISOString())} · ${key} · ${e.reason_tr} → ${e.action_tr}`}</span>
                    </li>
                  )))}
                </ul>
              </div>
            )}
          </div>

          <div>
            <h3 className="mb-1.5 font-semibold">{r.projects}</h3>
            <Table head={[pc.name, pc.fetched, pc.ok, pc.redirect, pc.removed, pc.errors, <span key="304" title={r.notModifiedHint}>{pc.notModified}</span>, pc.changes]}>
              {projects.map(([id, p]) => (
                <tr key={id}>
                  <Td>
                    <div className="font-medium">{p.name}</div>
                    {(p.baseline || p.stopped_reason) && (
                      <div className="text-xs text-muted">{[p.baseline ? r.baseline : null, p.stopped_reason].filter(Boolean).join(" · ")}</div>
                    )}
                  </Td>
                  <Td className="tabular">{sayi(p.stats.fetched ?? 0)}</Td>
                  <Td className="tabular">{sayi(p.stats.ok ?? 0)}</Td>
                  <Td className="tabular">{sayi(p.stats.redirect ?? 0)}</Td>
                  <Td className="tabular">{sayi(p.stats.removed ?? 0)}</Td>
                  <Td className={cn("tabular", ((p.stats.error ?? 0) + (p.stats.blocked ?? 0)) > 0 && "text-warn")}>{sayi((p.stats.error ?? 0) + (p.stats.blocked ?? 0))}</Td>
                  <Td className="tabular">{sayi(p.stats.not_modified ?? 0)}</Td>
                  <Td className="tabular">{sayi(p.stats.important_changes ?? 0)}</Td>
                </tr>
              ))}
            </Table>
          </div>
        </div>
      )}
    </Dialog>
  );
}

export function AlertList({ alerts, showProject }: { alerts: SiteAlert[]; showProject?: boolean }) {
  if (alerts.length === 0) return <p className="text-sm text-muted">{c.alerts.empty}</p>;
  return (
    <ul className="space-y-2">
      {alerts.map((a) => (
        <li key={a.id} className="flex items-start gap-2 text-sm">
          <ShieldAlert className={cn("mt-0.5 size-4 shrink-0", a.severity === "warning" ? "text-warn" : "text-bad")} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <AlertSeverityBadge severity={a.severity} />
              {showProject ? (
                <Link to={`/projeler/${a.project_id}`} className="font-medium hover:text-accent hover:underline">{a.project_name}</Link>
              ) : <span className="break-words">{a.title_tr}</span>}
            </div>
            {/* Proje adı varken başlık her kayıtta kendi satırında durur (uzunluğuna göre yer değiştirmez). */}
            {showProject && <p className="mt-0.5 break-words">{a.title_tr}</p>}
            {a.detail_tr && <p className="mt-0.5 break-words text-xs text-muted">{a.detail_tr}</p>}
            <p className="mt-0.5 text-xs text-muted">{c.alerts.since(tarihSaat(a.opened_at))}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}
