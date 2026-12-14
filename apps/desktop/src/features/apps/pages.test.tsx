// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulamalar sayfaları (Faz 48): liste ve ayrıntı açılır, ölçülmemiş KPI "Henüz ölçülmedi" der (0 değil),
 * reddedilen sürüm kırmızı rozetle ve geçmişiyle görünür, hesapsız uygulamada eşitle düğmesi yoktur. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { AppConsoleDetail, AppConsoleSummary, AppDetail, AppSummary } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { AppDetailPage } from "./AppDetailPage";
import { AppsPage } from "./AppsPage";

function mockApi(routes: Record<string, unknown>) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(String(input), "http://pcc.test");
      if (url.pathname === "/api/auth/status")
        return Response.json({ mode: "desktop", version: "0.6.0", login_required: false, setup_done: true });
      calls.push(`${init?.method ?? "GET"} ${url.pathname}`);
      const hit = url.pathname in routes;
      return new Response(JSON.stringify(hit ? routes[url.pathname] : { detail: "yok" }), {
        status: hit ? 200 : 404, headers: { "Content-Type": "application/json" },
      });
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
            <Routes>
              <Route path="/uygulamalar" element={<AppsPage />} />
              <Route path="/uygulamalar/:id" element={<AppDetailPage />} />
            </Routes>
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

const PLAIN: AppSummary = {
  id: 1, project_id: 1, project_name: "Örnek Seyahat", platform: "android", store_id: "com.ornekseyahat.app", label: null,
  name: "Örnek Seyahat", enabled: true, account_id: null, account_label: null, remote_id: null, public: null, status: null,
  installs_7d: null, installs_28d: null, visitors_28d: null, reviews: null, sync: null, console: null,
};

const IOS: AppSummary = {
  ...PLAIN, id: 2, platform: "ios", store_id: "123456", name: "Umre", account_id: 3, account_label: "Apple",
  status: {
    id: 9, kind: "version", external_key: "v", track: "IOS", track_tr: "IOS", version: "2.0", state: "REJECTED",
    state_tr: "Reddedildi", tone: "bad", state_at: "2026-10-22T10:00:00Z", first_seen_at: "2026-10-20T00:00:00Z",
    last_seen_at: "2026-10-22T10:00:00Z", present: true, user_fraction: null, version_codes: null,
  },
  installs_7d: { total: 0, days_measured: 7 },
  sync: { last_ok_at: "2026-10-23T05:30:00Z", failing: ["installs"] },
};

const DETAIL: AppDetail = {
  ...IOS,
  releases: [IOS.status!],
  events: [{
    at: "2026-10-22T10:00:00Z", kind: "version", version: "2.0", track: "IOS", track_tr: "IOS",
    from_state: "WAITING_FOR_REVIEW", to_state: "REJECTED", from_tr: "İnceleme bekliyor",
    to_tr: { state_tr: "Reddedildi", tone: "bad" },
  }],
  sections: [{ section: "installs", last_attempt_at: "2026-10-23T05:30:00Z", last_ok_at: null, last_error: "Vendor Number girilmemiş", failing: true }],
  latest: {}, analytics_not_started: false, console: null,
};

describe("Uygulamalar", () => {
  it("liste: ölçülen 0 sıfır, ölçülmeyen tire; reddedilen sayılır", async () => {
    mockApi({ "/api/apps": [PLAIN, IOS], "/api/projects": [] });
    renderAt("/uygulamalar");
    await screen.findByText("Umre");
    expect(screen.getByText(tr.apps.notMeasured)).toBeTruthy();
    expect(screen.getAllByText("Reddedildi").length).toBeGreaterThan(0);
    expect(screen.getByText(tr.apps.noAccount)).toBeTruthy();
    expect(screen.getByText(tr.apps.syncFailing(1))).toBeTruthy();
  });

  it("HUD pano: okunmamış durum 'Ölçülmemiş' sayılır (Yayında değil), kova süzer, liste görünümü açılır", async () => {
    const h = tr.apps.hud;
    const up = (x: string) => x.toLocaleUpperCase("tr-TR");
    mockApi({ "/api/apps": [PLAIN, IOS], "/api/projects": [] });
    renderAt("/uygulamalar");
    await screen.findByText("Umre");
    const counter = (t: keyof typeof h.tones) => screen.getByRole("button", { name: new RegExp(up(h.tones[t])) });
    expect(counter("none").textContent).toBe(`1${up(h.tones.none)}`);
    expect(counter("ok").textContent).toBe(`0${up(h.tones.ok)}`);
    expect(counter("bad").textContent).toBe(`1${up(h.tones.bad)}`);
    expect(screen.getByText(h.pillBad(1))).toBeTruthy();
    // ölçülen 0 indirme sıfır yazar; hiç yorum ölçülmediği için toplam "Henüz ölçülmedi"
    expect(screen.getByText(h.measuredOf(1, 2))).toBeTruthy();
    expect(screen.getByText(tr.common.notMeasured)).toBeTruthy();

    fireEvent.click(counter("bad"));
    expect(screen.getByText("123456")).toBeTruthy();
    expect(screen.queryByText("com.ornekseyahat.app")).toBeNull();
    expect(screen.getByText(h.boardSub(1, 2))).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: h.clear }));
    fireEvent.click(screen.getByRole("button", { name: h.view.list }));
    expect(screen.getByText(tr.apps.columns.status)).toBeTruthy();
    expect(screen.getByText("com.ornekseyahat.app")).toBeTruthy();
  });

  it("ayrıntı: durum, geçmiş ve hesap bağlıyken eşitle düğmesi", async () => {
    const calls = mockApi({ "/api/apps/2": DETAIL });
    renderAt("/uygulamalar/2");
    await screen.findByText(tr.apps.detail.currentStatus);
    expect(screen.getAllByText("Reddedildi").length).toBeGreaterThan(0);
    expect(screen.getByText("İnceleme bekliyor")).toBeTruthy();
    expect(screen.getByRole("button", { name: new RegExp(tr.apps.detail.syncNow) })).toBeTruthy();
    await waitFor(() => expect(calls).toContain("GET /api/apps/2"));
  });

  it("Play Console: okunmamış durum 'Okunmadı', asla 'sorun yok' değil", async () => {
    const notRead: AppConsoleDetail = {
      status_code: null, status_tr: "Okunmadı", tone: "neutral", status_text: null, status_read_at: null,
      policy_read_at: null, active_issues: null, worst: null, last_attempt_at: "2026-11-02T05:15:00Z",
      last_error: "Chrome profilinde Play Console'a giriş yapılmamış.", linked: false, link_source: null,
      review: { in_review: [], ready: [], not_sent: [], rejected: [] }, issues: [], events: [], console_url: null,
    };
    mockApi({ "/api/apps/1": { ...PLAIN, console: notRead, releases: [], events: [], sections: [], latest: {}, analytics_not_started: false } });
    renderAt("/uygulamalar/1");
    await screen.findByText(tr.apps.console.title);
    expect(screen.getAllByText(tr.apps.console.notRead).length).toBe(2);
    expect(screen.getByText(tr.apps.console.policyNotRead)).toBeTruthy();
    expect(screen.queryByText(tr.apps.console.noIssues)).toBeNull();
    expect(screen.getByText(/giriş yapılmamış/)).toBeTruthy();
    // masaüstünde (yönetici) şimdi oku düğmesi ve elle bağlama alanı görünür
    expect(screen.getByRole("button", { name: new RegExp(tr.apps.console.readNow) })).toBeTruthy();
    expect(screen.getByText(tr.apps.console.link.label)).toBeTruthy();
  });

  it("Play Console: ret ve politika sorunu listede ve ayrıntıda görünür", async () => {
    const summary: AppConsoleSummary = {
      status_code: "rejected", status_tr: "Reddedildi", tone: "bad", status_text: "Kapalı test · Reddedildi",
      status_read_at: "2026-11-02T05:15:00Z", policy_read_at: "2026-11-02T05:15:00Z", active_issues: 1, worst: "warning",
      last_attempt_at: "2026-11-02T05:15:00Z", last_error: null, linked: true, link_source: "list",
    };
    const app: AppSummary = { ...PLAIN, id: 4, name: "Karayolu", console: summary };
    const calls = mockApi({
      "/api/apps": [app],
      "/api/apps/4": {
        ...app, releases: [], events: [], sections: [], latest: {}, analytics_not_started: false,
        console: {
          ...summary, review: { in_review: [], ready: [], not_sent: [], rejected: ["Güncellemeniz reddedildi"] },
          issues: [{
            id: 1, title: "Veri güvenliği formu eksik", status_code: "action_required", status_text: "İşlem gerekli",
            severity: "warning", deadline: "2026-11-15", deadline_text: "15 Kas 2026", detail: null,
            first_seen_at: "2026-11-02T05:15:00Z", last_seen_at: "2026-11-02T05:15:00Z", present: true, gone_at: null,
          }],
          events: [], console_url: "https://play.google.com/console/u/0/developers/1/app/2/publishing",
        },
      },
      "/api/projects": [],
    });
    renderAt("/uygulamalar");
    await screen.findByText("Karayolu");
    expect(screen.getByText(tr.apps.console.badge("Reddedildi"))).toBeTruthy();
    expect(screen.getByText(tr.apps.console.activeIssues(1))).toBeTruthy();
    cleanup();
    renderAt("/uygulamalar/4");
    await screen.findByText(tr.apps.console.title);
    expect(screen.getByText("Güncellemeniz reddedildi")).toBeTruthy();
    expect(screen.getByText("Veri güvenliği formu eksik")).toBeTruthy();
    expect(screen.getByText(tr.apps.console.openConsole)).toBeTruthy();
    expect(screen.queryByText(tr.apps.console.noIssues)).toBeNull();
    await waitFor(() => expect(calls).toContain("GET /api/apps/4"));
  });

  it("ayrıntı: hesapsız uygulamada eşitle düğmesi yok, açıklama var", async () => {
    mockApi({ "/api/apps/1": { ...PLAIN, releases: [], events: [], sections: [], latest: {}, analytics_not_started: false } });
    renderAt("/uygulamalar/1");
    await screen.findByText(tr.apps.detail.currentStatus);
    expect(screen.queryByRole("button", { name: new RegExp(tr.apps.detail.syncNow) })).toBeNull();
    expect(screen.getAllByText(tr.apps.detail.noAccountNote).length).toBeGreaterThan(0);
  });
});
