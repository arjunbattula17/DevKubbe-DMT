// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndirmeleri Android ve iOS diye ayıran hesaplar: mağaza başına toplam ve aynı uygulamanın iki mağazadaki kaydının tek
 * satırda eşleşmesi. Ölçülmeyen değer null'dur, 0 sayılmaz (kural 6). */
import type { AppStorePlatform, AppSummary } from "@/api/types";

export const PLATFORMS: AppStorePlatform[] = ["android", "ios"];

export interface PlatformInstalls {
  apps: number;
  /** Toplam indirmesi ölçülen uygulama sayısı. */
  measured: number;
  total: number | null;
  week: number | null;
  /** Son 7 günü (en az bir günü) ölçülen uygulama sayısı. */
  weekMeasured: number;
  /** Son 7 günde ölçülen gün sayısı: uygulamalar arasında en az ve en çok. */
  days: [number, number] | null;
}

export function installsOf(apps: AppSummary[], platform: AppStorePlatform): PlatformInstalls {
  const own = apps.filter((a) => a.platform === platform);
  const totals = own.flatMap((a) => (a.installs_total ? [a.installs_total.total] : []));
  const weeks = own.flatMap((a) => (a.installs_7d ? [a.installs_7d] : []));
  const days = weeks.map((w) => w.days_measured);
  const sum = (xs: number[]) => (xs.length ? xs.reduce((n, x) => n + x, 0) : null);
  return {
    apps: own.length,
    measured: totals.length,
    total: sum(totals),
    week: sum(weeks.map((w) => w.total)),
    weekMeasured: weeks.length,
    days: days.length ? [Math.min(...days), Math.max(...days)] : null,
  };
}

/** İki mağazanın toplamı; biri hiç ölçülmediyse null (tek mağazanın sayısı "ikisi birlikte" diye gösterilmez). */
export const both = (values: (number | null)[]): number | null =>
  values.some((v) => v === null) ? null : values.reduce<number>((n, v) => n + (v ?? 0), 0);

export interface AppPair {
  key: string;
  name: string;
  apps: Partial<Record<AppStorePlatform, AppSummary>>;
  /** Tek mağazalı satır, ama aynı projede öbür mağazadan eşleşmemiş kayıt var: "ekli değil" denemez. */
  unsure: boolean;
}

const plain = (x: string) => x.toLocaleLowerCase("tr").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const equal = (a: string, b: string) => a !== "" && a === b;
/** Biri ötekinin içinde bütün sözcükleriyle geçiyor mu ("Örnek" ↔ "Örnek - Rehber"). */
const overlaps = (a: string, b: string) => a !== "" && b !== "" && (` ${a} `.includes(` ${b} `) || ` ${b} `.includes(` ${a} `));

/** Aynı uygulamanın Android ve iOS kaydı tek satır olur. Yalnız aynı projede: önce aynı mağaza kimliği, sonra birebir aynı ad,
 *  en son örtüşen ad; ad eşleşmesinde iki yönde de tek aday aranır. Emin olunamayan kayıt kendi satırında kalır. */
export function pairApps(apps: AppSummary[]): AppPair[] {
  const pairs: AppPair[] = [];
  const left: Record<AppStorePlatform, AppSummary[]> = { android: [], ios: [] };
  const byId = new Map<string, AppSummary[]>();
  for (const a of apps) {
    const key = `${a.project_id}:${a.store_id.toLowerCase()}`;
    byId.set(key, [...(byId.get(key) ?? []), a]);
  }
  const add = (list: AppSummary[], unsure = false) => {
    // Adı okunamayan kayıtta ad yerine mağaza kimliği gelir; öbür kayıtta gerçek ad varsa o yazar.
    const named = list.filter((a) => a.name !== a.store_id);
    const names = (named.length ? named : list).map((a) => a.name).sort((x, y) => x.length - y.length);
    pairs.push({
      key: list.map((a) => a.id).join("-"),
      name: names[0] ?? "",
      apps: Object.fromEntries(list.map((a) => [a.platform, a])),
      unsure,
    });
  };
  for (const list of byId.values()) {
    if (list.length === 2 && list[0]?.platform !== list[1]?.platform) add(list);
    else for (const a of list) left[a.platform].push(a);
  }
  for (const same of [equal, overlaps]) {
    const fits = (a: AppSummary, b: AppSummary) => a.project_id === b.project_id && same(plain(a.name), plain(b.name));
    const used = new Set<number>();
    for (const a of left.android) {
      const ios = left.ios.filter((b) => fits(a, b));
      const only = ios[0];
      if (ios.length === 1 && only && left.android.filter((x) => fits(x, only)).length === 1) {
        add([a, only]);
        used.add(a.id).add(only.id);
      }
    }
    for (const p of PLATFORMS) left[p] = left[p].filter((a) => !used.has(a.id));
  }
  for (const p of PLATFORMS) {
    const other = left[p === "android" ? "ios" : "android"];
    for (const a of left[p]) add([a], other.some((b) => b.project_id === a.project_id));
  }
  return pairs;
}
