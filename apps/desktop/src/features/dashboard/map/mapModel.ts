// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Harita görünümünün saf veri modeli: API tiplerinden bağımsız, test edilebilir girdilerden hücre listesi üretir.
 * Ölçülmeyen proje (GSC bağlı değil ya da 28 günlük veri yok) taban alanda, soluk ve "ölçülmedi" kalır — 0 tıklama
 * sayılmaz (kural 6). Alan doğrudan tıklamayla orantılıdır (kullanıcı kararı 2026-11-10: taban alan küçük siteleri
 * eşit boyda gösteriyordu); 0 tıklamalı/ölçülmeyen projenin görünür kalması çizimin işidir (`projectIslands` en küçük
 * yarıçap). */
export type EngineKey = "google" | "bing" | "yandex";
export type CellTone = "ok" | "warn" | "bad" | "idle";
export type Trend = "up" | "down" | "flat";

export interface MapCellInput {
  projectId: number;
  key: string;
  name: string;
  to: string;
  /** 28 günlük tıklama; proje GSC'ye bağlı değilse ya da henüz veri yoksa null. */
  clicks: number | null;
  prevClicks: number | null;
  engineClicks: Partial<Record<EngineKey, number>>;
  openAlerts: number;
  rulesFail: number;
  /** Son erişilebilirlik kontrolü başarısızsa true; hiç ölçülmediyse null. */
  siteDown: boolean | null;
  deploying: boolean;
  deployFailed: boolean;
  pushWaiting: boolean;
}

export interface MapCell extends MapCellInput {
  measured: boolean;
  area: number;
  tone: CellTone;
  trend: Trend;
}

export function cellTone(input: Pick<MapCellInput, "openAlerts" | "rulesFail" | "siteDown">, measured: boolean): CellTone {
  if (input.siteDown || input.openAlerts > 0) return "bad";
  if (input.rulesFail > 0) return "warn";
  return measured ? "ok" : "idle";
}

export function cellTrend(clicks: number | null, prevClicks: number | null): Trend {
  if (clicks === null || prevClicks === null) return "flat";
  if (clicks === prevClicks || (prevClicks > 0 && Math.abs(clicks - prevClicks) / prevClicks < 0.02)) return "flat";
  return clicks > prevClicks ? "up" : "down";
}

export function buildMapCells(inputs: MapCellInput[]): MapCell[] {
  return inputs.map((input) => {
    const measured = input.clicks !== null;
    return {
      ...input,
      measured,
      area: Math.max(0, input.clicks ?? 0),
      tone: cellTone(input, measured),
      trend: cellTrend(input.clicks, input.prevClicks),
    };
  });
}

/** Bir motordan projeye giden ışın hattı için kalınlık payı (0–1), o motorun toplam tıklamasına göre. */
export function engineShare(cells: MapCell[], engine: EngineKey): Map<string, number> {
  const total = cells.reduce((a, c) => a + (c.engineClicks[engine] ?? 0), 0);
  const m = new Map<string, number>();
  if (total <= 0) return m;
  for (const c of cells) {
    const v = c.engineClicks[engine] ?? 0;
    if (v > 0) m.set(c.key, v / total);
  }
  return m;
}

/** Akış haritası: tek kaynaktan projeye giden yayın payı (0–1), ölçülmüş tıklamaların toplamına göre. Ölçülmeyen ya da
 * tıklaması 0 olan projeye yay çizilmez (kural 6). */
export function flowShare(cells: MapCell[]): Map<string, number> {
  const total = cells.reduce((a, c) => a + (c.clicks ?? 0), 0);
  const m = new Map<string, number>();
  if (total <= 0) return m;
  for (const c of cells) {
    const v = c.clicks ?? 0;
    if (v > 0) m.set(c.key, v / total);
  }
  return m;
}

/** Kaynak halkası için motor başına toplam tıklama (yalnız ölçülmüş değerler). */
export function engineTotals(cells: MapCell[]): Record<EngineKey, number> {
  const t: Record<EngineKey, number> = { google: 0, bing: 0, yandex: 0 };
  for (const c of cells) for (const e of Object.keys(t) as EngineKey[]) t[e] += c.engineClicks[e] ?? 0;
  return t;
}
