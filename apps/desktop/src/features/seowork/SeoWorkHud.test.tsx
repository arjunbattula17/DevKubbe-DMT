// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 66 HUD: SEO Çalışmaları hattı — gerçek sayılardan çizer, veri yokken sakin ve yüzde uydurmaz. */
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { SeoWorkCounts } from "@/api/types";
import { SeoWorkPipeline } from "./SeoWorkHud";

afterEach(cleanup);

const counts = (p: Partial<SeoWorkCounts>): SeoWorkCounts => ({ yapilmadi: 0, planlandi: 0, suruyor: 0, yapildi: 0, gerekmez: 0, total: 0, applicable: 0, ...p });

describe("SEO çalışma hattı", () => {
  it("durakları, tamamlanmayı ve yayın yerlerini gerçek sayılardan çizer", () => {
    const { container, getByText } = render(
      <SeoWorkPipeline
        counts={[counts({ yapildi: 2, yapilmadi: 1, applicable: 3, total: 3 }), counts({ suruyor: 1, yapilmadi: 1, gerekmez: 1, applicable: 2, total: 3 })]}
        links={[{ work_id: 1, project_id: 1, active: 4, followed: 3, verified: 2 }]}
      />,
    );
    expect(getByText("Yapılmadı · 2")).toBeTruthy();
    expect(getByText("Yapıldı · 2")).toBeTruthy();
    expect(getByText("Gerekmez · 1")).toBeTruthy();
    expect(getByText("%40")).toBeTruthy(); // 2 / 5 hücre
    expect(getByText("4 etkin yayın yeri")).toBeTruthy();
    expect(getByText("Doğrulanan · 2/4")).toBeTruthy();
    // Bant yalnız bekleyen iş olan aşamadan akar: Yapılmadı (2) akar, Planlandı (0) durur, Sürüyor (1) akar.
    const belts = [...container.querySelectorAll(".seo-hud-belt")].map((b) => b.getAttribute("data-flow"));
    expect(belts).toEqual(["true", "false", "true"]);
  });

  it("açık çalışma yokken sakin kalır: yüzde yerine çizgi, akan bant yok", () => {
    const { container, getByText } = render(<SeoWorkPipeline counts={[]} links={[]} />);
    expect(getByText("Açık çalışma yok; hat boşta.")).toBeTruthy();
    expect(getByText("Henüz yayın yeri kaydı yok")).toBeTruthy();
    expect(container.querySelector(".seo-hud-core")?.getAttribute("data-measured")).toBe("false");
    expect(container.querySelector(".seo-hud-core-arc")).toBeNull();
    expect(container.querySelectorAll('.seo-hud-belt[data-flow="true"]').length).toBe(0);
  });
});
