// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İşler: plan anahtarı kapatmadan önce onay ister; çalışmadan atlanan plan "Atlandı" gösterir.
 * Widget: Trafik verisiyle kartlar; karta/bildirime tıklayınca ilgili sayfa açılır, ölçülmemiş sayı sıfır yazılmaz.
 * Masaüstünde sayfa ana pencerede açılır, widget yerinde kalır; üstte tutma ve gizleme yalnız masaüstünde. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { WidgetPlacement } from "@/bridge/shell";
import { webBridge } from "@/bridge/web";
import { AuthGate } from "@/features/auth/AuthGate";
import { agg, indexOverview, indexSite, trafficOverview, trafficSite } from "@/features/gsc/testData";
import { gun } from "@/lib/format";
import { AuditPage } from "./AuditPage";
import { HealthPage } from "./HealthPage";
import { JobsPage } from "./JobsPage";
import { WidgetPage } from "./WidgetPage";

type Handler = (url: URL, init?: RequestInit) => { status: number; body?: unknown } | undefined;

function mockApi(handler: Handler) {
  const fn = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://pcc.test");
    if (url.pathname === "/api/auth/status")
      return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
    const res = handler(url, init) ?? { status: 404, body: { detail: "yok" } };
    return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status: res.status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function renderUi(node: ReactNode, path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>{node}</MemoryRouter>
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

const schedule = (id: number, title: string, extra: Record<string, unknown> = {}) => ({
  id, key: `plan-${id}`, project_id: null, job_kind: "system.ping", title_tr: title, params: {}, interval_s: 86400,
  jitter_s: 0, misfire: "run_once", enabled: 1, next_run_at: "2026-10-17T00:00:00Z", last_run_at: "2026-10-16T00:00:00Z",
  last_job_id: null, ...extra,
});

describe("İşler: planlar", () => {
  it("anahtar kapatmadan önce onay ister; onaylanınca plan kapatılır", async () => {
    const patches: { path: string; body: unknown }[] = [];
    mockApi((url, init) => {
      if (url.pathname === "/api/schedules")
        return { status: 200, body: [schedule(1, "Gece taraması", { setting_key: "crawl.nightly_enabled" })] };
      if (url.pathname === "/api/jobs") return { status: 200, body: [] };
      if (url.pathname === "/api/schedules/1" && init?.method === "PATCH") {
        patches.push({ path: url.pathname, body: JSON.parse(String(init.body)) });
        return { status: 200, body: { ok: true } };
      }
      return undefined;
    });
    renderUi(<JobsPage />, "/isler?sekme=planlar");

    const sw = await screen.findByRole("switch", { name: "Gece taraması planı" });
    expect(sw.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(sw);
    // Tek tıkla kapanmaz: önce onay penceresi açılır, ayara bağlı plan bunu da söyler.
    const dialog = (await screen.findByText("“Gece taraması” planı kapatılsın mı?")).closest("dialog") as HTMLElement;
    expect(within(dialog).getByText(/o seçenek de kapanır/)).toBeTruthy();
    expect(patches).toEqual([]);

    fireEvent.click(within(dialog).getByRole("button", { name: "Planı kapat" }));
    await waitFor(() => expect(patches).toEqual([{ path: "/api/schedules/1", body: { enabled: false } }]));
  });

  it("kapalı plan onaysız açılır; çalışmadan atlanan plan nedeniyle 'Atlandı' gösterir", async () => {
    const patches: unknown[] = [];
    mockApi((url, init) => {
      if (url.pathname === "/api/schedules")
        return {
          status: 200,
          body: [
            schedule(2, "Günlük yedek", { enabled: 0 }),
            schedule(3, "Günlük özet", { last_job_status: "completed", last_skipped_tr: "Bildirimler kapalı" }),
          ],
        };
      if (url.pathname === "/api/jobs") return { status: 200, body: [] };
      if (url.pathname === "/api/schedules/2" && init?.method === "PATCH") {
        patches.push(JSON.parse(String(init.body)));
        return { status: 200, body: { ok: true } };
      }
      return undefined;
    });
    renderUi(<JobsPage />, "/isler?sekme=planlar");

    const skipped = (await screen.findByText("Günlük özet")).closest("tr") as HTMLElement;
    expect(within(skipped).getByText("Atlandı").getAttribute("title")).toBe("Bildirimler kapalı");

    fireEvent.click(screen.getByRole("switch", { name: "Günlük yedek planı" }));
    await waitFor(() => expect(patches).toEqual([{ enabled: true }]));
    expect(screen.queryByText(/planı kapatılsın mı/)).toBeNull();
  });
});

const job = (id: number, title: string, status: string, extra: Record<string, unknown> = {}) => ({
  id, kind: "system.ping", title_tr: title, project_id: null, status, attempts: 1, max_attempts: 3, progress: null,
  progress_text: null, error: null, created_at: "2026-11-06T08:00:00.000Z", started_at: "2026-11-06T08:00:00.000Z",
  finished_at: "2026-11-06T08:00:05.000Z", run_after: "2026-11-06T08:00:00.000Z", priority: 0, ...extra,
});

describe("İşler: özet ve sekmeler", () => {
  const recent = { running: 1, queued: 0, retrying: 0, failed: 2, completed: 9, cancelled: 0, interrupted: 0, hours: 24 };

  it("üstte özet; çalışan iş ilerlemesiyle görünür; sistem testi ikincil düğmede", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/jobs/recent") return { status: 200, body: recent };
      if (url.pathname === "/api/schedules") return { status: 200, body: [schedule(1, "Gece taraması"), schedule(2, "Yedek", { enabled: 0 })] };
      if (url.pathname === "/api/jobs") {
        const st = url.searchParams.get("status");
        if (st === "running") return { status: 200, body: [job(5, "Site taraması", "running", { progress: 0.4, progress_text: "40/100 sayfa", finished_at: null })] };
        return { status: 200, body: [] };
      }
      return undefined;
    });
    renderUi(<JobsPage />);
    expect(await screen.findByText("Site taraması")).toBeTruthy();
    expect(screen.getByText("40/100 sayfa")).toBeTruthy();
    expect(await screen.findByText("Son 24 saatte başarısız")).toBeTruthy();
    expect(await screen.findByText("9 iş tamamlandı")).toBeTruthy();
    expect(await screen.findByText("1 plan kapalı")).toBeTruthy();
    const ping = screen.getByRole("button", { name: "Sistem testi çalıştır" });
    expect(ping.getAttribute("title")).toMatch(/zararsız/);
  });

  it("çalışan iş yoksa boş durum; geçmişte arama ve 'önce başarısızlar' sıralaması", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/jobs/recent") return { status: 200, body: { ...recent, running: 0 } };
      if (url.pathname === "/api/schedules") return { status: 200, body: [] };
      if (url.pathname === "/api/jobs") {
        if (url.searchParams.get("status")) return { status: 200, body: [] };
        return {
          status: 200,
          body: [
            job(12, "Gece taraması", "completed"),
            job(11, "Yedek alma", "failed", { error: "disk dolu" }),
            job(10, "Gece taraması", "completed", { finished_at: "2026-11-06T09:00:00.000Z" }),
          ],
        };
      }
      return undefined;
    });
    renderUi(<JobsPage />);
    expect(await screen.findByText("Şu an çalışan ya da bekleyen iş yok")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Geçmişi göster" }));

    const firstTitle = () => within(screen.getAllByRole("row")[1] as HTMLElement).getByText(/Gece taraması|Yedek alma/).textContent;
    await screen.findByText("Yedek alma");
    expect(firstTitle()).toBe("Gece taraması");
    fireEvent.click(screen.getByRole("radio", { name: "Önce başarısızlar" }));
    expect(firstTitle()).toBe("Yedek alma");
    fireEvent.click(screen.getByRole("radio", { name: "En uzun süren" }));
    expect(within(screen.getAllByRole("row")[1] as HTMLElement).getByText("1 sa")).toBeTruthy();

    fireEvent.change(screen.getByRole("searchbox", { name: "İş ara" }), { target: { value: "yedek" } });
    expect(screen.queryAllByText("Gece taraması")).toHaveLength(0);
    expect(screen.getByText("1 / 3 iş")).toBeTruthy();
  });
});

describe("Sistem Durumu", () => {
  const info = {
    version: "0.7.7", boot_id: "b", started_at: "2026-11-06T08:00:00.000Z", pid: 1, dev: false, data_root: "C:\\veri",
    db_path: "C:\\veri\\pcc.db", backups_dir: "C:\\veri\\yedek", logs_dir: "C:\\veri\\log", python: "3.13.1", sqlite: "3.46",
    schema_version: 88, online: true,
  };
  it("sorun sayısı üst şeritte; sorunlu grup önce, düzeltme bağlantısı; kurulmamış denetim sağlıklı görünmez", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/health")
        return {
          status: 200,
          body: {
            overall: "warning", online: true, boot_id: "b", version: "0.7.7",
            checks: [
              { key: "database", label_tr: "Veritabanı", status: "ok", detail_tr: "Sağlam" },
              { key: "coolify", label_tr: "Coolify", status: "warning", detail_tr: "Eşitleme hatası" },
              { key: "github", label_tr: "GitHub erişimi", status: "not_configured", detail_tr: "Belirteç yok" },
            ],
          },
        };
      if (url.pathname === "/api/system/info") return { status: 200, body: info };
      return undefined;
    });
    renderUi(<HealthPage />);
    expect(await screen.findByText("1 uyarı var")).toBeTruthy();
    const coolify = (await screen.findByText("Coolify")).closest("li") as HTMLElement;
    expect(within(coolify).getByRole("link").getAttribute("href")).toBe("/yayin");
    const github = screen.getByText("GitHub erişimi").closest("li") as HTMLElement;
    expect(within(github).getByText("Yapılandırılmadı")).toBeTruthy();
    expect(within(github).queryByText("Sağlıklı")).toBeNull();
    expect(within(github).getByRole("link").getAttribute("href")).toBe("/ayarlar/baglantilar");
    const db = screen.getByText("Veritabanı").closest("li") as HTMLElement;
    expect(within(db).queryByRole("link")).toBeNull();
    // Bağlantılar grubu (uyarılı) çekirdek grubundan önce gelir.
    const headings = screen.getAllByText(/^(Bağlantılar|Çekirdek ve veritabanı)$/).map((e) => e.textContent);
    expect(headings.indexOf("Bağlantılar")).toBeLessThan(headings.indexOf("Çekirdek ve veritabanı"));
    expect(await screen.findByText("3.13.1")).toBeTruthy();
  });
});

describe("Denetim Kaydı", () => {
  const entry = (id: number, ts: string, extra: Record<string, unknown> = {}) => ({
    id, ts, actor_type: "user", actor: "kullanici", action: "settings.update", entity_type: null, entity_id: null,
    project_id: null, summary_tr: `Kayıt ${id}`, details: {}, risk: null, result: "ok", ...extra,
  });

  it("zincir şeridi, günlere göre gruplu satırlar, açılınca ayrıntı, süzgeç ve 'daha fazla'", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date("2026-11-06T12:00:00.000Z") });
    const calls: URLSearchParams[] = [];
    try {
      mockApi((url) => {
        if (url.pathname === "/api/audit/verify") return { status: 200, body: { ok: true, checked: 42, broken_at: null } };
        if (url.pathname === "/api/audit/actors") return { status: 200, body: [{ actor_type: "system", actor: "bulgu-motoru", n: 5 }] };
        if (url.pathname === "/api/audit") {
          calls.push(url.searchParams);
          if (url.searchParams.get("before_id")) return { status: 200, body: [entry(1, "2026-11-01T10:00:00.000Z")] };
          const page = Array.from({ length: 100 }, (_, i) =>
            entry(200 - i, i < 2 ? "2026-11-06T10:00:00.000Z" : "2026-11-05T10:00:00.000Z", i === 0 ? { details: { anahtar: "tema" } } : {}));
          return { status: 200, body: page };
        }
        return undefined;
      });
      renderUi(<AuditPage />);
      expect(await screen.findByText("Kayıt zinciri sağlam")).toBeTruthy();
      expect(screen.getByText("42 kaydın hiçbiri sonradan değiştirilmemiş.")).toBeTruthy();
      const today = await screen.findByRole("region", { name: "Bugün" });
      expect(within(today).getByText("2 işlem")).toBeTruthy();
      expect(screen.getByRole("region", { name: "Dün" })).toBeTruthy();

      fireEvent.click(within(today).getByText("Kayıt 200"));
      expect(within(today).getByText(/"anahtar": "tema"/)).toBeTruthy();

      fireEvent.click(screen.getByRole("button", { name: "Daha eski kayıtları yükle" }));
      expect(await screen.findByText("Kayıt 1")).toBeTruthy();
      expect(calls.at(-1)?.get("before_id")).toBe("101");
      expect(await screen.findByText("Listenin sonu")).toBeTruthy();

      await screen.findByRole("option", { name: "Sistem · bulgu motoru" });
      fireEvent.change(screen.getByRole("combobox", { name: "Kim" }), { target: { value: "system:bulgu-motoru" } });
      fireEvent.change(screen.getByRole("combobox", { name: "Tarih aralığı" }), { target: { value: "today" } });
      await waitFor(() => expect(calls.at(-1)?.get("since")).toBe("2026-11-05T21:00:00.000Z"));
      const last = calls.at(-1);
      expect(last?.get("actor_type")).toBe("system");
      expect(last?.get("actor")).toBe("bulgu-motoru");
    } finally {
      vi.useRealTimers();
    }
  });

  it("kırık zincir açıkça yazılır; süzgece uyan kayıt yoksa temizleme düğmesi", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/audit/verify") return { status: 200, body: { ok: false, checked: 10, broken_at: 7 } };
      if (url.pathname === "/api/audit/actors") return { status: 200, body: [] };
      if (url.pathname === "/api/audit") return { status: 200, body: [] };
      return undefined;
    });
    renderUi(<AuditPage />);
    expect(await screen.findByText("Kayıt zinciri kırık")).toBeTruthy();
    expect(screen.getByText(/#7 numaralı kayıt/)).toBeTruthy();
    expect(await screen.findByText("Henüz kayıtlı işlem yok.")).toBeTruthy();
    fireEvent.change(screen.getByRole("combobox", { name: "Risk" }), { target: { value: "C" } });
    expect(await screen.findByText("Bu süzgece uyan işlem yok.")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Süzgeçleri temizle" }).length).toBeGreaterThan(0);
  });
});

describe("Widget", () => {
  const SITES = [
    trafficSite(1, "Alfa"),
    trafficSite(2, "Beta", {
      current: agg(300, 6000),
      previous: agg(200, 5000),
      last_day: { date: "2026-10-14", clicks: 50, impressions: 600, prev_clicks: 40, prev_impressions: 700, record_clicks: true, record_impressions: false },
      warnings: [{ level: "critical", code: "drop", engine: "google", text: "Tıklamalar %60 düştü" }],
    }),
  ];
  const now = new Date().toISOString();
  const NOTES = {
    items: [
      { id: 11, ts: now, project_id: 1, kind: "gsc.index_dropped", severity: "warning", title_tr: "Alfa: 2 sayfa dizinden çıktı", body_tr: null, read_at: null },
      { id: 12, ts: now, project_id: null, kind: "backup.done", severity: "info", title_tr: "Yedek alındı", body_tr: null, read_at: null },
    ],
    unread: 2,
  };
  const EMPTY_TODAY = { findings: [], rules_ran: false, critical_count: 0, high_count: 0, pending_checks: 0, pending_projects: [] };

  function Where() {
    const l = useLocation();
    return <output data-testid="where">{`${l.pathname}${l.search}`}</output>;
  }
  const where = () => screen.getByTestId("where").textContent;

  function mockWidgetApi(index = indexOverview([indexSite(1, "Alfa")])) {
    const calls: string[] = [];
    mockApi((url, init) => {
      calls.push(`${init?.method ?? "GET"} ${url.pathname}${url.search}`);
      if (url.pathname === "/api/gsc/panel") return { status: 200, body: trafficOverview(SITES, { engines: ["google", "bing"], available_engines: ["google", "bing"] }) };
      if (url.pathname === "/api/gsc/index") return { status: 200, body: index };
      if (url.pathname === "/api/notifications") return { status: 200, body: NOTES };
      if (url.pathname === "/api/dashboard/today") return { status: 200, body: EMPTY_TODAY };
      return undefined;
    });
    return calls;
  }

  beforeEach(() => window.localStorage.clear());

  it("Performans: Trafik verisiyle site kartları; sıralama ve dönem değişir, karta tıklayınca site ayrıntısı açılır", async () => {
    const calls = mockWidgetApi();
    renderUi(
      <>
        <WidgetPage />
        <Where />
      </>,
    );

    expect(await screen.findByText(`2 site · son gün ${gun("2026-10-14")}`)).toBeTruthy();
    const order = () => screen.getAllByRole("button", { name: /: ayrıntıları aç$/ }).map((b) => b.getAttribute("aria-label"));
    // Varsayılan sıra: dönem tıklaması (Beta 300 > Alfa 120). Uyarı rozeti kart kapalıyken gizli, açılınca görünür.
    expect(order()).toEqual(["Beta: ayrıntıları aç", "Alfa: ayrıntıları aç"]);
    expect(screen.queryByText("1 uyarı")).toBeNull();
    // Son gün, bir önceki güne göre: oran ve adet (gsc-panel biçimi).
    expect(screen.getByText("▼ %20 (−5)")).toBeTruthy();

    // "Düşenler": son günde en çok tıklama kaybeden üstte; seçim saklanır.
    fireEvent.change(screen.getByLabelText("Sıralama"), { target: { value: "drop" } });
    expect(order()).toEqual(["Alfa: ayrıntıları aç", "Beta: ayrıntıları aç"]);
    expect(window.localStorage.getItem("pcc.widget.sira")).toBe('"drop"');

    // Dönem toplamı satırları kart başına açılır.
    const toggle = screen.getAllByRole("button", { name: "28 gün toplamını göster" })[0] as HTMLElement;
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(where()).toBe("/"); // açma düğmesi kartı açmaz

    expect(screen.getByRole("radio", { name: "15 gün" }).textContent).toBe("15g");
    fireEvent.click(screen.getByRole("radio", { name: "7 gün" }));
    await waitFor(() => expect(calls).toContain("GET /api/gsc/panel?days=7&engine=all"));

    fireEvent.click(screen.getByRole("button", { name: "Beta: ayrıntıları aç" }));
    expect(where()).toBe("/trafik?site=2");
  });

  it("Dizin: bekleyen sayfalar ve motor sayıları; okunmamış sayı sıfır değil 'henüz okunmadı'", async () => {
    mockWidgetApi();
    renderUi(
      <>
        <WidgetPage />
        <Where />
      </>,
    );
    await screen.findByText(`2 site · son gün ${gun("2026-10-14")}`);

    fireEvent.click(screen.getByRole("tab", { name: "Dizin" }));
    expect(await screen.findByText("5 sayfa bekliyor")).toBeTruthy();
    expect(screen.getByText("bekleyen sayı hesaplanmadı")).toBeTruthy(); // Bing: hesaplanmadı, "0" değil
    expect(screen.getByText("bugün 3/10")).toBeTruthy();
    expect(screen.getByText("URL Denetimi tahmini")).toBeTruthy();
    expect(screen.getAllByText("henüz okunmadı")).toHaveLength(2); // özet ve site kartı (Bing)
    expect(screen.getByText("tamamı ~2 günde")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Alfa: dizin ayrıntıları" }));
    expect(where()).toBe("/trafik?site=1&bolum=dizin");
  });

  it("Dizin (Faz 55): Google'da tek sayı resmî olandır (sitemap'teki sayfalar · URL Denetimi)", async () => {
    const at = "2026-10-14T08:00:00Z";
    const pages = { total: 80, inspected: 80, indexed: 70, unknown: 2, last_inspected_at: at, source: "pcc" as const };
    mockWidgetApi(
      indexOverview([indexSite(1, "Alfa", { site_pages: pages })], {
        sitemap_totals: { total: 80, inspected: 80, indexed: 70, unknown: 2, sites: 1, last_inspected_at: at },
      }),
    );
    renderUi(<WidgetPage />);
    await screen.findByText(`2 site · son gün ${gun("2026-10-14")}`);

    fireEvent.click(screen.getByRole("tab", { name: "Dizin" }));
    // Özet satırı ve site kartı: resmî sayı, sitemap sayfa sayısıyla; bilinen adreslerin tahmini gösterilmez.
    expect(await screen.findAllByText("/ 80 sitemap sayfası")).toHaveLength(2);
    expect(screen.queryByText("URL Denetimi tahmini")).toBeNull();
    expect(screen.getAllByText("70").length).toBeGreaterThanOrEqual(2);
  });

  it("Bildirimler: tıklanan bildirim ilgili sayfayı açar; açmak okundu saymaz", async () => {
    const calls = mockWidgetApi();
    renderUi(
      <>
        <WidgetPage />
        <Where />
      </>,
    );
    await screen.findByText(`2 site · son gün ${gun("2026-10-14")}`);

    fireEvent.click(screen.getByRole("tab", { name: /Bildirimler/ }));
    fireEvent.click(await screen.findByText("Alfa: 2 sayfa dizinden çıktı"));
    expect(where()).toBe("/trafik?site=1&bolum=dizin");
    fireEvent.click(screen.getByText("Yedek alındı"));
    expect(where()).toBe("/bildirimler");
    expect(calls.some((c) => c.startsWith("POST /api/notifications"))).toBe(false);
  });

  it("Bugün sekmesi: kurallar hiç çalışmadıysa sayı '0' değil 'Ölçülmedi' gösterir", async () => {
    mockWidgetApi();
    renderUi(<WidgetPage />);

    await screen.findByText(`2 site · son gün ${gun("2026-10-14")}`); // ilk sekme yüklenmeden tıklama AuthGate'in async girişini yarıda keser
    fireEvent.click(screen.getByRole("tab", { name: "Bugün" }));
    expect(await screen.findByText("Henüz kural sonucu yok.")).toBeTruthy();
    expect(screen.queryByText("0")).toBeNull();
  });

  it("masaüstü penceresi: kart ana pencerede açılır, widget yerinde kalır; üstte tutma ve gizleme", async () => {
    mockWidgetApi();
    const original = webBridge.widget;
    const opened: (string | undefined)[] = [];
    const placements: WidgetPlacement[] = [];
    let fromTray: ((p: WidgetPlacement) => void) | undefined;
    let hidden = 0;
    webBridge.widget = {
      supported: true,
      async openMain(path) {
        opened.push(path);
      },
      async hide() {
        hidden += 1;
      },
      placement: async () => "masaustu",
      async setPlacement(p) {
        placements.push(p);
      },
      onPlacement(cb) {
        fromTray = cb;
        return () => undefined;
      },
    };
    try {
      renderUi(
        <>
          <WidgetPage />
          <Where />
        </>,
      );
      await screen.findByText(`2 site · son gün ${gun("2026-10-14")}`);

      fireEvent.click(screen.getByRole("button", { name: "Beta: ayrıntıları aç" }));
      expect(opened).toEqual(["/trafik?site=2"]);
      expect(where()).toBe("/"); // widget kendi sayfasında kalır
      fireEvent.click(screen.getByRole("button", { name: "Trafik sayfasını aç" }));
      expect(opened.at(-1)).toBe("/trafik");

      // "Her zaman üstte tut": üstte ↔ masaüstünde; tepsiden değişen konum düğmeye yansır.
      const pin = screen.getByRole("button", { name: "Her zaman üstte tut" });
      await waitFor(() => expect(pin.getAttribute("aria-pressed")).toBe("false"));
      fireEvent.click(pin);
      expect(placements).toEqual(["ustte"]);
      expect(pin.getAttribute("aria-pressed")).toBe("true");
      fireEvent.click(pin);
      expect(placements).toEqual(["ustte", "masaustu"]);
      act(() => fromTray?.("ustte"));
      expect(pin.getAttribute("aria-pressed")).toBe("true");

      fireEvent.click(screen.getByRole("button", { name: "Gizle" }));
      expect(hidden).toBe(1);
    } finally {
      webBridge.widget = original;
    }
  });

  it("tarayıcıda üstte tutma ve gizleme düğmeleri yok", async () => {
    mockWidgetApi();
    renderUi(<WidgetPage />);
    await screen.findByText(`2 site · son gün ${gun("2026-10-14")}`);
    expect(screen.queryByRole("button", { name: "Her zaman üstte tut" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Gizle" })).toBeNull();
  });
});
