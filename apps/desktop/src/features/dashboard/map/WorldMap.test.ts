// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import type { TrafficCountryRow } from "@/api/types";
import { arcPath, landPath, toPoints } from "./WorldMap";
import { CENTERS, WORLD } from "./worldDots";

const row = (code: string, clicks: number, projects: [number, string, number][] = []): TrafficCountryRow => ({
  code, clicks, impressions: clicks * 10, prev_clicks: 0,
  projects: projects.map(([project_id, name, c]) => ({ project_id, name, clicks: c })),
});

describe("WorldMap", () => {
  it("kara noktaları haritanın içinde ve binlerce", () => {
    const d = landPath();
    const pts = d.split("M").filter(Boolean);
    expect(pts.length).toBeGreaterThan(3000);
    for (const p of pts.slice(0, 200)) {
      const [x, y] = p.replace("h0", "").split(" ").map(Number);
      expect(x).toBeGreaterThanOrEqual(0);
      expect(x).toBeLessThanOrEqual(WORLD.w);
      expect(y).toBeLessThanOrEqual(WORLD.h);
    }
  });

  it("Türkiye, Almanya ve Suudi Arabistan doğru bölgede", () => {
    const [tx, ty] = CENTERS.tur!;
    const [dx, dy] = CENTERS.deu!;
    const [sx, sy] = CENTERS.sau!;
    expect(dx).toBeLessThan(tx); // Almanya batıda
    expect(dy).toBeLessThan(ty); // ve kuzeyde
    expect(sy).toBeGreaterThan(ty); // Suudi Arabistan güneyde
    expect(sx).toBeGreaterThan(tx - 10);
  });

  it("yay denetim noktası iki ucun da üstünde", () => {
    const d = arcPath([100, 200], [300, 200]);
    const q = d.split("Q")[1]!.split(" ").map(Number);
    expect(q[1]).toBeLessThan(200);
  });

  it("tıklaması olmayan ülke çizilmez, pay toplamı 1", () => {
    const pts = toPoints([row("tur", 30), row("deu", 10), row("fra", 0)], null);
    expect(pts.map((p) => p.code)).toEqual(["tur", "deu"]);
    expect(pts[0]!.share).toBeCloseTo(0.75);
  });

  it("proje süzgeci yalnız o projenin tıklamasını sayar", () => {
    const pts = toPoints([row("tur", 30, [[1, "A", 20], [2, "B", 10]]), row("deu", 10, [[1, "A", 10]])], 2);
    expect(pts).toHaveLength(1);
    expect(pts[0]).toMatchObject({ code: "tur", clicks: 10, share: 1 });
  });
});
