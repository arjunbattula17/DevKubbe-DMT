// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { ChangesList, groupByDay, RunsCard } from "./ChangesList";
import { ChangesPage } from "./ChangesPage";
import { PageDetailPage } from "./PageDetailPage";
import { PagesTab } from "./PagesTab";
import { RunDetailDialog } from "./shared";
import { SitemapTab } from "./SitemapTab";

type Handler = (url: URL, init: RequestInit) => { status: number; body?: unknown } | undefined;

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

const PAGE = {
  id: 11, url: "https://www.ornek.com/blog/umre-rehberi", path: "/blog/umre-rehberi", page_type: "blog_article", state: "ok",
  last_status: 200, in_sitemap: 1, in_gsc: 1, inlinks: 0, depth: 1, last_checked_at: "2026-10-01T09:00:00Z",
  last_changed_at: null, excluded_reason: null, last_error: null, title: "Umre Rehberi 2026", word_count: 1450,
};

describe("sayfa envanteri", () => {
  it("sayfaları Türkçe durumla gösterir, filtre çekirdeğe gider", async () => {
    const fetchMock = mockApi((url) => {
      if (url.pathname === "/api/projects/1/pages")
        return {
          status: 200,
          body: { total: 2, items: [PAGE, { ...PAGE, id: 12, url: "https://www.ornek.com/eski", path: "/eski", state: "removed", last_status: 404, title: null, in_sitemap: 0, in_gsc: 0 }],
            states: { ok: 1, removed: 1 }, types: { blog_article: 1, "": 1 }, project_total: 2 },
        };
      if (url.pathname === "/api/projects/1/page-types") return { status: 200, body: [{ id: 1, project_id: 1, key: "blog_article", name_tr: "Blog makalesi", match: { patterns: ["/blog/*"] }, slots: {}, effective_slots: {}, priority: 10 }] };
      if (url.pathname === "/api/settings") return { status: 200, body: { "crawl.min_interval_ms": 1000 } };
      return undefined;
    });
    renderUi(<PagesTab projectId={1} projectName="Örnek" />);
    expect(await screen.findByText("/blog/umre-rehberi")).toBeTruthy();
    expect(screen.getByText("Umre Rehberi 2026")).toBeTruthy();
    expect(screen.getByText("Kaldırılmış")).toBeTruthy();
    expect(screen.getAllByText("Blog makalesi").length).toBeGreaterThan(0);
    expect(screen.getByText("Sitemap'te")).toBeTruthy();
    fireEvent.change(screen.getByDisplayValue("Tüm sayfalar"), { target: { value: "orphan" } });
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([u]) => new URL(String(u), "http://pcc.test"));
      expect(urls.some((u) => u.pathname === "/api/projects/1/pages" && u.searchParams.get("flag") === "orphan")).toBe(true);
    });
  });

  it("taranmamış projede açıklama ve onaylı tarama başlatma", async () => {
    const fetchMock = mockApi((url, init) => {
      if (url.pathname === "/api/projects/1/pages") return { status: 200, body: { total: 0, items: [], states: {}, types: {}, project_total: 0 } };
      if (url.pathname === "/api/projects/1/page-types") return { status: 200, body: [] };
      if (url.pathname === "/api/settings") return { status: 200, body: { "crawl.min_interval_ms": 1000 } };
      if (url.pathname === "/api/projects/1/crawl" && init.method === "POST") return { status: 202, body: { job_id: 9, created: true } };
      return undefined;
    });
    renderUi(<PagesTab projectId={1} projectName="Örnek" />);
    expect(await screen.findByText("Bu proje henüz taranmadı")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Projeyi şimdi tara" }));
    const dialog = screen.getByText("Proje taraması başlatılsın mı?").closest("dialog") as HTMLDialogElement;
    expect(dialog.open).toBe(true);
    expect(within(dialog).getByText(/yalnızca okur \(GET\)/)).toBeTruthy();
    expect(within(dialog).getByText(/1\.000 ms/)).toBeTruthy();
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/api/projects/1/crawl"))).toBe(false);   // onaysız istek yok
    fireEvent.click(within(dialog).getByRole("button", { name: "Taramayı başlat" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/api/projects/1/crawl"));
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ mode: "full" });
    });
    expect(await screen.findByText(/Tarama kuyruğa alındı/)).toBeTruthy();
  });
});

describe("tarama ayrıntısı ve sitemap", () => {
  it("sunucu yükünü (5xx, 429, gecikme, devre kesici) gösterir", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/crawl/runs/7")
        return {
          status: 200,
          body: {
            id: 7, job_id: 3, kind: "full", status: "stopped", reason_tr: null, started_at: "2026-10-01T10:00:00Z", finished_at: "2026-10-01T10:20:00Z",
            deadline_at: null, note_tr: "Sunucuyu korumak için tarama durduruldu", project_ids: [1],
            stats: {
              duration_s: 1200, pages_total: 80, pages_done: 60, remaining: 20,
              servers: { "203.0.113.10": { requests: 61, errors_5xx: 4, rate_limited: 1, latency_p50_ms: 420, latency_p95_ms: 2100, baseline_ms: 380, trips: 3, stopped: true,
                events: [{ at: 1790000000, reason_tr: "çok fazla istek (429)", trip: 1, action_tr: "5 dakika mola" }] } },
              projects: { "1": { name: "Örnek", server: "203.0.113.10", stats: { fetched: 61, ok: 50, error: 4, important_changes: 2 }, baseline: false, stopped_reason: null, robots_status: 200 } },
            },
          },
        };
      return undefined;
    });
    renderUi(<RunDetailDialog runId={7} onClose={() => undefined} />);
    expect(await screen.findByText("203.0.113.10")).toBeTruthy();
    expect(screen.getByText("Sunucuyu korumak için durduruldu")).toBeTruthy();
    expect(screen.getByText("Durduruldu")).toBeTruthy();
    expect(screen.getByText("420 ms")).toBeTruthy();
    expect(screen.getByText(/çok fazla istek \(429\) → 5 dakika mola/)).toBeTruthy();
    expect(screen.getByText("20 sayfa sonraki taramaya kaldı")).toBeTruthy();
  });

  it("bozuk sitemap satır/sütun ve alıntıyla, robots.txt tüm siteyi engelliyorsa uyarı", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/projects/1/sitemaps")
        return {
          status: 200,
          body: [{ id: 1, project_id: 1, url: "https://www.ornekseyahat.com/sitemap.xml", parent_id: null, kind: "urlset", source: "robots", fetched_at: "2026-10-01T02:00:00Z", status: 200, url_count: 931,
            errors: [{ severity: "error", message_tr: "XML ayrıştırılamadı: not well-formed (invalid token)", line: 8208, column: 87, excerpt: "<loc>https://www.ornekseyahat.com/a&b</loc>" }], sha256: "ab" }],
        };
      if (url.pathname === "/api/projects/1/robots")
        return { status: 200, body: { latest: { id: 1, host: "www.ornekseyahat.com", fetched_at: "2026-10-01T02:00:00Z", status: 200, sha256: "cd", body: "User-agent: *\nDisallow: /", sitemaps: [], blocks_all: 1, error: null }, history: [] } };
      return undefined;
    });
    renderUi(<SitemapTab projectId={1} />);
    expect(await screen.findByText(/Satır 8208, sütun 87/)).toBeTruthy();
    expect(screen.getByText("<loc>https://www.ornekseyahat.com/a&b</loc>")).toBeTruthy();
    expect(screen.getByText("1 hata")).toBeTruthy();
    expect(await screen.findByText("Tüm siteyi engelliyor!")).toBeTruthy();
  });
});

const NOW = new Date().toISOString();
const YESTERDAY = new Date(Date.now() - 86400000).toISOString();
const CHANGE = {
  id: 40, project_id: 1, page_id: 11, run_id: 3, detected_at: NOW, kind: "changed", fields: ["title", "h1"], important: 1,
  from_snapshot_id: 5, to_snapshot_id: 6, summary_tr: "Değişti: title etiketi, H1", url: "https://www.ornek.com/blog/umre-rehberi",
  path: "/blog/umre-rehberi", page_type: "blog_article", project_name: "Örnek",
};
const SUMMARY = { measured: true, days: 7, since: YESTERDAY, counts: { new: 2, changed: 5, removed: 1, returned: 0, redirected: 0 }, total: 8 };

function feedPage(n: number, startId: number) {
  return Array.from({ length: n }, (_, i) => ({ ...CHANGE, id: startId - i, path: `/sayfa-${startId - i}`, detected_at: i < 2 ? NOW : YESTERDAY }));
}

describe("değişiklikler", () => {
  it("özet, günlere göre gruplu liste, ESKİ → YENİ ayrıntı ve before_id ile daha fazla", async () => {
    const fetchMock = mockApi((url) => {
      if (url.pathname === "/api/projects") return { status: 200, body: [{ id: 1, name: "Örnek" }] };
      if (url.pathname === "/api/changes/summary") return { status: 200, body: SUMMARY };
      if (url.pathname === "/api/changes")
        return { status: 200, body: url.searchParams.get("before_id") ? [{ ...CHANGE, id: 3, path: "/en-eski" }] : feedPage(50, 100) };
      if (url.pathname === "/api/changes/100")
        return {
          status: 200,
          body: { ...CHANGE, id: 100, path: "/sayfa-100", page_state: "ok", before: { id: 5, fetched_at: YESTERDAY, status: 200, final_url: null },
            after: { id: 6, fetched_at: NOW, status: 200, final_url: null },
            diffs: [{ field: "title", old: ["Umre Rehberi"], new: ["Umre Rehberi 2027"], truncated: false }],
            text: { old_words: 1200, new_words: 1350, similarity: 0.62 } },
        };
      if (url.pathname === "/api/crawl/runs") return { status: 200, body: [] };
      return undefined;
    });
    renderUi(<ChangesPage />);
    expect(await screen.findByText("/sayfa-100")).toBeTruthy();
    // Özet: son 7 gün sayıları; ölçülmüş sıfır "0" yazar
    expect(screen.getByText("Son 7 gün · tüm projeler · yalnız önemli")).toBeTruthy();
    expect(screen.getByText("Değişen").parentElement?.textContent).toContain("5");
    expect(screen.getByText("Geri gelen").parentElement?.textContent).toContain("0");
    // Gün grupları ve proje adı
    expect(screen.getByText("Bugün")).toBeTruthy();
    expect(screen.getByText("Dün")).toBeTruthy();
    expect(screen.getAllByText("Örnek").length).toBeGreaterThan(1);
    expect(screen.getAllByText("Title etiketi, H1").length).toBe(50);

    fireEvent.click(screen.getByText("/sayfa-100"));
    const dialog = (await screen.findByText("Umre Rehberi 2027")).closest("dialog") as HTMLDialogElement;
    expect(dialog.open).toBe(true);
    expect(within(dialog).getByText("Umre Rehberi")).toBeTruthy();
    expect(within(dialog).getByText("1.200 kelime → 1.350 kelime")).toBeTruthy();
    expect(within(dialog).getByText(/Benzerlik %62/)).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Canlıda aç" })).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Sayfa ayrıntısı" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Daha fazla göster" }));
    expect(await screen.findByText("/en-eski")).toBeTruthy();
    const urls = fetchMock.mock.calls.map(([u]) => new URL(String(u), "http://pcc.test")).filter((u) => u.pathname === "/api/changes");
    expect(urls.at(-1)?.searchParams.get("before_id")).toBe("51");
    expect(urls.every((u) => u.searchParams.get("limit") === "50")).toBe(true);
    expect(screen.queryByRole("button", { name: "Daha fazla göster" })).toBeNull();   // son sayfa eksik geldi

    // Tür süzgeci çekirdeğe gider
    fireEvent.click(screen.getByRole("radio", { name: "Kaldırıldı" }));
    await waitFor(() => {
      const last = fetchMock.mock.calls.map(([u]) => new URL(String(u), "http://pcc.test")).filter((u) => u.pathname === "/api/changes").at(-1);
      expect(last?.searchParams.get("kind")).toBe("removed");
    });
  });

  it("proje sekmesinde proje seçici yok, istekler projeye süzülür; taranmamışsa özet ölçülmedi", async () => {
    const fetchMock = mockApi((url) => {
      if (url.pathname === "/api/projects") return { status: 200, body: [{ id: 1, name: "Örnek" }] };
      if (url.pathname === "/api/changes/summary")
        return { status: 200, body: { measured: false, days: 7, since: NOW, counts: { new: null, changed: null, removed: null, returned: null, redirected: null }, total: null } };
      if (url.pathname === "/api/changes") return { status: 200, body: [] };
      return undefined;
    });
    renderUi(<ChangesList projectId={1} />);
    expect(await screen.findByText("Henüz kaydedilmiş değişiklik yok.")).toBeTruthy();
    expect(screen.getAllByText("Henüz ölçülmedi").length).toBe(5);
    expect(screen.queryByDisplayValue("Tüm projeler")).toBeNull();
    expect(screen.getByText("Son 7 gün · yalnız önemli")).toBeTruthy();
    const urls = fetchMock.mock.calls.map(([u]) => new URL(String(u), "http://pcc.test")).filter((u) => u.pathname.startsWith("/api/changes"));
    expect(urls.length).toBeGreaterThan(1);
    expect(urls.every((u) => u.searchParams.get("project_id") === "1")).toBe(true);
  });

  it("tarama koşuları katlanır: başlıkta son tarama, tablo açılınca", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/crawl/runs")
        return { status: 200, body: [{ id: 7, job_id: 3, kind: "full", status: "completed", reason_tr: null, started_at: "2026-10-01T10:00:00Z", finished_at: null,
          deadline_at: null, note_tr: null, project_ids: [1], pages_done: 10, pages_total: 10, remaining: 0, important_changes: 2, errors: 0, duration_s: 90 }] };
      return undefined;
    });
    renderUi(<RunsCard />);
    expect(await screen.findByText(/Son: 01\.10\.2026 13:00 · Tamamlandı/)).toBeTruthy();
    expect(screen.queryByText("10 / 10 sayfa")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Son taramalar/ }));
    expect(screen.getByText("10 / 10 sayfa")).toBeTruthy();
    // Satır klavyeyle de açılır (Enter): tarama ayrıntısı penceresi; istek hata verirse sonsuz bekleme değil hata.
    fireEvent.keyDown(screen.getByText("10 / 10 sayfa").closest("tr")!, { key: "Enter" });
    expect(await screen.findByText("yok")).toBeTruthy();
  });

  it("sayfa ayrıntısı: kesilen bağlantı listesinde başlık gerçek toplamı ve 'ilk N / toplam' notunu gösterir", async () => {
    mockApi((url) =>
      url.pathname === "/api/pages/11"
        ? {
            status: 200,
            body: {
              page: { ...PAGE, last_changed_at: null, excluded_reason: null, last_error: null, title: null, word_count: null, project_id: 1, project_name: "Örnek",
                sources: ["sitemap"], first_seen_at: "2026-10-01T09:00:00Z", last_seen_at: "2026-10-01T09:00:00Z", current_snapshot_id: null },
              snapshots: [], changes: [], images: [],
              outlinks: [1, 2].map((i) => ({ target_url: `https://www.ornek.com/b${i}`, internal: 1, in_content: 0, nofollow: 0, anchor: null, target_state: "ok", target_status: 200 })),
              outlinks_total: 450,
              inlinks: [{ id: 12, url: "https://www.ornek.com/", anchor: null, in_content: 0 }],
              inlinks_total: 1,
            },
          }
        : undefined,
    );
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <CoreProvider>
          <AuthGate>
            <MemoryRouter initialEntries={["/sayfalar/11"]}>
              <Routes>
                <Route path="/sayfalar/:id" element={<PageDetailPage />} />
              </Routes>
            </MemoryRouter>
          </AuthGate>
        </CoreProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Bu sayfadaki bağlantılar (450)")).toBeTruthy();
    expect(screen.getByText("İlk 2 / 450 gösteriliyor")).toBeTruthy();
    expect(screen.getByText("Bu sayfaya bağlantı veren sayfalar (1 bağlantı)")).toBeTruthy();
  });

  it("sayfa ayrıntısı: geçersiz adreste boş ekran değil 'bulunamadı' ve geri dönüş bağlantısı", async () => {
    mockApi(() => undefined);
    renderUi(<PageDetailPage />);
    expect(await screen.findByText("Sayfa bulunamadı.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Değişikliklere dön" }).getAttribute("href")).toBe("/degisiklikler");
  });

  it("tarama listesi hata verince 'henüz tarama yok' denmez; hata gösterilir", async () => {
    mockApi((url) => (url.pathname === "/api/crawl/runs" ? { status: 500, body: { detail: "Sunucu hatası" } } : undefined));
    renderUi(<RunsCard />);
    expect(await screen.findByText("—")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Son taramalar/ }));
    expect(screen.getByText("Sunucu hatası")).toBeTruthy();
    expect(screen.queryByText("Henüz tarama yapılmadı.")).toBeNull();
  });

  it("günlere göre gruplama Türkiye takvimiyle", () => {
    const now = new Date("2026-11-06T09:00:00Z");
    const rows = [
      { ...CHANGE, id: 3, detected_at: "2026-11-06T08:00:00Z" },
      { ...CHANGE, id: 2, detected_at: "2026-11-05T22:30:00Z" },   // Türkiye saatiyle 6 Kasım 01:30: bugün
      { ...CHANGE, id: 1, detected_at: "2026-11-05T12:00:00Z" },
      { ...CHANGE, id: 0, detected_at: "2026-11-02T12:00:00Z" },
    ] as Parameters<typeof groupByDay>[0];
    const groups = groupByDay(rows, now);
    expect(groups.map((g) => [g.label, g.items.length])).toEqual([["Bugün", 2], ["Dün", 1], ["2 Kasım Pazartesi", 1]]);
  });
});
