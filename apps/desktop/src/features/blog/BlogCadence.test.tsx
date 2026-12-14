// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yayın temposu: yalnız tarihi bilinen yazılardan çizilir; tarih yoksa sakin boş durum (uydurma ay yok). */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { BlogPost } from "@/api/types";
import { BlogCadence, cadence } from "./BlogCadence";

afterEach(cleanup);

const post = (over: Partial<BlogPost>): BlogPost => ({
  slug: "a", title: "Yazı", status: "published", published_at: null, updated_at: null, url_path: "/blog/a",
  url: null, source_file: null, cover_image: null, first_seen_at: null, status_changed_at: null, removed_at: null,
  notes: [], source: null, live: null, published_by_pcc_at: null, state: "live", flags: ["live"], ...over,
});

const NOW = new Date(2026, 10, 15); // 15 Kasım 2026

describe("Yayın temposu", () => {
  it("ay ay sayar, ileri tarihli taslağı planlı ayda gösterir, ilk dolu aydan sonraki boş ayları sayar", () => {
    const c = cadence([
      post({ slug: "a", published_at: "2026-08-03" }),
      post({ slug: "b", published_at: "2026-08-20", state: "missing_live" }),
      post({ slug: "c", published_at: "2026-10-01" }),
      post({ slug: "d", published_at: "2027-01-05", status: "draft", state: "draft" }),
      post({ slug: "e" }), // tarihsiz: sayılmaz
    ], NOW);
    expect(c.months).toHaveLength(14); // 12 ay + Aralık + Ocak (planlı)
    const aug = c.months.find((m) => m.key === "2026-08")!;
    expect([aug.live, aug.problem]).toEqual([1, 1]);
    expect(c.dated).toBe(4);
    expect(c.planned).toBe(1);
    expect(c.gaps).toBe(1); // Eylül boş; Kasım (bu ay) sayılmaz, Ağustos öncesi sayılmaz
    expect(c.months.find((m) => m.key === "2027-01")?.future).toBe(true);
  });

  it("tarihi bilinen yazı yoksa çubuk çizmez, boş durumu yazar", () => {
    const { container } = render(<BlogCadence posts={[post({})]} now={NOW} />);
    expect(screen.getByText(/Tarihi bilinen yazı yok/)).toBeTruthy();
    expect(container.querySelector(".blog-cad-col")).toBeNull();
  });

  it("canlıda ilk görülme tarihini kullanır ve özet satırını tek metinde yazar", () => {
    const { container } = render(<BlogCadence now={NOW} posts={[
      post({ slug: "x", live: { first_seen_at: "2026-11-02" } as BlogPost["live"] }),
    ]} />);
    expect(screen.getByText("SON 12 AY · 1 TARİHLİ YAZI")).toBeTruthy();
    expect(container.querySelectorAll(".blog-cad-col")).toHaveLength(12);
    expect(container.querySelector('.blog-cad-col[data-current="true"] i[data-k="live"]')).toBeTruthy();
  });
});
