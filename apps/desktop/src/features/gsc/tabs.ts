// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik sekmeleri: sayfa ve sol menüdeki alt öğeler aynı listeyi kullanır (bkz. nav.ts). */
export const TRAFFIC_TABS = ["performans", "dizin", "buyume", "bildirimler", "veri-gelisi"] as const;
export type TrafficTab = (typeof TRAFFIC_TABS)[number];

/** Site ayrıntısının bölümleri (Faz 33): hem sayfa üstündeki sekme şeridi hem sol menüdeki ikinci seviye liste
 * bu listeyi kullanır (bkz. nav.ts, SiteNav.tsx). "genel" varsayılandır, adreste yazılmaz. */
export const SITE_SECTIONS = [
  "genel",
  "karsilastirma",
  "sorgular",
  "sayfalar",
  "segmentler",
  "sorunlu",
  "olaylar",
  "firsatlar",
  "dizin",
] as const;
export type SiteSection = (typeof SITE_SECTIONS)[number];

/** Trafik > Bildirimler'de listelenen bildirim türleri (core/src/pcc/gsc/panel.py `EVENT_KINDS` ile aynı). */
export const TRAFFIC_EVENT_KINDS: readonly string[] = [
  "gsc.data_arrived",
  "gsc.index_added",
  "gsc.index_dropped",
  "gsc.site_warning",
  "gsc_panel.event",
  "gsc.opportunity_opened",
  "indexing.batch_done",
  "indexing.engine_index_drop",
  "sitemaps.health",
];

/** Trafik sayfasının adresi: sekme (Performans varsayılan, adreste yazılmaz), istenirse site ayrıntısı ve
 * site ayrıntısının bölümü ("genel" varsayılan, adreste yazılmaz). */
export function trafficPath(tab: TrafficTab = "performans", site?: number, section?: SiteSection): string {
  const p = new URLSearchParams();
  if (tab !== "performans") p.set("sekme", tab);
  if (site) p.set("site", String(site));
  if (site && section && section !== "genel") p.set("bolum", section);
  const q = p.toString();
  return q ? `/trafik?${q}` : "/trafik";
}
