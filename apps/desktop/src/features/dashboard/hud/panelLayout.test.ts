// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import { clampSize, COLLAPSED_SIDE_PX, DEFAULT_LAYOUT, layoutVars, MIN_SIZE, parseLayout } from "./panelLayout";

describe("panel yerleşimi", () => {
  it("bozuk ya da boş kayıt varsayılana döner", () => {
    expect(parseLayout(null)).toEqual(DEFAULT_LAYOUT);
    expect(parseLayout("{bozuk")).toEqual(DEFAULT_LAYOUT);
    expect(parseLayout("42")).toEqual(DEFAULT_LAYOUT);
  });
  it("geçerli alanları okur, geçersiz boyutu atar", () => {
    const l = parseLayout(JSON.stringify({ left: { open: false, size: 300 }, right: { size: 10 }, bottom: { open: true, size: "x" } }));
    expect(l.left).toEqual({ open: false, size: 300 });
    expect(l.right).toEqual({ open: true, size: null });
    expect(l.bottom).toEqual({ open: true, size: null });
  });
  it("boyut sahne oranıyla ve en küçük değerle sınırlanır", () => {
    expect(clampSize("left", 50, 1600)).toBe(MIN_SIZE.left);
    expect(clampSize("left", 5000, 1600)).toBe(640);
    expect(clampSize("bottom", 400, 1000)).toBe(400);
    // Sahne çok darsa en küçük boyut kazanır.
    expect(clampSize("right", 900, 300)).toBe(MIN_SIZE.right);
  });
  it("CSS değişkenleri: kapalı yan panel dar şerit, boyutsuz panel değişken yazmaz", () => {
    expect(layoutVars(DEFAULT_LAYOUT)).toEqual({});
    const vars = layoutVars({ left: { open: false, size: 300 }, right: { open: true, size: 280 }, bottom: { open: false, size: 200 } });
    expect(vars).toEqual({ "--hud-left-w": `${COLLAPSED_SIDE_PX}px`, "--hud-right-w": "280px" });
  });
});
