// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kontrol matrisi: hücre gerçek satırdan (özet kartıyla aynı eşik); taranmamış hücre orana girmez; veri yokken
 * çizilmez; sütun başlığı sekmeyi seçer, hücre projenin sekmesini açar. */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { checkMatrix } from "./checks";
import { ChecksMatrix } from "./ChecksMatrix";

afterEach(cleanup);

const base = (id: number, name: string) => ({ project_id: id, name, domain: null });
const DATA = {
  guvenlik: [
    { ...base(1, "Alfa"), scanned_at: "2026-11-05T02:00:00Z", headers_missing: 2 },
    { ...base(2, "Beta"), scanned_at: null },
  ],
  geo: [{ ...base(1, "Alfa"), scanned_at: "2026-11-05T02:00:00Z", robots_blocked: 0, probe_blocked: 0 }],
};

describe("Kontrol matrisi", () => {
  it("durumlar: sorunlu, sorunsuz, taranmadı; yüklenmemiş alan 'loading', satırı olmayan proje taranmadı", () => {
    const rows = checkMatrix(DATA);
    expect(rows.map((r) => r.name)).toEqual(["Alfa", "Beta"]);
    expect(rows[0]?.cells).toEqual({ guvenlik: "issue", performans: "loading", geo: "clean", ui: "loading" });
    expect(rows[1]?.cells.guvenlik).toBe("unscanned");
    expect(rows[1]?.cells.geo).toBe("unscanned");
  });

  it("hücre projenin sekmesine gider; oran yalnız ölçülen hücrelerden", () => {
    render(<MemoryRouter><ChecksMatrix data={DATA} tab="guvenlik" onSelect={() => {}} /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Alfa · Güvenlik: sorun var" }).getAttribute("href")).toBe("/projeler/1?sekme=security");
    expect(screen.getByRole("link", { name: "Beta · GEO: taranmadı" }).getAttribute("href")).toBe("/projeler/2?sekme=geo");
    // 1 sorunlu + 1 sorunsuz ölçüldü; 2 taranmamış hücre orana girmez.
    expect(screen.getByText("Ölçülenlerde sorunsuz oran %50")).toBeTruthy();
    expect(screen.getByText("Kapsam 2/4 hücre")).toBeTruthy();
    expect(screen.getByText("Güvenlik · 1/1")).toBeTruthy();
  });

  it("sütun başlığı sekmeyi seçer; ölçülen yoksa oran yazılmaz; proje yoksa çizilmez", () => {
    const pick = vi.fn();
    const { container, rerender } = render(
      <MemoryRouter><ChecksMatrix data={{ guvenlik: [{ ...base(2, "Beta"), scanned_at: null }] }} tab="guvenlik" onSelect={pick} /></MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("button", { name: "GEO · —" }));
    expect(pick).toHaveBeenCalledWith("geo");
    expect(screen.getByText("Henüz ölçülen hücre yok; oran hesaplanmadı.")).toBeTruthy();
    expect(container.querySelector(".chk-g-arc")).toBeNull();
    rerender(<MemoryRouter><ChecksMatrix data={{ guvenlik: [] }} tab="guvenlik" onSelect={pick} /></MemoryRouter>);
    expect(container.querySelector(".chk-mx")).toBeNull();
  });
});
