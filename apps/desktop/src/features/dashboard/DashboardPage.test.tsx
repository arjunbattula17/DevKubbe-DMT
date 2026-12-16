// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Komuta Merkezi (Faz 66): WebGL yokken paneller çalışır, ölçülmeyen değer "—", sağlık endeksi yalnız ölçülenden. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { resolveQuality, setQuality } from "@/lib/motion";
import { DashboardPage } from "./DashboardPage";
import { capTier, damp, pickTier, stepSpring } from "./hud/brainScene";
import { homeViewFrom } from "./map/ViewSwitch";

function mockApi(routes: Record<string, unknown>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const { pathname } = new URL(String(input), "http://pcc.test");
      if (pathname === "/api/auth/status")
        return Response.json({ mode: "desktop", version: "0.7.9", login_required: false, setup_done: true });
      const body = routes[pathname];
      if (body === undefined) return new Response(JSON.stringify({ detail: "yok" }), { status: 404, headers: { "Content-Type": "application/json" } });
      return Response.json(body);
    }),
  );
}

const PROJECT = {
  id: 7, slug: "ornek", name: "Örnek Site", status: "active", primary_domain: "ornek.test", description: null, server_ref: null,
  notes: null, created_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-01T00:00:00Z", local_repo_path: null, release_hidden: 0,
  hosts: [], connections: [], tags: [], repo_path: null, gsc_property: null,
};

const OVERVIEW = {
  rules_ran: true, projects_total: 1, pages_total: 0, blogs_total: 0, open_findings: 0, critical_findings: 0, high_findings: 0,
  pending_checks: 0, open_tasks: 0, strategy_setup: { active_assignments: 1, quick_setup_available: false, pending: [] },
};

const HEALTH_OK = {
  overall: "ok", online: true, checked: 0, broken_at: null,
  checks: [{ key: "db", label_tr: "Veritabanı", status: "ok", detail_tr: "" }],
};

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={["/?gorunum=beyin"]}>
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

describe("Komuta Merkezi", () => {
  it("WebGL yokken 3B yerine uyarı çıkar, paneller gerçek veriyle dolar", async () => {
    mockApi({
      "/api/projects": [PROJECT],
      "/api/health": {
        overall: "warning", online: true, checked: 0, broken_at: null,
        checks: [
          { key: "db", label_tr: "Veritabanı", status: "ok", detail_tr: "" },
          { key: "disk", label_tr: "Disk", status: "warning", detail_tr: "Az yer" },
          { key: "gsc", label_tr: "GSC", status: "not_configured", detail_tr: "" },
        ],
      },
    });
    renderPage();
    expect(await screen.findByText(tr.hud.noGpu)).toBeTruthy();
    // Proje ağı listesinde proje var ve projesine bağlanır.
    const link = await screen.findByRole("link", { name: /Örnek Site/ });
    expect(link.getAttribute("href")).toBe("/projeler/7");
    // Ayarlanmamış kontrol orana girmez: 1/2 → %50, "DİKKAT".
    expect(await screen.findByText("50%")).toBeTruthy();
    expect(screen.getByText(tr.hud.levels.warn)).toBeTruthy();
    expect(screen.getByText(tr.hud.healthUnmeasured(1))).toBeTruthy();
    // Tarama ölçülmediyse yayındaki sayfa "—" (sıfır değil).
    const telemetry = screen.getByRole("region", { name: tr.hud.ops.title });
    const pagesRow = within(telemetry).getByText(tr.hud.rows.pages).closest("li") as HTMLElement;
    expect(within(pagesRow).getByText(tr.common.dash)).toBeTruthy();
    // Erişilebilirlik ölçülmediyse site rozeti yeşil değil "ölçülmedi".
    const pill = await screen.findByText(tr.hud.ops.pillSitesNone);
    expect(pill.closest("a")?.hasAttribute("data-tone")).toBe(false);
    // Sahne kurulmadı: yakınlaştırma, duraklatma ve sürükleme ipucu işe yaramaz, gösterilmez.
    expect(screen.queryByRole("button", { name: tr.hud.zoomIn })).toBeNull();
    expect(screen.queryByText(tr.hud.pause)).toBeNull();
    expect(screen.queryByText(tr.hud.dragHint)).toBeNull();
  });

  it("tüm durumlar gelince yeşil 'bekleyen iş yok'; gsc-panel kaynağı yoksa eski kopya uyarısı çıkmaz", async () => {
    mockApi({
      "/api/projects": [PROJECT],
      "/api/dashboard/overview": OVERVIEW,
      "/api/jobs/counts": {},
      "/api/alerts": [],
      "/api/health": HEALTH_OK,
      // Yedek listesi okunamasa da (sunucuda düzenleyiciye 403) yeşil durum engellenmez.
      "/api/legacy/gsc": { source_path: "C:/yok/gsc.db", source_exists: false, latest: null, snapshot_count: 0, history_rows: 0 },
    });
    renderPage();
    expect(await screen.findByText(tr.dashboard.todoEmpty)).toBeTruthy();
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(screen.queryByText(tr.dashboard.todo.noLegacy)).toBeNull();
    expect(screen.queryByText(tr.dashboard.todoUnknown)).toBeNull();
  });

  it("durumlardan biri okunamazsa yeşil durum yerine 'okunamadı'; gsc-panel varsa kopya uyarısı çıkar", async () => {
    mockApi({
      "/api/projects": [PROJECT],
      "/api/dashboard/overview": OVERVIEW,
      "/api/jobs/counts": {},
      "/api/alerts": [],
      // /api/health ve /api/notifications yok: 404 → hata.
      "/api/legacy/gsc": { source_path: "C:/gsc.db", source_exists: true, latest: null, snapshot_count: 0, history_rows: 0 },
    });
    renderPage();
    expect(await screen.findByText(tr.dashboard.todo.noLegacy)).toBeTruthy();
    expect(await screen.findByText(tr.dashboard.todoUnknown)).toBeTruthy();
    expect(screen.queryByText(tr.dashboard.todoEmpty)).toBeNull();
    expect(await screen.findByText(tr.hud.eventsFailed)).toBeTruthy();
    expect(screen.queryByText(tr.hud.eventsEmpty)).toBeNull();
  });

  it("proje listesi okunamazsa proje ağı sonsuza dek 'yükleniyor' demez", async () => {
    mockApi({});
    renderPage();
    expect(await screen.findByText(tr.hud.networkFailed)).toBeTruthy();
  });

  it("proje ağının tıklama sütunu tek trafik isteğinden gelir (proje başına eski kopya isteği yok)", async () => {
    mockApi({
      "/api/projects": [PROJECT, { ...PROJECT, id: 8, slug: "ikinci", name: "İkinci Site", primary_domain: "ikinci.test" }],
      "/api/gsc/panel": { engine: "all", engines: ["google"], empty: false, site_count: 1, sites: [{ project_id: 7, current: { clicks: 1234 } }] },
    });
    renderPage();
    const link = await screen.findByRole("link", { name: /Örnek Site/ });
    expect(await within(link).findByText("1.234")).toBeTruthy();
    // Trafik verisi olmayan proje "—" (sıfır değil).
    const other = screen.getByRole("link", { name: /İkinci Site/ });
    expect(within(other).getAllByText(tr.common.dash).length).toBeGreaterThan(0);
    const calls = vi.mocked(fetch).mock.calls.map(([u]) => String(u));
    expect(calls.some((u) => u.includes("gsc-legacy"))).toBe(false);
    expect(calls.filter((u) => u.includes("/api/gsc/panel")).length).toBe(1);
  });

  it("canlı operasyon: site, Coolify, deploy ve commitler gerçek veriden", async () => {
    mockApi({
      "/api/projects": [PROJECT],
      "/api/uptime": {
        summary: [
          { project_id: 7, name: "Örnek Site", checks: 10, ok: 10, avg_ms: 120, last_at: "2026-11-07T09:00:00Z", uptime: 1,
            last: { status: 200, ok: 1, elapsed_ms: 120, error: null } },
          { project_id: 8, name: "Kapalı Site", checks: 10, ok: 6, avg_ms: 300, last_at: "2026-11-07T09:00:00Z", uptime: 0.6,
            last: { status: null, ok: 0, elapsed_ms: null, error: "zaman aşımı" } },
        ],
        series: [], tls: [],
      },
      "/api/coolify/overview": {
        servers: [{ id: 1, name: "hetzner", base_url: "https://c.test", enabled: true, insecure: false, version: "4",
          last_ok_at: null, last_error: "401", app_count: 2 }],
        apps: [],
      },
      "/api/git/recent": {
        watching: true, repos: 1,
        commits: [{ project_id: 7, project_name: "Örnek Site", sha: "a".repeat(40), committed_at: "2026-11-07T08:00:00Z",
          detected_at: "2026-11-07T08:05:00Z", author: "Ali", subject: "Umre sayfası düzeltildi", pusher_login: null,
          username: null, user_display: null }],
      },
    });
    renderPage();
    const sites = await screen.findByText(tr.hud.ops.pillSites(1, 2));
    expect(sites.closest("a")?.getAttribute("data-tone")).toBe("bad");
    expect(await screen.findByText(tr.hud.ops.sitesDown("Kapalı Site"))).toBeTruthy();
    const coolify = await screen.findByText(tr.hud.ops.pillCoolify(0, 1));
    expect(coolify.closest("a")?.getAttribute("data-tone")).toBe("bad");
    expect(await screen.findByText("Umre sayfası düzeltildi")).toBeTruthy();
  });
});

describe("panel aç/kapat ve boyut", () => {
  it("panel kapanınca gövdesi çizilmez, seçim saklanır ve yeniden açılır", async () => {
    mockApi({
      "/api/projects": [PROJECT],
      "/api/dashboard/overview": OVERVIEW,
      "/api/jobs/counts": {},
      "/api/alerts": [],
      "/api/health": HEALTH_OK,
    });
    renderPage();
    expect(await screen.findByText(tr.dashboard.todoEmpty)).toBeTruthy();
    const label = tr.hud.dock.bottomLabel;
    act(() => screen.getByRole("button", { name: tr.hud.dock.collapse(label) }).click());
    expect(screen.queryByText(tr.dashboard.todoEmpty)).toBeNull();
    expect(JSON.parse(window.localStorage.getItem("pcc.anasayfa.paneller") ?? "{}").bottom.open).toBe(false);
    act(() => screen.getByRole("button", { name: tr.hud.dock.expand(label) }).click());
    expect(screen.getByText(tr.dashboard.todoEmpty)).toBeTruthy();
    // Açık her panelin klavyeyle kullanılabilen boyutlandırma tutamağı var.
    expect(screen.getAllByRole("separator")).toHaveLength(3);
  });
});

describe("ana sayfa görünümü", () => {
  it("adres önce gelir, yoksa son seçim; Proje Haritası da harita görünümüdür (kabuk kaydırılabilir alan verir)", () => {
    expect(homeViewFrom("?gorunum=projeler")).toBe("projeler");
    expect(homeViewFrom("?gorunum=harita")).toBe("harita");
    expect(homeViewFrom("")).toBe("brifing");
    expect(homeViewFrom("?gorunum=brifing")).toBe("brifing");
    window.localStorage.setItem("pcc.anasayfa.gorunum", "projeler");
    expect(homeViewFrom("")).toBe("projeler");
    expect(homeViewFrom("?gorunum=bozuk")).toBe("projeler");
    expect(homeViewFrom("?gorunum=beyin")).toBe("beyin");
  });
});

describe("hareket tercihi", () => {
  it("kullanıcı seçimi sistem ayarından önce gelir", () => {
    expect(resolveQuality(null, true)).toBe("performans");
    expect(resolveQuality(null, false)).toBe("yuksek");
    expect(resolveQuality("yuksek", true)).toBe("yuksek");
  });
  it("seçim bu bilgisayarda saklanır (eski anahtar da yazılır)", () => {
    setQuality("performans");
    expect(window.localStorage.getItem("pcc.animasyon")).toBe("performans");
    expect(window.localStorage.getItem("pcc.hareket")).toBe("azaltilmis");
  });
  it("Kapalı kalitede 3B sahne kurulmaz; GPU uyarısı yerine kapalı notu çıkar", async () => {
    setQuality("kapali");
    mockApi({ "/api/projects": [PROJECT] });
    renderPage();
    expect(await screen.findByText(tr.hud.sceneOff)).toBeTruthy();
    expect(screen.queryByText(tr.hud.noGpu)).toBeNull();
    expect(document.querySelector("canvas.hud-canvas")).toBeNull();
  });
});

describe("sahne matematiği", () => {
  it("damp kare hızından bağımsız: 60 ve 144 fps aynı sonuca varır", () => {
    let a = 0;
    let b = 0;
    for (let i = 0; i < 60; i++) a = damp(a, 1, 0.5, 1 / 60);
    for (let i = 0; i < 144; i++) b = damp(b, 1, 0.5, 1 / 144);
    expect(Math.abs(a - b)).toBeLessThan(1e-9);
  });
  it("yay hedefi aşmaz", () => {
    let s = { value: 0, velocity: 0 };
    for (let i = 0; i < 300; i++) {
      s = stepSpring(s, 1, 6, 1 / 60);
      expect(s.value).toBeLessThanOrEqual(1 + 1e-9);
    }
    expect(s.value).toBeGreaterThan(0.99);
  });
  it("animasyon kalitesi kademeyi sınırlar, yükseltmez", () => {
    expect(capTier("high", "medium")).toBe("medium");
    expect(capTier("high", "low")).toBe("low");
    expect(capTier("low", "medium")).toBe("low");
    expect(capTier("medium")).toBe("medium");
  });
  it("kalite kademesi çekirdek sayısı ve piksel yükünden", () => {
    expect(pickTier(2, 1920, 1080, 1)).toBe("low");
    expect(pickTier(4, 1920, 1080, 1)).toBe("medium");
    expect(pickTier(12, 3840, 2160, 1)).toBe("medium");
    expect(pickTier(12, 1920, 1080, 1)).toBe("high");
  });
});
