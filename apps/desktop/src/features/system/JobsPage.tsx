// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Arka Plan İşleri: üstte özet (çalışan, kuyruk, son 24 saatte başarısız, planlar); altında üç sekme —
 * çalışanlar ve kuyruk (canlı ilerleme), geçmiş (süzgeç + sıralama), planlı işler (sıradaki çalışmaya göre). */
import { History, Inbox, Play, Square, Zap } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { actions, useAction, useJob, useJobLogs, useJobs, useJobsRecent, useSchedules } from "@/api/hooks";
import type { Job, Schedule } from "@/api/types";
import { RefreshingHint, SkeletonLine, SkeletonRows } from "@/components/Skeleton";
import { JobStatusBadge } from "@/components/status";
import {
  Badge, Button, Card, Dialog, EmptyState, ErrorNote, Input, Page, PageHeader, Progress, RowOpen, Segmented, Select, StatCard, Switch, Table, Tabs, Td,
} from "@/components/ui";
import { HudQueue } from "@/components/HudSignals";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, saatAraligi, tarihSaat } from "@/lib/format";
import { useTabParam } from "@/lib/useTabParam";
import { ACTIVE, fmtDuration, type JobSort, jobSeconds, matchesJob, sortActive, sortJobs, sortSchedules, untilText } from "./jobsUtil";

const t = tr.jobs;
const c = t.columns;

function JobDialog({ id, onClose }: { id: number | null; onClose: () => void }) {
  const job = useJob(id);
  const logs = useJobLogs(id);
  const cancel = useAction(() => actions.post(`/api/jobs/${id}/cancel`), [["jobs"], ["job"]]);
  // Pencere açık kalan bileşendir: başka iş açılınca önceki işin iptal hatası görünmesin.
  const { reset: resetCancel } = cancel;
  useEffect(() => resetCancel(), [id, resetCancel]);
  // İptal sunucuda yalnız yöneticiye açık (server_guard: `/api/jobs/<id>/cancel` düzenleyiciye kapalı).
  const can = useCan();
  const j = job.data;
  const active = j && ["queued", "running", "retrying"].includes(j.status);
  return (
    <Dialog
      open={id !== null}
      onClose={onClose}
      wide
      title={j ? `#${j.id} · ${j.title_tr}` : job.error ? `#${id}` : tr.common.loading}
      footer={
        <>
          {active && can.admin && (
            <Button variant="danger" icon={<Square className="size-4" />} busy={cancel.isPending} onClick={() => cancel.mutate(undefined)}>
              {t.cancel}
            </Button>
          )}
          <Button onClick={onClose}>{tr.common.close}</Button>
        </>
      }
    >
      {/* İş okunamazsa (ör. 404: iş yok ya da proje görünmüyor) süresiz iskelet yerine hata. */}
      {!j ? (
        job.error ? <ErrorNote error={job.error} /> : <SkeletonRows plain rows={3} cols={["w-24", "w-48", "w-32"]} label={t.loadingActive} />
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <JobStatusBadge status={j.status} />
            <span className="text-xs text-muted">{`${c.attempts}: ${j.attempts}/${j.max_attempts}`}</span>
            <span className="text-xs text-muted">{`${t.duration}: ${fmtDuration(jobSeconds(j))}`}</span>
          </div>
          {active && (
            <div className="space-y-1">
              <Progress value={j.progress} />
              <div className="text-xs text-muted">{j.progress_text}</div>
            </div>
          )}
          {j.agent_user && j.agent_name && <div className="text-xs text-info">{t.onComputer(j.agent_user, j.agent_name)}</div>}
          {j.error && <div className="rounded-lg bg-bad-soft px-3 py-2 text-sm text-bad">{j.error}</div>}
          {j.result && <pre className="max-h-48 overflow-auto rounded-lg bg-panel-2 p-3 font-mono text-xs">{JSON.stringify(j.result, null, 2)}</pre>}
          <div>
            <div className="mb-1 text-sm font-medium">{t.logs}</div>
            <ul className="max-h-56 space-y-1 overflow-auto rounded-lg border border-line p-2 font-mono text-xs">
              {!logs.data && !logs.error && <li className="text-muted">{tr.common.loading}</li>}
              {logs.data?.length === 0 && <li className="text-muted">{t.noLogs}</li>}
              {(logs.data ?? []).map((l) => (
                <li key={l.id} className={cn(l.level === "error" && "text-bad", l.level === "warning" && "text-warn")}>
                  {`${tarihSaat(l.ts)}  ${l.message}`}
                </li>
              ))}
            </ul>
            <ErrorNote error={logs.error} />
          </div>
        </div>
      )}
      <ErrorNote error={cancel.error} />
    </Dialog>
  );
}

/** Bir işin kim/nerede bilgisi (başlatan kişi, ajan bilgisayarı). */
function JobMeta({ job }: { job: Job }) {
  return (
    <>
      {job.created_by && <span>{`${c.createdBy}: ${job.created_by}`}</span>}
      {job.agent_user && job.agent_name && (
        <span className="text-info">{job.status === "running" ? t.onComputer(job.agent_user, job.agent_name) : t.ranOnComputer(job.agent_user)}</span>
      )}
    </>
  );
}

// --- çalışanlar ve kuyruk ------------------------------------------------------------------------------------------
function ActivePanel({ jobs, loading, onOpen, onHistory }: { jobs: Job[]; loading: boolean; onOpen: (id: number) => void; onHistory: () => void }) {
  if (loading) return <SkeletonRows rows={3} cols={["w-56", "w-20", "w-full", "w-16"]} label={t.loadingActive} />;
  if (!jobs.length) {
    return (
      <Card>
        <EmptyState icon={<Inbox className="size-6" />} title={t.activeEmpty} hint={t.activeEmptyHint}
          action={<Button size="sm" icon={<History className="size-3.5" />} onClick={onHistory}>{t.showHistory}</Button>} />
      </Card>
    );
  }
  return (
    <ul className="space-y-2.5">
      {jobs.map((j) => {
        const running = j.status === "running";
        return (
          <li key={j.id}>
            <button type="button" onClick={() => onOpen(j.id)}
              className={cn("block w-full rounded-xl border border-l-4 border-line bg-panel px-4 py-3 text-left shadow-sm transition-colors hover:bg-panel-2",
                running ? "border-l-info" : j.status === "retrying" ? "border-l-warn" : "border-l-line")}>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="min-w-0 flex-1 truncate font-medium">{j.title_tr}</span>
                <JobStatusBadge status={j.status} />
                {running && <span className="tabular w-24 text-right text-xs text-muted" title={t.duration}>{fmtDuration(jobSeconds(j))}</span>}
              </div>
              {running && (
                <div className="mt-2 space-y-1">
                  <Progress value={j.progress} />
                  {j.progress_text && <div className="truncate text-xs text-muted">{j.progress_text}</div>}
                </div>
              )}
              {!running && j.progress_text && <div className="mt-1 truncate text-xs text-warn">{j.progress_text}</div>}
              {j.status === "retrying" && j.error && <div className="mt-1 line-clamp-1 text-xs text-bad">{j.error}</div>}
              <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted">
                <span className="tabular">{`#${j.id}`}</span>
                <span title={tarihSaat(running ? j.started_at : j.created_at)}>
                  {running ? t.startedAgo(once(j.started_at)) : t.queuedAgo(once(j.created_at))}
                </span>
                {j.status === "retrying" && <span>{t.retryAt(tarihSaat(j.run_after))}</span>}
                <JobMeta job={j} />
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

// --- geçmiş -----------------------------------------------------------------------------------------------------------
/** Liste 100'er 100'er büyür; çekirdek en çok 500 iş döndürür. */
const STEP = 100;
const MAX = 500;
const HISTORY_STATUSES = ["completed", "failed", "cancelled", "interrupted"] as const;

function HistoryPanel({ onOpen }: { onOpen: (id: number) => void }) {
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<JobSort>("newest");
  const [limit, setLimit] = useState(STEP);
  const jobs = useJobs(status || undefined, limit);
  const loaded = useMemo(() => (jobs.data ?? []).filter((j) => !ACTIVE.has(j.status)), [jobs.data]);
  const shown = useMemo(() => sortJobs(loaded.filter((j) => matchesJob(j, query)), sort), [loaded, query, sort]);
  const filtered = Boolean(status || query.trim());
  const sorts = { newest: t.sorts.newest, longest: t.sorts.longest, failedFirst: t.sorts.failedFirst };
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Input className="w-72" type="search" value={query} placeholder={t.searchPlaceholder} aria-label={t.searchLabel}
          onChange={(e) => setQuery(e.target.value)} />
        <Select className="w-44" value={status} onChange={(e) => { setStatus(e.target.value); setLimit(STEP); }} aria-label={t.filterStatus}>
          <option value="">{tr.common.all}</option>
          {HISTORY_STATUSES.map((k) => <option key={k} value={k}>{tr.status.job[k]}</option>)}
        </Select>
        {jobs.data && <span className="text-xs text-muted">{t.historyCount(shown.length, loaded.length)}</span>}
        <RefreshingHint show={jobs.isFetching && !!jobs.data} label={t.refreshing} />
        <div className="ml-auto" title={t.sortHints[sort]}>
          <Segmented size="sm" label={t.sortLabel} value={sort} options={sorts} onChange={setSort} />
        </div>
      </div>
      {jobs.error ? (
        <ErrorNote error={jobs.error} />
      ) : !jobs.data ? (
        <SkeletonRows plain rows={6} cols={["w-10", "w-64", "w-20", "w-28", "w-16", "w-28"]} label={t.loadingHistory} />
      ) : !shown.length ? (
        <EmptyState title={filtered ? t.noMatch : t.noJobs}
          action={filtered && <Button size="sm" variant="ghost" onClick={() => { setQuery(""); setStatus(""); }}>{t.clearFilters}</Button>} />
      ) : (
        <>
          <Table head={[c.id, c.title, c.status, t.started, t.duration, c.finished]} numeric={[4]}>
            {shown.map((j) => (
              <tr key={j.id} className="cursor-pointer hover:bg-panel-2" onClick={() => onOpen(j.id)}>
                <Td className="tabular text-muted">{j.id}</Td>
                <Td>
                  <RowOpen className="block font-medium" onOpen={() => onOpen(j.id)}>{j.title_tr}</RowOpen>
                  {j.error && <div className="line-clamp-1 text-xs text-bad" title={j.error}>{j.error}</div>}
                  <div className="flex flex-wrap gap-x-3 text-caption text-muted"><JobMeta job={j} /></div>
                </Td>
                <Td className="w-36"><JobStatusBadge status={j.status} /></Td>
                <Td className="whitespace-nowrap text-xs text-muted" title={once(j.started_at ?? j.created_at)}>{tarihSaat(j.started_at ?? j.created_at)}</Td>
                <Td className="tabular whitespace-nowrap text-right text-xs">{fmtDuration(jobSeconds(j))}</Td>
                <Td className="whitespace-nowrap text-xs text-muted" title={j.finished_at ? once(j.finished_at) : undefined}>{tarihSaat(j.finished_at)}</Td>
              </tr>
            ))}
          </Table>
          {(jobs.data ?? []).length >= limit && limit < MAX && (
            <div className="mt-3 text-center">
              <Button size="sm" busy={jobs.isFetching} onClick={() => setLimit(Math.min(MAX, limit + STEP))}>{t.more}</Button>
            </div>
          )}
        </>
      )}
    </Card>
  );
}

// --- planlı işler -------------------------------------------------------------------------------------------------------
function PlanRows({ list, busyId, running, onToggle, onRun }: {
  list: Schedule[]; busyId: number | null; running: number | null; onToggle: (s: Schedule, on: boolean) => void; onRun: (id: number) => void;
}) {
  return (
    <>
      {list.map((s) => (
        <tr key={s.id}>
          <Td>
            <div className={cn("font-medium", !s.enabled && "text-muted")}>{s.title_tr}</div>
            <div className="text-xs text-muted">{t.every(saatAraligi(s.interval_s))}</div>
          </Td>
          <Td className="whitespace-nowrap">
            {s.enabled ? (
              <>
                <div className="text-sm">{untilText(s.next_run_at)}</div>
                <div className="text-xs text-muted">{tarihSaat(s.next_run_at)}</div>
              </>
            ) : <span className="text-muted">{tr.common.dash}</span>}
          </Td>
          <Td className="whitespace-nowrap text-xs text-muted" title={once(s.last_run_at)}>
            {s.last_run_at ? tarihSaat(s.last_run_at) : t.neverRan}
            {s.last_skipped_tr ? <Badge className="ml-2" title={s.last_skipped_tr}>{t.skipped}</Badge>
              : s.last_job_status && s.last_job_status !== "completed" && <span className="ml-2"><JobStatusBadge status={s.last_job_status} /></span>}
          </Td>
          <Td>
            <div className="flex items-center gap-2">
              <Switch checked={Boolean(s.enabled)} label={t.planSwitch(s.title_tr)}
                title={s.enabled ? t.disableHint : t.enableHint}
                disabled={busyId === s.id} onChange={(on) => onToggle(s, on)} />
              <span className={cn("text-xs", s.enabled ? "text-ok" : "text-muted")}>{s.enabled ? t.enabled : t.disabled}</span>
            </div>
          </Td>
          <Td className="text-right">
            <Button size="sm" icon={<Play className="size-3.5" />} busy={running === s.id} onClick={() => onRun(s.id)}>
              {t.runNow}
            </Button>
          </Td>
        </tr>
      ))}
    </>
  );
}

function PlansPanel() {
  const schedules = useSchedules();
  // Ayara bağlı planlar (gece taraması, günlük özet) ayarı da değiştirir; sağlık ve tarama özeti de yenilenir.
  const toggle = useAction((s: { id: number; enabled: boolean }) => actions.patch(`/api/schedules/${s.id}`, { enabled: s.enabled }),
    [["jobs"], ["settings"], ["health"], ["crawl", "overview"]]);
  // Kapatma onay ister (tek tıkla yedek ya da gece taraması kapanmasın); açma hemen uygulanır.
  const [turnOff, setTurnOff] = useState<Schedule | null>(null);
  const setEnabled = (s: Schedule, on: boolean) => (on ? toggle.mutate({ id: s.id, enabled: true }) : setTurnOff(s));
  const runNow = useAction((id: number) => actions.post(`/api/schedules/${id}/run`), [["jobs"]]);
  const { on, off } = useMemo(() => sortSchedules(schedules.data ?? []), [schedules.data]);
  const head = [t.planColumns.plan, t.planColumns.next, t.planColumns.last, t.planColumns.state, ""];
  const busyId = toggle.isPending ? toggle.variables.id : null;
  const running = runNow.isPending ? runNow.variables : null;
  return (
    <>
      <Card>
        {schedules.error ? (
          <ErrorNote error={schedules.error} />
        ) : !schedules.data ? (
          <SkeletonRows plain rows={5} cols={["w-64", "w-28", "w-32", "w-16", "w-28"]} label={t.loadingPlans} />
        ) : (
          <div className="space-y-4">
            {on.length > 0 && (
              <Table head={head}>
                <PlanRows list={on} busyId={busyId} running={running} onToggle={setEnabled} onRun={(id) => runNow.mutate(id)} />
              </Table>
            )}
            {off.length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold text-muted">{t.offPlans}</h3>
                <Table head={head}>
                  <PlanRows list={off} busyId={busyId} running={running} onToggle={setEnabled} onRun={(id) => runNow.mutate(id)} />
                </Table>
              </div>
            )}
            <ErrorNote error={runNow.error} />
          </div>
        )}
      </Card>
      <Dialog
        open={turnOff !== null}
        onClose={() => setTurnOff(null)}
        title={turnOff ? t.offTitle(turnOff.title_tr) : ""}
        footer={
          <>
            <Button variant="ghost" onClick={() => setTurnOff(null)}>{tr.common.cancel}</Button>
            <Button variant="danger" busy={toggle.isPending}
              onClick={() => turnOff && toggle.mutate({ id: turnOff.id, enabled: false }, { onSuccess: () => setTurnOff(null) })}>
              {t.offConfirm}
            </Button>
          </>
        }
      >
        <p className="text-sm">{t.offBody}</p>
        {turnOff?.setting_key && <p className="mt-2 text-sm text-muted">{t.offSetting}</p>}
        <ErrorNote error={toggle.error} />
      </Dialog>
    </>
  );
}

// --- sayfa ----------------------------------------------------------------------------------------------------------------
const TAB_KEYS = ["simdi", "gecmis", "planlar"] as const;
type TabKey = (typeof TAB_KEYS)[number];

export function JobsPage() {
  const [tab, setTab] = useTabParam<TabKey>(TAB_KEYS, "simdi");
  const [openId, setOpenId] = useState<number | null>(null);
  const recent = useJobsRecent();
  const schedules = useSchedules();
  const running = useJobs("running", 100);
  const queued = useJobs("queued", 200);
  const retrying = useJobs("retrying", 100);
  const ping = useAction(() => actions.post("/api/jobs", { kind: "system.ping", payload: { steps: 5, delay: 0.4 } }), [["jobs"]]);

  const active = useMemo(() => sortActive([...(running.data ?? []), ...(retrying.data ?? []), ...(queued.data ?? [])]),
    [running.data, retrying.data, queued.data]);
  const activeLoading = !running.data || !queued.data || !retrying.data;
  const plans = schedules.data;
  const plansOn = plans?.filter((s) => s.enabled).length ?? 0;
  const r = recent.data;
  const loadingValue = <SkeletonLine className="my-1 h-7 w-12" />;

  const tabs = [
    { key: "simdi" as const, label: t.tabs.active, badge: !activeLoading && active.length > 0 ? <Badge tone="info">{active.length}</Badge> : undefined },
    { key: "gecmis" as const, label: t.tabs.history, badge: r && r.failed > 0 ? <Badge tone="bad">{r.failed}</Badge> : undefined },
    { key: "planlar" as const, label: t.tabs.plans, badge: plans ? <Badge>{plans.length}</Badge> : undefined },
  ];

  return (
    <Page>
      <PageHeader
        title={t.title}
        subtitle={t.subtitle}
        actions={
          <Button variant="ghost" size="sm" icon={<Zap className="size-3.5" />} title={t.pingHint} busy={ping.isPending} onClick={() => ping.mutate(undefined)}>
            {t.startPing}
          </Button>
        }
      />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label={t.summary.running} value={r ? r.running : loadingValue} hint={r && t.summary.runningHint(r.retrying)} />
        <StatCard label={t.summary.queued} value={r ? r.queued : loadingValue} hint={t.summary.queuedHint} />
        <StatCard label={t.summary.failed} value={r ? r.failed : loadingValue} tone={r && r.failed > 0 ? "bad" : undefined}
          hint={r && t.summary.failedHint(r.completed)} />
        <StatCard label={t.summary.plans} value={plans ? t.summary.plansValue(plansOn, plans.length) : loadingValue}
          hint={plans && t.summary.plansHint(plans.length - plansOn)} />
      </div>
      {r && <HudQueue running={r.running} queued={r.queued} retrying={r.retrying} />}
      <ErrorNote error={recent.error ?? running.error ?? queued.error ?? retrying.error ?? ping.error} />
      <div>
        <Tabs items={tabs} value={tab} onChange={setTab} className="mb-4" />
        {tab === "simdi" && <ActivePanel jobs={active} loading={activeLoading} onOpen={setOpenId} onHistory={() => setTab("gecmis")} />}
        {tab === "gecmis" && <HistoryPanel onOpen={setOpenId} />}
        {tab === "planlar" && <PlansPanel />}
      </div>
      <JobDialog id={openId} onClose={() => setOpenId(null)} />
    </Page>
  );
}
