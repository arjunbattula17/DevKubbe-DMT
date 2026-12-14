// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Tüm projeler özeti: ölçülmemiş değer "0"/"sorun yok" gösterilmez (kural 6). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { SecurityOverviewPage } from "./OverviewPages";

type Handler = (url: URL) => { status: number; body?: unknown } | undefined;

function mockApi(handler: Handler) {
  const fn = vi.fn(async (input: string) => {
    const url = new URL(String(input), "http://pcc.test");
    if (url.pathname === "/api/auth/status")
      return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
    const res = handler(url) ?? { status: 404, body: { detail: "yok" } };
    return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status: res.status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function renderUi(node: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter>{node}</MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

beforeAll(() => {
  // jsdom <dialog> kipli açmayı bilmiyor.
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.open = false;
  };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

const SCANNED = {
  project_id: 1, name: "Örnek Umre", domain: "ornek.com", scanned_at: "2026-10-14T03:00:00Z",
  headers_missing: 2, cookies_weak: 0, cors_reflected: 0, exposed: 1, tls_min_days: 10, tls_unreachable: 0,
};
const NOT_SCANNED = { project_id: 2, name: "Yeni Site", domain: "yeni.com", scanned_at: null };

describe("Güvenlik özeti", () => {
  it("taranmamış proje '—' ve 'Taranmadı' gösterir, satır proje sekmesine gider", async () => {
    mockApi((url) => (url.pathname === "/api/overview/security"
      ? { status: 200, body: { engine_enabled: true, rows: [SCANNED, NOT_SCANNED] } } : undefined));
    renderUi(<SecurityOverviewPage />);

    const scannedRow = (await screen.findByText("Örnek Umre")).closest("tr") as HTMLElement;
    expect(within(scannedRow).getByText("10 gün")).toBeTruthy();
    expect(within(scannedRow).getByText("1")).toBeTruthy();
    expect(within(scannedRow).getByRole("link").getAttribute("href")).toBe("/projeler/1?sekme=security");

    const freshRow = screen.getByText("Yeni Site").closest("tr") as HTMLElement;
    expect(within(freshRow).getByText("Taranmadı")).toBeTruthy();
    expect(within(freshRow).queryByText("0"), "taranmamış projede sayı 0 gösterilmez").toBeNull();
    expect(within(freshRow).getAllByText("—").length).toBeGreaterThanOrEqual(4);
  });

  it("güvenlik taraması yoksa sertifika sütunu günlük SSL kontrolünü gösterir", async () => {
    mockApi((url) => (url.pathname === "/api/overview/security"
      ? {
          status: 200,
          body: {
            engine_enabled: true,
            rows: [
              { ...NOT_SCANNED, tls_daily_checked_at: "2026-10-15T06:00:00Z", tls_daily_days: 40, tls_daily_error: null },
              { ...NOT_SCANNED, project_id: 3, name: "Bozuk Sertifika", tls_daily_checked_at: "2026-10-15T06:00:00Z",
                tls_daily_days: null, tls_daily_error: "sertifika doğrulanamadı" },
              { ...NOT_SCANNED, project_id: 4, name: "Hiç Bakılmadı" },
            ],
          },
        }
      : undefined));
    renderUi(<SecurityOverviewPage />);

    const okRow = (await screen.findByText("Yeni Site")).closest("tr") as HTMLElement;
    expect(within(okRow).getByText("40 gün").getAttribute("title")).toMatch(/^Günlük SSL kontrolü/);
    const badRow = screen.getByText("Bozuk Sertifika").closest("tr") as HTMLElement;
    expect(within(badRow).getByText("Doğrulanamadı").getAttribute("title")).toContain("sertifika doğrulanamadı");
    const noneRow = screen.getByText("Hiç Bakılmadı").closest("tr") as HTMLElement;
    expect(within(noneRow).queryByText(/gün$/)).toBeNull();
    expect(within(noneRow).queryByText("Doğrulanamadı")).toBeNull();
  });

  it("gece taraması kapalıysa not kendiliğinden yenilenmediğini söyler", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/overview/security") return { status: 200, body: { engine_enabled: true, rows: [SCANNED] } };
      if (url.pathname === "/api/crawl/overview")
        return { status: 200, body: { freshness: { last_full_at: null, age_hours: null, overdue: false, overdue_hours: 30, nightly_enabled: false } } };
      return undefined;
    });
    renderUi(<SecurityOverviewPage />);
    expect(await screen.findByText(/kendiliğinden yenilenmez/)).toBeTruthy();
    expect(screen.queryByText(/haftada bir kendiliğinden yenilenir/)).toBeNull();
  });

  it("proje yoksa boş durum, motor kapalıysa açıklama gösterir", async () => {
    mockApi((url) => (url.pathname === "/api/overview/security" ? { status: 200, body: { engine_enabled: false, rows: [] } } : undefined));
    renderUi(<SecurityOverviewPage />);
    expect(await screen.findByText("Etkin proje yok.")).toBeTruthy();
    expect(screen.getByText(/dış bağlantısı bu sürümde kapalı/)).toBeTruthy();
  });
});

