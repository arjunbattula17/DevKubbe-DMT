// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Testler için Trafik verisi (yalnız *.test.tsx dosyaları kullanır; uygulama kodu içe aktarmaz). */
import type {
  TrafficAgg,
  TrafficCommon,
  TrafficIndexOverview,
  TrafficIndexSite,
  TrafficOverview,
  TrafficSite,
  TrafficSiteDetail,
  TrafficSiteEngine,
} from "@/api/types";

export const agg = (clicks: number, impressions: number, position: number | null = 8.5): TrafficAgg => ({
  clicks,
  impressions,
  ctr: impressions ? clicks / impressions : null,
  position,
  position_impressions: position === null ? 0 : impressions,
});

const LAST_DAY = { clicks: 20, impressions: 400, prev_clicks: 25, prev_impressions: 380 };

/** Sitenin bir motordaki özeti (varsayılan: dönem 120/3.000; dizin sayısı okunmamış). */
export function siteEngine(siteId: string, extra: Partial<TrafficSiteEngine> = {}): TrafficSiteEngine {
  return {
    site_id: siteId,
    current: agg(120, 3000),
    previous: agg(90, 2500),
    last_day: LAST_DAY,
    series: [10, 15, 20],
    last_date: "2026-10-14",
    last_sync_at: "2026-10-16T05:00:00Z",
    last_error: null,
    pages_with_impressions: 12,
    sitemap: null,
    report: null,
    ...extra,
  };
}

/** Yalnız Google'a bağlı bir site; dönem 120/3.000, son gün 20 tıklama (önceki gün 25). */
export function trafficSite(id: number, name: string, extra: Partial<TrafficSite> = {}): TrafficSite {
  const domain = `${name.toLowerCase()}.com`;
  const current = extra.current ?? agg(120, 3000);
  const previous = extra.previous ?? agg(90, 2500);
  const lastDay = LAST_DAY;
  return {
    project_id: id,
    name,
    domain,
    property: `sc-domain:${domain}`,
    kind: "domain",
    engines: { google: siteEngine(`sc-domain:${domain}`, { current, previous }) },
    current,
    previous,
    series: [10, 15, 20],
    impressions_series: [300, 350, 400],
    last_day: { date: "2026-10-14", ...lastDay, record_clicks: false, record_impressions: true },
    pages_with_impressions: 12,
    sitemap: null,
    index: null,
    site_pages: null,
    last_sync_at: "2026-10-16T05:00:00Z",
    warnings: [],
    account_no: null,
    ...extra,
  };
}

const common = (sites: number): TrafficCommon => ({
  engine: "all",
  engines: ["google"],
  available_engines: ["google"],
  engine_info: { google: { name: "Google", last_date: "2026-10-14", sites, behind: false } },
  last_sync_at: "2026-10-16T05:00:00Z",
  last_inspection_at: null,
  google_account: 0,
});

/** Henüz veri yok (site_count 0: hiçbir projeye motor bağlı değil). */
export const emptyOverview = (siteCount: number): TrafficOverview => ({ ...common(siteCount), empty: true, site_count: siteCount });

export function trafficOverview(sites: TrafficSite[], extra: Partial<Extract<TrafficOverview, { empty: false }>> = {}): TrafficOverview {
  return {
    ...common(sites.length),
    empty: false,
    site_count: sites.length,
    window: { start: "2026-09-17", end: "2026-10-14", prev_start: "2026-08-20", prev_end: "2026-09-16" },
    dates: ["2026-10-12", "2026-10-13", "2026-10-14"],
    total: {
      current: agg(420, 9000),
      previous: agg(300, 8000),
      series: [50, 60, 70],
      impressions_series: [900, 950, 1000],
      engines: { google: { current: agg(420, 9000), previous: agg(300, 8000), series: [50, 60, 70] } },
      last_day: { date: "2026-10-14", clicks: 70, impressions: 1000, prev_clicks: 65, prev_impressions: 1100, record_clicks: false, record_impressions: false },
    },
    sites,
    ...extra,
  };
}

/** Sitenin ayrıntısı: üç günlük seri; motorların dizin sayısı okunmamış, URL Denetimi yok. */
export function siteDetail(site: TrafficSite, extra: Partial<Extract<TrafficSiteDetail, { empty: false }>> = {}): TrafficSiteDetail {
  const set = { clicks: [5, 6, 7], impressions: [100, 120, 140], ctr: [0.05, 0.05, 0.05], position: [8, 8, 8] };
  return {
    ...common(1),
    project_id: site.project_id,
    name: site.name,
    domain: site.domain,
    empty: false,
    property: site.property,
    site_ids: { google: site.property ?? "" },
    window: { start: "2026-10-12", end: "2026-10-14", prev_start: "2026-10-09", prev_end: "2026-10-11" },
    daily: {
      dates: ["2026-10-12", "2026-10-13", "2026-10-14"],
      prev_dates: ["2026-10-09", "2026-10-10", "2026-10-11"],
      current: set,
      previous: set,
      engines: { google: { clicks: set.clicks, impressions: set.impressions } },
    },
    summary: site,
    sitemaps: [],
    engine_index: { google: { engine: "google" } },
    index: null,
    account_no: null,
    ...extra,
  };
}

export function indexSite(id: number, name: string, extra: Partial<TrafficIndexSite> = {}): TrafficIndexSite {
  const domain = `${name.toLowerCase()}.com`;
  return {
    project_id: id,
    name,
    domain,
    engines: ["google", "bing"],
    site_ids: { google: `sc-domain:${domain}`, bing: `https://${domain}/` },
    total: 100,
    inspected: 60,
    indexed: 50,
    not_indexed: 10,
    unknown: 0,
    pending: 40,
    added7: 3,
    dropped7: 1,
    reasons: [{ coverage: "Tarandı - şu anda dizine eklenmiş değil", n: 7 }],
    today_inspected: 20,
    days_left: 2,
    reports: {},
    ...extra,
  };
}

/** Google + Bing; Bing'in dizin sayısı hiç okunmadı, Google'da yalnız URL Denetimi sayıları var. */
export function indexOverview(sites: TrafficIndexSite[], extra: Partial<TrafficIndexOverview> = {}): TrafficIndexOverview {
  return {
    engine: "all",
    engines: ["google", "bing"],
    sites,
    totals: { total: 100, inspected: 60, indexed: 50, not_indexed: 10, unknown: 0, pending: 40, added7: 3, dropped7: 1 },
    engine_totals: {},
    daily_limit: 2000,
    google_account: 0,
    submit: {
      auto_approve: true,
      google: { limit: 10, used: 3, remaining: 7, pending: 5, last_batch: null },
      bing: { limit: 100, used: 0, pending: null, sites: 1, last_batch: null },
    },
    ...extra,
  };
}
