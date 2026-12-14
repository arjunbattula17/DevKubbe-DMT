// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Gündem Radarı (Faz 69, Blog Merkezi'nin alt sayfası): sitelerin haber kaynakları düzenli okunur, haberler konulara
 * ayrılır, Claude günde bir kez konuları sitelere göre puanlar ve makale önerir. "Makale yazdır" Claude terminalini
 * projenin klasöründe açar; Claude projenin makale stratejisine (Faz 70, "Makale stratejileri" sekmesi) uyarak yalnız
 * taslak yazar; görsel eklenip yayına alma Blog Merkezi'nden yapılır. */
import { Newspaper } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { useRadarEvaluate, useRadarFetch, useRadarOverview, useRadarProjects } from "@/api/hooks";
import type { RadarRun } from "@/api/types";
import { QueryFreshness } from "@/components/Freshness";
import { JobWatch } from "@/components/JobWatch";
import { Badge, Button, Card, ErrorNote, OffNote, Page, PageHeader, Spinner, StatCard, Tabs } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { once, sayi, tarihSaat } from "@/lib/format";
import { useTabParam } from "@/lib/useTabParam";
import { ProjectsTab, ReportsTab, SettingsTab, SourcesTab } from "./RadarAdmin";
import { StrategiesTab } from "./RadarStrategies";
import { TopicList } from "./RadarTopics";
import "./radar.css";

const r = tr.radar;
const TABS = ["konular", "stratejiler", "raporlar", "kaynaklar", "siteler", "ayarlar"] as const;
type TabKey = (typeof TABS)[number];

function RunLine({ label, run }: { label: string; run: RadarRun | null }) {
  let state = <Badge>{r.runs.never}</Badge>;
  if (run && run.finished_at === null) state = <Badge tone="warn">{r.runs.running}</Badge>;
  else if (run && run.ok === false) state = <Badge tone="bad">{r.runs.failed}</Badge>;
  return (
    <li className="rdr-run">
      <span className="rdr-run-label">{label}</span>
      {run && <span className="text-caption text-muted" title={tarihSaat(run.started_at)}>{once(run.started_at)}</span>}
      {(!run || run.finished_at === null || run.ok === false) && state}
      {run?.error_tr ? <span className="text-xs text-bad">{run.error_tr}</span> : run?.summary_tr && <span className="text-xs">{run.summary_tr}</span>}
    </li>
  );
}

export function RadarPage() {
  const can = useCan();
  const navigate = useNavigate();
  const ov = useRadarOverview();
  const projects = useRadarProjects();
  const fetchAll = useRadarFetch();
  const evaluate = useRadarEvaluate();
  const [fetchJob, setFetchJob] = useState<number | null>(null);
  const [evalJob, setEvalJob] = useState<number | null>(null);
  const [tab, setTab] = useTabParam<TabKey>(TABS, "konular");
  const o = ov.data;
  const enabledProjects = (projects.data ?? []).filter((p) => p.enabled);

  return (
    <Page width="wide">
      <PageHeader
        title={r.title}
        subtitle={r.subtitle}
        actions={<>
          <QueryFreshness queryKeys={[["radar"]]} />
          <Button size="sm" variant="ghost" icon={<Newspaper className="size-4" />} onClick={() => navigate("/blog")}>{r.backToBlog}</Button>
          {can.edit && (
            <Button size="sm" busy={fetchAll.isPending} onClick={() => fetchAll.mutate(null, { onSuccess: (res) => setFetchJob(res.job_id) })}>{r.fetchNow}</Button>
          )}
          {can.admin && (
            <Button size="sm" variant="primary" busy={evaluate.isPending} disabled={o ? !o.claude_ready : true}
              onClick={() => evaluate.mutate(undefined, { onSuccess: (res) => setEvalJob(res.job_id) })}>{r.evaluateNow}</Button>
          )}
        </>}
      />
      <ErrorNote error={ov.error ?? fetchAll.error ?? evaluate.error} />
      <JobWatch jobId={fetchJob} refresh={[["radar"]]} queuedText={r.fetchQueued} />
      <JobWatch jobId={evalJob} refresh={[["radar"]]} queuedText={r.evaluateQueued} />

      {ov.isLoading || !o ? (!ov.error && <Spinner />) : (
        <>
          {o.projects_enabled === 0 && <OffNote>{r.offNoProjects}</OffNote>}
          {!o.claude_ready && <OffNote>{r.offClaude}</OffNote>}
          {!o.settings.enabled && <OffNote>{r.offDisabled}</OffNote>}

          <div className={`grid gap-3 sm:grid-cols-2 ${o.counts.written !== undefined ? "xl:grid-cols-5" : "xl:grid-cols-4"}`}>
            <StatCard label={r.stats.lastDay} value={sayi(o.counts.last_day)} />
            <StatCard label={r.stats.importantWeek} value={sayi(o.counts.important_week)} hint={r.stats.importantHint} tone={o.counts.important_week > 0 ? "warn" : undefined} />
            <StatCard label={r.stats.unevaluated} value={sayi(o.counts.unevaluated)} hint={r.stats.unevaluatedHint} />
            <StatCard label={r.stats.open} value={sayi(o.counts.open)} hint={r.stats.openHint} />
            {o.counts.written !== undefined && (
              <StatCard label={r.stats.written} value={sayi(o.counts.written)} hint={r.stats.writtenHint} />
            )}
          </div>

          <Card title={r.runs.title}>
            <ul className="space-y-1.5">
              <RunLine label={r.runs.fetch} run={o.runs.fetch} />
              <RunLine label={r.runs.evaluate} run={o.runs.evaluate} />
              <RunLine label={r.runs.digest} run={o.runs.digest} />
            </ul>
            <p className="mt-2 text-caption text-muted">{r.runs.schedule(o.settings.fetch_minutes, o.settings.evaluate_at, o.settings.report_at)}</p>
            {(o.post_files?.errors.length ?? 0) > 0 && (
              <div className="mt-2 text-xs text-warn">
                <p>{r.runs.postFiles(o.post_files?.errors.length ?? 0)}</p>
                <ul className="list-disc pl-4">{o.post_files?.errors.slice(0, 8).map((e) => <li key={e}>{e}</li>)}</ul>
              </div>
            )}
          </Card>

          <Tabs<TabKey>
            value={tab}
            onChange={setTab}
            items={[
              { key: "konular", label: r.tabs.topics, badge: o.counts.open > 0 ? sayi(o.counts.open) : undefined },
              { key: "stratejiler", label: r.tabs.strategies },
              { key: "raporlar", label: r.tabs.reports },
              { key: "kaynaklar", label: r.tabs.sources, badge: o.sources.failing > 0 ? sayi(o.sources.failing) : undefined },
              { key: "siteler", label: r.tabs.projects, badge: sayi(o.projects_enabled) },
              { key: "ayarlar", label: r.tabs.settings },
            ]}
          />
          {tab === "konular" && <TopicList overview={o} projects={enabledProjects.length ? enabledProjects : (projects.data ?? [])} />}
          {tab === "stratejiler" && <StrategiesTab />}
          {tab === "raporlar" && <ReportsTab />}
          {tab === "kaynaklar" && <SourcesTab />}
          {tab === "siteler" && <ProjectsTab />}
          {tab === "ayarlar" && <SettingsTab overview={o} />}
        </>
      )}
    </Page>
  );
}
