// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulamalar sayfaları (Faz 48): liste ve ayrıntı açılır, ölçülmemiş KPI "Henüz ölçülmedi" der (0 değil),
 * reddedilen sürüm kırmızı rozetle ve geçmişiyle görünür, hesapsız uygulamada eşitle düğmesi yoktur. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { AppConsoleDetail, AppConsoleSummary, AppDetail, AppsOverview, AppSummary } from "@/api/types";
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
  installs_total: { total: 1240, days_measured: 200, since: "2026-01-05" },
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
    await screen.findAllByText("Umre");
    const plain = screen.getByText("com.ornekseyahat.app").closest<HTMLElement>(".app-card")!;
    expect(within(plain).getByText(tr.apps.notMeasured)).toBeTruthy();
    expect(screen.getAllByText("Reddedildi").length).toBeGreaterThan(0);
    expect(screen.getByText(tr.apps.noAccount)).toBeTruthy();
    expect(screen.getByText(tr.apps.syncFailing(1))).toBeTruthy();
  });

  it("HUD pano: okunmamış durum 'Ölçülmemiş' sayılır (Yayında değil), kova süzer, liste görünümü açılır", async () => {
    const h = tr.apps.hud;
    const up = (x: string) => x.toLocaleUpperCase("tr-TR");
    mockApi({ "/api/apps": [PLAIN, IOS], "/api/projects": [] });
    renderAt("/uygulamalar");
    await screen.findAllByText("Umre");
    const counter = (t: keyof typeof h.tones) => screen.getByRole("button", { name: new RegExp(up(h.tones[t])) });
    expect(counter("none").textContent).toBe(`1${up(h.tones.none)}`);
    expect(counter("ok").textContent).toBe(`0${up(h.tones.ok)}`);
    expect(counter("bad").textContent).toBe(`1${up(h.tones.bad)}`);
    expect(screen.getByText(h.pillBad(1))).toBeTruthy();
    // kartta toplam öne çıkar, ölçülen 0 haftalık indirme altında sıfır yazar; hiç yorum ölçülmediği için "Henüz ölçülmedi"
    const total = screen.getByTitle(tr.apps.since("05.01.2026"));
    expect(total.textContent).toBe("1.240");
    expect(total.parentElement?.textContent).toContain(h.weekShort(0, 7));
    expect(screen.getByText(tr.common.notMeasured)).toBeTruthy();

    fireEvent.click(counter("bad"));
    expect(screen.getByText(/^123456/)).toBeTruthy();
    expect(screen.queryByText("com.ornekseyahat.app")).toBeNull();
    expect(screen.getByText(h.boardSub(1, 2))).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: h.clear }));
    fireEvent.click(screen.getByRole("button", { name: h.view.list }));
    expect(screen.getByText(tr.apps.columns.status)).toBeTruthy();
    expect(screen.getByText("com.ornekseyahat.app")).toBeTruthy();
  });

  it("indirmeler Android ve iOS diye ayrı yazılır; aynı uygulama tek satırda, ölçülmeyen mağaza toplama 0 diye girmez", async () => {
    const h = tr.apps.hud;
    const f = h.fleetPanels;
    const android: AppSummary = {
      ...PLAIN, id: 3, name: "Umre Rehberi", installs_total: { total: 60, days_measured: 90, since: "2026-09-01" },
      installs_7d: { total: 2, days_measured: 3 },
    };
    const ios: AppSummary = { ...IOS, installs_7d: { total: 8, days_measured: 6 } };
    const other: AppSummary = { ...PLAIN, id: 4, project_id: 2, project_name: "Diğer", name: "Diğer", store_id: "com.diger" };
    mockApi({ "/api/apps": [android, ios, other], "/api/projects": [] });
    renderAt("/uygulamalar");
    await screen.findAllByText("Umre");
    const cells = (panel: string) => {
      const box = within(screen.getByRole("region", { name: panel }));
      return box.getAllByRole("row").slice(1).map((r) => [...r.children].map((c) => c.textContent));
    };
    expect(cells(h.split.title)).toEqual([
      ["Android", "60", "2"],
      ["iOS", "1.240", "8"],
      [h.split.both, "1.300", "10"],
    ]);
    expect(screen.getByText(h.split.appsMeasured("Android", 1, 2))).toBeTruthy();
    expect(screen.getByText(h.split.daysMeasured("Android", "3"))).toBeTruthy();
    expect(screen.getByText(h.split.daysMeasured("iOS", "6"))).toBeTruthy();
    expect(cells(f.installs)).toEqual([
      [f.allApps, "60", "1.240", "1.300"],
      ["Umre", "60", "1.240", "1.300"],
      ["Diğer", tr.apps.notMeasured, f.notAdded, tr.common.dash],
    ]);
    expect(screen.getByText(h.split.weekMeasured("Android", 1, 2))).toBeTruthy();
    // haftanın yalnız 3 günü ölçüldüyse kart "7 günde" demez
    expect(screen.getByText(h.weekShort(2, 3)).getAttribute("title")).toBe(h.weekHint(3));
    // tek kart = tek uygulama: iki mağaza aynı kartta, her satır kendi ayrıntısına gider; başlık en acil kayda
    const names = () => screen.getAllByRole("article").map((c) => c.getAttribute("aria-label"));
    const hrefs = () => within(screen.getByRole("article", { name: "Umre" })).getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(names()).toEqual(["Umre", "Diğer"]);
    expect(hrefs()).toEqual(["/uygulamalar/2", "/uygulamalar/3", "/uygulamalar/2"]);
    expect(screen.getByText(h.boardSub(2, 2))).toBeTruthy();
    expect(screen.getByText(h.pillTotal(2))).toBeTruthy();
    // sıralama iki mağazanın toplamıyla; hiç ölçülmeyen sonda
    fireEvent.change(screen.getByRole("combobox", { name: h.sortLabel }), { target: { value: "installs" } });
    expect(names()).toEqual(["Umre", "Diğer"]);
    // mağaza adıyla arama, Türkçe büyük I ile de; bir kaydı uyan kart bütün bilgisiyle kalır
    for (const q of ["ios", "IOS", "app store"]) {
      fireEvent.change(screen.getByRole("searchbox", { name: tr.apps.search }), { target: { value: q } });
      expect(names()).toEqual(["Umre"]);
      expect(hrefs()).toHaveLength(3);
    }
    // mağaza süzgeci kartta da yalnız o mağazayı bırakır
    fireEvent.click(within(screen.getByRole("region", { name: h.stores })).getByRole("button", { name: /App Store/ }));
    expect(hrefs()).toEqual(["/uygulamalar/2", "/uygulamalar/2"]);
    // analitik paneller kartların altında
    const order = screen.getByRole("article").compareDocumentPosition(screen.getByRole("region", { name: f.installs }));
    expect(order & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("eşleştirilemeyen kayıt için 'Ekli değil' denmez", async () => {
    const f = tr.apps.hud.fleetPanels;
    const sum = (total: number) => ({ installs_total: { total, days_measured: 9, since: "2026-09-01" } });
    mockApi({
      "/api/apps": [{ ...PLAIN, name: "Defter", ...sum(9) }, { ...IOS, name: "Notlarım", ...sum(4) }], "/api/projects": [],
    });
    renderAt("/uygulamalar");
    const box = within(await screen.findByRole("region", { name: f.installs }));
    expect(box.queryByText(f.notAdded)).toBeNull();
    expect(box.getAllByTitle(f.unsure).map((x) => x.textContent)).toEqual(Array(4).fill(tr.common.dash));
  });

  it("ortak paneller: dikkat, eğilim, son hareketler; ilgili sekmeye bağlantı", async () => {
    const f = tr.apps.hud.fleetPanels;
    const app: AppSummary = {
      ...IOS,
      installs_trend: [null, 3, 4], installs_change: { current: 15, previous: 10, until: "2026-10-22" },
      reviews: { total: 4, avg_rating: 3, new_7d: 1, low_7d: 1, low_unanswered: 2 },
    };
    const overview: AppsOverview = {
      dates: ["2026-10-20", "2026-10-21", "2026-10-22"],
      installs: {
        ios: { values: [null, 3, 4], total: 7, until: "2026-10-22", apps_measured: 1, apps: 1 },
        android: { values: [null, null, null], total: null, until: null, apps_measured: 0, apps: 1 },
      },
      events: [{ ...DETAIL.events[0]!, listing_id: 2, platform: "ios", app_name: "Umre" }],
      reviews: [{
        listing_id: 2, platform: "ios", app_name: "Umre", id: 5, rating: 1, title: "Açılmıyor", body: "Giriş yapamıyorum",
        author: null, at: "2026-10-22T10:00:00Z", answered: false,
      }],
    };
    const calls = mockApi({ "/api/apps": [PLAIN, app], "/api/apps/overview": overview, "/api/projects": [] });
    renderAt("/uygulamalar");
    await screen.findByText("Açılmıyor");
    const href = (name: string) => screen.getByRole("link", { name }).getAttribute("href");
    expect(href(f.why.release("2.0"))).toBe("/uygulamalar/2?sekme=releases");
    expect(href(f.why.reviews(2))).toBe("/uygulamalar/2?sekme=reviews");
    expect(href(f.why.sync)).toBe("/uygulamalar/2?sekme=sync");
    expect(screen.getByText(f.attentionSub(1))).toBeTruthy(); // ölçülmemiş uygulama sorunlu sayılmaz
    expect(screen.getByText("▲ %50 (+5)")).toBeTruthy();
    expect(screen.getByText(f.measuredUntil(1, 1, "22.10.2026"))).toBeTruthy();
    expect(screen.getByText(f.unanswered)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: f.days(90) }));
    await waitFor(() => expect(calls.filter((c) => c === "GET /api/apps/overview")).toHaveLength(2));
  });

  it("eski sunucuda ortak paneller hata göstermeden gizlenir", async () => {
    mockApi({ "/api/apps": [PLAIN], "/api/projects": [] });
    renderAt("/uygulamalar");
    await screen.findByText("com.ornekseyahat.app");
    expect(screen.queryByText(tr.apps.hud.fleetPanels.trend)).toBeNull();
    expect(screen.queryByText("yok")).toBeNull();
    expect(screen.queryByText(tr.apps.hud.fleetPanels.attention)).toBeNull();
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
    const app: AppSummary = { ...PLAIN, id: 4, name: "Örnek Rota", console: summary };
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
    await screen.findAllByText("Örnek Rota");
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
