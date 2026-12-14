// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Trafik (Faz 29): gsc-panel'in detaylı paneli ve widget'ı tek sayfada — Performans, Dizin, Bildirimler, Veri
 * gelişi. Sekmeler sol menüde de listelenir (nav.ts, `?sekme=`); site ayrıntısı aynı sayfada `?site=ID` ile açılır
 * (Dizin sekmesinden açılınca dizin bölümüne iner). Motor (`?motor=`) ve dönem (`?gun=`) seçimi tarayıcıda saklanır.
 */
import { RefreshCw, ScanSearch } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { useTrafficEvents, useTrafficInspectAll, useTrafficOverview, useTrafficRefresh } from "@/api/hooks";
import type { TrafficEngineFilter, TrafficJobsResult, TrafficOverview } from "@/api/types";
import { HudSpark } from "@/components/HudSignals";
import { JobWatch } from "@/components/JobWatch";
import { Badge, Button, ErrorNote, Page, PageHeader, Segmented, Spinner, Tabs } from "@/components/ui";
import { isAdmin, useAuth } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { gun, sayi, tarihSaat } from "@/lib/format";
import { ArrivalsTab } from "./ArrivalsTab";
import { EventsTab } from "./EventsTab";
import { GrowthTab } from "./growth/GrowthTab";
import { IndexTab } from "./IndexTab";
import { PerformanceTab } from "./PerformanceTab";
import { ENGINES, type Period, PERIODS, t, useTrafficFilters } from "./shared";
import { SiteDetail } from "./site/SiteDetail";
import { SITE_SECTIONS, type SiteSection, TRAFFIC_TABS, type TrafficTab } from "./tabs";
import "./traffic-hud.css";

const REFRESH = [["traffic"]] as const;

function infoLine(data: TrafficOverview): string {
  if (data.empty) return t.info.waiting;
  const w = data.window;
  const parts = [t.info.sites(data.sites.length), t.info.range(gun(w.start), gun(w.end), gun(w.prev_start), gun(w.prev_end))];
  // Tümü görünümü motorların ortak son veri gününde biter; her motorun son günü ayrıca yazılır.
  if (data.engines.length > 1) {
    const lasts = data.engines.flatMap((e) => {
      const last = data.engine_info[e]?.last_date;
      return last ? [`${t.engines[e]} ${gun(last)}`] : [];
    });
    if (lasts.length) parts.push(t.info.lastData(lasts.join(", ")));
  }
  parts.push(t.info.lastSync(data.last_sync_at ? tarihSaat(data.last_sync_at) : t.info.never));
  if (data.engines.includes("google")) parts.push(t.info.lastInspection(data.last_inspection_at ? tarihSaat(data.last_inspection_at) : t.info.never));
  return parts.join(" · ");
}

export function TrafficPage() {
  const [params, setParams] = useSearchParams();
  const raw = params.get("sekme");
  const tab: TrafficTab = (TRAFFIC_TABS as readonly string[]).includes(raw ?? "") ? (raw as TrafficTab) : "performans";
  const siteId = Number(params.get("site")) || 0;
  const rawSection = params.get("bolum");
  // Faz 33 öncesi adres: `?sekme=dizin&site=ID` site ayrıntısını dizin bölümüne inerek açardı.
  const legacySection: SiteSection | null = !rawSection && tab === "dizin" && siteId > 0 ? "dizin" : null;
  const section: SiteSection = (SITE_SECTIONS as readonly string[]).includes(rawSection ?? "")
    ? (rawSection as SiteSection)
    : legacySection ?? "genel";
  const { engine, setEngine, period, setPeriod, days } = useTrafficFilters();
  const overview = useTrafficOverview(days, engine);
  const data = overview.data;
  const available = data?.available_engines;
  const eventEngine = engine === "all" ? null : engine;
  const events = useTrafficEvents(eventEngine);
  const unread = (events.data ?? []).filter((e) => !e.read_at).length;
  const admin = isAdmin(useAuth());
  const refresh = useTrafficRefresh();
  const inspect = useTrafficInspectAll();
  const [jobs, setJobs] = useState<TrafficJobsResult["jobs"]>([]);

  // Seçili motor artık bağlı değilse "Tümü"ne dönülür (gsc-panel de böyle yapar).
  useEffect(() => {
    if (available && engine !== "all" && !available.includes(engine)) setEngine("all");
  }, [available, engine, setEngine]);

  const go = (next: { tab?: TrafficTab; site?: number | null; section?: SiteSection }) =>
    setParams((prev) => {
      const p = new URLSearchParams(prev);
      if (next.tab !== undefined) {
        if (next.tab === "performans") p.delete("sekme");
        else p.set("sekme", next.tab);
      }
      if (next.site !== undefined) {
        if (next.site) p.set("site", String(next.site));
        else p.delete("site");
      }
      if (next.section !== undefined) {
        if (next.section === "genel") p.delete("bolum");
        else p.set("bolum", next.section);
      }
      return p;
    });

  const engineOptions = Object.fromEntries(
    (["all", ...ENGINES] as TrafficEngineFilter[]).filter((e) => e === "all" || available?.includes(e)).map((e) => [e, t.engines[e]]),
  ) as Record<TrafficEngineFilter, string>;
  const periodOptions = Object.fromEntries(PERIODS.map((p) => [p, t.periods[p]])) as Record<Period, string>;
  const showSite = siteId > 0;
  // Dönem yalnız trafik sayılarını etkiler (Dizin/Bildirimler/Veri gelişi listelerini değil).
  const showPeriod = tab === "performans" || showSite;
  // Büyüme Deneyleri motor süzgeci kullanmaz (yalnız Google Search Console verisi).
  const manyEngines = Object.keys(engineOptions).length > 2 && (tab !== "buyume" || showSite);
  const onJobs = (r: TrafficJobsResult) => setJobs(r.jobs);

  return (
    <Page width="wide">
      <PageHeader
        title={t.title}
        subtitle={data ? infoLine(data) : undefined}
        actions={admin && (
          <>
            {available?.includes("google") && (
              <Button icon={<ScanSearch className="size-4" />} busy={inspect.isPending} title={t.actions.inspectHint} onClick={() => inspect.mutate(undefined, { onSuccess: onJobs })}>
                {t.actions.inspect}
              </Button>
            )}
            <Button variant="primary" icon={<RefreshCw className="size-4" />} busy={refresh.isPending} title={t.actions.refreshHint} onClick={() => refresh.mutate(undefined, { onSuccess: onJobs })}>
              {t.actions.refresh}
            </Button>
          </>
        )}
      />
      <ErrorNote error={refresh.error ?? inspect.error} />
      {data && !data.empty && !showSite && (
        <HudSpark label={tr.hud.signals.spark} values={data.total.series}
          caption={tr.hud.signals.sparkCaption(sayi(data.total.current.clicks), data.total.series.length)} />
      )}
      {jobs.length > 0 && (
        <div className="grid gap-3 rounded-xl border border-line bg-panel p-3 shadow-sm md:grid-cols-2">
          {jobs.map((j) => (
            <div key={j.job_id} className="space-y-1">
              <div className="flex flex-wrap items-baseline gap-x-2 text-xs">
                <span className="font-medium">{t.jobs[j.kind] ?? j.kind}</span>
                {!j.created && <span className="text-muted">{t.actions.alreadyQueued}</span>}
              </div>
              <JobWatch jobId={j.job_id} refresh={REFRESH} queuedText={t.queued} />
            </div>
          ))}
        </div>
      )}
      <Tabs
        items={TRAFFIC_TABS.map((k) => ({
          key: k,
          label: t.tabs[k],
          badge: k === "bildirimler" && unread > 0 ? <Badge tone="accent">{unread}</Badge> : undefined,
        }))}
        value={tab}
        onChange={(k) => go({ tab: k, site: null, section: "genel" })}
      />
      {(manyEngines || showPeriod) && (
        <div className="flex flex-wrap items-center gap-2">
          {manyEngines && <Segmented size="sm" label={t.engineFilter} value={engine} options={engineOptions} onChange={setEngine} />}
          {showPeriod && <Segmented size="sm" label={t.periodFilter} value={period} options={periodOptions} onChange={setPeriod} />}
        </div>
      )}
      {overview.isLoading ? (
        <Spinner />
      ) : overview.error ? (
        <ErrorNote error={overview.error} />
      ) : !data ? null : showSite ? (
        <SiteDetail
          key={siteId}
          projectId={siteId}
          days={days}
          engine={engine}
          period={period}
          section={section}
          onSection={(s) => go({ section: s })}
          onBack={() => go({ site: null, section: "genel" })}
        />
      ) : tab === "performans" ? (
        <PerformanceTab data={data} onOpenSite={(id) => go({ site: id, section: "genel" })} />
      ) : tab === "dizin" ? (
        <IndexTab engine={engine} admin={admin} onOpenSite={(id) => go({ tab: "dizin", site: id, section: "dizin" })} />
      ) : tab === "buyume" ? (
        <GrowthTab />
      ) : tab === "bildirimler" ? (
        <EventsTab events={events} onOpenSite={(id) => go({ tab: "performans", site: id, section: "genel" })} />
      ) : (
        <ArrivalsTab engine={eventEngine} />
      )}
    </Page>
  );
}
