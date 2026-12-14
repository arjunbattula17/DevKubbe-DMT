// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndeksleme Etkinlik paneli (Faz 19c): şu an yapılan / sıradaki (neden beklediğiyle) / yeni biten işler.
 * Sayfadaki her eylem düğmesi başlattığı işi `track` ile işaretler; panel o işi vurgular, iş bitince bildirim
 * gösterir ve ilgili verileri tazeler. */
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Clock, Loader2, WifiOff, X, XCircle } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useCancelJob, useIndexingActivity, useJobLogsLive } from "@/api/hooks";
import type { ActivityJob } from "@/api/types";
import { Badge, Button, Card, ErrorNote, Progress, Spinner, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { tarihSaat } from "@/lib/format";
import { ListSkeleton } from "./parts";

const a = tr.indexing.activity;

const STATUS_TONE: Record<string, Tone> = {
  queued: "info", retrying: "warn", running: "accent", completed: "ok", failed: "bad", cancelled: "neutral", interrupted: "warn",
};

const ACTIVE = new Set(["queued", "retrying", "running"]);

type Toast = { key: number; tone: "ok" | "warn" | "bad"; title: string; body: string | null };

type ActivityCtx = {
  /** Bir eylem iş başlattı: kimlik biliniyorsa onu, bilinmiyorsa şu andan sonra açılan işleri vurgula. */
  track: (jobId?: number | null) => void;
  isTracked: (job: ActivityJob) => boolean;
};

const Ctx = createContext<ActivityCtx>({ track: () => undefined, isTracked: () => false });

export const useActivity = () => useContext(Ctx);

export function ActivityProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [ids, setIds] = useState<number[]>([]);
  const [since, setSince] = useState<string | null>(null);
  const track = useCallback((jobId?: number | null) => {
    if (jobId) setIds((cur) => (cur.includes(jobId) ? cur : [...cur, jobId]));
    else setSince(new Date(Date.now() - 3000).toISOString());
    // Panel boştayken 15 sn'de bir tazelenir; yeni iş hemen görünsün.
    void qc.invalidateQueries({ queryKey: ["jobs", "indexing-activity"] });
  }, [qc]);
  const value = useMemo<ActivityCtx>(() => ({
    track,
    isTracked: (j) => ids.includes(j.id) || (since !== null && j.created_at >= since),
  }), [ids, since, track]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [active]);
  return now;
}

export function sure(fromIso: string | null, toMs: number): string {
  if (!fromIso) return tr.common.dash;
  const s = Math.max(0, Math.round((toMs - Date.parse(fromIso)) / 1000));
  if (s < 60) return a.seconds(s);
  if (s < 3600) return a.minutes(Math.floor(s / 60), s % 60);
  return a.hours(Math.floor(s / 3600), Math.floor((s % 3600) / 60));
}

function Steps({ job }: { job: ActivityJob }) {
  const logs = useJobLogsLive(job.id, ACTIVE.has(job.status));
  if (logs.isLoading) return <Spinner />;
  const rows = logs.data ?? [];
  if (!rows.length) return <p className="text-xs text-muted">{a.stepsEmpty}</p>;
  return (
    <ol className="max-h-48 space-y-0.5 overflow-auto font-mono text-caption">
      {rows.map((l) => (
        <li key={l.id} className={cn(l.level === "error" ? "text-bad" : l.level === "warning" ? "text-warn" : "text-muted")}>
          <span className="mr-1 opacity-70">{l.ts.slice(11, 19)}</span>
          {l.message}
        </li>
      ))}
    </ol>
  );
}

function JobItem({ job, now, highlighted }: { job: ActivityJob; now: number; highlighted: boolean }) {
  const [open, setOpen] = useState(false);
  const cancel = useCancelJob();
  // İş iptali (/api/jobs/<id>/cancel) yalnız yöneticide: düzenleyiciye açık olan yalnız /api/jobs (iş başlatma).
  const can = useCan();
  const live = ACTIVE.has(job.status);
  // Hatalı biten iş başarı rengiyle gösterilmez (ör. "Google: eşitlenemedi · 1 hata").
  const partial = job.status === "completed" && job.problems;
  const icon = job.status === "running" ? <Loader2 className="size-4 animate-spin text-accent" />
    : partial ? <AlertTriangle className="size-4 text-warn" />
    : job.status === "completed" ? <CheckCircle2 className="size-4 text-ok" />
      : job.status === "failed" ? <XCircle className="size-4 text-bad" />
        : <Clock className="size-4 text-info" />;
  const where = job.project_name ?? (job.project_id ? null : a.allSites);
  return (
    <li
      data-testid={`activity-job-${job.id}`}
      className={cn("rounded-lg border bg-panel p-2.5 transition-colors", highlighted ? "border-accent ring-1 ring-accent" : "border-line")}
    >
      <div className="flex items-start gap-2">
        <span className="mt-0.5 shrink-0">{icon}</span>
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-sm font-medium">{job.title_tr}</span>
            {partial ? <Badge tone="warn">{a.partial}</Badge> : <Badge tone={STATUS_TONE[job.status] ?? "neutral"}>{a.status[job.status] ?? job.status}</Badge>}
            {highlighted && live && <Badge tone="accent">{a.justStarted}</Badge>}
          </div>
          <div className="flex flex-wrap gap-x-2 text-xs text-muted">
            {where && <span>{where}</span>}
            {job.status === "running" && <span>{a.elapsed(sure(job.started_at, now))}</span>}
            {(job.status === "queued" || job.status === "retrying") && <span>{a.waited(sure(job.created_at, now))}</span>}
            {!live && <span>{tarihSaat(job.finished_at ?? job.created_at)}</span>}
            {!live && job.started_at && job.finished_at && <span>{a.elapsed(sure(job.started_at, Date.parse(job.finished_at)))}</span>}
          </div>
          {job.status === "running" && (
            <div className="space-y-0.5">
              <Progress value={job.progress} />
              {job.progress_text && <p className="text-xs text-muted">{job.progress_text}</p>}
            </div>
          )}
          {job.wait && (
            <div className="space-y-1 rounded-md bg-panel-2 p-2 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge tone="info">{a.position(job.wait.position)}</Badge>
                <span>{job.wait.reason_tr}</span>
              </div>
              {job.wait.blockers.length > 0 && (
                <ul className="space-y-0.5 text-muted">
                  {job.wait.blockers.map((b) => (
                    <li key={b.id} className="flex flex-wrap gap-x-1.5">
                      <span>{b.status === "running" ? "▸" : "·"}</span>
                      <span>{b.title_tr}</span>
                      {b.project_name && <span>{`(${b.project_name})`}</span>}
                      {b.progress_text && <span className="text-info">{b.progress_text}</span>}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {job.status === "completed" && job.summary_tr && <p className="text-xs">{job.summary_tr}</p>}
          {job.status === "failed" && (
            <div className="space-y-0.5 text-xs">
              {job.error && <p className="text-bad">{job.error}</p>}
              {job.hint_tr && <p className="text-warn">{a.nextStep(job.hint_tr)}</p>}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-1">
            <Button size="sm" variant="ghost" className="h-6 px-1.5 text-xs" onClick={() => setOpen((v) => !v)}
              icon={open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}>
              {a.steps}
            </Button>
            {live && can.admin && (
              <Button size="sm" variant="ghost" className="h-6 px-1.5 text-xs" busy={cancel.isPending}
                disabled={cancel.isSuccess} onClick={() => cancel.mutate(job.id)}>
                {cancel.isSuccess ? a.cancelled : a.cancel}
              </Button>
            )}
          </div>
          <ErrorNote error={cancel.error} />
          {open && <Steps job={job} />}
        </div>
      </div>
    </li>
  );
}

function Toasts({ items, onClose }: { items: Toast[]; onClose: (key: number) => void }) {
  if (!items.length) return null;
  return (
    <div className="fixed bottom-4 right-4 z-50 flex w-80 flex-col gap-2" role="status">
      {items.map((t) => (
        <div key={t.key} className={cn("rounded-lg border bg-panel p-3 shadow-lg", t.tone === "ok" ? "border-ok" : t.tone === "warn" ? "border-warn" : "border-bad")}>
          <div className="flex items-start gap-2">
            {t.tone === "ok" ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-ok" />
              : t.tone === "warn" ? <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" />
              : <XCircle className="mt-0.5 size-4 shrink-0 text-bad" />}
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{t.title}</p>
              {t.body && <p className="text-xs text-muted">{t.body}</p>}
            </div>
            <button type="button" aria-label={tr.common.close} className="text-muted hover:text-ink" onClick={() => onClose(t.key)}>
              <X className="size-4" />
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Biten işi algılar: bildirim gösterir, ilgili sorguları tazeler. */
function useCompletions(jobs: ActivityJob[] | undefined, recent: ActivityJob[] | undefined, isTracked: (j: ActivityJob) => boolean) {
  const qc = useQueryClient();
  const seen = useRef<Set<number> | null>(null);
  const notified = useRef<Set<number>>(new Set());
  const [toasts, setToasts] = useState<Toast[]>([]);
  useEffect(() => {
    if (!jobs || !recent) return;
    const activeIds = new Set(jobs.map((j) => j.id));
    const prev = seen.current;
    seen.current = activeIds;
    if (prev === null) {
      recent.forEach((j) => notified.current.add(j.id));
      return;
    }
    // Önceki turda etkin olan ya da bu sayfadan başlatılıp iki yoklama arasında biten işler.
    const finished = recent.filter((j) => !activeIds.has(j.id) && !notified.current.has(j.id) && (prev.has(j.id) || isTracked(j)));
    if (!finished.length) return;
    finished.forEach((j) => notified.current.add(j.id));
    void qc.invalidateQueries({ queryKey: ["indexing"] });
    if (finished.some((j) => j.kind.startsWith("crawl."))) void qc.invalidateQueries({ queryKey: ["crawl"] });
    const fresh: Toast[] = finished
      .filter((j) => j.status === "completed" || j.status === "failed")
      .map((j) => ({
        key: j.id,
        tone: j.status === "failed" ? "bad" : j.problems ? "warn" : "ok",
        title: j.status === "completed" ? a.toastDone(j.title_tr) : a.toastFailed(j.title_tr),
        body: j.status === "completed" ? j.summary_tr : j.hint_tr ?? j.error,
      }));
    if (fresh.length) setToasts((cur) => [...cur.filter((t) => !fresh.some((f) => f.key === t.key)), ...fresh]);
  }, [jobs, recent, qc, isTracked]);
  useEffect(() => {
    if (!toasts.length) return;
    const id = window.setTimeout(() => setToasts((cur) => cur.slice(1)), 9000);
    return () => window.clearTimeout(id);
  }, [toasts]);
  return { toasts, close: (key: number) => setToasts((cur) => cur.filter((t) => t.key !== key)) };
}

export function ActivityPanel({ projectId, className }: { projectId: number | null; className?: string }) {
  const q = useIndexingActivity(projectId);
  const { isTracked } = useActivity();
  const d = q.data;
  const now = useNow((d?.active.length ?? 0) > 0);
  const { toasts, close } = useCompletions(d?.active, d?.recent, isTracked);
  return (
    <>
      <Card className={className} title={
        <span className="flex items-center gap-2">
          {a.title}
          {(d?.active.length ?? 0) > 0 && <Badge tone="accent">{d?.active.length}</Badge>}
        </span>
      }>
        <p className="-mt-1 mb-3 text-xs text-muted">{a.subtitle}</p>
        <ErrorNote error={q.error} />
        {q.isLoading ? <ListSkeleton rows={3} /> : d && (
          <div className="space-y-4">
            {!d.online && (
              <p className="flex items-center gap-1.5 rounded-md bg-panel-2 p-2 text-xs text-warn">
                <WifiOff className="size-3.5" />
                {a.offline}
              </p>
            )}
            <section>
              <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">{a.active}</h3>
              {d.active.length === 0 ? <p className="text-sm text-muted">{a.empty}</p> : (
                <ul className="space-y-2">
                  {d.active.map((j) => <JobItem key={j.id} job={j} now={now} highlighted={isTracked(j)} />)}
                </ul>
              )}
            </section>
            <section>
              <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">{a.recent}</h3>
              {d.recent.length === 0 ? <p className="text-sm text-muted">{a.emptyRecent}</p> : (
                <ul className="space-y-2">
                  {d.recent.slice(0, 8).map((j) => <JobItem key={j.id} job={j} now={now} highlighted={isTracked(j)} />)}
                </ul>
              )}
            </section>
          </div>
        )}
      </Card>
      <Toasts items={toasts} onClose={close} />
    </>
  );
}
