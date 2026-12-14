// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** UI Testleri > Kapsam: liste çekirdekte sayfalıdır; toplam 50'yi aşınca aralık ve Önceki/Sonraki görünür,
 * liste hatası "bu durumda sayfa yok" diye gösterilmez. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { UiCoveragePage } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { UiTestsTab } from "./UiTestsTab";

type Reply = { status: number; body?: unknown } | undefined;

function mockApi(handler: (url: URL) => Reply) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = new URL(String(input), "http://pcc.test");
      if (url.pathname === "/api/auth/status")
        return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
      calls.push(`${url.pathname}${url.search}`);
      const res = handler(url) ?? { status: 404, body: { detail: "yok" } };
      return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status: res.status, headers: { "Content-Type": "application/json" } });
    }),
  );
  return calls;
}

function renderTab() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter>
            <UiTestsTab projectId={1} />
          </MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

const page = (i: number): UiCoveragePage => ({
  project_id: 1, url: `https://ornek.com/sayfa-${i}`, page_type: null, group_mode: "direct", status: "test_edilmedi",
  tested_at: null, tested_run_id: null, auto_status: null, combos_done: 0, approved_at: null, approve_note_tr: null,
  stale_since: null, stale_kind: null, stale_reason_tr: null,
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("UI test kapsamı", () => {
  it("toplam 50'yi aşınca aralık ve Sonraki/Önceki ile sonraki sayfa istenir", async () => {
    const calls = mockApi((url) => {
      if (url.pathname !== "/api/projects/1/uitest/coverage/pages") return undefined;
      const offset = Number(url.searchParams.get("offset") ?? 0);
      const limit = Number(url.searchParams.get("limit") ?? 50);
      const items = Array.from({ length: Math.max(0, Math.min(limit, 120 - offset)) }, (_, i) => page(offset + i + 1));
      return { status: 200, body: { project_id: 1, total: 120, pages: items } };
    });
    renderTab();

    expect(await screen.findByText("1–50 / 120 sayfa")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Önceki" })).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("button", { name: "Sonraki" }));
    expect(await screen.findByText("51–100 / 120 sayfa")).toBeTruthy();
    expect(screen.getByText("https://ornek.com/sayfa-51")).toBeTruthy();
    expect(calls).toContain("/api/projects/1/uitest/coverage/pages?limit=50&offset=50");
    fireEvent.click(screen.getByRole("button", { name: "Sonraki" }));
    expect(await screen.findByText("101–120 / 120 sayfa")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sonraki" })).toHaveProperty("disabled", true);
  });

  it("liste hata verince 'bu durumda sayfa yok' yerine hata gösterilir", async () => {
    mockApi((url) =>
      url.pathname === "/api/projects/1/uitest/coverage/pages" ? { status: 500, body: { detail: "Kapsam okunamadı" } } : undefined,
    );
    renderTab();

    expect(await screen.findByText("Kapsam okunamadı")).toBeTruthy();
    expect(screen.queryByText("Bu durumda sayfa yok.")).toBeNull();
  });
});
