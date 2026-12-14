// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 64: "Güncellendi: X önce · ↻" göstergesi. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { tr } from "@/i18n/tr";
import { Freshness, QueryFreshness } from "./Freshness";

afterEach(cleanup);

describe("Freshness", () => {
  it("zaman yoksa uydurma 'az önce' değil '—' yazar", () => {
    render(<Freshness at={0} />);
    expect(screen.getByTestId("freshness").textContent).toBe(tr.freshness.updated(tr.common.dash));
  });

  it("zamanı 'X dk önce' olarak yazar, düğme yenilemeyi çağırır", () => {
    const onRefresh = vi.fn();
    render(<Freshness at={Date.now() - 5 * 60_000} onRefresh={onRefresh} />);
    expect(screen.getByTestId("freshness").textContent).toContain(tr.format.minutesAgo(5));
    fireEvent.click(screen.getByRole("button", { name: tr.freshness.refresh }));
    expect(onRefresh).toHaveBeenCalledOnce();
  });

  it("yenilenirken düğme kapalıdır", () => {
    render(<Freshness at={new Date().toISOString()} onRefresh={() => undefined} refreshing />);
    expect(screen.getByRole("button", { name: tr.freshness.refreshing })).toHaveProperty("disabled", true);
  });

  it("QueryFreshness: verisi olmayan sorgu için '—', düğme eşleşen sorguları yeniler", () => {
    const qc = new QueryClient();
    const spy = vi.spyOn(qc, "invalidateQueries");
    render(
      <QueryClientProvider client={qc}>
        <QueryFreshness queryKeys={[["traffic", "site", 1]]} />
      </QueryClientProvider>,
    );
    expect(screen.getByTestId("freshness").textContent).toBe(tr.freshness.updated(tr.common.dash));
    fireEvent.click(screen.getByRole("button", { name: tr.freshness.refresh }));
    expect(spy).toHaveBeenCalledOnce();
  });
});
