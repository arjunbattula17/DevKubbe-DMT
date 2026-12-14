// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik sayfası: sekme ve açık site adreste (?sekme=, ?site=); site ayrıntısı aynı sayfada açılır; okunmamış motor
 * "henüz okunmadı" gösterir (sıfır değil); okundu işareti yalnız görünen okunmamışlara konur (boş liste API'de
 * "hepsi" demektir, asla gönderilmez). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { TrafficEvent } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { gun } from "@/lib/format";
import { type ColPrefs, normalizeCols } from "./PerformanceTab";
import { agg, emptyOverview, indexOverview, indexSite, siteDetail, siteEngine, trafficOverview, trafficSite } from "./testData";
import { TrafficPage } from "./TrafficPage";

type Reply = { status: number; body?: unknown } | undefined;

/** İstekleri kaydeder; `routes` yol → yanıt gövdesi, `handler` yöntem ya da sorguya göre özel yanıt. */
function mockApi(routes: Record<string, unknown>, handler?: (url: URL, init?: RequestInit) => Reply) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(String(input), "http://pcc.test");
      if (url.pathname === "/api/auth/status")
        return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
      calls.push(`${init?.method ?? "GET"} ${url.pathname}${url.search}`);
      const res = handler?.(url, init) ?? (url.pathname in routes ? { status: 200, body: routes[url.pathname] } : { status: 404, body: { detail: "yok" } });
      return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status: res.status, headers: { "Content-Type": "application/json" } });
    }),
  );
  return calls;
}

function Where() {
  const l = useLocation();
  return <output data-testid="where">{`${l.pathname}${l.search}`}</output>;
}
const where = () => screen.getByTestId("where").textContent;

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            <TrafficPage />
            <Where />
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

const ALFA = trafficSite(1, "Alfa");
const BETA = trafficSite(2, "Beta", {
  current: agg(300, 6000),
  previous: agg(200, 5000),
  warnings: [{ level: "critical", code: "google:clicks_drop", engine: "google", text: "Tıklamalar %60 düştü" }],
});
const OVERVIEW = trafficOverview([ALFA, BETA]);
const now = new Date().toISOString();
const event = (id: number, extra: Partial<TrafficEvent> = {}): TrafficEvent => ({
  id,
  ts: now,
  project_id: 1,
  project_name: "Alfa",
  kind: "gsc.index_dropped",
  severity: "warning",
  title_tr: `Olay ${id}`,
  body_tr: null,
  read_at: null,
  engine: "google",
  imported: false,
  ...extra,
});

describe("Trafik", () => {
  it("Performans: son gün, KPI'lar ve site tablosu; satıra tıklayınca site ayrıntısı aynı sayfada açılır", async () => {
    mockApi({ "/api/gsc/panel": OVERVIEW, "/api/gsc/events": [], "/api/gsc/panel/2": siteDetail(BETA) });
    renderAt("/trafik");

    expect(await screen.findByText(`Son gün · ${gun("2026-10-14")}`)).toBeTruthy();
    expect(screen.getByText(/^2 site · /)).toBeTruthy();
    // Varsayılan sıra: dönem tıklaması (Beta 300 > Alfa 120); kritik uyarılı site "acil" sayılır.
    expect(screen.getAllByText(/^(Alfa|Beta)$/).map((e) => e.textContent)).toEqual(["Beta", "Alfa"]);
    expect(screen.getByText("1 / 2")).toBeTruthy();

    fireEvent.click(screen.getByText("Beta"));
    expect(where()).toBe("/trafik?site=2");
    expect(await screen.findByRole("heading", { name: "Beta" })).toBeTruthy();
    expect(screen.getByText("Tıklamalar %60 düştü")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Tüm siteler" }));
    expect(where()).toBe("/trafik");
  });

  it("Karşılaştırma > Portföy: değişimler Türkçe yüzde biçiminde (+%50; '+50%' ya da ham oran değil)", async () => {
    mockApi({ "/api/gsc/panel": OVERVIEW, "/api/gsc/events": [], "/api/gsc/panel/2": siteDetail(BETA) });
    renderAt("/trafik?site=2&bolum=karsilastirma");

    fireEvent.click(await screen.findByRole("radio", { name: "Portföy" }));
    // Beta tıklama 200 → 300 (+%50), Alfa 90 → 120 (+%33,3): ortanca +%41,7; gösterim ikisinde de +%20.
    expect(await screen.findByText("+%50")).toBeTruthy();
    expect(screen.getByText("portföy ortanca: +%41,7")).toBeTruthy();
    expect(screen.getByText("+%20")).toBeTruthy();
    expect(screen.getByText("portföy ortanca: +%20")).toBeTruthy();
  });

  it("Siteler tablosu: dizin 'X sayfada Y dizinde'; sütunlar ve sıralama tablonun üstünden seçilir ve saklanır", async () => {
    const alfa = trafficSite(1, "Alfa", { site_pages: { total: 1482, inspected: 1482, indexed: 1307, source: "pcc" } });
    mockApi({ "/api/gsc/panel": trafficOverview([alfa, BETA]), "/api/gsc/events": [] });
    renderAt("/trafik");

    // Google dizini: sitemap sayfalarının URL Denetimi sonucu, altında sayfa sayısı ve oranı.
    expect(await screen.findByText("1.307")).toBeTruthy();
    expect(screen.getByText("1.482 sitemap sayfasında · %88,2")).toBeTruthy();
    const headers = () => screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(headers()).toEqual(["Site", "Tıklama↓", "Gösterim", "TO", "Ort. pozisyon", "Eğilim", "İndekste", "Gösterim alan sayfa", "Sitemap", "Uyarılar"]);

    // Sütunlar: Gösterim gizlenir, İndekste bir öne alınır; tercih tarayıcıda saklanır.
    fireEvent.click(screen.getByRole("button", { name: "Sütunlar" }));
    const menu = screen.getByRole("dialog", { name: "Görünen sütunlar ve sırası" });
    expect(within(menu).queryByRole("checkbox", { name: "Site" })).toBeNull();
    fireEvent.click(within(menu).getByRole("checkbox", { name: "Gösterim" }));
    fireEvent.click(within(menu).getByRole("button", { name: "İndekste: öne al" }));
    expect(headers()).toEqual(["Site", "Tıklama↓", "TO", "Ort. pozisyon", "İndekste", "Eğilim", "Gösterim alan sayfa", "Sitemap", "Uyarılar"]);
    expect(JSON.parse(window.localStorage.getItem("pcc.trafik.sutunlar") ?? "{}")).toMatchObject({ hidden: ["impressions"] });
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();

    // Sıralama: üstteki seçimle site adına göre (ilk yön artan), yön düğmesiyle ters.
    const names = () => screen.getAllByText(/^(Alfa|Beta)$/).map((e) => e.textContent);
    expect(names()).toEqual(["Beta", "Alfa"]);
    fireEvent.change(screen.getByRole("combobox", { name: "Sıralama sütunu" }), { target: { value: "site" } });
    expect(names()).toEqual(["Alfa", "Beta"]);
    expect(headers()[0]).toBe("Site↑");
    fireEvent.click(screen.getByRole("button", { name: "Artan" }));
    expect(names()).toEqual(["Beta", "Alfa"]);
    expect(screen.getByRole("button", { name: "Azalan" })).toBeTruthy();
    expect(JSON.parse(window.localStorage.getItem("pcc.trafik.sira") ?? "{}")).toEqual({ key: "site", dir: -1 });

    // "Varsayılana dön" bütün sütunları eski sırasıyla geri getirir.
    fireEvent.click(screen.getByRole("button", { name: "Sütunlar" }));
    fireEvent.click(screen.getByRole("button", { name: "Varsayılana dön" }));
    expect(headers()).toEqual(["Site↓", "Tıklama", "Gösterim", "TO", "Ort. pozisyon", "Eğilim", "İndekste", "Gösterim alan sayfa", "Sitemap", "Uyarılar"]);
  });

  it("Site ayrıntısı: Dizin sekmesinden açılır; okunmamış motorun dizin sayısı sıfır değil 'henüz okunmadı'", async () => {
    const site = trafficSite(1, "Alfa", {
      engines: { google: siteEngine("sc-domain:alfa.com"), bing: siteEngine("https://alfa.com/", { current: agg(10, 200, null), previous: agg(8, 150, null) }) },
    });
    const detail = siteDetail(site, {
      site_ids: { google: "sc-domain:alfa.com", bing: "https://alfa.com/" },
      engine_index: { google: { engine: "google" }, bing: { engine: "bing" } },
    });
    const calls = mockApi({ "/api/gsc/panel": OVERVIEW, "/api/gsc/events": [], "/api/gsc/panel/1": detail });
    renderAt("/trafik?sekme=dizin&site=1");

    expect(await screen.findByRole("heading", { name: "Alfa" })).toBeTruthy();
    expect(calls).toContain("GET /api/gsc/panel/1?days=28&engine=all");
    const bing = screen.getByText("Bing dizini").closest("div") ?? document.body;
    expect(within(bing).getByText("henüz okunmadı")).toBeTruthy();
    expect(within(bing).getByText("Dizin sayısı henüz alınmadı; bir sonraki senkronda okunur.")).toBeTruthy();
    expect(within(bing).queryByText("0")).toBeNull();
  });

  it("Site ayrıntısı > Dizin (Faz 55): üç dizin sayısı yan yana, kapsamıyla ve tarihiyle; ölçülmeyen küme sıfır değil", async () => {
    const at = "2026-10-14T08:00:00Z";
    const site = trafficSite(1, "Alfa", {
      site_pages: { total: 6055, inspected: 6000, indexed: 3323, unknown: 100, last_inspected_at: at, source: "pcc" },
    });
    const detail = siteDetail(site, {
      index: {
        summary: { total: 7000, inspected: 6900, indexed: 3500, added7: 0, dropped7: 0, unknown: 150, last_inspected_at: at },
        distribution: [],
        not_indexed: [],
        history: [],
        report: null,
        daily_limit: 2000,
        today_inspected: 0,
        last_inspected_at: at,
      },
    });
    mockApi({ "/api/gsc/panel": trafficOverview([site]), "/api/gsc/events": [], "/api/gsc/panel/1": detail });
    renderAt("/trafik?sekme=dizin&site=1");

    const box = async (label: string) => (await screen.findByText(label)).closest("section") as HTMLElement;
    const official = await box("Sitemap'teki sayfalar · URL Denetimi");
    expect(within(official).getByText("resmî")).toBeTruthy();
    expect(within(official).getByText("3.323")).toBeTruthy();
    expect(within(official).getByText("2.577")).toBeTruthy(); // 6.000 denetlenen − 3.323 dizinde − 100 Google bilmiyor
    expect(within(official).getByText("Google bilmiyor: 100 · Denetlenmedi: 55 · toplam 6.055")).toBeTruthy();
    expect(within(official).getByText(/^son denetim: /)).toBeTruthy();

    const known = await box("Bilinen tüm adresler (sitemap + trafik) · URL Denetimi");
    expect(within(known).getByText("3.500")).toBeTruthy();
    expect(within(known).getByText("3.250")).toBeTruthy();

    // Search Console raporu hiç okunmadı: "0" değil "henüz ölçülmedi" (kural 6).
    const report = await box("Search Console raporu · Google'ın bildiği tüm adresler");
    expect(within(report).getByText("Henüz ölçülmedi.")).toBeTruthy();
    expect(within(report).queryByText("0")).toBeNull();
    expect(screen.getByText(/^Neden farklı\?/)).toBeTruthy();
  });

  it("Dizin sekmesi (Faz 55): Google'ın üç sütunu ayrı başlıklı; resmî sitemap sayısı ve özet kutuları", async () => {
    const at = "2026-10-14T08:00:00Z";
    const alfa = indexSite(1, "Alfa", {
      site_pages: { total: 80, inspected: 80, indexed: 70, unknown: 2, last_inspected_at: at, source: "pcc" },
      last_inspected_at: at,
    });
    mockApi({
      "/api/gsc/panel": OVERVIEW,
      "/api/gsc/events": [],
      "/api/gsc/index": indexOverview([alfa], {
        sitemap_totals: { total: 80, inspected: 80, indexed: 70, unknown: 2, sites: 1, last_inspected_at: at },
      }),
    });
    renderAt("/trafik?sekme=dizin");

    expect(await screen.findByText("Sitemap · URL Denetimi (resmî)")).toBeTruthy();
    expect(screen.getByText("Bilinen adresler · URL Denetimi")).toBeTruthy();
    expect(screen.getAllByText("Search Console raporu").length).toBeGreaterThan(0);
    expect(screen.getByText("8 dizinde değil · 80 içinde")).toBeTruthy(); // 80 − 70 − 2
    expect(screen.getByText("10 dizinde değil · 100 içinde")).toBeTruthy(); // bilinen adresler
    const official = screen.getByText("Sitemap'teki sayfalar · URL Denetimi").closest("section") as HTMLElement;
    expect(within(official).getByText("70")).toBeTruthy();
  });

  it("Bildirimler: okundu düğmesi yalnız görünen okunmamışları gönderir; hepsi okununca düğme kalkar", async () => {
    let events = [event(5), event(6, { read_at: "2026-10-15T10:00:00Z" }), event(7, { project_id: null, project_name: null, kind: "sitemaps.health", engine: null })];
    const posts: unknown[] = [];
    mockApi({ "/api/gsc/panel": OVERVIEW }, (url, init) => {
      if (url.pathname === "/api/notifications/read" && init?.method === "POST") {
        posts.push(JSON.parse(String(init.body)));
        events = events.map((e) => ({ ...e, read_at: e.read_at ?? now }));
        return { status: 200, body: { marked: 2, unread: 0 } };
      }
      if (url.pathname === "/api/gsc/events") return { status: 200, body: events };
      return undefined;
    });
    renderAt("/trafik?sekme=bildirimler");

    const tab = await screen.findByRole("tab", { name: /Bildirimler/ });
    await waitFor(() => expect(within(tab).getByText("2")).toBeTruthy());
    fireEvent.click(await screen.findByRole("button", { name: "Görünen okunmamışları okundu say (2)" }));
    await waitFor(() => expect(posts).toEqual([{ ids: [5, 7] }]));
    await waitFor(() => expect(screen.queryByRole("button", { name: /okundu say/ })).toBeNull());
    expect(posts).toHaveLength(1);

    // Site adı sitenin Performans ayrıntısını açar.
    fireEvent.click(screen.getAllByRole("button", { name: "Alfa" })[0] as HTMLElement);
    expect(where()).toBe("/trafik?site=1");
  });

  it("Sekme adreste tutulur: ?sekme=dizin Dizin'i açar; sekme değişince adres güncellenir", async () => {
    mockApi({
      "/api/gsc/panel": OVERVIEW,
      "/api/gsc/events": [],
      "/api/gsc/index": indexOverview([indexSite(1, "Alfa")]),
      "/api/gsc/arrivals": { items: [], checked_at: { google: null, bing: null, yandex: null }, wait_hours: 12 },
    });
    renderAt("/trafik?sekme=dizin");

    expect(await screen.findByText("Dizin özeti")).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Dizin" }).getAttribute("aria-selected")).toBe("true");
    // Dönem seçimi Dizin sekmesini etkilemez; gösterilmez.
    expect(screen.queryByRole("radiogroup", { name: "Dönem" })).toBeNull();

    fireEvent.click(screen.getByRole("tab", { name: "Veri gelişi" }));
    expect(where()).toBe("/trafik?sekme=veri-gelisi");
    expect(await screen.findByText(/^Henüz kayıt yok/)).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Performans" }));
    expect(where()).toBe("/trafik");
  });

  it("Genel bakış 'Dikkat' şeridi: istek hata verince 'dikkat gerektiren bir şey yok' demez; ölçüm gelince der (kural 6)", async () => {
    mockApi({ "/api/gsc/panel": OVERVIEW, "/api/gsc/events": [], "/api/gsc/panel/2": siteDetail(BETA) });
    renderAt("/trafik?site=2");
    expect(await screen.findByText("Son deploy —")).toBeTruthy();
    expect(screen.queryByText("Dikkat gerektiren bir şey yok.")).toBeNull();
    expect(screen.queryByText("Deploy kaydı yok")).toBeNull();
    cleanup();

    mockApi({
      "/api/gsc/panel": OVERVIEW,
      "/api/gsc/events": [],
      "/api/gsc/panel/2": siteDetail(BETA),
      "/api/gsc/panel/2/issues": { empty: true, rows: [], counts: { critical: 0, warning: 0, info: 0 } },
      "/api/projects/2/gsc/opportunities": [],
      "/api/gsc/panel/2/timeline": { commits: [], page_change_counts: {}, notifications: [], deploy_impact: [] },
    });
    renderAt("/trafik?site=2");
    expect(await screen.findByText("Dikkat gerektiren bir şey yok.")).toBeTruthy();
    expect(screen.getByText("Deploy kaydı yok")).toBeTruthy();
  });

  it("Hiçbir siteye motor bağlı değilse Bağlantılar'a yönlendirir", async () => {
    mockApi({ "/api/gsc/panel": emptyOverview(0), "/api/gsc/events": [] });
    renderAt("/trafik");

    expect(await screen.findByText("Hiçbir projeye Search Console mülkü ya da Bing/Yandex sitesi bağlı değil.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Bağlantılara git" }));
    expect(where()).toBe("/indeksleme?tab=connections");
  });

  it("Verileri yenile: işler kuyruğa alınır; zaten kuyruktaysa ikinci kez eklenmediği söylenir", async () => {
    const calls = mockApi({ "/api/gsc/panel": OVERVIEW, "/api/gsc/events": [] }, (url, init) =>
      url.pathname === "/api/gsc/refresh" && init?.method === "POST"
        ? {
            status: 202,
            body: {
              jobs: [
                { kind: "gsc.sync_all", job_id: 7, created: true },
                { kind: "indexing.engine_sync", job_id: 8, created: false },
              ],
              queued: 1,
            },
          }
        : undefined,
    );
    renderAt("/trafik");

    fireEvent.click(await screen.findByRole("button", { name: "Verileri yenile" }));
    expect(await screen.findByText("Search Console senkronu")).toBeTruthy();
    expect(screen.getByText("Bing/Yandex eşitlemesi")).toBeTruthy();
    expect(screen.getAllByText("Zaten kuyrukta; ikinci kez eklenmedi.")).toHaveLength(1);
    expect(calls.filter((c) => c === "POST /api/gsc/refresh")).toHaveLength(1);
  });
});

describe("Sütun tercihi", () => {
  it("bilinmeyen sütun atılır, yeni sütun sona eklenir; Site hep ilk ve görünür", () => {
    const stored = { order: ["warnings", "eski", "site", "clicks"], hidden: ["site", "clicks", "eski"] } as unknown as ColPrefs;
    expect(normalizeCols(stored)).toEqual({
      order: ["site", "warnings", "clicks", "share", "impressions", "ctr", "position", "trend", "index", "pages", "sitemap"],
      hidden: ["clicks"],
    });
  });
});
