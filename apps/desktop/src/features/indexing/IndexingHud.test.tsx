// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Dizine giriş hunisi ve Google günlük hak yayı (Faz 66): yalnız gerçek sayılardan çizilir; denetim yoksa huni
 * çizilmez (kural 6), kota geldiyse kalan dilimler "kullanılamaz" olur. */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { IndexingGoogleQuota } from "@/api/types";
import { IndexFunnel, QuotaGauge, quotaCells } from "./IndexingHud";

afterEach(cleanup);

const G: IndexingGoogleQuota = {
  pacific_date: "2026-10-15", limit: 10, pcc_used: 1, gsc_panel_used: 6, remaining: 3, gsc_panel_copy_at: null, kota_at: null, history: [],
  next_attempt: { kind: "send", at: null, check_at: null, day_start_at: "2026-10-16T07:00:00Z" },
};

describe("IndexFunnel", () => {
  it("gerçek sayılardan aşamaları ve blokları çizer", () => {
    const { container } = render(<IndexFunnel counts={{ indexed: 25, notIndexed: 3, unknown: 1, pending: 2, total: 30 }} hint="ipucu" />);
    expect(screen.getByText("Sitemap'teki sayfalar · 30")).toBeTruthy();
    expect(screen.getByText(/^Denetlenen · 28 · /)).toBeTruthy();
    expect(screen.getByText(/^Dizinde · 25 · /)).toBeTruthy();
    expect(screen.getByText("içinde Google'ın hiç görmediği 1 adres")).toBeTruthy();
    const blocks = [...container.querySelectorAll(".idx-block")].map((el) => el.getAttribute("data-stage"));
    expect(blocks).toEqual(["sitemap", "inspected", "pending", "indexed", "notIndexed"]);
    // Bekleyen bant henüz sorulmadı: üstünde akan ışın yok.
    expect(container.querySelector('.idx-stream[data-band="pending"]')).toBeNull();
  });

  it("sıfır olan bölüt çizilmez, denetim yoksa huni sakin kalır", () => {
    const { container, rerender } = render(<IndexFunnel counts={{ indexed: 4, notIndexed: 0, unknown: 0, pending: 0, total: 4 }} hint="" />);
    expect(container.querySelector('.idx-block[data-stage="notIndexed"]')).toBeNull();
    expect(container.querySelector('.idx-block[data-stage="pending"]')).toBeNull();
    rerender(<IndexFunnel counts={null} hint="" />);
    expect(container.querySelector(".idx-funnel-svg")).toBeNull();
    expect(container.querySelector('[data-idle="true"]')).not.toBeNull();
  });
});

describe("QuotaGauge", () => {
  it("dilimler kullanılan/kalan hakkı gösterir; onay bekleyen parti sayısı", () => {
    expect(quotaCells(G)).toEqual(["pcc", "panel", "panel", "panel", "panel", "panel", "panel", "free", "free", "free"]);
    render(<QuotaGauge google={G} waiting={2} />);
    expect(screen.getByText("7 kullanıldı")).toBeTruthy();
    expect(screen.getByText("Kalan · 3")).toBeTruthy();
    expect(screen.getByText("Onay kuyruğunda 2 parti")).toBeTruthy();
  });

  it("kota geldiyse kalan dilimler kullanılamaz sayılır", () => {
    const g = { ...G, kota_at: "2026-10-15T09:00:00Z", pcc_used: 2, gsc_panel_used: 0, remaining: 8 };
    expect(quotaCells(g).filter((c) => c === "blocked")).toHaveLength(8);
    render(<QuotaGauge google={g} waiting={undefined} />);
    expect(screen.getByText("Kota: kalan kullanılamıyor")).toBeTruthy();
    expect(screen.queryByText("Onay kuyruğu boş")).toBeNull();
  });
});
