// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { HUB_CLEAR, MIN_R, dotTarget, islandDots, layoutIslands, placeIslandLabels, shoreRadius } from "./projectIslands";

const BOX = { w: 1000, h: 383 };
const HUB = { x: 500, y: 191 };
const sample = [
  { key: "ornekseyahat", area: 5200 }, { key: "umre", area: 3100 }, { key: "islami", area: 1400 }, { key: "vize", area: 900 },
  { key: "ornekgezi", area: 600 }, { key: "bireysel", area: 350 }, { key: "ornektur", area: 240 }, { key: "kurban", area: 120 },
  { key: "beyt", area: 60 }, { key: "bursa", area: 30 }, { key: "pro", area: 0 },
];

describe("layoutIslands", () => {
  const islands = layoutIslands(sample, BOX, HUB);

  it("her proje yerleşir; adalar üst üste binmez, kaynağı ve tuvali taşmaz", () => {
    expect(islands).toHaveLength(sample.length);
    for (const a of islands) {
      expect(a.cx - a.r).toBeGreaterThanOrEqual(0);
      expect(a.cx + a.r).toBeLessThanOrEqual(BOX.w);
      expect(a.cy - a.r).toBeGreaterThanOrEqual(0);
      expect(a.cy + a.r).toBeLessThanOrEqual(BOX.h);
      expect(Math.hypot(a.cx - HUB.x, a.cy - HUB.y)).toBeGreaterThanOrEqual(HUB_CLEAR + a.r - 1e-9);
      for (const b of islands) if (a !== b) expect(Math.hypot(a.cx - b.cx, a.cy - b.cy)).toBeGreaterThan(a.r + b.r);
    }
  });

  it("alan oranı korunur: en çok tıklanan en büyük ada", () => {
    const by = new Map(islands.map((i) => [i.key, i]));
    expect(islands[0]!.key).toBe("ornekseyahat");
    const ratio = (by.get("ornekseyahat")!.r / by.get("umre")!.r) ** 2;
    expect(ratio).toBeCloseTo(5200 / 3100, 5);
  });

  it("küçük projeler de tıklamayla orantılı (eşit boy değil); 0 tıklamalı en küçük boyda kalır", () => {
    const by = new Map(islands.map((i) => [i.key, i]));
    for (const [a, b] of [["bireysel", "ornektur"], ["ornektur", "kurban"], ["kurban", "beyt"]] as const) {
      const ra = by.get(a)!.r;
      const rb = by.get(b)!.r;
      const ca = sample.find((s) => s.key === a)!.area;
      const cb = sample.find((s) => s.key === b)!.area;
      expect(ra).toBeGreaterThan(rb);
      if (rb > MIN_R) expect((ra / rb) ** 2).toBeCloseTo(ca / cb, 5);
    }
    expect(by.get("pro")!.r).toBe(MIN_R);
  });

  it("deterministik; boş girdi boş", () => {
    expect(layoutIslands(sample, BOX, HUB)).toEqual(islands);
    expect(layoutIslands([], BOX, HUB)).toEqual([]);
  });

  it("çok projede de sığar (küçülterek)", () => {
    const many = Array.from({ length: 40 }, (_, i) => ({ key: `p${i}`, area: 100 + i * 10 }));
    expect(layoutIslands(many, BOX, HUB)).toHaveLength(40);
  });
});

describe("islandDots", () => {
  it("nokta sayısı ada alanıyla orantılı; kıyı sınırlı", () => {
    const islands = layoutIslands(sample, BOX, HUB);
    const { byKey, sea } = islandDots(islands, BOX, 5);
    const big = byKey.get("ornekseyahat")!.count;
    const small = byKey.get("umre")!.count;
    expect(big / small).toBeCloseTo(5200 / 3100, 1);
    for (const isl of islands) expect(byKey.get(isl.key)!.count).toBe(dotTarget(isl.r, 5));
    expect(sea.length).toBeGreaterThan(0);
    const isl = islands[0]!;
    for (let t = 0; t < 6.28; t += 0.3) {
      const s = shoreRadius(isl, t);
      expect(s).toBeLessThanOrEqual(isl.r * 1.08);
      expect(s).toBeGreaterThan(isl.r * 0.6);
    }
  });

  it("gerçek dağılımda (binler + birkaç tıklama) az tıklamalılar eşit boy değil; her ada en az bir nokta", () => {
    // 2026-11-10 kurulu pakette görülen dağılım: küçük siteler 0–22 tıklama, hepsi aynı boyda çiziliyordu.
    const real = [
      { key: "ornekseyahat", area: 6000 }, { key: "umre", area: 2500 }, { key: "vize", area: 900 }, { key: "ornekgezi", area: 400 },
      { key: "bursa", area: 22 }, { key: "kurban", area: 19 }, { key: "z360", area: 5 }, { key: "islami", area: 4 },
      { key: "pro", area: 3 }, { key: "bireysel", area: 2 }, { key: "beyt", area: 0 },
    ];
    const islands = layoutIslands(real, BOX, HUB);
    const { byKey } = islandDots(islands, BOX, 5);
    const n = (k: string) => byKey.get(k)!.count;
    for (const r of real) expect(n(r.key)).toBeGreaterThanOrEqual(1);
    expect(n("bursa")).toBeGreaterThan(n("z360"));
    expect(n("z360")).toBeGreaterThan(n("bireysel"));
    expect(n("islami")).toBeGreaterThanOrEqual(n("pro"));
    expect(n("pro")).toBeGreaterThanOrEqual(n("bireysel"));
    expect(n("ornekseyahat") / n("bursa")).toBeGreaterThan(100);
  });
});

describe("placeIslandLabels", () => {
  it("büyük ada içine, küçük ada dışına; dış etiket dolu yeri atlar", () => {
    const labels = placeIslandLabels([
      { key: "big", cx: 200, cy: 100, r: 80, nameLen: 8, fs: 12, outsideLen: 14 },
      { key: "small", cx: 200, cy: 200, r: 10, nameLen: 16, fs: 8, outsideLen: 22 },
    ], [{ x: 0, y: 180, w: 400, h: 10 }]);
    expect(labels.get("big")!.mode).toBe("inside");
    const s = labels.get("small")!;
    expect(s.mode).toBe("outside");
    // üst aday engelli kutuya çarpar → alt aday
    if (s.mode === "outside") expect(s.y).toBeGreaterThan(200);
  });
});
