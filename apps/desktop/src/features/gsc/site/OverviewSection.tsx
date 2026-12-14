// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Genel bakış (Faz 33): KPI'lar, "Dikkat" şeridi (sorunlu sayfa/fırsat/son deploy),
 * günlük grafikler (deploy günleri işaretli) ve günlük tablo. */
import { useGscOpportunities, useTrafficIssues, useTrafficTimeline } from "@/api/hooks";
import type { TrafficDailySet, TrafficEngineFilter, TrafficSiteDetail } from "@/api/types";
import { type ChartMarker, LineChart } from "@/components/LineChart";
import { Badge, Card, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { gun, once, ondalik, sayi, yuzde } from "@/lib/format";
import { COLOR, Delta, Kpi, t } from "../shared";

type Detail = Extract<TrafficSiteDetail, { empty: false }>;
const st = tr.traffic.site;

function AttentionBanner({ projectId, days, engine }: { projectId: number; days: number; engine: TrafficEngineFilter }) {
  const issues = useTrafficIssues(projectId, days, engine);
  const opportunities = useGscOpportunities(projectId, "open");
  const timeline = useTrafficTimeline(projectId, days);
  const critical = issues.data?.counts.critical ?? 0;
  const warning = issues.data?.counts.warning ?? 0;
  const highOpen = (opportunities.data ?? []).filter((o) => o.severity === "high" || o.severity === "critical").length;
  const lastDeploy = timeline.data?.commits[0]?.committed_at ?? null;
  const hasAttention = critical > 0 || warning > 0 || highOpen > 0;
  // Kural 6: yüklenirken ya da hata varken "dikkat gerektiren bir şey yok" denmez; yeşil rozet yalnız iki ölçüm de gelince.
  const loading = issues.isLoading || opportunities.isLoading;
  const measured = issues.data !== undefined && opportunities.data !== undefined;
  const error = issues.error ?? opportunities.error ?? timeline.error;
  const deploy = timeline.error
    ? st.overview.lastDeploy(tr.common.dash)
    : !timeline.data
      ? null
      : lastDeploy
        ? st.overview.lastDeploy(once(lastDeploy))
        : st.overview.noDeploy;
  return (
    <Card title={st.overview.attention}>
      <div className="flex flex-wrap items-center gap-1.5">
        {loading ? (
          <Spinner />
        ) : hasAttention ? (
          <>
            {(critical > 0 || warning > 0) && <Badge tone={critical > 0 ? "critical" : "warn"}>{st.overview.issues(critical, warning)}</Badge>}
            {highOpen > 0 && <Badge tone="warn">{st.overview.opportunities(highOpen)}</Badge>}
          </>
        ) : measured ? (
          <Badge tone="ok">{st.overview.noAttention}</Badge>
        ) : null}
        {deploy && <span className="text-xs text-muted">{deploy}</span>}
      </div>
      {error ? <div className="mt-2"><ErrorNote error={error} /></div> : null}
    </Card>
  );
}

function DailyCharts({ d, markers }: { d: Detail; markers: ChartMarker[] }) {
  const { dates, prev_dates, current, previous } = d.daily;
  const ch = t.detail.charts;
  const pair = (field: keyof TrafficDailySet, color: string) => [
    { label: ch.current, color, values: current[field] },
    { label: ch.previous, color: COLOR.previous, values: previous[field], dates: prev_dates, dashed: true },
  ];
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Card title={ch.clicks}>
        <LineChart dates={dates} height={170} shared series={pair("clicks", COLOR.clicks)} markers={markers} />
      </Card>
      <Card title={ch.impressions}>
        <LineChart dates={dates} height={170} shared series={pair("impressions", COLOR.impressions)} markers={markers} />
      </Card>
      <Card title={ch.ctr}>
        <LineChart dates={dates} height={170} shared series={pair("ctr", COLOR.ctr)} format={(v) => yuzde(v)} markers={markers} />
      </Card>
      <Card title={ch.position}>
        <LineChart dates={dates} height={170} shared invert series={pair("position", COLOR.position)} format={(v) => ondalik(v)} markers={markers} />
      </Card>
    </div>
  );
}

function DailyTable({ d }: { d: Detail }) {
  const c = t.detail.daily.columns;
  const { dates, current } = d.daily;
  return (
    <details className="rounded-xl border border-line bg-panel p-3 shadow-sm">
      <summary className="cursor-pointer text-sm font-medium">{t.detail.daily.toggle}</summary>
      <div className="mt-3">
        <Table head={[c.date, c.clicks, c.impressions, c.ctr, c.position]} numeric={[1, 2, 3, 4]}>
          {dates
            .map((day, i) => (
              <tr key={day}>
                <Td className="whitespace-nowrap">{gun(day)}</Td>
                <Td className="tabular text-right">{sayi(current.clicks[i])}</Td>
                <Td className="tabular text-right">{sayi(current.impressions[i])}</Td>
                <Td className="tabular text-right">{yuzde(current.ctr[i])}</Td>
                <Td className="tabular text-right">{ondalik(current.position[i])}</Td>
              </tr>
            ))
            .reverse()}
        </Table>
      </div>
    </details>
  );
}

export function OverviewSection({ d, projectId, days, engine }: { d: Detail; projectId: number; days: number; engine: TrafficEngineFilter }) {
  const s = d.summary;
  const timeline = useTrafficTimeline(projectId, days);
  const markers: ChartMarker[] = (timeline.data?.commits ?? []).flatMap((c) => {
    const date = c.committed_at.slice(0, 10);
    return d.daily.dates.includes(date) ? [{ date, label: st.timeline.commit(c.sha.slice(0, 7), c.author) }] : [];
  });
  return (
    <div className="space-y-5">
      <AttentionBanner projectId={projectId} days={days} engine={engine} />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi label={t.detail.kpi.clicks} value={sayi(s.current.clicks)} delta={<Delta now={s.current.clicks} prev={s.previous.clicks} />} previous={sayi(s.previous.clicks)} />
        <Kpi
          label={t.detail.kpi.impressions}
          value={sayi(s.current.impressions)}
          delta={<Delta now={s.current.impressions} prev={s.previous.impressions} />}
          previous={sayi(s.previous.impressions)}
        />
        <Kpi label={t.detail.kpi.ctr} value={yuzde(s.current.ctr)} delta={<Delta now={s.current.ctr} prev={s.previous.ctr} mode="points" />} previous={yuzde(s.previous.ctr)} />
        <Kpi
          label={t.detail.kpi.position}
          value={ondalik(s.current.position)}
          delta={<Delta now={s.current.position} prev={s.previous.position} mode="diff" inverse />}
          previous={ondalik(s.previous.position)}
          hint={d.site_ids.google ? undefined : t.kpi.noPosition}
        />
      </div>
      <DailyCharts d={d} markers={markers} />
      <DailyTable d={d} />
    </div>
  );
}
