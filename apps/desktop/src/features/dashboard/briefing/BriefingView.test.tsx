// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Günlük Brifing: ölçülen veriden sayılar, okunamayan kaynak "okunamadı", boş durum yalnız veri boş gelince (kural 6). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { DashboardPage } from "../DashboardPage";

const b = tr.hud.briefing;

function mockApi(routes: Record<string, unknown>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const { pathname } = new URL(String(input), "http://pcc.test");
      if (pathname === "/api/auth/status")
        return Response.json({ mode: "desktop", version: "0.8.7", login_required: false, setup_done: true });
      const body = routes[pathname];
      if (body === undefined) return new Response(JSON.stringify({ detail: "yok" }), { status: 404, headers: { "Content-Type": "application/json" } });
      return Response.json(body);
    }),
  );
}

const item = (over: Record<string, unknown>) => ({
  id: 1, project_id: 7, project_name: "Örnek Site", source: "file", ext_id: "a", title: "Başlık", description: null, kind: "kontrol",
  due_date: "2026-12-10", deadline: null, condition: null, deps: [], file_status: "acik", file_added: null, file_closed: null,
  result: null, source_path: null, in_file: true, override_status: null, override_due: null, override_note: null, override_at: null,
  created_at: "", updated_at: "", status: "acik", closed_by: null, due: "2026-12-10", late: false, group: "today", mode: "yok",
  mode_source: "guess", prompt_hint: null, claude_ready: false, claude_run: null, claude_verdict: null, claude_note: null,
  claude_next: null, claude_at: null, claude_waiting: false, ...over,
});

function renderPage(path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            <DashboardPage />
          </MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("Günlük Brifing", () => {
  it("varsayılan görünümdür; senin işlerin, dikkat, push ve trafik ölçülenden çizilir", async () => {
    mockApi({
      "/api/calendar/summary": {
        today: "2026-12-10",
        counts: { overdue: 1, today: 1, week: 0, conditional: 0 },
        due: [
          item({ id: 1, title: "Sitemap gönder", user_step: "Search Console'da sitemap'i gönder", late: true, group: "overdue" }),
          item({ id: 2, title: "Kod işi", mode: "kod", owner: "claude" }),
        ],
      },
      "/api/alerts": [{ id: 5, project_id: 7, project_name: "Örnek Site", kind: "uptime", target: "/", severity: "critical",
        title_tr: "Ana sayfa erişilemiyor", detail_tr: null, details: {}, opened_at: "" }],
      "/api/jobs/counts": { failed: 2 },
      "/api/claude/approvals": [],
      "/api/review/count": { open: 0, sorunlu: 0 },
      "/api/localrepo/pending": { repos: [{ project_id: 7, name: "ornek", ahead: 3, dirty_count: 0, behind: 0 }], unconfigured: [] },
      "/api/notifications": { items: [], unread: 4 },
      "/api/gsc/panel": {
        empty: false, site_count: 1, dates: [], window: {},
        total: { current: { clicks: 120 }, previous: { clicks: 100 }, series: [], impressions_series: [], engines: {}, last_day: {} },
        sites: [{ project_id: 7, name: "Örnek Site", current: { clicks: 120 }, previous: { clicks: 100 } }],
      },
    });
    renderPage();

    const mine = await screen.findByRole("region", { name: b.mine.title });
    // Kullanıcının adımı (sade cümle) gösterilir; Claude'un işi bu listeye girmez, yalnız sayılır.
    expect(await within(mine).findByText("Search Console'da sitemap'i gönder")).toBeTruthy();
    expect(within(mine).queryByText("Kod işi")).toBeNull();
    expect(within(mine).getByText(b.mine.others(1))).toBeTruthy();

    const attention = screen.getByRole("region", { name: b.attention.title });
    expect(await within(attention).findByText("Ana sayfa erişilemiyor")).toBeTruthy();
    expect(within(attention).getByText(b.attention.failedJobs(2))).toBeTruthy();

    const push = screen.getByRole("region", { name: b.push.title });
    expect(await within(push).findByText(b.push.row(3, 0))).toBeTruthy();

    // Onay bekleyen yok: yalnız iki kaynak da okunduysa "bekleyen yok".
    const approvals = screen.getByRole("region", { name: b.approvals.title });
    expect(await within(approvals).findByText(b.nothing)).toBeTruthy();

    // Trafik: 100 → 120 = +%20.
    expect((await screen.findAllByText(b.change(0.2))).length).toBeGreaterThan(0);
  });

  it("kaynak okunamazsa 'bekleyen yok' değil 'okunamadı' der", async () => {
    mockApi({ "/api/review/count": { open: 0, sorunlu: 0 } });
    renderPage();
    const mine = await screen.findByRole("region", { name: b.mine.title });
    expect(await within(mine).findByText(b.loadFailed)).toBeTruthy();
    const approvals = screen.getByRole("region", { name: b.approvals.title });
    expect(await within(approvals).findByText(b.loadFailed)).toBeTruthy();
    expect(screen.queryByText(b.nothing)).toBeNull();
  });
});
