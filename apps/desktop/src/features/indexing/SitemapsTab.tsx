// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndeksleme → Sitemap'ler (Faz 19b/19c, Faz 64'te yeniden düzenlendi): "sitemap'lerimde sorun var mı?"
 * Tüm siteler: yapılacak iş özeti, gönderim çubuğu ve site listesi; satıra tıklayınca site ayrıntısı (motor
 * gereklilikleri, yapılacaklar, site ↔ motor karşılaştırması, ham kayıtlar). Gönderim her zaman önizlenir, onaydan
 * sonra arka planda yapılır; DevKubbe motorlardan sitemap silmez. Başlatılan işler Etkinlik panelinde izlenir. */
import { type ReactNode, useState } from "react";
import {
  useEngineSync,
  useIndexingProject,
  useIndexingStatus,
  useSitemapComparison,
  useSitemapOverview,
  useSitemapPreview,
  useSitemapRefresh,
  useSitemapRuns,
  useSitemapSubmit,
} from "@/api/hooks";
import type {
  EngineSitemapCell,
  IndexEngine,
  SitemapAction,
  SitemapActionDo,
  SitemapComparisonRow,
  SitemapEngineState,
  SitemapItemStatus,
  SitemapRunStatus,
  SitemapSubmitArgs,
} from "@/api/types";
import { severityTone } from "@/components/status";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, StatCard, Table, Td, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { scopeHint } from "@/features/gsc/IndexScopes";
import { tr } from "@/i18n/tr";
import { sayi, tarihSaat } from "@/lib/format";
import { useActivity } from "./activity";
import { SitemapRecords } from "./IndexingProjectPanel";
import { ClickRow, Fold, ListSkeleton, Note, SiteBar, StatGrid, StatSkeleton } from "./parts";
import { sitemapsRead } from "./tabs";

const t = tr.indexing;
const s = t.sitemaps;
const d = s.detail;
const ENGINES: IndexEngine[] = ["google", "bing", "yandex"];
const SEVERITIES = ["critical", "high", "medium", "low", "info"] as const;

const STATE_TONE: Record<SitemapEngineState, Tone> = { blocked: "neutral", not_synced: "warn", error: "bad", missing: "warn", ok: "ok" };
const RUN_TONE: Record<SitemapRunStatus, Tone> = { queued: "info", running: "info", done: "ok", failed: "bad" };
const ITEM_TONE: Record<SitemapItemStatus, Tone> = { pending: "info", submitted: "ok", failed: "bad", skipped: "neutral" };

type Runner = {
  submit: (args: SitemapSubmitArgs) => void;
  refresh: (projectId: number | null) => void;
  sync: (projectId: number | null, engines: IndexEngine[]) => void;
};

function PreviewDialog({ args, onClose }: { args: SitemapSubmitArgs | null; onClose: () => void }) {
  const preview = useSitemapPreview(args);
  const submit = useSitemapSubmit();
  const { track } = useActivity();
  const close = () => { submit.reset(); onClose(); };
  const p = preview.data;
  const pv = s.preview;
  return (
    <Dialog
      open={args !== null}
      onClose={close}
      wide
      title={pv.title}
      footer={
        <>
          <Button variant="ghost" onClick={close}>{pv.cancel}</Button>
          <Button variant="primary" disabled={!p || p.send_count === 0} busy={submit.isPending}
            onClick={() => args && submit.mutate(args, { onSuccess: (r) => { track(r.job_id); close(); } })}>
            {pv.confirm(p?.send_count ?? 0)}
          </Button>
        </>
      }
    >
      <ErrorNote error={preview.error ?? submit.error} />
      {preview.isFetching ? <ListSkeleton rows={3} /> : p && (
        <div className="space-y-3">
          <p className="text-sm font-medium">{pv.summary(p.send_count, p.skip_count)}</p>
          {p.blockers.length > 0 && (
            <div className="rounded-lg border border-line p-2 text-xs">
              <div className="mb-1 font-medium">{pv.blockers}</div>
              <ul className="list-disc space-y-0.5 pl-4">
                {p.blockers.map((b) => (
                  <li key={`${b.project_id}:${b.engine ?? ""}`}>{`${b.project_name}${b.engine ? ` · ${t.engines[b.engine]}` : ""}: ${b.text_tr}`}</li>
                ))}
              </ul>
            </div>
          )}
          {p.items.length === 0 ? <p className="text-sm text-muted">{pv.nothing}</p> : (
            <Table head={[pv.columns.project, pv.columns.engine, pv.columns.site, pv.columns.url, pv.columns.decision, pv.columns.reason]}>
              {p.items.map((i) => (
                <tr key={`${i.project_id}:${i.engine}:${i.sitemap_url}`}>
                  <Td className="text-xs">{i.project_name}</Td>
                  <Td className="text-xs">{i.engine_tr}</Td>
                  <Td className="break-all font-mono text-xs">{i.site}</Td>
                  <Td className="max-w-[20rem] break-all font-mono text-xs">{i.sitemap_url}</Td>
                  <Td>{i.will_send ? <Badge tone="info">{pv.send}</Badge> : <Badge tone="neutral">{pv.skip}</Badge>}</Td>
                  <Td className="text-xs text-muted">{i.reason_tr}</Td>
                </tr>
              ))}
            </Table>
          )}
        </div>
      )}
    </Dialog>
  );
}

/** Gönderim çubuğu: motor seçimi, "yeniden gönder" ve üç eylem (gönder, yeniden oku, motorlardan eşitle). */
function SendBar({ scope, engines, onEngine, force, onForce, run, projectId, refreshBusy, syncBusy, googleBlock, error }: {
  scope: string;
  engines: IndexEngine[];
  onEngine: (e: IndexEngine, on: boolean) => void;
  force: boolean;
  onForce: (on: boolean) => void;
  run: Runner;
  projectId: number | null;
  refreshBusy: boolean;
  syncBusy: boolean;
  googleBlock: string | null;
  error: unknown;
}) {
  const none = engines.length === 0;
  return (
    <div className="space-y-2 rounded-xl border border-line bg-panel px-4 py-3 shadow-sm" data-testid="sitemap-send-bar">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          <Badge tone="accent">{scope}</Badge>
          <fieldset className="flex flex-wrap items-center gap-3">
            <legend className="sr-only">{s.engines}</legend>
            <span className="text-ui text-muted">{s.engines}</span>
            {ENGINES.map((e) => (
              <label key={e} className="flex items-center gap-1">
                <input type="checkbox" checked={engines.includes(e)} onChange={(ev) => onEngine(e, ev.target.checked)} />
                {t.engines[e]}
              </label>
            ))}
          </fieldset>
          <label className="flex items-center gap-1" title={s.forceHint}>
            <input type="checkbox" checked={force} onChange={(e) => onForce(e.target.checked)} />
            {s.force}
          </label>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" size="sm" disabled={none} title={none ? t.reasons.pickEngine : s.submitHint}
            onClick={() => run.submit({ project_id: projectId, engines, force })}>{s.submit}</Button>
          <Button size="sm" busy={refreshBusy} title={s.refreshHint} onClick={() => run.refresh(projectId)}>{s.refresh}</Button>
          <Button size="sm" busy={syncBusy} disabled={none} title={none ? t.reasons.pickEngine : s.syncHint}
            onClick={() => run.sync(projectId, engines)}>{s.sync}</Button>
        </div>
      </div>
      {none && <Note tone="warn">{t.reasons.pickEngine}</Note>}
      {googleBlock && <Note tone="warn">{googleBlock}</Note>}
      <ErrorNote error={error} />
    </div>
  );
}

function AllSitemaps({ onOpen, bar }: { onOpen: (id: number) => void; bar: ReactNode }) {
  const ov = useSitemapOverview();
  const o = ov.data;
  const col = s.overview.columns;
  const projects = o?.projects ?? [];
  const withTodo = projects.filter((p) => p.action_count > 0).length;
  // Önem toplamları yalnız site haritası okunmuş projelerden: okunmamış sitede henüz ölçülmüş bir sorun yoktur.
  const measured = projects.filter(sitemapsRead);
  const total = (k: "critical" | "high" | "medium" | "low" | "info") => measured.reduce((n, p) => n + p.actions[k], 0);
  const count = (n: number) => (measured.length || !projects.length ? sayi(n) : tr.common.dash);
  // Hiçbir sitede bağlantısı olmayan motorun sütunu gizlenir (Bağlantılar sekmesi bunu söyler); Google hep görünür.
  const engines = ENGINES.filter((e) => e === "google" || projects.some((p) => p.engines[e].state !== "blocked"));
  return (
    <div className="space-y-5">
      <ErrorNote error={ov.error} />
      {ov.isLoading ? <StatSkeleton /> : o && (
        <StatGrid>
          <StatCard label={s.stat.sites} value={sayi(projects.length)} hint={withTodo ? s.stat.withTodo(withTodo) : s.stat.allOk} />
          <StatCard label={d.severities.critical} value={count(total("critical"))} tone={total("critical") ? "bad" : undefined} />
          <StatCard label={d.severities.high} value={count(total("high"))} tone={total("high") ? "warn" : undefined} />
          <StatCard label={d.severities.medium} value={count(total("medium"))} hint={s.stat.lowInfo(total("low"), total("info"))} />
        </StatGrid>
      )}
      {bar}
      <Card title={s.overview.title} actions={<span className="text-xs text-muted">{s.overview.hint}</span>}>
        {ov.isLoading ? <ListSkeleton /> : projects.length === 0 ? <EmptyState title={s.overview.empty} /> : (
          <Table head={[col.site, col.own, col.robots, ...engines.map((e) => col[e]), col.todo, col.read, ""]}>
            {projects.map((p) => (
              <ClickRow key={p.project_id} testId={`sitemap-row-${p.project_id}`} onOpen={() => onOpen(p.project_id)}>
                <Td className="whitespace-nowrap font-medium">{p.project_name}</Td>
                <Td className="whitespace-nowrap text-xs">
                  {sitemapsRead(p) ? <span className={p.own_broken ? "text-bad" : undefined}>{s.overview.own(p.own_count, p.own_broken)}</span>
                    : <Badge>{tr.common.notMeasured}</Badge>}
                </Td>
                <Td>{p.robots_has_sitemap ? <Badge tone="ok">{t.yes}</Badge> : sitemapsRead(p) ? <Badge tone="warn">{t.no}</Badge> : <Badge>{tr.common.notMeasured}</Badge>}</Td>
                {engines.map((e) => {
                  const en = p.engines[e];
                  return (
                    <Td key={e} className="text-xs">
                      <Badge tone={STATE_TONE[en.state]} title={en.reason_tr ?? undefined}>{s.overview.states[en.state]}</Badge>
                      {en.state !== "blocked" && <div className="mt-0.5 whitespace-nowrap text-muted">{s.overview.engineCell(en.registered, en.missing, en.errors)}</div>}
                    </Td>
                  );
                })}
                <Td>
                  <div className="flex flex-wrap gap-1">
                    {SEVERITIES.map((k) => p.actions[k] > 0 && (
                      <Badge key={k} tone={severityTone(k)}>{`${d.severities[k]}: ${p.actions[k]}`}</Badge>
                    ))}
                    {p.action_count === 0 && <Badge tone="ok">{s.overview.states.ok}</Badge>}
                  </div>
                </Td>
                <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(p.own_last_read_at)}</Td>
              </ClickRow>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}

function EngineCell({ cell }: { cell: EngineSitemapCell | null }) {
  if (!cell) return <span className="text-muted">{d.notRegistered}</span>;
  return (
    <div className="space-y-0.5" title={d.cellTitle(tarihSaat(cell.last_submitted), tarihSaat(cell.last_downloaded))}>
      <div className="flex flex-wrap gap-1">
        {cell.errors ? <Badge tone="bad">{d.errors(cell.errors)}</Badge> : null}
        {cell.warnings ? <Badge tone="warn">{d.warnings(cell.warnings)}</Badge> : null}
        {cell.pending && <Badge tone="info">{d.pending}</Badge>}
        {!cell.errors && !cell.warnings && !cell.pending && <Badge tone="ok">{s.overview.states.ok}</Badge>}
      </div>
      <div className="text-muted">
        {cell.read_age_days === null ? d.neverReadByEngine : d.readAgo(Math.floor(cell.read_age_days))}
        {cell.url_count !== null && ` · ${d.engineCount(sayi(cell.url_count))}`}
      </div>
    </div>
  );
}

function ComparisonRow({ r }: { r: SitemapComparisonRow }) {
  const o = r.on_site;
  return (
    <tr>
      <Td className="max-w-[22rem] text-xs">
        <div className="break-all font-mono">{r.url}</div>
        {o?.parent_url && <div className="break-all text-muted">{d.child(o.parent_url)}</div>}
        {r.submit_candidate && <Badge tone="accent" className="mt-0.5">{d.candidate}</Badge>}
        {r.variants.length > 0 && <div className="text-warn">{d.variants(r.variants.join(", "))}</div>}
      </Td>
      <Td className="text-xs">
        {!o ? <span className="text-muted">{d.onlyEngine}</span> : (
          <div className="space-y-0.5">
            <Badge tone={o.readable ? "ok" : "bad"}>{d.siteCell(o.status === null ? tr.common.dash : String(o.status), sayi(o.url_count))}</Badge>
            {o.error_count > 0 && <Badge tone="bad">{d.errors(o.error_count)}</Badge>}
            {o.warning_count > 0 && <Badge tone="warn">{d.warnings(o.warning_count)}</Badge>}
            {o.issues.length > 0 && <ul className="list-disc pl-4 text-muted">{o.issues.map((i) => <li key={i}>{i}</li>)}</ul>}
          </div>
        )}
      </Td>
      <Td>{r.in_robots ? <Badge tone="ok">{t.yes}</Badge> : <span className="text-xs text-muted">{t.no}</span>}</Td>
      {ENGINES.map((e) => <Td key={e} className="text-xs"><EngineCell cell={r.engines[e]} /></Td>)}
    </tr>
  );
}

function ActionButton({ act, projectId, run }: { act: SitemapActionDo; projectId: number; run: Runner }) {
  // Gönder / yeniden oku / eşitle /api/indexing/* yalnız yöneticide.
  const can = useCan();
  if (!can.admin) return null;
  if (act.type === "submit")
    return <Button size="sm" onClick={() => run.submit({ project_id: projectId, engines: act.engines, urls: act.urls, force: act.force })}>{d.doSubmit}</Button>;
  if (act.type === "refresh") return <Button size="sm" onClick={() => run.refresh(projectId)}>{d.doRefresh}</Button>;
  if (act.type === "sync") return <Button size="sm" onClick={() => run.sync(projectId, act.engines)}>{d.doSync}</Button>;
  return <span className="text-xs text-muted">{d.connectHint}</span>;
}

function ActionList({ actions, projectId, run }: { actions: SitemapAction[]; projectId: number; run: Runner }) {
  if (actions.length === 0) return <p className="text-sm text-ok">{d.actionsEmpty}</p>;
  return (
    <ul className="divide-y divide-line">
      {actions.map((a, i) => (
        <li key={`${a.code}:${a.engine ?? ""}:${a.sitemap_url ?? ""}:${i}`} className="flex flex-wrap items-start justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
          <div className="min-w-0 flex-1 space-y-0.5">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={severityTone(a.severity)}>{d.severities[a.severity]}</Badge>
              {a.engine_tr && <Badge tone="neutral">{a.engine_tr}</Badge>}
              <span className="text-sm font-medium">{a.title_tr}</span>
            </div>
            {a.sitemap_url && <div className="break-all font-mono text-xs text-muted">{a.sitemap_url}</div>}
            {a.detail_tr && <p className="text-xs text-muted">{a.detail_tr}</p>}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Badge tone={a.fix === "auto" ? "info" : "warn"}>{a.fix === "auto" ? d.fixAuto : d.fixManual}</Badge>
            {a.action && <ActionButton act={a.action} projectId={projectId} run={run} />}
          </div>
        </li>
      ))}
    </ul>
  );
}

function SiteSitemaps({ projectId, name, run, bar, onBack }: { projectId: number; name: string; run: Runner; bar: ReactNode; onBack: () => void }) {
  const cmp = useSitemapComparison(projectId);
  const rec = useIndexingProject(projectId);
  const c = cmp.data;
  const col = d.columns;
  const urgent = c ? c.actions.filter((a) => a.severity === "critical").length : 0;
  return (
    <div className="space-y-5">
      <SiteBar name={name} onBack={onBack} />
      <ErrorNote error={cmp.error} />
      {cmp.isLoading ? <StatSkeleton /> : c && (
          <StatGrid>
            <StatCard label={d.todoTitle} value={sayi(c.actions.length)} tone={urgent ? "bad" : c.actions.length ? "warn" : undefined}
              hint={<><span className="block">{c.own_last_read_at ? d.lastRead(tarihSaat(c.own_last_read_at)) : d.neverRead}</span>
                <span className="block">{c.robots.read ? d.robots(c.robots.sitemaps.length) : d.robotsUnread}</span></>} />
            {ENGINES.map((e) => {
              const req = c.requirements[e];
              const st = c.engine_stats[e];
              return (
                <StatCard key={e} label={req.engine_tr} value={<span className="text-lg">{req.ok ? d.ready : s.overview.states.blocked}</span>}
                  tone={req.ok ? undefined : "warn"}
                  hint={
                    <>
                      <span className="block break-all">{req.ok ? d.reqOk(req.site ?? "") : req.text_tr}</span>
                      <span className="block">{req.last_sync_at ? d.lastSync(tarihSaat(req.last_sync_at)) : d.neverSynced}</span>
                      {req.last_error && <span className="block text-bad">{req.last_error}</span>}
                      {st && (
                        <span className="block" title={e === "google" ? scopeHint("report") : undefined}>
                          {e === "google" ? d.statsGoogle(sayi(st.in_index), st.date) : d.stats(sayi(st.in_index), st.date)}
                        </span>
                      )}
                    </>
                  } />
              );
            })}
          </StatGrid>
      )}
      {bar}
      {c && (
        <>
          <Card title={d.actions}><ActionList actions={c.actions} projectId={projectId} run={run} /></Card>
          <Card title={d.comparison}>
            {c.rows.length === 0 ? <EmptyState title={d.comparisonEmpty} /> : (
              <Table head={[col.url, col.site, col.robots, col.google, col.bing, col.yandex]}>
                {c.rows.map((r) => <ComparisonRow key={r.url} r={r} />)}
              </Table>
            )}
          </Card>
        </>
      )}
      {cmp.isLoading && <Card title={d.actions}><ListSkeleton /></Card>}
      <Fold title={d.records}>
        <ErrorNote error={rec.error} />
        {rec.isLoading ? <ListSkeleton rows={3} /> : rec.data && <SitemapRecords data={rec.data} stats={false} />}
      </Fold>
    </div>
  );
}

/** Son sitemap gönderimleri: en yenisi açık, diğerleri başlık satırı. */
export function RunsList({ projectId, limit = 5 }: { projectId: number | null; limit?: number }) {
  const runs = useSitemapRuns(projectId, limit);
  const rs = s.runs;
  return (
    <div className="space-y-2">
      <ErrorNote error={runs.error} />
      {runs.isLoading ? <ListSkeleton rows={3} /> : !runs.data || runs.data.length === 0 ? <p className="text-sm text-muted">{rs.empty}</p> : (
        runs.data.map((r) => {
          const res = r.summary.results ?? {};
          return (
            <details key={r.id} className="rounded-lg border border-line p-2" open={r.id === runs.data?.[0]?.id}>
              <summary className="flex cursor-pointer flex-wrap items-center gap-2 text-sm">
                <Badge tone={RUN_TONE[r.status]}>{r.status_tr}</Badge>
                <span>{rs.head(r.id, r.project_name ?? rs.allSites, tarihSaat(r.created_at))}</span>
                {r.status === "done" || r.status === "failed"
                  ? <span className="text-xs text-muted">{rs.results(res.submitted ?? 0, res.failed ?? 0, res.skipped ?? 0)}</span> : null}
              </summary>
              {r.error_tr && <p className="mt-1 text-sm text-bad">{r.error_tr}</p>}
              <div className="mt-2">
                <Table head={[rs.columns.project, rs.columns.engine, rs.columns.url, rs.columns.status, rs.columns.message]}>
                  {r.items.map((i) => (
                    <tr key={i.id}>
                      <Td className="text-xs">{i.project_name ?? tr.common.dash}</Td>
                      <Td className="text-xs">{i.engine_tr}</Td>
                      <Td className="max-w-[22rem] break-all font-mono text-xs">{i.sitemap_url}</Td>
                      <Td><Badge tone={ITEM_TONE[i.status]}>{i.status_tr}</Badge></Td>
                      <Td className="text-xs text-muted">{i.message ?? ""}</Td>
                    </tr>
                  ))}
                </Table>
              </div>
            </details>
          );
        })
      )}
    </div>
  );
}

export function SitemapsTab({ projectId, projectName, onSite }: {
  projectId: number | null;
  projectName: string;
  onSite: (id: number | null) => void;
}) {
  const refresh = useSitemapRefresh();
  const sync = useEngineSync();
  const status = useIndexingStatus();
  const { track } = useActivity();
  const [engines, setEngines] = useState<IndexEngine[]>(ENGINES);
  const [force, setForce] = useState(false);
  const [args, setArgs] = useState<SitemapSubmitArgs | null>(null);
  const can = useCan();
  const g = status.data?.google;
  // Google seçili ama yazma izni yoksa nedeni yazılır (Bing/Yandex yine gönderilebilir).
  const googleBlock = engines.includes("google") && g && !g.connected ? t.reasons.needGoogle
    : engines.includes("google") && g && !g.can_submit_sitemaps ? t.reasons.needGoogleWrite : null;
  const run: Runner = {
    submit: (a) => setArgs({ ...a }),
    refresh: (pid) => refresh.mutate({ project_id: pid }, { onSuccess: (r) => track(r.job_id) }),
    sync: (pid, en) => sync.mutate({ project_id: pid, engines: en }, { onSuccess: (r) => track(r.job_id) }),
  };
  // Gönderim çubuğu yalnız yöneticiye: gönderim önizlemesi de POST'tur, diğer rollerde 403 dönerdi.
  const bar = can.admin && (
    <SendBar
      scope={projectId ? projectName : s.allSites}
      engines={engines}
      onEngine={(e, on) => setEngines((cur) => ENGINES.filter((x) => (x === e ? on : cur.includes(x))))}
      force={force}
      onForce={setForce}
      run={run}
      projectId={projectId}
      refreshBusy={refresh.isPending}
      syncBusy={sync.isPending}
      googleBlock={googleBlock}
      error={refresh.error ?? sync.error}
    />
  );
  return (
    <div className="space-y-5">
      {projectId
        ? <SiteSitemaps projectId={projectId} name={projectName} run={run} bar={bar} onBack={() => onSite(null)} />
        : <AllSitemaps onOpen={onSite} bar={bar} />}
      <Fold title={s.runs.title} testId="sitemap-runs">
        <RunsList projectId={projectId} limit={projectId ? 10 : 20} />
      </Fold>
      <PreviewDialog args={args} onClose={() => setArgs(null)} />
    </div>
  );
}
