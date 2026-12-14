// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Proje Genel Bakış'ındaki tarama ve izleme özeti: sayfa sayıları, son/sonraki tarama, alarmlar, uptime, SSL, git. */
import { GitCommitHorizontal } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router";
import { useAlerts, useCrawlOverview, useCrawlRuns, useRepoWatch, useRobots, useSettings, useUptime } from "@/api/hooks";
import type { ProjectDetail } from "@/api/types";
import { Badge, Card } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { gelecekte, gunKaldi, once, sayi, tarih, tarihSaat, yuzde } from "@/lib/format";
import { AlertList, RunDetailDialog, RunStatusBadge, StartCrawlButton } from "./shared";

const k = tr.crawl.card;

function Line({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="grid gap-1 py-1.5 text-sm md:grid-cols-[150px_1fr]">
      <div className="text-xs text-muted">{label}</div>
      <div className="min-w-0 break-words">{children}</div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: ReactNode; tone?: "bad" | "warn" }) {
  return (
    <div className="rounded-lg border border-line px-3 py-2">
      <div className="text-caption text-muted">{label}</div>
      <div className={cn("tabular text-lg font-semibold", tone === "bad" && "text-bad", tone === "warn" && "text-warn")}>{value}</div>
    </div>
  );
}

function RepoLine({ projectId }: { projectId: number }) {
  const repo = useRepoWatch(projectId);
  const d = repo.data;
  if (!d) return null;
  if (!d.watching) return <Line label={k.repo}><span className="text-muted">{k.repoNotWatching}</span></Line>;
  const m = d.mirror;
  const quiet = gelecekte(m?.quiet_until);
  return (
    <Line label={k.repo}>
      {!m ? <span className="text-muted">{k.repoNone}</span> : (
        <div className="space-y-1">
          {m.last_error ? <span className="text-warn">{m.last_error}</span> : (
            <span className="text-xs">{k.repoHead(m.head_sha?.slice(0, 7) ?? tr.common.dash, once(m.last_fetch_at))}</span>
          )}
          {quiet && <p className="text-xs text-info">{k.repoQuiet(tarihSaat(m.quiet_until))}</p>}
          {m.snapshot_error ? <p className="text-xs text-warn">{k.repoSnapshotError(m.snapshot_error)}</p>
            : m.snapshot_sha && <p className="text-xs text-muted">{k.repoSnapshot(m.snapshot_sha.slice(0, 7), once(m.snapshot_at))}</p>}
          {d.commits.length > 0 && (
            <ul className="space-y-0.5 text-xs">
              {d.commits.slice(0, 5).map((cm) => (
                <li key={cm.id} className="flex items-start gap-1.5">
                  <GitCommitHorizontal className="mt-0.5 size-3.5 shrink-0 text-muted" />
                  <span className="min-w-0 flex-1 break-words">
                    <span className="font-mono text-muted">{cm.sha.slice(0, 7)}</span>
                    {` ${cm.subject ?? ""}`}
                    <span className="text-muted" title={cm.attribution === "github" ? k.repoByGithub : cm.attribution === "email" ? k.repoByEmail : undefined}>
                      {` · ${cm.user_id != null ? (cm.user_display || cm.username) : k.repoUnknownAuthor(cm.author ?? tr.common.dash)}`}
                    </span>
                  </span>
                  {cm.task_ids.map((id) => <Badge key={id} tone="accent" className="shrink-0 font-mono">{`PCC-${id}`}</Badge>)}
                  {(cm.recheck.urls ?? 0) > 0 && <Badge tone="info" className="shrink-0">{k.repoRecheck(cm.recheck.urls ?? 0)}</Badge>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Line>
  );
}

export function CrawlCard({ p }: { p: ProjectDetail }) {
  const overview = useCrawlOverview();
  const runs = useCrawlRuns(p.id, 1);
  const alerts = useAlerts(p.id);
  const uptime = useUptime(p.id);
  const robots = useRobots(p.id);
  const settings = useSettings();
  const [openRun, setOpenRun] = useState<number | null>(null);
  const row = overview.data?.projects.find((x) => x.id === p.id);
  const last = runs.data?.[0];
  const up = uptime.data?.summary[0];
  const tls = uptime.data?.tls[0];
  const rb = robots.data?.latest;
  const hasRepo = p.connections.some((c) => c.kind === "repo");
  const nightlyOn = settings.data?.["crawl.enabled"] !== false;
  const tlsDays = gunKaldi(tls?.not_after);

  return (
    <Card title={k.title} className="lg:col-span-2" actions={<StartCrawlButton projectId={p.id} projectName={p.name} running={last?.status === "running"} />}>
      <div className="grid gap-4 lg:grid-cols-2">
        <div>
          <div className="grid grid-cols-3 gap-2">
            <Stat label={k.pages} value={row && row.pages > 0 ? sayi(row.ok) : tr.common.dash} />
            <Stat label={k.blogs} value={row && row.pages > 0 ? sayi(row.blog) : tr.common.dash} />
            <Stat label={tr.crawl.alerts.title} value={sayi(alerts.data?.length ?? 0)} tone={(alerts.data?.length ?? 0) > 0 ? "bad" : undefined} />
          </div>
          <div className="mt-2 divide-y divide-line">
            <Line label={k.lastRun}>
              {last ? (
                <button className="flex flex-wrap items-center gap-2 text-left hover:underline" onClick={() => setOpenRun(last.id)}>
                  <RunStatusBadge status={last.status} />
                  <span>{`${tr.crawl.runKind[last.kind] ?? last.kind} · ${tarihSaat(last.started_at)}`}</span>
                  {last.pages_total !== null && (
                    <span className="text-muted">
                      {last.pages_total === 0 ? tr.crawl.runs.noPages : tr.crawl.runs.progress(last.pages_done ?? 0, last.pages_total)}
                    </span>
                  )}
                </button>
              ) : <span className="text-muted">{k.never}</span>}
            </Line>
            <Line label={tr.crawl.dashboard.nightly}>
              {!nightlyOn ? <Link to="/ayarlar/tarama" className="text-muted hover:text-accent hover:underline">{k.nightlyOff}</Link>
                : overview.data?.next_nightly_tr ? k.nextNightly(overview.data.next_nightly_tr) : <span className="text-muted">{tr.common.dash}</span>}
            </Line>
            <Line label={k.robots}>
              {!rb ? <span className="text-muted">{tr.crawl.sitemap.robotsEmpty}</span> : (
                <Badge tone={rb.blocks_all ? "bad" : rb.status >= 400 ? "warn" : "ok"}>{rb.blocks_all ? k.robotsBlocksAll : k.robotsOk(rb.status)}</Badge>
              )}
            </Line>
            <Line label={k.uptime}>
              {up ? (
                <span className={cn((up.uptime ?? 1) < 0.99 && "text-warn")}>{k.uptimeValue(yuzde(up.uptime), up.avg_ms)}</span>
              ) : <span className="text-muted">{k.uptimeNone}</span>}
            </Line>
            <Line label={k.tls}>
              {!tls ? <span className="text-muted">{k.tlsNone}</span> : tls.error ? <span className="text-bad">{tls.error}</span> : tls.not_after && tlsDays !== null ? (
                <span className={cn(tlsDays < 14 && "text-warn", tlsDays < 7 && "text-bad")}>{k.tlsValid(tarih(tls.not_after), tlsDays)}</span>
              ) : null}
            </Line>
          </div>
        </div>
        <div>
          <h3 className="mb-2 text-sm font-semibold">{k.alerts}</h3>
          <AlertList alerts={alerts.data ?? []} />
        </div>
      </div>
      {/* Git izleme tam genişlikte: commit listesi uzayınca sol sütun, alarmların yanında boşluk bırakıyordu. */}
      <div className="mt-2 border-t border-line">
        {hasRepo ? <RepoLine projectId={p.id} /> : <Line label={k.repo}><span className="text-muted">{k.repoOff}</span></Line>}
      </div>
      <RunDetailDialog runId={openRun} onClose={() => setOpenRun(null)} />
    </Card>
  );
}
