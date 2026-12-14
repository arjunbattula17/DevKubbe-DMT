// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { buildMapCells, cellTone, cellTrend, engineShare, engineTotals, flowShare, type MapCellInput } from "./mapModel";

const base = (over: Partial<MapCellInput>): MapCellInput => ({
  projectId: 1,
  key: "p:1",
  name: "Proje",
  to: "/projeler/1",
  clicks: null,
  prevClicks: null,
  engineClicks: {},
  openAlerts: 0,
  rulesFail: 0,
  siteDown: null,
  deploying: false,
  deployFailed: false,
  pushWaiting: false,
  ...over,
});

describe("cellTone", () => {
  it("alarm ya da site erişilemiyor: kırmızı", () => {
    expect(cellTone({ openAlerts: 1, rulesFail: 0, siteDown: false }, true)).toBe("bad");
    expect(cellTone({ openAlerts: 0, rulesFail: 0, siteDown: true }, true)).toBe("bad");
  });
  it("kural ihlali: sarı", () => {
    expect(cellTone({ openAlerts: 0, rulesFail: 2, siteDown: false }, true)).toBe("warn");
  });
  it("ölçülmüş ve sorunsuz: ok, ölçülmemiş: idle", () => {
    expect(cellTone({ openAlerts: 0, rulesFail: 0, siteDown: false }, true)).toBe("ok");
    expect(cellTone({ openAlerts: 0, rulesFail: 0, siteDown: null }, false)).toBe("idle");
  });
});

describe("cellTrend", () => {
  it("ölçülmemiş değerde düz", () => {
    expect(cellTrend(null, 10)).toBe("flat");
    expect(cellTrend(10, null)).toBe("flat");
  });
  it("yüzde 2'den az fark düz sayılır", () => {
    expect(cellTrend(1000, 1005)).toBe("flat");
  });
  it("artış/azalış", () => {
    expect(cellTrend(200, 100)).toBe("up");
    expect(cellTrend(100, 200)).toBe("down");
  });
});

describe("buildMapCells", () => {
  it("ölçülmeyen proje ölçülmemiş kalır (0 tıklama sayılmaz), alanı 0", () => {
    const cells = buildMapCells([
      base({ key: "a", clicks: 1000 }),
      base({ key: "b", clicks: null }),
    ]);
    const b = cells.find((c) => c.key === "b")!;
    expect(b.measured).toBe(false);
    expect(b.area).toBe(0);
  });
  it("alan tıklamayla doğrudan orantılı; küçük siteler taban alana eşitlenmez", () => {
    const cells = buildMapCells([base({ key: "a", clicks: 10000 }), base({ key: "b", clicks: 60 }), base({ key: "c", clicks: 30 })]);
    expect(cells.map((c) => c.area)).toEqual([10000, 60, 30]);
  });
});

describe("engineShare", () => {
  it("tıklaması olmayan motorda hat yok", () => {
    const cells = buildMapCells([base({ key: "a", clicks: 100, engineClicks: { google: 100 } })]);
    expect(engineShare(cells, "bing").size).toBe(0);
  });
  it("paylar toplamı 1'e yaklaşır", () => {
    const cells = buildMapCells([
      base({ key: "a", clicks: 300, engineClicks: { google: 300 } }),
      base({ key: "b", clicks: 100, engineClicks: { google: 100 } }),
    ]);
    const shares = engineShare(cells, "google");
    expect(shares.get("a")).toBeCloseTo(0.75);
    expect(shares.get("b")).toBeCloseTo(0.25);
  });
});

describe("flowShare", () => {
  it("ölçülmeyen ve tıklaması 0 olan projeye akış yok, paylar tıklamayla orantılı", () => {
    const cells = buildMapCells([
      base({ key: "a", clicks: 600 }),
      base({ key: "b", clicks: 200 }),
      base({ key: "c", clicks: 0 }),
      base({ key: "d", clicks: null }),
    ]);
    const s = flowShare(cells);
    expect(s.get("a")).toBeCloseTo(0.75);
    expect(s.get("b")).toBeCloseTo(0.25);
    expect(s.has("c")).toBe(false);
    expect(s.has("d")).toBe(false);
  });
  it("hiç tıklama yoksa boş", () => {
    expect(flowShare(buildMapCells([base({ key: "a", clicks: null })])).size).toBe(0);
  });
});

describe("engineTotals", () => {
  it("motor başına toplar, olmayan motor 0", () => {
    const cells = buildMapCells([
      base({ key: "a", clicks: 120, engineClicks: { google: 100, bing: 20 } }),
      base({ key: "b", clicks: 50, engineClicks: { google: 50 } }),
    ]);
    expect(engineTotals(cells)).toEqual({ google: 150, bing: 20, yandex: 0 });
  });
});
