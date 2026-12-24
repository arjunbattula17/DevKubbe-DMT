// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ana sayfa "Harita" görünümü (Faz 68, Crucix Monitor HUD tasarımından esinlenildi): her proje 28 günlük tıklamayla
 * orantılı bir "ülke"; çevresinde gerçek ölçülmüş paneller (sensör ızgarası, site uyarıları, sinyal çekirdeği,
 * değişim, son commit, trafik piyasası, deploy hattı). Ölçülmeyen değer "—"dir, süs animasyonu durum uydurmaz
 * (kural 6). Veri kaynakları Genel Bakış'la (3B beyin) aynıdır; yalnız görünüm farklıdır. Ortadaki harita görünüme
 * göre: `harita` ziyaretçi ülkeleri (`WorldMap`), `projeler` tek kaynaktan proje adalarına akış (`ProjectWorld`). */
import type { ReactNode } from "react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  useAlerts, useCoolifyOverview, useCrawlOverview, useLocalRepoQuick, useProjects, useReadiness, useTrafficCountries, useTrafficOverview, useUptime,
} from "@/api/hooks";
import type { ReadinessCounts, TrafficEngine } from "@/api/types";
import { HudBackdrop } from "@/components/HudBackdrop";
import { Segmented } from "@/components/ui";
import { PageHelp } from "@/features/onboarding/PageHelp";
import { HOME_VIEW_GUIDES } from "@/features/onboarding/requirements";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { countryCodeTr } from "@/lib/countries";
import { sayi } from "@/lib/format";
import { useMotion } from "@/lib/motion";
import { PERIODS, type Period, useTrafficFilters } from "@/features/gsc/shared";
import { OpsRows, RecentCommits, useLiveOps } from "../LiveOps";
import { buildMapCells, type MapCell, type MapCellInput } from "./mapModel";
import { ProjectWorld } from "./ProjectWorld";
import { toPoints, WorldMap } from "./WorldMap";
import { CENTERS } from "./worldDots";
import { ViewSwitch, type HomeView } from "./ViewSwitch";
import "./map-hud.css";

const h = tr.hud.map;
const hw = tr.hud.map.world;
const hp = tr.hud.map.projects;
const ENGINES: readonly TrafficEngine[] = ["google", "bing", "yandex"];

function Panel({ title, aside, children, className }: { title: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("hud-panel", className)} aria-label={typeof title === "string" ? title : undefined}>
      <h2 className="hud-h2">
        <span>{title}</span>
        {aside && <small>{aside}</small>}
      </h2>
      {children}
    </section>
  );
}

function TmRow({ label, value, tone }: { label: string; value: string; tone?: "ok" | "warn" | "bad" }) {
  return (
    <li className="hud-tm" data-tone={tone}>
      <div className="hud-tm-head">
        <span className="hud-tm-label">{label}</span>
        <span className="hud-tm-value hud-mono">{value}</span>
      </div>
    </li>
  );
}

export function MapView({ view, onViewChange }: { view: HomeView; onViewChange: (v: HomeView) => void }) {
  const { reduced } = useMotion();
  const navigate = useNavigate();
  const projectView = view === "projeler";
  const { engine, setEngine, period, setPeriod, days } = useTrafficFilters();
  const projects = useProjects();
  const traffic = useTrafficOverview(days, engine);
  const crawl = useCrawlOverview();
  const readiness = useReadiness();
  const uptime = useUptime(undefined, 24);
  const coolify = useCoolifyOverview();
  const repos = useLocalRepoQuick(true);
  const alerts = useAlerts();
  const ops = useLiveOps();
  const countries = useTrafficCountries(days, engine);
  const [projectFilter, setProjectFilter] = useState<number | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);

  const list = useMemo(() => projects.data ?? [], [projects.data]);
  const data = traffic.data;
  const siteByProject = useMemo(() => new Map((!data || data.empty ? [] : data.sites).map((s) => [s.project_id, s])), [data]);
  const crawlById = useMemo(() => new Map((crawl.data?.projects ?? []).map((p) => [p.id, p])), [crawl.data]);
  const uptimeById = useMemo(() => new Map((uptime.data?.summary ?? []).map((s) => [s.project_id, s])), [uptime.data]);
  const apps = useMemo(() => coolify.data?.apps ?? [], [coolify.data]);
  const repoById = useMemo(() => new Map((repos.data?.repos ?? []).map((r) => [r.project_id, r])), [repos.data]);
  const rulesByProject = useMemo(() => {
    const m = new Map<number, ReadinessCounts>();
    for (const row of readiness.data?.projects ?? []) {
      const total = { pass: 0, fail: 0, warn: 0, other: 0 };
      for (const cat of Object.values(row.categories)) {
        total.pass += cat.pass; total.fail += cat.fail; total.warn += cat.warn; total.other += cat.other;
      }
      m.set(row.project_id, total);
    }
    return m;
  }, [readiness.data]);

  const cells: MapCell[] = useMemo(() => {
    const inputs: MapCellInput[] = list.map((p) => {
      const site = siteByProject.get(p.id);
      const cp = crawlById.get(p.id);
      const u = uptimeById.get(p.id);
      const app = apps.filter((a) => a.project_id === p.id);
      const repo = repoById.get(p.id);
      const engineClicks: MapCellInput["engineClicks"] = {};
      for (const e of ENGINES) {
        const v = site?.engines[e]?.current.clicks;
        if (v) engineClicks[e] = v;
      }
      return {
        projectId: p.id,
        key: `p:${p.id}`,
        name: p.name,
        to: `/projeler/${p.id}`,
        clicks: site ? site.current.clicks : null,
        prevClicks: site ? site.previous.clicks : null,
        engineClicks,
        openAlerts: cp?.open_alerts ?? 0,
        rulesFail: rulesByProject.get(p.id)?.fail ?? 0,
        siteDown: u?.last ? !u.last.ok : null,
        deploying: app.some((a) => a.active),
        deployFailed: app.some((a) => a.latest?.status === "failed"),
        pushWaiting: Boolean(repo && !repo.error && (repo.ahead > 0 || repo.dirty_count > 0)),
      };
    });
    return buildMapCells(inputs);
  }, [list, siteByProject, crawlById, uptimeById, apps, repoById, rulesByProject]);

  const totalClicks = data && !data.empty ? data.total.current.clicks : 0;
  const totalImpr = data && !data.empty ? data.total.impressions_series.reduce((a, b) => a + b, 0) : 0;
  const avgPos = data && !data.empty && data.total.current.position !== null ? data.total.current.position : null;

  const checked = (uptime.data?.summary ?? []).filter((s) => s.last);
  const up = checked.filter((s) => s.last?.ok).length;
  const openAlerts = alerts.data ?? [];
  const deployingCount = apps.filter((a) => a.active).length;
  const pushCount = (repos.data?.repos ?? []).filter((r) => !r.error && (r.ahead > 0 || r.dirty_count > 0)).length;

  const cData = countries.data;
  const points = useMemo(() => (cData && !cData.empty ? toPoints(cData.countries, projectFilter) : []), [cData, projectFilter]);
  const unplaced = points.filter((p) => !CENTERS[p.code]).length;
  const filterProjects = cData && !cData.empty ? cData.projects.filter((p) => p.clicks > 0) : [];
  // Ülke verisi okunamadıysa sonsuza dek "yükleniyor" denmez; hata ayrıca yazılır (kural 6).
  const countriesFailed = countries.isError && !cData;
  const countriesTone = countriesFailed ? "bad" : undefined;
  const emptyText = countriesFailed ? hw.loadFailed : !cData ? tr.common.loading : !cData.empty ? (points.length ? null : h.noClicks)
    : cData.reason === "google-only" ? hw.googleOnly : cData.reason === "no-google" ? hw.noGoogle : hw.noData;

  const sorted = [...cells].sort((a, b) => (b.clicks ?? 0) - (a.clicks ?? 0));
  const movers = sorted.filter((c) => c.measured && c.trend !== "flat").slice(0, 6);
  const market = sorted.filter((c) => c.measured).slice(0, 6);
  const projectTotal = cells.reduce((a, c) => a + (c.clicks ?? 0), 0);

  return (
    <div className="hud-page dark hmap-page">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      <h1 className="sr-only">{h.title}</h1>
      <header className="hud-panel hud-page-top">
        <div className="hud-brand">
          <span className="hud-glyph" aria-hidden>{tr.hud.glyph}</span>
          <span>{tr.hud.brand}</span>
          <em>{h.title}</em>
        </div>
        <PageHelp guide={HOME_VIEW_GUIDES[projectView ? "projeler" : "harita"]} />
        <div className="hud-status">
          <span className="hud-pill hud-mono">{h.sub(list.length)}</span>
          <Segmented size="sm" label={h.engine} value={engine} onChange={setEngine} options={{
            all: h.engineAll,
            google: tr.traffic.engines.google,
            bing: tr.traffic.engines.bing,
            yandex: tr.traffic.engines.yandex,
          }} />
          <Segmented size="sm" label={h.period} value={period} onChange={setPeriod}
            options={Object.fromEntries(PERIODS.map((p) => [p, tr.traffic.periods[p]])) as Record<Period, string>} />
        </div>
        <div className="hud-page-actions">
          <ViewSwitch view={view} onChange={onViewChange} />
        </div>
      </header>

      <div className="hmap-row">
        <Panel title={projectView ? hp.title : hw.title} aside={<span className="hud-legend-hint">{projectView ? hp.hint : hw.hint}</span>} className="hmap-stage">
          {projectView ? (
            // Trafik okunamadıysa adalar "ölçülmedi" gibi soluk çizilmez; hata yazılır (kural 6).
            traffic.isError && !data ? <p className="hud-empty" data-tone="bad">{hp.loadFailed}</p>
            : traffic.isLoading ? <p className="hud-empty">{tr.common.loading}</p> : (
              <ProjectWorld cells={cells} engine={engine} reduced={reduced} hovered={hovered} onHover={setHovered} onOpen={(id) => navigate(`/projeler/${id}`)} />
            )
          ) : <>
          {filterProjects.length > 1 && (
            <div className="hmap-filter" role="group" aria-label={hw.projects}>
              <span className="hmap-filter-label">{hw.projects}</span>
              <button type="button" data-on={projectFilter === null || undefined} onClick={() => setProjectFilter(null)}>{hw.allProjects}</button>
              {filterProjects.map((p) => (
                <button key={p.project_id} type="button" data-on={projectFilter === p.project_id || undefined}
                  onClick={() => setProjectFilter(projectFilter === p.project_id ? null : p.project_id)}>
                  {`${p.name} · ${sayi(p.clicks)}`}
                </button>
              ))}
            </div>
          )}
          {emptyText ? <p className="hud-empty" data-tone={countriesTone}>{emptyText}</p> : (
            <WorldMap points={points} reduced={reduced} hovered={hovered} onHover={setHovered} />
          )}
          </>}
        </Panel>

        <div className="hmap-side-col">
          {projectView ? (
          <Panel className="hmap-countries-panel" title={hp.list} aside={<small>{hp.listSub(cells.length)}</small>}>
            {sorted.length === 0 ? <p className="hud-empty">{h.noProjects}</p> : (
              <ul className="hmap-countries">
                {sorted.map((c) => (
                  <li key={c.key} data-tone={c.tone} data-hot={hovered === c.key || undefined} onPointerEnter={() => setHovered(c.key)} onPointerLeave={() => setHovered(null)}>
                    <Link to={c.to} className="hmap-c-name">{c.name}</Link>
                    <span className="hud-mono">{c.measured ? sayi(c.clicks ?? 0) : tr.common.dash}</span>
                    {c.measured && projectTotal > 0 && (
                      <i aria-hidden className="hmap-c-bar" style={{ width: `${Math.max(2, ((c.clicks ?? 0) / projectTotal) * 100).toFixed(1)}%` }} />
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          ) : (
          <Panel className="hmap-countries-panel" title={hw.countries} aside={<small>{cData && !cData.empty ? hw.countriesSub(cData.country_count) : tr.common.dash}</small>}>
            {points.length === 0 ? <p className="hud-empty" data-tone={countriesTone}>{emptyText ?? h.noClicks}</p> : (
              <ul className="hmap-countries">
                {points.slice(0, 30).map((p) => (
                  <li key={p.code} data-hot={hovered === p.code || undefined} onPointerEnter={() => setHovered(p.code)} onPointerLeave={() => setHovered(null)}>
                    <span className="hmap-c-name">{countryCodeTr(p.code)}</span>
                    <span className="hud-mono">{sayi(p.clicks)}</span>
                    <i aria-hidden className="hmap-c-bar" style={{ width: `${Math.max(2, p.share * 100).toFixed(1)}%` }} />
                  </li>
                ))}
              </ul>
            )}
            {unplaced > 0 && <p className="hmap-note">{hw.unplaced(unplaced)}</p>}
          </Panel>
          )}
        </div>
      </div>

      <div className="hmap-bottom">
        <Panel title={h.signalCore} aside={<small>{h.signalCoreSub}</small>}>
          {market.length === 0 ? (
            <p className="hud-empty">{h.noClicks}</p>
          ) : (
            <ul className="hud-telemetry">
              {market.map((c) => (
                <TmRow key={c.key} label={c.name} value={sayi(c.clicks ?? 0)} tone={c.tone === "bad" ? "bad" : c.tone === "warn" ? "warn" : undefined} />
              ))}
            </ul>
          )}
        </Panel>
        <Panel title={h.change} aside={<small>{h.changeSub}</small>}>
          {movers.length === 0 ? (
            <p className="hud-empty">{h.changeEmpty}</p>
          ) : (
            <ul className="hud-todo">
              {movers.map((c) => (
                <li key={c.key} data-tone={c.trend === "up" ? undefined : "warn"}>
                  <Link to={c.to}><span>{c.trend === "up" ? h.changeUp(c.name) : h.changeDown(c.name)}</span></Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      <Panel title={h.sensors} aside={<span className="hud-live"><i aria-hidden className="hud-dot" />{h.sensorsSub}</span>}>
        <ul className="hud-telemetry">
          <TmRow label={h.sensorClicks} value={data && !data.empty ? sayi(totalClicks) : tr.common.dash} />
          <TmRow label={h.sensorImpr} value={data && !data.empty ? sayi(totalImpr) : tr.common.dash} />
          <TmRow label={h.sensorPosition} value={avgPos !== null ? avgPos.toFixed(1) : tr.common.dash} />
          <TmRow label={h.sensorUp} value={uptime.data ? `${sayi(up)} / ${sayi(checked.length)}` : tr.common.dash} tone={checked.length && up < checked.length ? "bad" : undefined} />
          <TmRow label={h.sensorAlerts} value={alerts.isSuccess ? sayi(openAlerts.length) : tr.common.dash} tone={openAlerts.length ? "bad" : undefined} />
          <TmRow label={h.sensorFindings} value={readiness.isSuccess ? sayi([...rulesByProject.values()].reduce((a, c) => a + c.fail, 0)) : tr.common.dash} />
          <TmRow label={h.sensorDeploy} value={coolify.isSuccess ? sayi(deployingCount) : tr.common.dash} tone={deployingCount ? "warn" : undefined} />
          <TmRow label={h.sensorPush} value={repos.isSuccess ? sayi(pushCount) : tr.common.dash} tone={pushCount ? "warn" : undefined} />
        </ul>
      </Panel>
      <Panel title={h.siteWarnings}>
        {openAlerts.length === 0 ? (
          alerts.isError ? <p className="hud-empty" data-tone="bad">{h.siteWarningsFailed}</p>
          : <p className="hud-empty">{alerts.isSuccess ? h.siteWarningsEmpty : tr.common.loading}</p>
        ) : (
          <ul className="hud-todo">
            {openAlerts.slice(0, 10).map((a) => (
              <li key={a.id} data-tone={a.severity === "warning" ? "warn" : "bad"}>
                <Link to={`/projeler/${a.project_id}`}><span>{`${a.project_name}: ${a.title_tr}`}</span></Link>
              </li>
            ))}
          </ul>
        )}
      </Panel>
        <Panel title={h.eventBand}>
          <RecentCommits data={ops.commits} loaded={ops.commitsLoaded} />
        </Panel>
        <Panel title={h.trafficMarket}>
          {market.length === 0 ? <p className="hud-empty">{h.noClicks}</p> : (
            <ul className="hmap-market">
              {market.map((c) => (
                <li key={c.key} data-tone={c.tone}>
                  <Link to={c.to}>
                    <span className="hmap-market-name">{c.name}</span>
                    <span className="hud-mono">{sayi(c.clicks ?? 0)}</span>
                    <span className="hmap-market-trend" data-trend={c.trend}>{c.trend === "up" ? "▲" : c.trend === "down" ? "▼" : "■"}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title={h.deployLine}>
          {/* Yükleniyor, okunamadı, bağlantı yok ve uygulama yok ayrı durumlardır: hepsine "bağlantı eklenmedi" denmez. */}
          {coolify.isPending ? <p className="hud-empty">{tr.common.loading}</p>
            : coolify.isError ? <p className="hud-empty" data-tone="bad">{h.deployLineFailed}</p>
            : coolify.data.servers.length === 0 ? <p className="hud-empty">{h.deployLineEmpty}</p>
            : apps.length === 0 ? <p className="hud-empty">{h.deployLineNoApps}</p>
            : <OpsRows rows={ops.rows.filter((r) => r.key === "deploy" || r.key === "coolify" || r.key === "push")} />}
        </Panel>
      </div>
    </div>
  );
}
