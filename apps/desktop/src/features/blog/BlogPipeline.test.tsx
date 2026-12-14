// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yayın hattı (Faz 66): bant yalnız kaynağında bekleyen varsa akar; görünmeyen taslak "—" (0 değil); hazırlık
 * aşaması yalnız hazırlık klasörü olan site varsa. */
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { BlogTotals } from "./blog";
import { BlogPipeline } from "./BlogPipeline";

const T = (o: Partial<BlogTotals> = {}): BlogTotals => ({
  sites: 3, all: 10, live: 6, draft: 4, problem: 0, push_pending: 0, problemSites: 0, pushSites: 0, hiddenDrafts: 0, ...o,
});

afterEach(cleanup);

describe("BlogPipeline", () => {
  it("taslak varsa taslak→push bandı akar, push bekleyen yoksa sonraki bant durur", () => {
    const { container } = render(<BlogPipeline t={T()} staging={0} stagingSites={0} />);
    const belts = [...container.querySelectorAll(".hud-bbelt")].map((el) => el.getAttribute("data-active"));
    expect(belts).toEqual(["true", "false"]);
    expect(screen.queryByText("Hazırlık")).toBeNull();
    expect(container.querySelector(".hud-bstage-alarm")).toBeNull();
  });

  it("hazırlık aşaması, sorun alarmı ve görünmeyen taslak", () => {
    const { container } = render(<BlogPipeline t={T({ draft: 0, hiddenDrafts: 1, problem: 2, problemSites: 1 })} staging={3} stagingSites={2} />);
    const region = screen.getByRole("region", { name: "Tüm sitelerin özeti" });
    expect(within(region).getByText("Hazırlık").parentElement?.textContent).toContain("3");
    expect(within(region).getByText("Taslak").parentElement?.textContent).toContain("—");
    expect(container.querySelector(".hud-bstage-alarm")).not.toBeNull();
    const belts = [...container.querySelectorAll(".hud-bbelt")].map((el) => el.getAttribute("data-active"));
    expect(belts).toEqual(["true", "false", "false"]);
  });
});
