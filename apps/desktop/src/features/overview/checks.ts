// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Site Kontrolleri sekmeleri ve özet kartlarının hesabı (saf fonksiyonlar; bkz. SiteChecksPage.tsx). */
import type { GeoOverviewRow, PerformanceOverviewRow, SecurityOverviewRow, UiTestOverviewRow } from "@/api/types";
import { LOCALE } from "@/i18n/lang";

export const CHECK_TABS = ["guvenlik", "performans", "geo", "ui"] as const;
export type CheckTab = (typeof CHECK_TABS)[number];

/** Bir kontrol alanının tüm projelerdeki özeti. Taranmamış proje sorunlu da sorunsuz da sayılmaz (kural 6). */
export interface CheckSummary {
  projects: number;
  scanned: number;
  withIssues: number;
  /** En son tarama/ölçüm zamanı; hiç yoksa null. */
  last: string | null;
}

const sum = (...values: (number | null | undefined)[]) => values.reduce<number>((a, v) => a + (v ?? 0), 0);

function summarize<R>(rows: R[], when: (r: R) => string | null, issue: (r: R) => boolean): CheckSummary {
  let scanned = 0;
  let withIssues = 0;
  let last: string | null = null;
  for (const r of rows) {
    const at = when(r);
    if (!at) continue;
    scanned += 1;
    if (issue(r)) withIssues += 1;
    if (!last || at > last) last = at;
  }
  return { projects: rows.length, scanned, withIssues, last };
}

/** Sertifika 14 günden az kaldıysa ya da okunamadıysa sorun (tablodaki kırmızı rozetle aynı eşik). */
function tlsBad(r: SecurityOverviewRow): boolean {
  if (r.tls_unreachable || r.tls_daily_error) return true;
  const days = r.tls_min_days ?? r.tls_daily_days;
  return days !== null && days !== undefined && days < 14;
}

/** Güvenlik taraması olmayan projede günlük SSL kontrolü de ölçüm sayılır (tablodaki sertifika sütunu gibi). */
const secWhen = (r: SecurityOverviewRow) => r.scanned_at ?? r.tls_daily_checked_at ?? null;
const secIssue = (r: SecurityOverviewRow) => sum(r.headers_missing, r.cookies_weak, r.cors_reflected, r.exposed) > 0 || tlsBad(r);
const geoWhen = (r: GeoOverviewRow) => r.scanned_at;
const geoIssue = (r: GeoOverviewRow) => sum(r.robots_blocked, r.probe_blocked) > 0;
const perfWhen = (r: PerformanceOverviewRow) => r.last_measured_at;
/** Core Web Vitals "iyi" eşikleri: LCP 2,5 sn, INP 200 ms, CLS 0,1. */
const perfIssue = (r: PerformanceOverviewRow) => (r.worst_lcp_ms ?? 0) > 2500 || (r.worst_inp_ms ?? 0) > 200 || (r.worst_cls ?? 0) > 0.1;
const uiWhen = (r: UiTestOverviewRow) => r.run_at;
const uiIssue = (r: UiTestOverviewRow) => sum(r.failed, r.overflow, r.contrast_issues, r.console_errors) > 0;

export const securitySummary = (rows: SecurityOverviewRow[]) => summarize(rows, secWhen, secIssue);
export const geoSummary = (rows: GeoOverviewRow[]) => summarize(rows, geoWhen, geoIssue);
export const performanceSummary = (rows: PerformanceOverviewRow[]) => summarize(rows, perfWhen, perfIssue);
export const uiTestSummary = (rows: UiTestOverviewRow[]) => summarize(rows, uiWhen, uiIssue);

// ---- proje × kontrol matrisi (özet kartlarıyla aynı ölçüt; taranmamış hücre ne sorunlu ne sorunsuz) ----

/** Bir projenin bir kontrol alanındaki durumu; `loading` = o alanın verisi henüz gelmedi. */
export type CellState = "issue" | "clean" | "unscanned" | "loading";

export interface CheckRowsByTab {
  guvenlik?: SecurityOverviewRow[];
  performans?: PerformanceOverviewRow[];
  geo?: GeoOverviewRow[];
  ui?: UiTestOverviewRow[];
}

export interface MatrixRow {
  id: number;
  name: string;
  cells: Record<CheckTab, CellState>;
}

function stateMap<R extends { project_id: number }>(rows: R[] | undefined, when: (r: R) => string | null, issue: (r: R) => boolean) {
  if (!rows) return null;
  return new Map<number, CellState>(rows.map((r) => [r.project_id, !when(r) ? "unscanned" : issue(r) ? "issue" : "clean"]));
}

/** Dört alanın satırlarını proje başına birleştirir. Yüklenmiş bir alanda projenin satırı yoksa taranmadı sayılır.
 * Sıra: sorunlu hücresi çok olan önce, sonra taranmamışı çok olan, sonra ada göre. */
export function checkMatrix(data: CheckRowsByTab): MatrixRow[] {
  const maps: Record<CheckTab, Map<number, CellState> | null> = {
    guvenlik: stateMap(data.guvenlik, secWhen, secIssue),
    performans: stateMap(data.performans, perfWhen, perfIssue),
    geo: stateMap(data.geo, geoWhen, geoIssue),
    ui: stateMap(data.ui, uiWhen, uiIssue),
  };
  const names = new Map<number, string>();
  for (const rows of [data.guvenlik, data.performans, data.geo, data.ui]) {
    for (const r of rows ?? []) if (!names.has(r.project_id)) names.set(r.project_id, r.name);
  }
  const rows: MatrixRow[] = [...names].map(([id, name]) => ({
    id,
    name,
    cells: Object.fromEntries(CHECK_TABS.map((t) => [t, maps[t]?.get(id) ?? (maps[t] ? "unscanned" : "loading")])) as Record<CheckTab, CellState>,
  }));
  const count = (r: MatrixRow, s: CellState) => CHECK_TABS.filter((t) => r.cells[t] === s).length;
  return rows.sort((a, b) => count(b, "issue") - count(a, "issue") || count(b, "unscanned") - count(a, "unscanned") || a.name.localeCompare(b.name, LOCALE));
}
