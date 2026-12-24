// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { IndexingStatus, Me } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { AuthContext, type AuthInfo } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { connectionProblems, ConnectionsTab } from "./ConnectionsTab";
import { IndexingPage } from "./IndexingPage";
import { resolveIndexingTab } from "./tabs";

type Res = { status: number; body?: unknown } | undefined;
type Handler = (url: URL, init: RequestInit) => Res;

function mockApi(handler: Handler) {
  const fn = vi.fn(async (input: string, init: RequestInit = {}) => {
    const url = new URL(String(input), "http://pcc.test");
    if (url.pathname === "/api/auth/status")
      return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
    const res = handler(url, init) ?? { status: 404, body: { detail: "yok" } };
    return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status: res.status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

/** Adres çubuğu: sekme/site değişikliği ve eski sekme adının çevrilmesi buradan okunur. */
function Where() {
  const loc = useLocation();
  return <output data-testid="where">{`${loc.pathname}${loc.search}`}</output>;
}

function renderUi(node: ReactNode, path = "/indeksleme") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            {node}
            <Where />
          </MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

const where = () => screen.getByTestId("where").textContent ?? "";
const selectedTab = () => screen.getAllByRole("tab").find((x) => x.getAttribute("aria-selected") === "true")?.textContent ?? "";

beforeAll(() => {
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

const SITE = (engine: "google" | "bing") => ({ engine, site: "ornek.com", project_id: 1, last_sync_at: null, last_error: null });
const QUOTA = {
  google: {
    pacific_date: "2026-10-15", limit: 10, pcc_used: 1, gsc_panel_used: 6, remaining: 3, gsc_panel_copy_at: "2026-10-15T08:00:00Z",
    kota_at: null, history: [],
    next_attempt: { kind: "send", at: null, check_at: "2026-10-15T08:30:00Z", day_start_at: "2026-10-16T07:00:00Z" },
  },
  engines: [],
};

const STATUS = {
  google: { client_configured: true, connected: true, email: "kisi@ornek.com", scope: "https://www.googleapis.com/auth/webmasters", can_submit_sitemaps: true, login: { state: "idle" } },
  chrome: { port: 9333, profile_dir: "C:/veri/chrome", profile_exists: true, chrome_found: true, running: false, login: true, login_checked_at: null, server_mode: false },
  bing: { keys: [{ label: "bing:1", source: "gsc-panel", sites: 4 }] },
  yandex: { connected: false, user_id: null, source: null, tested_with_real_api: false },
  gsc_panel: { dir: "C:/gsc-panel/veri", client_secret: true, bing: true, yandex: false },
  sites: [],
  quota: QUOTA,
};

const BATCH = {
  id: 5, engine: "google", engine_tr: "Google", project_id: 1, project_name: "Örnek", status: "pending_approval", status_tr: "Onay bekliyor",
  created_at: "2026-10-15T09:00:00Z", created_by: "kullanici", decided_at: null, decided_by: null, note_tr: null, job_id: null,
  started_at: null, finished_at: null, url_count: 2, sent_count: 0, target: 3, summary: { warnings: ["Örnek: 4 sitemap adresi hiç denetlenmedi (önce 'Denetle')"] },
  error_tr: null,
  items: [
    { id: 1, batch_id: 5, project_id: 1, project_name: "Örnek", site: "sc-domain:ornek.com", url: "https://ornek.com/yeni", position: 0, reason_tr: "Keşfedildi - şu anda dizine eklenmemiş", result: null, result_tr: null, message: null, at: null },
  ],
};

const PROJECTS = [{ id: 1, name: "Örnek", gsc_property: "sc-domain:ornek.com" }, { id: 2, name: "İkinci", gsc_property: null }];
const IDLE = { active: [], recent: [], online: true, server_time: "2026-10-15T10:00:00Z" };
const NO_ACTIONS = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };

/** Site ayrıntısı (Dizin Durumu): resmî küme 30 sayfa, 28 denetlendi, 25 dizinde, 1'ini Google bilmiyor. */
const PROJECT_OV = {
  project_id: 1, property: "sc-domain:ornek.com", own_sitemaps: [], engine_sitemaps: [], engine_sites: [],
  engine_stats: { google: null, bing: { date: "2026-10-14", in_index: 77, excluded: null, extra: {} }, yandex: null },
  inspection: {
    total: 50, indexed: 40, not_indexed: 10, inspected: 50, sitemap_pages: 30, sitemap_never_inspected: 2, breakdown: [],
    sitemap: { total: 30, inspected: 28, indexed: 25, unknown: 1, last_inspected_at: "2026-10-15T08:00:00Z", source: "pcc" },
    last_inspected_at: "2026-10-15T08:00:00Z",
  },
};

const job = (over: Record<string, unknown>) => ({
  id: 1, kind: "crawl.sitemaps", title_tr: "Sitemap'leri yeniden oku", project_id: null, status: "queued", attempts: 0, max_attempts: 3,
  progress: null, progress_text: null, error: null, created_at: "2026-10-15T09:59:00Z", started_at: null, finished_at: null,
  run_after: "2026-10-15T09:59:00Z", priority: 50, resource_key: "crawl", resource_tr: "site tarayıcısı", project_name: null,
  summary_tr: null, hint_tr: null, wait: null, ...over,
});

const WAIT = {
  position: 2, ahead: 1, reason_tr: "Aynı kaynağı (site tarayıcısı) kullanan iş sürüyor: Blog sayfa kontrolü (Örnek) · önünde 1 iş var",
  blockers: [{ id: 3, kind: "crawl.pages", title_tr: "Blog sayfa kontrolü", status: "running", project_name: "Örnek", progress: 0.4, progress_text: "40/100 sayfa" }],
};

/** Her testte ortak uç noktalar; testin kendi yanıtı önce denenir. */
function base(url: URL): Res {
  if (url.pathname === "/api/indexing/status") return { status: 200, body: STATUS };
  if (url.pathname === "/api/indexing/quota") return { status: 200, body: QUOTA };
  if (url.pathname === "/api/indexing/activity") return { status: 200, body: IDLE };
  if (url.pathname === "/api/indexing/sites") return { status: 200, body: [] };
  if (url.pathname === "/api/indexing/batches") return { status: 200, body: [] };
  if (url.pathname === "/api/indexing/sitemaps/overview") return { status: 200, body: { projects: [], totals: NO_ACTIONS } };
  if (url.pathname === "/api/indexing/sitemaps/runs") return { status: 200, body: [] };
  if (url.pathname === "/api/projects") return { status: 200, body: PROJECTS };
  if (url.pathname === "/api/projects/1/indexing") return { status: 200, body: PROJECT_OV };
  if (url.pathname === "/api/projects/1/indexing/inspections") return { status: 200, body: [] };
  if (url.pathname.endsWith("/logs")) return { status: 200, body: [] };
  return undefined;
}

describe("sekme adları", () => {
  it("yeni sekmeler olduğu gibi; eski adlar yeni karşılığına, tanınmayan ilk sekmeye", () => {
    expect(resolveIndexingTab("sitemaps")).toEqual({ tab: "sitemaps", legacy: false });
    expect(resolveIndexingTab("overview")).toEqual({ tab: "index", legacy: true });
    expect(resolveIndexingTab("inspection")).toEqual({ tab: "index", legacy: true });
    expect(resolveIndexingTab("history")).toEqual({ tab: "requests", legacy: true });
    expect(resolveIndexingTab("yok")).toEqual({ tab: "index", legacy: false });
    expect(resolveIndexingTab(null)).toEqual({ tab: "index", legacy: false });
  });
});

describe("indeksleme sayfası", () => {
  it("sekmeler kullanıcının soru sırasında: Dizin Durumu, Dizine Ekleme, Sitemap'ler, Bağlantılar", async () => {
    mockApi((url) => base(url));
    renderUi(<IndexingPage />);
    await screen.findByText("Siteler");
    expect(screen.getAllByRole("tab").map((x) => x.textContent)).toEqual(["Dizin Durumu", "Dizine Ekleme", "Sitemap'ler", "Bağlantılar"]);
    expect(selectedTab()).toBe("Dizin Durumu");
  });

  it("Bağlantılar: özet, bağlantılar ve paylaşılan Google hakkı; gizli değer istemez", async () => {
    mockApi((url) => base(url));
    renderUi(<IndexingPage />, "/indeksleme?tab=connections");
    expect(await screen.findByText("Bağlı: kisi@ornek.com")).toBeTruthy();
    // Google, Chrome ve Bing çalışıyor; Yandex bağlı değil ama isteğe bağlı (sorun sayılmaz).
    expect(screen.getByText("3 / 4")).toBeTruthy();
    expect(screen.getByText("Gerekli bağlantılar hazır (Yandex isteğe bağlı)")).toBeTruthy();
    expect(screen.queryByTestId("connection-banner")).toBeNull();
    expect(screen.getByText("bing:1 · 4 site · gsc-panel")).toBeTruthy();
    expect(screen.getByText("Yandex belirteci yok")).toBeTruthy();
    expect(screen.getByText("Bulunan dosyalar: client_secret.json, bing.json")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Dizine Ekleme" }));
    expect(await screen.findByText("DevKubbe 1 · gsc-panel 6")).toBeTruthy();
    expect(screen.getByText("3 / 10")).toBeTruthy();
    expect(await screen.findByText("Henüz parti yok.")).toBeTruthy();
  });

  it("bağlantı sorunu her sekmede tek satırda; düğme Bağlantılar'a götürür", async () => {
    // Daha önce çalışmış bağlantı: bu motorlardan okunmuş site kayıtları duruyor.
    const broken = { ...STATUS, google: { ...STATUS.google, connected: false, email: null }, bing: { keys: [] }, sites: [SITE("google"), SITE("bing")] };
    mockApi((url) => (url.pathname === "/api/indexing/status" ? { status: 200, body: broken } : base(url)));
    renderUi(<IndexingPage />, "/indeksleme?tab=sitemaps");
    const banner = await screen.findByTestId("connection-banner");
    expect(banner.textContent).toContain("Google bağlı değil · Bing anahtarı yok");
    expect(within(screen.getByRole("tab", { name: /Bağlantılar/ })).getByText("2")).toBeTruthy();
    fireEvent.click(within(banner).getByRole("button", { name: "Bağlantılara git" }));
    await waitFor(() => expect(selectedTab()).toContain("Bağlantılar"));
    expect(screen.queryByTestId("connection-banner")).toBeNull();
  });

  it("hiç kurulmamış bağlantı sorun sayılmaz: uyarı ve rozet yok, özette 'Bağlı değil' yazar", async () => {
    const empty = { ...STATUS, google: { ...STATUS.google, client_configured: false, connected: false, email: null }, bing: { keys: [] }, sites: [] };
    mockApi((url) => (url.pathname === "/api/indexing/status" ? { status: 200, body: empty } : base(url)));
    renderUi(<IndexingPage />, "/indeksleme?tab=connections");
    expect(await screen.findByText("Bağlı değil: Google (Search Console), Bing Webmaster")).toBeTruthy();
    expect(screen.queryByTestId("connection-banner")).toBeNull();
    expect(within(screen.getByRole("tab", { name: /Bağlantılar/ })).queryByText("2")).toBeNull();
    expect(connectionProblems(empty as never)).toEqual([]);
  });

  it("kurulup bozulan bağlantı sorundur: istemcisi giden Google, anahtarı giden Bing, yetkisi eksik Google, kapanan Chrome girişi", () => {
    const p = tr.indexing.connections.problems;
    const st = (over: object) => ({ ...STATUS, ...over }) as never;
    const off = { ...STATUS.google, connected: false, email: null };
    expect(connectionProblems(st({ google: { ...off, client_configured: false }, sites: [SITE("google")] }))).toEqual([p.googleNoClient]);
    expect(connectionProblems(st({ google: off, sites: [SITE("google")] }))).toEqual([p.google]);
    expect(connectionProblems(st({ google: off, sites: [SITE("bing")] }))).toEqual([]);
    expect(connectionProblems(st({ bing: { keys: [] }, sites: [SITE("bing")] }))).toEqual([p.bing]);
    expect(connectionProblems(st({ google: { ...STATUS.google, connected: true, client_configured: true, can_submit_sitemaps: false } }))).toEqual([p.googleReadOnly]);
    expect(connectionProblems(st({ chrome: { ...STATUS.chrome, login: false } }))).toEqual([p.chrome]);
  });

  it("parti penceresi: hazırlanınca parti açılır, onay çekirdeğe gider ve iş Etkinlik'te vurgulanır", async () => {
    let approved = false;
    const fetchMock = mockApi((url, init) => {
      if (url.pathname === "/api/indexing/batches" && init.method === "POST") return { status: 200, body: BATCH };
      if (url.pathname === "/api/indexing/batches") return { status: 200, body: [BATCH] };
      if (url.pathname === "/api/indexing/batches/5") return { status: 200, body: BATCH };
      if (url.pathname === "/api/indexing/batches/5/decide") {
        approved = true;
        return { status: 200, body: { ...BATCH, status: "approved", status_tr: "Onaylandı (sırada)", job_id: 9 } };
      }
      if (url.pathname === "/api/indexing/activity" && approved)
        return { status: 200, body: { ...IDLE, active: [job({ id: 9, kind: "indexing.send", title_tr: "Dizine ekleme gönderimi", project_id: 1, project_name: "Örnek", resource_key: "indexing-send", wait: { position: 1, ahead: 0, reason_tr: "Boş işçi bekleniyor; birazdan başlayacak", blockers: [] } })] } };
      return base(url);
    });
    renderUi(<IndexingPage />, "/indeksleme?tab=requests");
    // Onay bekleyen parti: özet kartında ve sekme rozetinde.
    expect(await screen.findByTestId("batch-row-5")).toBeTruthy();
    expect(screen.getByText("Partiye tıklayıp onaylayın ya da reddedin")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Parti hazırla" }));
    fireEvent.click(screen.getByText("Aday listesi hazırla"));
    expect(await screen.findByText("Parti #5 · Google")).toBeTruthy();
    expect(screen.getByText(/en çok 3 adres gönderilir/)).toBeTruthy();
    expect(screen.getByText("https://ornek.com/yeni")).toBeTruthy();
    fireEvent.click(screen.getByText("Onayla ve gönder"));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/api/indexing/batches/5/decide"));
      expect(call).toBeTruthy();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ approve: true });
    });
    const prepareCall = fetchMock.mock.calls.find(([u, i]) => String(u).endsWith("/api/indexing/batches") && i?.method === "POST");
    expect(JSON.parse(String(prepareCall?.[1]?.body))).toEqual({ engine: "google", project_ids: null, limit: null });
    const item = await screen.findByTestId("activity-job-9");
    expect(item.textContent).toContain("Yeni başlatıldı");
    expect(item.textContent).toContain("Boş işçi bekleniyor");
  });

  it("partiye tıklayınca ayrıntı penceresi açılır", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/indexing/batches") return { status: 200, body: [BATCH] };
      if (url.pathname === "/api/indexing/batches/5") return { status: 200, body: BATCH };
      return base(url);
    });
    renderUi(<IndexingPage />, "/indeksleme?tab=requests");
    fireEvent.click(await screen.findByTestId("batch-row-5"));
    expect(await screen.findByText("Parti #5 · Google")).toBeTruthy();
    expect(screen.getByText("Örnek: 4 sitemap adresi hiç denetlenmedi (önce 'Denetle')")).toBeTruthy();
  });

  it("Bing partisi site seçilmeden hazırlanamaz; neden yazılır", async () => {
    mockApi((url) => base(url));
    renderUi(<IndexingPage />, "/indeksleme?tab=requests");
    fireEvent.click(await screen.findByRole("button", { name: "Parti hazırla" }));
    fireEvent.change(screen.getByLabelText("Motor"), { target: { value: "bing" } });
    expect(screen.getByText("Önce bir site seçin.")).toBeTruthy();
    expect((screen.getByText("Aday listesi hazırla").closest("button") as HTMLButtonElement).disabled).toBe(true);
  });

  it("Dizin Durumu: özet, en çok dizinde olmayan site üstte; satıra tıklayınca site ayrıntısı açılır", async () => {
    const SITES = [
      {
        project_id: 1, project_name: "Örnek", has_gsc: true, sitemap_pages: 120,
        inspection: { total: 50, indexed: 40, last_at: "2026-10-15T08:00:00Z" },
        sitemap_inspection: { total: 30, inspected: 30, indexed: 28, unknown: 0, last_inspected_at: "2026-10-15T08:00:00Z", source: "pcc" },
        engines: { google: null, bing: { date: "2026-10-14", in_index: 77, excluded: null }, yandex: null },
        pending_batches: 1, last_activity_at: null,
      },
      {
        project_id: 2, project_name: "İkinci", has_gsc: false, sitemap_pages: 10, inspection: null,
        sitemap_inspection: { total: 10, inspected: 4, indexed: 1, unknown: 0, last_inspected_at: null, source: "pcc" },
        engines: { google: null, bing: null, yandex: null }, pending_batches: 0, last_activity_at: null,
      },
    ];
    mockApi((url) => (url.pathname === "/api/indexing/sites" ? { status: 200, body: SITES } : base(url)));
    renderUi(<IndexingPage />);
    const rows = await screen.findAllByTestId(/^site-row-/);
    // İkinci sitede 3 adres dizinde değil (Örnek'te 2): üstte o durur.
    expect(rows.map((r) => r.getAttribute("data-testid"))).toEqual(["site-row-2", "site-row-1"]);
    // Özet: resmî küme (sitemap sayfaları) toplamı, iki sitede ölçüldü; dizinde olmayan ve denetlenmeyen ayrı.
    expect(screen.getByText("29 / 40")).toBeTruthy();
    expect(screen.getByText(/2\/2 sitede ölçüldü/)).toBeTruthy();
    expect(screen.getByText("1 sitede GSC mülkü yok")).toBeTruthy();
    const first = within(screen.getByTestId("site-row-1"));
    expect(first.getByText("28 / 30")).toBeTruthy();
    expect(first.getByText("Tüm kayıtlar: 40 / 50")).toBeTruthy();
    expect(first.getByText("77")).toBeTruthy();
    expect(first.getByText("1 parti onay bekliyor")).toBeTruthy();
    expect(within(screen.getByTestId("site-row-2")).getByText("GSC mülkü yok")).toBeTruthy();

    fireEvent.click(screen.getByTestId("site-row-1"));
    expect(await screen.findByTestId("site-bar")).toBeTruthy();
    expect(selectedTab()).toBe("Dizin Durumu");
    expect((screen.getByLabelText("Site") as HTMLSelectElement).value).toBe("1");
    expect(where()).toContain("site=1");
  });

  it("site ayrıntısı: sayılar, motorların kendi sayıları, dizinde olmayanlar listesi ve nedenlere bağlantı", async () => {
    const ROWS = [{
      project_id: 1, url: "https://ornek.com/a", property: "sc-domain:ornek.com", source: "pcc", inspected_at: "2026-10-15T08:00:00Z",
      verdict: "NEUTRAL", coverage_state: "Keşfedildi - şu anda dizine eklenmemiş", indexing_state: null, robots_state: null, page_fetch_state: null,
      last_crawl_time: null, google_canonical: null, user_canonical: null, legacy_requested_at: null, legacy_new: 0, legacy_in_sitemap: 0,
    }];
    const fetchMock = mockApi((url) => (url.pathname === "/api/projects/1/indexing/inspections" ? { status: 200, body: ROWS } : base(url)));
    renderUi(<IndexingPage />, "/indeksleme?site=1");
    expect(await screen.findByText("25 / 30")).toBeTruthy();
    // 28 denetlendi − 25 dizinde = 3 dizinde değil (1'ini Google bilmiyor); 2 hiç denetlenmedi; tüm kayıtlar ayrı.
    expect(screen.getByText("1 tanesini Google bilmiyor")).toBeTruthy();
    expect(screen.getByText("40 / 50")).toBeTruthy();
    expect(screen.getByTestId("engine-counts").textContent).toContain("77 dizinde");
    expect(await screen.findByText("Keşfedildi - şu anda dizine eklenmemiş")).toBeTruthy();
    // Liste varsayılan olarak dizinde olmayanlarla açılır.
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/api/projects/1/indexing/inspections?") && String(u).includes("verdict=NOT_PASS"))).toBe(true);
    expect(screen.getByRole("link", { name: /Nedenler ve Sorunu çöz/ }).getAttribute("href")).toBe("/trafik?site=1&bolum=dizin");

    fireEvent.click(screen.getByRole("button", { name: "Tüm siteler" }));
    await waitFor(() => expect(screen.queryByTestId("site-bar")).toBeNull());
    expect(where()).not.toContain("site=");
  });

  it("eski URL Denetimi bağlantısı (?tab=inspection) Dizin Durumu'na çevrilir, seçili site korunur", async () => {
    mockApi((url) => base(url));
    renderUi(<IndexingPage />, "/indeksleme?tab=inspection&site=1");
    expect(await screen.findByText("URL Denetimi (Google)")).toBeTruthy();
    await waitFor(() => expect(where()).toBe("/indeksleme?tab=index&site=1"));
    expect(selectedTab()).toBe("Dizin Durumu");
  });

  it("eski Geçmiş bağlantısı Dizine Ekleme'ye gider; sitemap gönderimleri Sitemap'ler sekmesinde katlanır bölümde", async () => {
    mockApi((url) => base(url));
    renderUi(<IndexingPage />, "/indeksleme?tab=history");
    await waitFor(() => expect(where()).toBe("/indeksleme?tab=requests"));
    expect(await screen.findByText("Henüz parti yok.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Sitemap'ler" }));
    const runs = await screen.findByTestId("sitemap-runs");
    expect(within(runs).getByText("Son sitemap gönderimleri")).toBeTruthy();
    expect(await within(runs).findByText("Henüz sitemap gönderimi yok.")).toBeTruthy();
  });

  it("Etkinlik: sıradaki işin nedeni, önündeki iş, iptal; bitince bildirim ve özet", async () => {
    let done = false;
    const fetchMock = mockApi((url, init) => {
      if (url.pathname === "/api/jobs/7/cancel" && init.method === "POST") return { status: 200, body: { status: "cancelled" } };
      if (url.pathname === "/api/indexing/activity")
        return { status: 200, body: done
          ? { ...IDLE, recent: [job({ id: 7, status: "completed", started_at: "2026-10-15T10:00:00Z", finished_at: "2026-10-15T10:00:40Z", summary_tr: "19 sitemap okundu (12 site)" })] }
          : { ...IDLE, active: [job({ id: 7, wait: WAIT })] } };
      return base(url);
    });
    renderUi(<IndexingPage />);
    const item = await screen.findByTestId("activity-job-7");
    expect(item.textContent).toContain("Sıra: 2");
    expect(item.textContent).toContain("önünde 1 iş var");
    expect(item.textContent).toContain("Blog sayfa kontrolü");
    fireEvent.click(screen.getByText("İptal et"));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/api/jobs/7/cancel"))).toBe(true));
    done = true;
    expect(await screen.findByText("Sitemap'leri yeniden oku bitti", undefined, { timeout: 5000 })).toBeTruthy();
    expect(screen.getAllByText("19 sitemap okundu (12 site)").length).toBeGreaterThan(0);
  }, 10000);

  it("site haritası hiç okunmamış projede acil iş sayılmaz: '—' ve ölçülmedi yazar", async () => {
    const engine = { state: "blocked", registered: 0, missing: 0, errors: 0, reason_tr: null };
    const totals = { critical: 0, high: 4, medium: 0, low: 0, info: 0 };
    mockApi((url) => url.pathname === "/api/indexing/sitemaps/overview"
      ? { status: 200, body: { totals, projects: [{
        project_id: 1, project_name: "Örnek", own_count: 0, own_broken: 0, candidates: 0, robots_has_sitemap: false,
        own_last_read_at: null, engines: { google: engine, bing: engine, yandex: engine }, actions: totals, action_count: 4,
      }] } }
      : base(url));
    renderUi(<IndexingPage />, "/indeksleme?tab=sitemaps");
    const row = await screen.findByTestId("sitemap-row-1");
    expect(within(row).getAllByText("Henüz ölçülmedi").length).toBeGreaterThan(0);
    expect(within(row).queryByText("Yok")).toBeNull();
    expect(screen.getByRole("img", { name: /Acil site haritası işi —/ })).toBeTruthy();
  });

  it("Sitemap'ler: özet, site listesi, yeniden okuma Etkinlik'te; satır → ayrıntı, yapılacaklar ve önizlemeli gönderim", async () => {
    const engine = (state: string) => ({ state, registered: 1, missing: 0, errors: 0, reason_tr: null });
    const OVERVIEW = {
      projects: [{
        project_id: 1, project_name: "Örnek", own_count: 2, own_broken: 0, candidates: 1, robots_has_sitemap: true,
        own_last_read_at: "2026-10-15T08:00:00Z", engines: { google: engine("ok"), bing: { ...engine("missing"), registered: 0, missing: 1 }, yandex: engine("blocked") },
        actions: { critical: 0, high: 1, medium: 0, low: 0, info: 1 }, action_count: 2,
      }],
      totals: { critical: 0, high: 1, medium: 0, low: 0, info: 1 },
    };
    const req = (engine: string, ok: boolean) => ({ ok, code: ok ? "ok" : "yandex_no_token", engine, engine_tr: engine, site: ok ? "sc-domain:ornek.com" : null, text_tr: ok ? null : "Yandex belirteci girilmemiş", action: null, last_sync_at: null, last_error: null });
    const COMPARISON = {
      project_id: 1,
      rows: [{
        url: "https://ornek.com/sitemap.xml", key: "ornek.com/sitemap.xml", in_robots: true, submit_candidate: true, variants: ["http://ornek.com/sitemap.xml"],
        on_site: { id: 1, url: "https://ornek.com/sitemap.xml", parent_id: null, parent_url: null, kind: "urlset", source: "robots", fetched_at: "2026-10-15T08:00:00Z", status: 200, url_count: 40, lastmod: null, children: 0, error_count: 0, warning_count: 0, issues: [], readable: true, own_host: true },
        engines: { google: { path: "https://ornek.com/sitemap.xml", type: null, last_submitted: null, last_downloaded: null, pending: false, errors: 0, warnings: 0, url_count: 40, fetched_at: null, read_age_days: 30 }, bing: null, yandex: null },
      }],
      robots: { read: true, ok: true, sitemaps: ["https://ornek.com/sitemap.xml"], fetched_at: "2026-10-15T08:00:00Z" },
      requirements: { google: req("google", true), bing: req("bing", true), yandex: req("yandex", false) },
      engine_stats: { google: null, bing: null, yandex: null },
      own_last_read_at: "2026-10-15T08:00:00Z",
      actions: [
        { code: "not_submitted", severity: "high", engine: "bing", engine_tr: "Bing", sitemap_url: "https://ornek.com/sitemap.xml", title_tr: "Bing'e gönderilmemiş", detail_tr: null, fix: "auto", action: { type: "submit", engines: ["bing"], urls: ["https://ornek.com/sitemap.xml"], force: false } },
        { code: "engine_registered_broken", severity: "medium", engine: "google", engine_tr: "Google", sitemap_url: "https://ornek.com/eski.xml", title_tr: "Kayıtlı ama sitede açılmıyor", detail_tr: "PCC motorlardan sitemap silmez; Google konsolundan elle kaldırın.", fix: "manual", action: null },
      ],
    };
    const PLAN = {
      items: [{ project_id: 1, project_name: "Örnek", engine: "bing", engine_tr: "Bing", site: "https://ornek.com/", sitemap_url: "https://ornek.com/sitemap.xml", will_send: true, reason_tr: "robots.txt'te listeleniyor" }],
      blockers: [], engines: ["bing"], force: false, send_count: 1, skip_count: 0,
    };
    let refreshed = false;
    const fetchMock = mockApi((url, init) => {
      if (url.pathname === "/api/indexing/sitemaps/overview") return { status: 200, body: OVERVIEW };
      if (url.pathname === "/api/projects/1/sitemap-comparison") return { status: 200, body: COMPARISON };
      if (url.pathname === "/api/indexing/sitemaps/submit/preview") return { status: 200, body: PLAN };
      if (url.pathname === "/api/indexing/sitemaps/submit" && init.method === "POST")
        return { status: 200, body: { id: 3, status: "queued", items: [], job_id: 11 } };
      if (url.pathname === "/api/indexing/sitemaps/refresh") {
        refreshed = true;
        return { status: 200, body: { job_id: 7, created: true } };
      }
      if (url.pathname === "/api/indexing/activity" && refreshed)
        return { status: 200, body: { ...IDLE, active: [job({ id: 7, wait: WAIT })] } };
      return base(url);
    });
    renderUi(<IndexingPage />, "/indeksleme?tab=sitemaps");
    expect(await screen.findByText("1 sitede yapılacak iş var")).toBeTruthy();
    expect(screen.getByText("Düşük 0 · Bilgi 1")).toBeTruthy();
    // Sekme rozeti: kritik + yüksek iş sayısı.
    expect(within(screen.getByRole("tab", { name: /Sitemap'ler/ })).getByText("1")).toBeTruthy();
    expect(screen.getByText("Eksik")).toBeTruthy();
    // Hiçbir sitede bağlantısı olmayan motorun (Yandex) sütunu gizlenir.
    expect(screen.queryByRole("columnheader", { name: "Yandex" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Sitemap'leri yeniden oku" }));
    const item = await screen.findByTestId("activity-job-7");
    expect(item.textContent).toContain("Yeni başlatıldı");
    expect(item.textContent).toContain("Aynı kaynağı (site tarayıcısı) kullanan iş sürüyor");
    expect(item.textContent).toContain("40/100 sayfa");
    expect(JSON.parse(String(fetchMock.mock.calls.find(([u]) => String(u).endsWith("/api/indexing/sitemaps/refresh"))?.[1]?.body))).toEqual({ project_id: null });

    fireEvent.click(screen.getByTestId("sitemap-row-1"));
    expect(await screen.findByText("Kayıtlı ama sitede açılmıyor")).toBeTruthy();
    expect(within(screen.getByTestId("site-bar")).getByText("Örnek")).toBeTruthy();
    expect(screen.getByText("Elle yapılır")).toBeTruthy();
    expect(screen.getByText("30 gün önce okundu · 40 adres")).toBeTruthy();
    expect(screen.getByText("Aynı sitemap'in başka yazımı da var: http://ornek.com/sitemap.xml")).toBeTruthy();
    expect(screen.getByText("Yandex belirteci girilmemiş")).toBeTruthy();
    expect(screen.getByText("robots.txt'te 1 Sitemap satırı var")).toBeTruthy();

    fireEvent.click(screen.getByText("Gönder"));
    expect(await screen.findByText("1 gönderilecek, 0 atlanacak")).toBeTruthy();
    fireEvent.click(screen.getByText("Onayla ve 1 gönderimi başlat"));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([u, i]) => String(u).endsWith("/api/indexing/sitemaps/submit") && i?.method === "POST");
      expect(call).toBeTruthy();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ project_id: 1, engines: ["bing"], urls: ["https://ornek.com/sitemap.xml"], force: false });
    });
    expect(fetchMock.mock.calls.some(([u, i]) => i?.method === "DELETE" && String(u).includes("sitemap"))).toBe(false);
  });

  it("Dizine Ekleme özeti: kalan hak, kota saati, sıradaki deneme; 14 gün ve ölçüm notu katlanır bölümde; partiler motora göre süzülür", async () => {
    const quota = {
      ...QUOTA,
      google: {
        ...QUOTA.google, pcc_used: 11, remaining: 0, kota_at: "2026-10-26T18:06:59Z",
        next_attempt: { kind: "retry", at: "2026-10-26T21:07:00Z", check_at: "2026-10-26T21:30:00Z", day_start_at: "2026-10-27T07:00:00Z" },
        history: [{ day: "2026-10-26", sent: 11, kota: true }, { day: "2026-10-25", sent: 9, kota: false }],
      },
    };
    const fetchMock = mockApi((url) => (url.pathname === "/api/indexing/quota" ? { status: 200, body: quota } : base(url)));
    renderUi(<IndexingPage />, "/indeksleme?tab=requests");
    expect(await screen.findByText("Kota sonrası bekleniyor")).toBeTruthy();
    expect(screen.getByText("0 / 10")).toBeTruthy();
    expect(screen.getByText(/^Bugün Google "kota" dedi: /)).toBeTruthy();
    expect(screen.getByText(/Google kota dedi; .* sularında yeniden sorulacak/)).toBeTruthy();
    expect(screen.getByText(/^Bir sonraki kontrol: /)).toBeTruthy();
    expect(screen.getByText("Son 14 gün")).toBeTruthy();
    expect(screen.getByText("1 gün kota geldi")).toBeTruthy();
    expect(screen.getByText("Kota geldi")).toBeTruthy();
    expect(screen.getByText("Gelmedi")).toBeTruthy();
    expect(screen.getByText(/Google hesabı başına veriyor, günde yaklaşık 11 adres/)).toBeTruthy();

    const filter = screen.getByRole("radiogroup", { name: "Motora göre süz" });
    fireEvent.click(within(filter).getByRole("radio", { name: "Google" }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/api/indexing/batches?engine=google"))).toBe(true);
    });
  });
});

describe("eski gsc-panel aracı olmayan kurulum", () => {
  const c = tr.indexing.connections;
  const none = { configured: false, dir: "C:/veri/gsc-panel-yok", client_secret: false, bing: false, yandex: false };

  it("Bağlantılar'da aktarma kutusu yok, Chrome açıklaması genel; Dizine Ekleme'de eski araçtan söz edilmez", async () => {
    const google = { ...QUOTA.google, gsc_panel_used: 0, gsc_panel_copy_at: null, remaining: 9 };
    mockApi((url) =>
      url.pathname === "/api/indexing/status" ? { status: 200, body: { ...STATUS, bing: { keys: [] }, gsc_panel: none, quota: { ...QUOTA, google } } }
        : url.pathname === "/api/indexing/quota" ? { status: 200, body: { ...QUOTA, google } } : base(url));
    const { container } = renderUi(<IndexingPage />, "/indeksleme?tab=connections");
    expect(await screen.findByText("Bağlı: kisi@ornek.com")).toBeTruthy();
    expect(screen.queryByText(c.importTitle)).toBeNull();
    expect(container.textContent).not.toContain("gsc-panel");
    fireEvent.click(screen.getByRole("tab", { name: "Dizine Ekleme" }));
    expect(await screen.findByText("9 / 10")).toBeTruthy();
    expect(container.textContent).not.toContain("gsc-panel");
  });
});

describe("rol: bağlantı düğmeleri yalnız yöneticide", () => {
  const c = tr.indexing.connections;
  const serverAs = (role: Me["role"]): AuthInfo => ({ server: true, status: null, me: { id: 2, username: "deniz", role } as Me });
  const tab = (auth: AuthInfo) => (
    <AuthContext.Provider value={auth}><ConnectionsTab st={STATUS as unknown as IndexingStatus} projectId={null} /></AuthContext.Provider>
  );

  it("düzenleyici ve izleyici bağlama/eşitleme düğmelerini görmez; durum rozetleri kalır", async () => {
    mockApi(() => undefined);
    for (const role of ["editor", "viewer"] as const) {
      renderUi(tab(serverAs(role)));
      expect(await screen.findByText(c.bingKeys(1))).toBeTruthy();
      expect(screen.queryByRole("button", { name: c.bingAdd })).toBeNull();
      expect(screen.queryByRole("button", { name: c.sync })).toBeNull();
      expect(screen.queryByRole("button", { name: c.googleRelogin })).toBeNull();
      expect(screen.queryByRole("button", { name: c.importButton })).toBeNull();
      cleanup();
    }
  });

  it("yönetici düğmeleri görür", async () => {
    mockApi(() => undefined);
    renderUi(tab(serverAs("admin")));
    expect(await screen.findByRole("button", { name: c.bingAdd })).toBeTruthy();
    expect(screen.getByRole("button", { name: c.sync })).toBeTruthy();
  });
});
