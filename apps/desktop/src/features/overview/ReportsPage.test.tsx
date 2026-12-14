// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 66 HUD: Raporlar sayfasındaki rapor montaj şeması — proje varsa hat akar, yoksa sakin; PDF yalnız açıksa yanar. */
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ReportAssembly } from "./ReportsPage";

afterEach(cleanup);

describe("rapor montajı", () => {
  it("proje sayısını ve açık biçimleri gösterir; PDF kapalıysa sönük", () => {
    const { container, getByText } = render(<ReportAssembly projects={12} pdf={false} />);
    expect(getByText("12 proje hazır")).toBeTruthy();
    expect(container.querySelector(".rpt-asm")?.getAttribute("data-live")).toBe("true");
    expect(getByText("CSV · JSON · Excel").getAttribute("data-on")).toBe("true");
    expect(getByText("PDF · kapalı").getAttribute("data-on")).toBe("false");
    expect(container.querySelectorAll(".rpt-asm-sources li").length).toBe(10);
  });

  it("proje yoksa hat sakin kalır, hiçbir çıktı yanmaz", () => {
    const { container, getByText } = render(<ReportAssembly projects={0} pdf />);
    expect(getByText("Rapor alınacak proje yok")).toBeTruthy();
    expect(container.querySelector(".rpt-asm")?.getAttribute("data-live")).toBe("false");
    expect(getByText("PDF · açık").getAttribute("data-on")).toBe("false");
    expect(container.querySelectorAll('[data-on="true"]').length).toBe(0);
  });
});
