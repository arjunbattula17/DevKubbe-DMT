// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import type { AppStorePlatform, AppSummary } from "@/api/types";
import { both, installsOf, pairApps } from "./pairs";

const app = (id: number, platform: AppStorePlatform, name: string, store_id: string, extra: Partial<AppSummary> = {}): AppSummary => ({
  id, project_id: 1, project_name: "Örnek", platform, store_id, label: null, name, enabled: true, account_id: 1, account_label: null,
  remote_id: null, public: null, status: null, installs_7d: null, installs_28d: null, visitors_28d: null, reviews: null, sync: null,
  console: null, ...extra,
});
const ids = (apps: AppSummary[]) => pairApps(apps).map((p) => [p.name, p.apps.android?.id ?? null, p.apps.ios?.id ?? null]);

describe("pairApps", () => {
  it("aynı mağaza kimliği adları farklı olsa da eşleşir", () => {
    expect(ids([app(1, "android", "Örnek Not Defteri", "com.ornek.App"), app(2, "ios", "Notlarım", "com.ornek.app")]))
      .toEqual([["Notlarım", 1, 2]]);
  });

  it("kimlik farklıysa örtüşen ad ve tek aday aranır (Türkçe İ dahil)", () => {
    expect(ids([app(1, "android", "GEZİ İLE TATİL - Rehber", "com.a"), app(2, "ios", "Gezi ile Tatil", "com.b")]))
      .toEqual([["Gezi ile Tatil", 1, 2]]);
  });

  it("birebir aynı ad, onu içeren ikinci uygulama olsa da eşleşir", () => {
    expect(ids([
      app(1, "android", "Örnek", "com.a"), app(2, "android", "Örnek Sürücü", "com.b"),
      app(3, "ios", "Örnek", "111"), app(4, "ios", "Örnek Sürücü", "222"),
    ])).toEqual([["Örnek", 1, 3], ["Örnek Sürücü", 2, 4]]);
  });

  it("adı okunamayan kayıtta kimlik değil öbür kaydın adı yazar", () => {
    expect(ids([app(1, "android", "Örnek: Uzun Uygulama Adı", "com.ornek"), app(2, "ios", "com.ornek", "com.ornek")]))
      .toEqual([["Örnek: Uzun Uygulama Adı", 1, 2]]);
    expect(ids([app(2, "ios", "com.ornek", "com.ornek")])).toEqual([["com.ornek", null, 2]]);
  });

  it("öbür mağazada eşleşmemiş kayıt varsa emin değildir, yoksa emindir", () => {
    const unsure = (apps: AppSummary[]) => pairApps(apps).map((p) => p.unsure);
    expect(unsure([app(1, "android", "Defter", "com.a"), app(2, "ios", "Notlarım", "com.b")])).toEqual([true, true]);
    expect(unsure([app(1, "android", "Defter", "com.a"), app(2, "ios", "Notlarım", "com.b", { project_id: 2 })])).toEqual([false, false]);
    expect(unsure([app(1, "android", "Defter", "com.a"), app(2, "ios", "Defter", "com.a")])).toEqual([false]);
  });

  it("belirsiz eşleşme, sözcük parçası, başka proje ve tek mağaza ayrı satırda kalır", () => {
    expect(ids([app(1, "android", "Örnek", "com.a"), app(2, "ios", "Örnek Müşteri", "com.b"), app(3, "ios", "Örnek Sürücü", "com.c")]))
      .toHaveLength(3);
    expect(ids([app(1, "android", "Not", "com.a"), app(2, "ios", "Notalar", "com.b")])).toHaveLength(2);
    expect(ids([app(1, "android", "Örnek", "com.a"), app(2, "ios", "Örnek", "com.a", { project_id: 2 })])).toHaveLength(2);
    expect(ids([app(1, "android", "Örnek", "com.a"), app(2, "android", "Örnek", "com.b")])).toHaveLength(2);
  });
});

describe("indirme toplamı", () => {
  it("ölçülmeyen mağaza null kalır, 0 olmaz", () => {
    const apps = [
      app(1, "android", "A", "a", { installs_total: { total: 0, days_measured: 4, since: "2026-01-01" }, installs_7d: { total: 0, days_measured: 3 } }),
      app(2, "android", "B", "b", { installs_total: { total: 5, days_measured: 9, since: "2026-01-01" }, installs_7d: { total: 1, days_measured: 6 } }),
      app(3, "ios", "A", "a"),
    ];
    expect(installsOf(apps, "android")).toEqual({ apps: 2, measured: 2, total: 5, week: 1, weekMeasured: 2, days: [3, 6] });
    expect(installsOf(apps, "ios")).toEqual({ apps: 1, measured: 0, total: null, week: null, weekMeasured: 0, days: null });
    expect(both([5, null])).toBeNull();
    expect(both([5, 0])).toBe(5);
  });
});
