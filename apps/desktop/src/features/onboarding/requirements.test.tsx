// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sayfa şartları: eksik → tanıtım, toplanıyor, ölçülemeyen kilitlemez, eski veri açar, okuma hatası tanıtım değildir. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { SetupAnalysis } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { NAV } from "@/nav";
import { guideFor, HOME_VIEW_GUIDES, type Inputs, NEVER_LOCKED, PAGE_GUIDES, pageState, reqState, type Source } from "./requirements";
import { toSource, useRequirements } from "./useRequirements";

const ok = <T,>(data: T): Source<T> => ({ state: "ok", data });
const setup = (analysis: SetupAnalysis | null, over: { pages?: number; findings?: number; rules?: number; tools?: object } = {}) =>
  ok({
    projects: analysis === null ? [] : [{ id: 1, name: "Örnek", domain: "ornek.com", repo: false, analysis, pages: over.pages ?? 0,
      open_findings: over.findings ?? 0, last_crawl_at: null }],
    rules: { active_assignments: over.rules ?? 0, quick_setup_available: true, pending: [] },
    tools: over.tools ?? {},
  });

/** Boş kurulum: her şey okundu, hiçbir şey yok. */
const inputs = (over: Partial<Inputs> = {}): Inputs => ({
  projects: ok([]), setup: setup(null, { tools: { claude: { found: false } } }), indexing: ok({ sites: [] }),
  traffic: ok({ empty: true as const, last_sync_at: null }), repos: ok({ repos: [], unconfigured: [] }), coolify: ok({ servers: [] }), apps: ok([]),
  storeAccounts: ok([]),
  inbox: ok({ projects: [], counts: { total: 0, new: 0, last_day: 0, last_week: 0 } }),
  radar: ok({ projects_enabled: 0, runs: { fetch: null, evaluate: null, digest: null }, counts: { total: 0 } } as never),
  growth: ok({ counts: {} } as never), server: false, ...over,
});
const site = { projects: ok([{ id: 1, name: "Örnek", primary_domain: "ornek.com" }]) };
const at = (path: string, over: Partial<Inputs> = {}) => {
  const [pathname, search] = path.split("?");
  return pageState(guideFor(pathname!, search)!, inputs(over));
};

describe("sayfa şartları", () => {
  it("boş kurulumda şartı olan her sayfa tanıtımdır ve ilk eksik şartı gösterir", () => {
    for (const g of [...PAGE_GUIDES, ...Object.values(HOME_VIEW_GUIDES)])
      expect(pageState(g, inputs()), `${g.path} ${g.tab ?? ""}`).toMatchObject({ state: "intro", target: g.needs[0] });
  });

  it("alan adı yoksa hedef alan adı; tarama başlamadıysa ya da sürüyorsa toplanıyor; başarısızsa hata", () => {
    expect(at("/blog", { projects: ok([{ id: 1, name: "Örnek", primary_domain: null }]), setup: setup("no_domain") })).toMatchObject({ state: "intro", target: "domain" });
    expect(at("/blog", { ...site, setup: setup("not_crawled") })).toMatchObject({ state: "collecting", target: "crawl", waiting: true });
    expect(at("/blog", { ...site, setup: setup("running") })).toMatchObject({ state: "collecting", waiting: false });
    expect(at("/blog", { ...site, setup: setup("failed") })).toMatchObject({ state: "error", target: "crawl" });
    // Tarama bitti ama sonuç sıfır: sayfa kendi boş durumunu gösterir.
    expect(at("/blog", { ...site, setup: setup("done") }).state).toBe("open");
    // Taramayı beklemeyen sayfa hemen açılır.
    expect(at("/kontroller", { ...site, setup: setup("not_crawled") }).state).toBe("open");
  });

  it("daha önce verisi olan sayfa şart eksilse de açıktır", () => {
    expect(at("/blog", { projects: ok([{ id: 1, name: "Örnek", primary_domain: null }]), setup: setup("no_domain", { pages: 4 }) }).state).toBe("open");
    expect(at("/blog", { ...site, setup: setup("failed", { pages: 4 }) }).state).toBe("open");
    expect(at("/bulgular", { ...site, setup: setup("done", { findings: 2 }) }).state).toBe("open");
    expect(at("/trafik", { traffic: ok({ empty: false as const, last_sync_at: null }) }).state).toBe("open");
  });

  it("ölçülemeyen şart kilitlemez; okuma hatası tanıtım değil hatadır", () => {
    const radar = ok({ projects_enabled: 1, runs: { fetch: {}, evaluate: null, digest: null }, counts: { total: 0 } } as never);
    // Sunucuda araç listesi boş gelir: Claude ölçülemedi.
    expect(at("/gundem", { ...site, setup: setup("done"), radar }).state).toBe("open");
    expect(at("/gundem", { ...site, setup: setup("done", { tools: { claude: { found: false } } }), radar })).toMatchObject({ state: "intro", target: "claude" });
    expect(at("/trafik", { indexing: { state: "unavailable" }, traffic: { state: "unavailable" } }).state).toBe("open");
    expect(at("/blog", { projects: { state: "error" } }).state).toBe("error");
    // Eski veri var mı bilinmeden tanıtım yok.
    expect(at("/trafik", { traffic: { state: "error" } }).state).toBe("error");
    expect(at("/trafik", { traffic: { state: "loading" } }).state).toBe("loading");
  });

  it("arama: herhangi bir motorun eşleşmesi yeter; ilk veri gelmediyse toplanıyor", () => {
    for (const engine of ["google", "bing"] as const) {
      const indexing = ok({ sites: [{ engine, project_id: 1 }] });
      expect(at("/trafik", { indexing }), engine).toMatchObject({ state: "collecting", target: "search" });
      expect(at("/trafik", { indexing, traffic: ok({ empty: true as const, last_sync_at: "2026-12-01T00:00:00Z" }) }).state).toBe("open");
    }
    expect(at("/trafik", { indexing: ok({ sites: [{ engine: "google", project_id: null }] }) }).state).toBe("intro");
  });

  it("yayın sayfası klasörü tanımsız projede de açılır; ekip yalnız sunucuda", () => {
    expect(at("/yayin", { repos: ok({ repos: [], unconfigured: [{ project_id: 1, name: "Örnek" }] }) }).state).toBe("open");
    expect(at("/ekip", { server: true }).state).toBe("open");
  });

  it("Coolify: etkin sunucu yoksa eksik, ilk eşitleme olmadıysa toplanıyor", () => {
    const s = { id: 1, name: "x", base_url: "https://ornek.com", enabled: true, insecure: false, version: null, last_ok_at: null, last_error: null, app_count: 0 };
    expect(reqState("coolify", inputs({ coolify: ok({ servers: [{ ...s, enabled: false }] }) }))).toBe("missing");
    expect(reqState("coolify", inputs({ coolify: ok({ servers: [s] }) }))).toBe("collecting");
    expect(reqState("coolify", inputs({ coolify: ok({ servers: [{ ...s, last_error: "x" }] }) }))).toBe("ok");
  });
});

/** Sol menüde alt listesi olmayan sayfaların sekmeleri (menü taraması bunları görmez). */
const OTHER_TABS = [
  ...["konular", "stratejiler", "raporlar", "kaynaklar", "siteler", "ayarlar"].map((t) => ["/gundem", t] as const),
  ...["apps", "accounts"].map((t) => ["/uygulamalar", t] as const),
  ...["messages", "sources"].map((t) => ["/gelen-mesajlar", t] as const),
];

describe("kılavuz kapsamı", () => {
  it("menüdeki her sayfa ve sekme kılavuzda ya da asla kilitlenmez listesinde", () => {
    const check = (path: string, param?: string, tab?: string) => {
      const q = param ? `?${param}=${tab}` : "";
      const guide = guideFor(path, q);
      expect(guide !== null || NEVER_LOCKED.includes(`${path}${q}`), `${path}${q}`).toBe(true);
      // Sekme kendi kılavuzuyla eşleşir, sessizce ilk sekmeye düşmez.
      if (guide && param) expect(guide.tab, `${path}${q}`).toBe(tab);
    };
    for (const item of NAV.flatMap((g) => g.items)) {
      if (item.sub) for (const t of item.sub.items) check(item.path, item.sub.param, t.value);
      else check(item.path);
    }
    for (const [path, tab] of OTHER_TABS) check(path, "sekme", tab);
  });

  it("bağlantı kurulan yerler, ayarlar ve ayrıntı adresleri kilitlenmez", () => {
    for (const href of NEVER_LOCKED) {
      const [path, q] = href.split("?");
      expect(guideFor(path!, q), href).toBeNull();
    }
    for (const path of ["/projeler", "/projeler/5", "/ayarlar/sunucu", "/uygulamalar/3", "/sayfalar/9"]) expect(guideFor(path)).toBeNull();
    expect(guideFor("/trafik", "?site=5")).toBeNull();
    expect(guideFor("/trafik", "?sekme=yok")?.tab).toBe("performans");
    expect(guideFor("/indeksleme", "?tab=history")?.tab).toBe("requests"); // eski sekme adı
  });
});

describe("kaynak okuma", () => {
  it("eldeki veri hatadan önceliklidir; 4xx ölçülemedi, diğerleri hata", () => {
    expect(toSource({ data: 1, error: new Error("x") })).toEqual({ state: "ok", data: 1 });
    expect(toSource({ data: undefined, error: null })).toEqual({ state: "loading" });
    expect(toSource({ data: undefined, error: new ApiError(403, "yetki yok") }).state).toBe("unavailable");
    expect(toSource({ data: undefined, error: new ApiError(500, "çöktü") }).state).toBe("error");
  });
});

function Probe({ path }: { path: string }) {
  const s = useRequirements(guideFor(path));
  return <output>{`${s.state}:${s.target ?? ""}`}</output>;
}

function probe(path: string, routes: Record<string, unknown>) {
  const paths: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: string) => {
    const { pathname } = new URL(String(input), "http://pcc.test");
    paths.push(pathname);
    if (pathname === "/api/auth/status") return Response.json({ mode: "desktop", version: "0.9.5", login_required: false, setup_done: true });
    return pathname in routes ? Response.json(routes[pathname]) : Response.json({ detail: "yok" }, { status: 404 });
  }));
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <CoreProvider><AuthGate><Probe path={path} /></AuthGate></CoreProvider>
    </QueryClientProvider>,
  );
  return paths;
}

describe("useRequirements", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    setEndpoint(null);
  });

  it("projesiz kurulumda Blog tanıtıma döner; ilgisiz kaynak istenmez", async () => {
    const status = { desktop: true, projects: [], rules: { active_assignments: 0, quick_setup_available: true, pending: [] }, tools: {} };
    const paths = probe("/blog", { "/api/projects": [], "/api/setup/status": status });
    expect(await screen.findByText("intro:project")).toBeTruthy();
    for (const p of ["/api/indexing/status", "/api/gsc/panel", "/api/inbox", "/api/radar", "/api/apps", "/api/appstore/accounts", "/api/localrepo/pending"]) expect(paths).not.toContain(p);
  });

  it("Uygulamalar: hesap yoksa tanıtım, bağlıysa açık; uygulaması olan kullanıcıda hesap hiç sorulmaz", async () => {
    probe("/uygulamalar", { "/api/projects": [], "/api/apps": [], "/api/appstore/accounts": [] });
    expect(await screen.findByText("intro:store")).toBeTruthy();
    cleanup();
    probe("/uygulamalar", { "/api/projects": [], "/api/apps": [], "/api/appstore/accounts": [{ id: 1, last_test_ok: null }] });
    expect(await screen.findByText("open:")).toBeTruthy();
    cleanup();
    const paths = probe("/uygulamalar", { "/api/projects": [], "/api/apps": [{ id: 1 }] });
    expect(await screen.findByText("open:")).toBeTruthy();
    expect(paths).not.toContain("/api/appstore/accounts");
  });

  it("Trafik: eşleşme yok ve eski veri yoksa tanıtım; şartsız sayfa hemen açık ve ek istek yok", async () => {
    probe("/trafik", { "/api/projects": [], "/api/indexing/status": { sites: [], google: { login: { state: "idle" } } }, "/api/gsc/panel": { empty: true, last_sync_at: null } });
    expect(await screen.findByText("intro:search")).toBeTruthy();
    cleanup();
    const paths = probe("/takvim", { "/api/projects": [] });
    expect(await screen.findByText("open:")).toBeTruthy();
    expect(paths).not.toContain("/api/setup/status");
    expect(paths).not.toContain("/api/indexing/status");
  });
});
