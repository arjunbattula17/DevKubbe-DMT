// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 88 — Trafik site ayrıntısı ikinci faz: Karşılaştırma > Geçen yıl (geçen yıl verisi olmayan motor sıfır
 * sayılmaz), Sayfalar > sayfa grupları (önceki dönem / geçen yıl) ve aynı sorguda yarışan sayfalar. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { TrafficCannibalization, TrafficPageGroups } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { agg, siteDetail, trafficOverview, trafficSite } from "./testData";
import { TrafficPage } from "./TrafficPage";

type Reply = { status: number; body?: unknown } | undefined;

function mockApi(routes: Record<string, unknown>, handler?: (url: URL) => Reply) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(String(input), "http://pcc.test");
      if (url.pathname === "/api/auth/status")
        return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
      calls.push(`${init?.method ?? "GET"} ${url.pathname}${url.search}`);
      const res = handler?.(url) ?? (url.pathname in routes ? { status: 200, body: routes[url.pathname] } : { status: 404, body: { detail: "yok" } });
      return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status: res.status, headers: { "Content-Type": "application/json" } });
    }),
  );
  return calls;
}

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            <TrafficPage />
          </MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
  window.localStorage.clear();
});

const BETA = trafficSite(2, "Beta", { current: agg(300, 6000), previous: agg(200, 5000) });
const OVERVIEW = trafficOverview([BETA]);
const YOY_WINDOW = { start: "2026-10-12", end: "2026-10-14", prev_start: "2025-10-13", prev_end: "2025-10-15" };

const yoyDetail = (previousDays: number) =>
  siteDetail(BETA, {
    compare: "yoy",
    window: YOY_WINDOW,
    coverage: { google: { days: 3, current: 3, previous: previousDays } },
  });

describe("Trafik ikinci faz", () => {
  it("Karşılaştırma > Geçen yıl: 364 gün önceki haftalarla tablo; değişim kartı da geçen yılı ister", async () => {
    const calls = mockApi({ "/api/gsc/panel": OVERVIEW, "/api/gsc/events": [] }, (url) =>
      url.pathname === "/api/gsc/panel/2"
        ? { status: 200, body: url.searchParams.get("compare") === "yoy" ? yoyDetail(3) : siteDetail(BETA) }
        : undefined,
    );
    renderAt("/trafik?site=2&bolum=karsilastirma");
    fireEvent.click(await screen.findByRole("radio", { name: "Geçen yıl" }));

    const card = (await screen.findByText("Geçen yılın aynı haftalarıyla")).closest("section") as HTMLElement;
    const row = within(card).getByText("Tıklama").closest("tr") as HTMLElement;
    expect(within(row).getByText("300")).toBeTruthy();
    expect(within(row).getByText("200")).toBeTruthy();
    expect(within(row).getByText(/%50/)).toBeTruthy();
    expect(calls.some((c) => c.startsWith("GET /api/gsc/panel/2?") && c.includes("compare=yoy"))).toBe(true);
    await waitFor(() => expect(calls.some((c) => c.startsWith("GET /api/gsc/panel/2/changes?") && c.includes("compare=yoy"))).toBe(true));
  });

  it("Karşılaştırma > Geçen yıl: geçen yıl verisi yoksa %-100 düşüş değil 'veri yok' yazar", async () => {
    mockApi({ "/api/gsc/panel": OVERVIEW, "/api/gsc/events": [] }, (url) =>
      url.pathname === "/api/gsc/panel/2"
        ? { status: 200, body: url.searchParams.get("compare") === "yoy" ? yoyDetail(0) : siteDetail(BETA) }
        : undefined,
    );
    renderAt("/trafik?site=2&bolum=karsilastirma");
    fireEvent.click(await screen.findByRole("radio", { name: "Geçen yıl" }));
    expect(await screen.findByText(/Geçen yılın bu haftaları için hiçbir motorda veri yok/)).toBeTruthy();
    expect(screen.queryByText(/-%100/)).toBeNull();
  });

  it("Sayfalar: URL deseni grupları ve aynı sorguda yarışan sayfalar; grup karşılaştırması geçen yıla çevrilir", async () => {
    const groups = (compare: "prev" | "yoy"): TrafficPageGroups => ({
      empty: false,
      compare,
      window: YOY_WINDOW,
      engines: ["google"],
      group_count: 2,
      items: [
        { kind: "folder", path: "/blog/", clicks: 40, impressions: 400, ctr: 0.1, position: 5, pages: 2, prev_clicks: compare === "yoy" ? 10 : 20, prev_impressions: 250 },
        { kind: "home", path: "/", clicks: 30, impressions: 300, ctr: 0.1, position: 2, pages: 1, prev_clicks: 30, prev_impressions: 300 },
      ],
      error: null,
      unsupported: {},
      fetched_at: "2026-10-16T05:00:00Z",
    });
    const cannibal: TrafficCannibalization = {
      empty: false,
      window: { start: "2026-10-12", end: "2026-10-14" },
      query_count: 1,
      items: [
        {
          query: "umre fiyatları",
          clicks: 42,
          impressions: 640,
          page_count: 2,
          top_share: 0.55,
          pages: [
            { page: "https://beta.com/umre", clicks: 32, impressions: 352, position: 3.2, share: 0.55 },
            { page: "https://beta.com/blog/umre-fiyat", clicks: 10, impressions: 288, position: 6, share: 0.45 },
          ],
        },
      ],
      truncated: false,
      error: null,
      fetched_at: "2026-10-16T05:00:00Z",
    };
    const calls = mockApi(
      { "/api/gsc/panel": OVERVIEW, "/api/gsc/events": [], "/api/gsc/panel/2": siteDetail(BETA), "/api/gsc/panel/2/cannibalization": cannibal },
      (url) =>
        url.pathname === "/api/gsc/panel/2/groups"
          ? { status: 200, body: groups(url.searchParams.get("compare") === "yoy" ? "yoy" : "prev") }
          : undefined,
    );
    renderAt("/trafik?site=2&bolum=sayfalar");

    const card = (await screen.findByText("Sayfa grupları (URL deseni)")).closest("section") as HTMLElement;
    const blog = (await within(card).findByText("/blog/")).closest("tr") as HTMLElement;
    expect(within(blog).getByText("20")).toBeTruthy();
    expect(within(card).getByText("Ana sayfa")).toBeTruthy();

    fireEvent.click(within(card).getByRole("radio", { name: "Geçen yıl" }));
    await waitFor(() => expect(within((within(card).getByText("/blog/")).closest("tr") as HTMLElement).getByText("10")).toBeTruthy());
    expect(calls.some((c) => c.startsWith("GET /api/gsc/panel/2/groups?") && c.includes("compare=yoy"))).toBe(true);

    const canni = (await screen.findByText("Aynı sorguda yarışan sayfalar")).closest("section") as HTMLElement;
    expect(await within(canni).findByText("umre fiyatları")).toBeTruthy();
    expect(within(canni).getByText("1 sorguda birden çok sayfa gösterim alıyor.")).toBeTruthy();
    expect(within(canni).getByText("Bölünmüş")).toBeTruthy();
    expect(within(canni).getByText("/blog/umre-fiyat")).toBeTruthy();
  });

  it("Sayfalar: Google'a bağlı olmayan sitede yarışan sayfalar yerine açıklama", async () => {
    mockApi({
      "/api/gsc/panel": OVERVIEW,
      "/api/gsc/events": [],
      "/api/gsc/panel/2": siteDetail(BETA),
      "/api/gsc/panel/2/groups": { empty: true },
      "/api/gsc/panel/2/cannibalization": { empty: true, reason: "no_google" },
    });
    renderAt("/trafik?site=2&bolum=sayfalar");
    expect(await screen.findByText(/Bu kırılımı yalnız Google verir; bu site Google Search Console'a bağlı değil/)).toBeTruthy();
    expect(screen.getByText("Bu dönemde sayfa verisi yok.")).toBeTruthy();
  });
});
