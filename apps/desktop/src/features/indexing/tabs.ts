// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndeksleme & Sitemap sekmeleri: sayfa ve sol menüdeki alt öğeler aynı listeyi kullanır (bkz. nav.ts).
 * Sıra kullanıcının sorularına göre (Faz 64): sayfalarım dizinde mi → Google'a ne gönderiliyor → sitemap'lerde
 * sorun var mı → bağlantılar çalışıyor mu. */
export const INDEXING_TABS = ["index", "requests", "sitemaps", "connections"] as const;
export type IndexingTab = (typeof INDEXING_TABS)[number];

/** Faz 64'ten önceki sekme adları: eski bağlantılar (bildirim, yer imi) yeni karşılığına gider. */
const LEGACY: Record<string, IndexingTab> = { overview: "index", inspection: "index", history: "requests" };

/** Adresteki `tab` değerini sekmeye çevirir; tanınmayan değer ilk sekmedir. */
export function resolveIndexingTab(raw: string | null): { tab: IndexingTab; legacy: boolean } {
  if (raw && (INDEXING_TABS as readonly string[]).includes(raw)) return { tab: raw as IndexingTab, legacy: false };
  const old = raw ? LEGACY[raw] : undefined;
  return old ? { tab: old, legacy: true } : { tab: INDEXING_TABS[0], legacy: false };
}

/** Sitenin kendi site haritası en az bir kez okundu mu; okunmadıysa sayıları ölçülmemiştir. */
export const sitemapsRead = (row: { own_last_read_at: string | null }): boolean => row.own_last_read_at !== null;
