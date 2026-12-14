// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kıvılcım grafik (Sparkline): üzerine gelince en yakın günün değeri ipucunda görünür, ayrılınca kaybolur. */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { gun } from "@/lib/format";
import { Sparkline } from "./shared";

afterEach(cleanup);

describe("Sparkline", () => {
  it("üzerine gelince değeri gösterir, ayrılınca gizler", () => {
    render(<Sparkline series={[{ values: [10, 20, 90, 40], color: "#008300" }]} width={100} height={30} label="Tıklama" />);
    expect(screen.queryByText("90")).toBeNull();

    const svg = screen.getByRole("img", { name: "Tıklama" });
    const wrap = svg.parentElement as HTMLElement; // onMouseMove dış <span>'a bağlı (olay orada yakalanır)
    // Üçüncü nokta (indeks 2) genişliğin ~2/3'ünde: x ≈ 1 + (2/3)*(98) ≈ 66.3 → 100 px genişlikte sol kenardan %66.
    Object.defineProperty(wrap, "getBoundingClientRect", {
      value: () => ({ left: 0, right: 100, width: 100, top: 0, bottom: 30, height: 30 }),
    });
    fireEvent.mouseMove(svg, { clientX: 66 });
    expect(screen.queryByText("90")).not.toBeNull();

    fireEvent.mouseLeave(wrap);
    expect(screen.queryByText("90")).toBeNull();
  });

  it("tarih verilince ipucunda o günün tarihini gösterir", () => {
    const dates = ["2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"];
    render(<Sparkline series={[{ values: [10, 20, 90, 40], color: "#008300" }]} dates={dates} width={100} height={30} label="Tıklama" />);
    const svg = screen.getByRole("img", { name: "Tıklama" });
    const wrap = svg.parentElement as HTMLElement;
    Object.defineProperty(wrap, "getBoundingClientRect", {
      value: () => ({ left: 0, right: 100, width: 100, top: 0, bottom: 30, height: 30 }),
    });
    fireEvent.mouseMove(svg, { clientX: 66 });
    expect(screen.queryByText(gun("2026-10-14"))).not.toBeNull();
    expect(screen.queryByText(gun("2026-10-13"))).toBeNull();
  });
});
