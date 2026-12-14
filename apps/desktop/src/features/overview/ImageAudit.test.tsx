// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Görsel denetim konsolu: yalnız ölçülmüş sayılardan çizer; indirilmemiş proje "temiz" sayılmaz (kural 6). */
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ImagesOverviewRow } from "@/api/types";
import { ImageAudit, imageState } from "./ImageAudit";

afterEach(cleanup);

const row = (over: Partial<ImagesOverviewRow>): ImagesOverviewRow => ({
  project_id: 1, name: "Örnek", domain: "ornek.com", total: 0, fetched: 0, last_fetched_at: null, counts: {}, ...over,
} as ImagesOverviewRow);

const MEASURED = row({
  project_id: 1, name: "Ölçülen", total: 200, fetched: 100,
  counts: { missing: 2, large: 10, wrong_format: 0, duplicate: 0, missing_alt: 20, missing_og: 3, orphan: 0, no_cover: null },
});
const CLEAN = row({
  project_id: 2, name: "Temiz", total: 50, fetched: 50,
  counts: { missing: 0, large: 0, wrong_format: 0, duplicate: 0, missing_alt: 0, missing_og: 0, orphan: 4 },
});
const UNFETCHED = row({
  project_id: 3, name: "İndirilmedi", total: 80, fetched: 0,
  counts: { missing: null, large: null, wrong_format: null, duplicate: null, missing_alt: 0, missing_og: 0, orphan: 0 },
});

describe("Görsel denetim konsolu", () => {
  it("proje durumu: indirilmemiş proje sorunsuz değil 'idle'", () => {
    expect(imageState(MEASURED)).toBe("bad");
    expect(imageState(CLEAN)).toBe("ok");
    expect(imageState(UNFETCHED)).toBe("idle");
    expect(imageState(row({ fetched: 5, total: 5, counts: { missing: 0, large: 1 } }))).toBe("warn");
  });

  it("oranları indirilen görsele böler, kapsamı ve proje sinyallerini gerçek sayılardan yazar", () => {
    const { container } = render(<ImageAudit rows={[MEASURED, CLEAN, UNFETCHED]} />);
    const audit = screen.getByRole("region", { name: "Görsel denetim konsolu" });
    expect(within(audit).getByText("150 / 330 görsel indirildi")).toBeTruthy();
    // Erişilemeyen: 2 / 150 indirilen = %1,3; yalnız ölçen iki proje sayılır
    expect(within(audit).getByText("2 · %1,3 · 1 projede")).toBeTruthy();
    expect(within(audit).getByText("3 · sayfa · 1 projede")).toBeTruthy();
    expect(within(audit).getByText("1 temiz · 1 sorunlu · 1 ölçülmedi")).toBeTruthy();
    expect(container.querySelectorAll(".img-hud-cells li[data-state='idle']")).toHaveLength(1);
  });

  it("hiçbir projede indirme yoksa indirme şeritleri 'Ölçülmedi', çubuk çizilmez", () => {
    const { container } = render(<ImageAudit rows={[UNFETCHED]} />);
    expect(screen.getAllByText("Ölçülmedi")).toHaveLength(4);
    expect(container.querySelectorAll(".img-hud-lane[data-measured='false'] .img-hud-lane-track i")).toHaveLength(0);
    expect(container.querySelector(".img-hud-ring")?.getAttribute("data-idle")).toBe("true");
    expect(container.querySelector(".img-hud-cells li[data-state='ok']")).toBeNull();
  });
});
