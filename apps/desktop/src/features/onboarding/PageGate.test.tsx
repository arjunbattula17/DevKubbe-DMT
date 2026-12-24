// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sayfa kapısı: şart eksikken sayfa kurulmaz (POST gitmez), şart sağlanınca yenilemeden açılır, açık sayfa kapanmaz. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthContext } from "@/features/auth/context";
import { AuthGate } from "@/features/auth/AuthGate";
import { en } from "@/i18n/locales/en";
import { tr } from "@/i18n/tr";
import { markPageOpen } from "@/lib/workspace";
import { PageGate } from "./PageGate";
import { guideText, guideTitle } from "./guideText";
import { guideId, HOME_VIEW_GUIDES, PAGE_GUIDES } from "./requirements";

const g = tr.guide;
const RULES = { active_assignments: 0, quick_setup_available: true, pending: [] };
const setupOf = (analysis: string, pages = 0) => ({ desktop: true, rules: RULES, tools: {},
  projects: [{ id: 5, name: "Örnek", domain: "ornek.com", repo: false, analysis, pages, open_findings: 0, last_crawl_at: null }] });
const EMPTY = { "/api/projects": [], "/api/setup/status": { desktop: true, rules: RULES, tools: {}, projects: [] } };
const PROJECT = [{ id: 5, name: "Örnek", primary_domain: "ornek.com" }];

let routes: Record<string, unknown>;
let calls: string[];

/** Açılınca istek gönderen sayfa (Blog Merkezi gibi). */
function RealPage() {
  useEffect(() => void fetch("http://pcc.test/api/blog/refresh-all", { method: "POST" }), []);
  return <p>{"gerçek sayfa"}</p>;
}
function Where() {
  const l = useLocation();
  return <output data-testid="yer">{l.pathname + l.search}</output>;
}

function open(path: string, member?: "viewer" | "editor" | "admin") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const page = <><PageGate><RealPage /></PageGate><Where /></>;
  render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            {member ? <AuthContext.Provider value={{ server: true, me: { id: 3, role: member } as never, status: null }}>{page}</AuthContext.Provider> : page}
          </MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
  return qc;
}
const posted = () => calls.filter((c) => c.startsWith("POST"));

beforeEach(() => {
  window.localStorage.clear();
  calls = [];
  routes = { ...EMPTY };
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const { pathname } = new URL(String(input), "http://pcc.test");
    calls.push(`${init?.method ?? "GET"} ${pathname}`);
    if (pathname === "/api/auth/status") return Response.json({ mode: "desktop", version: "0.9.5", login_required: false, setup_done: true });
    const body = routes[pathname];
    if (body === 500) return Response.json({ detail: "bozuk" }, { status: 500 });
    return body === undefined ? Response.json({ detail: "yok" }, { status: 404 }) : Response.json(body);
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("sayfa kapısı", () => {
  it("proje yokken sayfa kurulmaz, istek gitmez; tek ana düğme Kurulum'un proje adımına götürür", async () => {
    open("/blog");
    expect(await screen.findByText(g.pages.blog.what)).toBeTruthy();
    expect(screen.getByText(g.sample)).toBeTruthy();
    expect(screen.queryByText("gerçek sayfa")).toBeNull();
    expect(posted()).toEqual([]);
    expect(screen.getAllByRole("button")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: g.req.project.action }));
    expect(screen.getByTestId("yer").textContent).toBe("/kurulum?adim=projects");
  });

  it("proje eklenip tarama bitince yenilemeden açılır; açılınca yoklama biter ve sayfa kapanmaz", async () => {
    const qc = open("/blog");
    await screen.findByText(g.req.project.missing);
    routes = { "/api/projects": PROJECT, "/api/setup/status": setupOf("not_crawled") };
    await act(() => qc.invalidateQueries());
    expect(await screen.findByText(g.crawlWaiting)).toBeTruthy();
    routes["/api/setup/status"] = setupOf("running");
    await act(() => qc.invalidateQueries());
    expect(await screen.findByText(g.collecting.crawl.text)).toBeTruthy();
    expect(posted()).toEqual([]);
    routes["/api/setup/status"] = setupOf("done", 3);
    await act(() => qc.invalidateQueries());
    expect(await screen.findByText("gerçek sayfa")).toBeTruthy();
    const asked = calls.filter((c) => c.includes("/api/setup/status")).length;
    routes = { ...EMPTY };
    await act(() => qc.invalidateQueries());
    expect(screen.getByText("gerçek sayfa")).toBeTruthy();
    expect(calls.filter((c) => c.includes("/api/setup/status"))).toHaveLength(asked);
  });

  it("alan adı eksikse ve tarama başarısızsa ilgili projeye götürür", async () => {
    routes["/api/projects"] = [{ id: 5, name: "Örnek", primary_domain: null }];
    routes["/api/setup/status"] = setupOf("no_domain");
    open("/gorseller");
    expect(await screen.findByText(g.domainMissing("Örnek"))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: g.req.domain.action }));
    expect(screen.getByTestId("yer").textContent).toBe("/projeler/5?sekme=settings");
    cleanup();
    routes = { "/api/projects": PROJECT, "/api/setup/status": setupOf("failed") };
    open("/blog");
    expect(await screen.findByText(g.crawlFailed("Örnek"))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: g.openProject }));
    expect(screen.getByTestId("yer").textContent).toBe("/projeler/5?sekme=pages");
  });

  it("okunamayan bilgide tanıtım değil hata ve Tekrar dene", async () => {
    routes["/api/projects"] = 500;
    open("/raporlar");
    expect(await screen.findByText(g.readError)).toBeTruthy();
    routes["/api/projects"] = PROJECT;
    fireEvent.click(screen.getByRole("button", { name: g.retry }));
    expect(await screen.findByText("gerçek sayfa")).toBeTruthy();
  });

  it("daha önce açılmış sayfa hemen çizilir; ölçüm eksik derse tanıtıma döner ve ipucu silinir", async () => {
    markPageOpen("", "raporlar", true);
    routes["/api/projects"] = 500;
    open("/raporlar");
    expect(await screen.findByText("gerçek sayfa")).toBeTruthy();
    cleanup();
    routes = { ...EMPTY };
    open("/raporlar");
    expect(await screen.findByText(g.req.project.missing)).toBeTruthy();
    expect(window.localStorage.getItem("pcc.sayfa.acilan")).toBe("[]");
  });

  it("yalnız IndexNow gönderimi olan kişi dizine ekleme sayfasını görür", async () => {
    routes = { "/api/projects": PROJECT, "/api/indexing/status": { sites: [], google: { login: { state: "idle" } } },
      "/api/gsc/panel": { empty: true, last_sync_at: null }, "/api/setup/status": { ...setupOf("done"), has: { indexing: true } } };
    open("/indeksleme?tab=requests");
    expect(await screen.findByText("gerçek sayfa")).toBeTruthy();
  });

  it("sunucuda üye: düğme yok, kimin yapacağı yazar; yönetici projeler sayfasına gider", async () => {
    open("/raporlar", "editor");
    expect(await screen.findByText(g.noProjectForYou)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    cleanup();
    routes["/api/projects"] = [{ id: 5, name: "Örnek", primary_domain: null }];
    open("/gorseller", "viewer");
    expect(await screen.findByText(new RegExp(g.askAdmin))).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    cleanup();
    routes = { ...EMPTY };
    open("/raporlar", "admin");
    fireEvent.click(await screen.findByRole("button", { name: g.req.project.action }));
    await waitFor(() => expect(screen.getByTestId("yer").textContent).toBe("/projeler"));
  });

  it("kilitlenmeyen adreste ek istek atılmaz", async () => {
    open("/takvim");
    expect(await screen.findByText("gerçek sayfa")).toBeTruthy();
    expect(calls.some((c) => c.includes("/api/setup/status"))).toBe(false);
  });
});

describe("tanıtım metinleri", () => {
  it("her kılavuzun iki dilde metni ve adı var; artık metin yok", () => {
    const guides = [...PAGE_GUIDES, ...Object.values(HOME_VIEW_GUIDES)];
    for (const x of guides) {
      expect(guideText(x)?.gains.length, guideId(x)).toBeGreaterThanOrEqual(2);
      expect(guideTitle(x).length, guideId(x)).toBeGreaterThan(1);
    }
    const ids = guides.map(guideId).sort();
    expect(Object.keys(tr.guide.pages).sort()).toEqual(ids);
    expect(Object.keys(en.guide.pages).sort()).toEqual(ids);
  });
});
