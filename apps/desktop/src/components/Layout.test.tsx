// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sol menü: gruplar açılıp kapanır, tercih hatırlanır, açık sayfanın grubu açılır, kapalı grupta uyarı kaybolmaz. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { setFirstSteps, setMenuLayout, setNarrow, setPinned, setPurposes, setSetupDone, workspaceNow } from "@/lib/workspace";
import { purposeLayout } from "@/navLayout";
import { Sidebar } from "./Layout";

const STORAGE = "pcc.menu.kapali-gruplar";

function mockApi(routes: Record<string, unknown> = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const { pathname } = new URL(String(input), "http://pcc.test");
      if (pathname === "/api/auth/status")
        return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
      const body = routes[pathname];
      if (body === undefined) return new Response(JSON.stringify({ detail: "yok" }), { status: 404, headers: { "Content-Type": "application/json" } });
      return Response.json(body);
    }),
  );
}

/** Menü dışından gezinme (sayfa içi bağlantı, arama, bildirim yerine). */
function GoTo({ to }: { to: string }) {
  const navigate = useNavigate();
  return <button type="button" aria-label={`git ${to}`} onClick={() => navigate(to)} />;
}

function renderSidebar(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            <Sidebar />
            <GoTo to="/ayarlar" />
          </MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

const header = (name: string) => screen.findByRole("button", { name: new RegExp(`^${name}`) });
const saved = () => JSON.parse(window.localStorage.getItem(STORAGE) ?? "null") as string[] | null;

beforeEach(() => {
  setSetupDone(false);
  setFirstSteps("");
  setPurposes([]);
  setMenuLayout(null);
  window.localStorage.clear();
  setNarrow(false);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("sol menü", () => {
  it("blog ile ilgili sayfalar tek grupta; ilk açılışta Sistem kapalı", async () => {
    mockApi();
    renderSidebar("/");
    const blog = await header("Blog ve Yayın");
    expect(blog.getAttribute("aria-expanded")).toBe("true");
    const list = document.getElementById(blog.getAttribute("aria-controls") ?? "");
    expect(within(list as HTMLElement).getAllByRole("link").map((a) => a.textContent)).toEqual([
      "Blog Merkezi",
      "Gündem Radarı",
      "Commit & Push & Deploy",
      "İndeksleme & Sitemap",
      "Görseller",
    ]);
    expect((await header("Sistem")).getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("link", { name: "Ayarlar" })).toBeNull();
  });

  it("Ayarlar içinde açılan eski adreslerde (ör. /projeler) Ayarlar seçili; proje ayrıntısında değil", async () => {
    mockApi();
    const first = renderSidebar("/projeler");
    expect((await header("Sistem")).getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("link", { name: "Ayarlar" }).className).toContain("text-white");
    first.unmount();
    window.localStorage.clear();
    renderSidebar("/projeler/7");
    expect((await header("Sistem")).getAttribute("aria-expanded")).toBe("false");
  });

  it("İndeksleme seçiliyken sekmeleri altında listelenir; seçili site korunur", async () => {
    mockApi();
    const first = renderSidebar("/");
    await header("Blog ve Yayın");
    expect(screen.queryByRole("list", { name: "İndeksleme & Sitemap" })).toBeNull();
    first.unmount();

    renderSidebar("/indeksleme?site=3&tab=sitemaps");
    const sub = await screen.findByRole("list", { name: "İndeksleme & Sitemap" });
    const links = within(sub).getAllByRole("link");
    expect(links.map((a) => a.textContent)).toEqual(["Dizin Durumu", "Dizine Ekleme", "Sitemap'ler", "Bağlantılar"]);
    expect(within(sub).getByRole("link", { name: "Sitemap'ler" }).getAttribute("aria-current")).toBe("true");
    expect(within(sub).getByRole("link", { name: "Bağlantılar" }).getAttribute("href")).toBe("/indeksleme?site=3&tab=connections");
  });

  it("Trafik seçiliyken sayfaları altında listelenir; başka sayfaya geçince açık site kapanır", async () => {
    mockApi();
    renderSidebar("/trafik?sekme=dizin&site=3");
    const sub = await screen.findByRole("list", { name: "Trafik" });
    // Site açıkken sekmelerin altına site ayrıntısının bölümleri (bkz. SiteNav.tsx) ikinci bir girintili liste olarak eklenir.
    expect(within(sub).getAllByRole("link").map((a) => a.textContent)).toEqual([
      "Performans",
      "Dizin",
      "Genel bakış",
      "Karşılaştırma",
      "Sorgular",
      "Sayfalar",
      "Segmentler",
      "Sorunlu sayfalar",
      "Olaylar",
      "Fırsatlar",
      "Dizin",
      "Büyüme Deneyleri",
      "Bildirimler",
      "Veri gelişi",
    ]);
    const dizinLinks = within(sub).getAllByRole("link", { name: "Dizin" });
    expect(dizinLinks[0]?.getAttribute("aria-current")).toBe("true");
    expect(dizinLinks[1]?.getAttribute("aria-current")).toBe("true");
    expect(within(sub).getByRole("link", { name: "Veri gelişi" }).getAttribute("href")).toBe("/trafik?sekme=veri-gelisi");
  });

  it("grup başlığı grubu kapatıp açar; seçim yeniden açılışta hatırlanır", async () => {
    mockApi();
    const first = renderSidebar("/");
    fireEvent.click(await header("Blog ve Yayın"));
    expect((await header("Blog ve Yayın")).getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("link", { name: "Blog Merkezi" })).toBeNull();
    expect(saved()).toContain("blog");
    first.unmount();

    renderSidebar("/");
    const blog = await header("Blog ve Yayın");
    expect(blog.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(blog);
    expect(screen.getByRole("link", { name: "Blog Merkezi" })).toBeTruthy();
    expect(saved()).not.toContain("blog");
  });

  it("menü dışından açılan sayfanın grubu kapalıysa açılır ve öğe seçili görünür", async () => {
    window.localStorage.setItem(STORAGE, JSON.stringify(["system"]));
    mockApi();
    renderSidebar("/");
    expect((await header("Sistem")).getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: "git /ayarlar" }));
    expect((await header("Sistem")).getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("link", { name: "Ayarlar" }).getAttribute("aria-current")).toBe("page");
  });

  it("açılışta açık sayfanın grubu kapalı kayıtlı olsa da açık gelir", async () => {
    window.localStorage.setItem(STORAGE, JSON.stringify(["system", "blog"]));
    mockApi();
    renderSidebar("/ayarlar");
    expect((await header("Sistem")).getAttribute("aria-expanded")).toBe("true");
    expect((await header("Blog ve Yayın")).getAttribute("aria-expanded")).toBe("false");
  });

  it("bozuk kayıt varsayılana döner", async () => {
    window.localStorage.setItem(STORAGE, "{bozuk");
    mockApi();
    renderSidebar("/");
    expect((await header("Sistem")).getAttribute("aria-expanded")).toBe("false");
    expect((await header("Genel")).getAttribute("aria-expanded")).toBe("true");
  });

  it("kapalı grubun uyarı rozeti grup başlığında görünür", async () => {
    window.localStorage.setItem(STORAGE, JSON.stringify(["general"]));
    mockApi({ "/api/calendar/summary": { today: "2026-10-16", counts: { overdue: 1, today: 2, week: 0, conditional: 0 }, due: [] } });
    renderSidebar("/blog");
    const general = await screen.findByRole("button", { name: /^Genel\s*3$/ });
    expect(general.getAttribute("aria-expanded")).toBe("false");
    expect(within(general).getByTitle("1 gecikmiş, 2 bugün vadesi gelen madde").textContent).toBe("3");

    // Grup açılınca rozet başlıktan menü öğesine geçer.
    fireEvent.click(general);
    expect(within(general).queryByText("3")).toBeNull();
    expect(within(screen.getByRole("link", { name: /^Kontrol Takvimi/ })).getByText("3")).toBeTruthy();
  });

  it("dar menü (Faz 85): yalnız simgeler, grup başlıkları yok, adlar erişilebilir kalır", async () => {
    mockApi();
    renderSidebar("/trafik?sekme=dizin");
    const toggle = await screen.findByRole("button", { name: tr.hud.side.toggle });
    expect(toggle.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
    expect(document.querySelector(".hud-side")?.className).toContain("hud-side-rail");
    expect(screen.queryByRole("button", { name: /^Blog ve Yayın/ })).toBeNull();
    // Kapalı gelen Sistem grubu dar menüde de görünür; sekme alt listesi çizilmez.
    expect(screen.getByRole("link", { name: "Ayarlar" }).getAttribute("title")).toContain("Ayarlar");
    expect(screen.queryByRole("list", { name: "Trafik" })).toBeNull();
    expect(window.localStorage.getItem("pcc.menu.dar")).toBe("1");
    fireEvent.click(screen.getByRole("button", { name: tr.hud.side.toggle }));
    expect(document.querySelector(".hud-side")?.className).not.toContain("hud-side-rail");
  });

  it("sağ tık menüsünden sabitlenen sayfa en üstte Sabitlenenler grubunda", async () => {
    mockApi();
    renderSidebar("/");
    const link = await screen.findByRole("link", { name: /^Kontrol Takvimi/ });
    fireEvent.contextMenu(link);
    const menu = screen.getByRole("menu", { name: "Kontrol Takvimi" });
    fireEvent.click(within(menu).getByRole("menuitem", { name: tr.command.menu.pin }));
    expect(screen.queryByRole("menu")).toBeNull();
    const pins = screen.getByRole("list", { name: tr.hud.side.pinned });
    expect(within(pins).getAllByRole("link").map((a) => a.textContent)).toEqual(["Kontrol Takvimi"]);
    // Sabitliyken menü "kaldır" der.
    fireEvent.contextMenu(within(pins).getByRole("link"));
    fireEvent.click(screen.getByRole("menuitem", { name: tr.command.menu.unpin }));
    expect(screen.queryByRole("list", { name: tr.hud.side.pinned })).toBeNull();
  });

  it("çözülemeyen sabit (silinmiş proje) gösterilmez", async () => {
    setPinned("/projeler/999", true);
    mockApi({ "/api/projects": [] });
    renderSidebar("/");
    await header("Genel");
    expect(screen.queryByRole("list", { name: tr.hud.side.pinned })).toBeNull();
  });

  it("sağ tık menüsü klavyeyle: ilk öğe odakta, ↓/Home/End gezinir, Esc kapatıp odağı geri verir, Tab kapatır", async () => {
    mockApi();
    renderSidebar("/");
    const link = await screen.findByRole("link", { name: /^Bildirimler/ });
    link.focus();
    fireEvent.contextMenu(link);
    const items = within(screen.getByRole("menu")).getAllByRole("menuitem");
    expect(document.activeElement).toBe(items[0]);
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
    expect(document.activeElement).toBe(items[1]);
    fireEvent.keyDown(document.activeElement!, { key: "Home" });
    expect(document.activeElement).toBe(items[0]);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(link);
    fireEvent.contextMenu(link);
    fireEvent.keyDown(document.activeElement!, { key: "Tab" });
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("yapay resize (sayfa açılışı) sağ tık menüsünü kapatmaz", async () => {
    mockApi();
    renderSidebar("/");
    fireEvent.contextMenu(await screen.findByRole("link", { name: /^Bildirimler/ }));
    window.dispatchEvent(new Event("resize"));
    expect(screen.getByRole("menu")).toBeTruthy();
  });

  it("proje sekmesinden sabitlenen sayfa sekmesiz tek kayıt olarak menüde görünür", async () => {
    setPinned("/projeler/7", true);
    mockApi({ "/api/projects": [{ id: 7, slug: "o", name: "Örnek Site", status: "active", primary_domain: "ornek.test", tags: [] }] });
    renderSidebar("/projeler/7?sekme=bulgular");
    const pins = await screen.findByRole("list", { name: tr.hud.side.pinned });
    expect(within(pins).getByRole("link").textContent).toBe("Örnek Site");
  });

  const setupBody = (projects: object[], rules: number) => ({
    "/api/projects": projects.map((x) => ({ ...x, slug: "o", status: "active", primary_domain: "ornek.test", tags: [] })),
    "/api/setup/status": { desktop: true, projects, rules: { active_assignments: rules, quick_setup_available: true, pending: [] }, tools: {} },
    "/api/indexing/status": { google: { connected: true, email: "kisi@ornek.com", login: { state: "idle" } }, chrome: { login: null }, sites: [{ engine: "google", project_id: 7 }] },
  });
  const site = { id: 7, name: "Örnek Site", domain: "ornek.test", repo: false, analysis: "done", pages: 1, open_findings: 0, last_crawl_at: null };

  const finish = () => screen.queryByRole("list", { name: tr.firstSteps.menu });

  it("ilk kullanımda yapılacak adım varsa Kurulum menünün başında; bitmiş ya da ölçülememişse menü aynı", async () => {
    mockApi(setupBody([], 0));
    const first = renderSidebar("/");
    const top = await screen.findByRole("list", { name: tr.firstSteps.menu });
    expect(within(top).getByRole("link").getAttribute("href")).toBe("/kurulum");
    expect((await header("Sistem")).getAttribute("aria-expanded")).toBe("false");
    // Üstte görünürken Sistem grubunda ikinci kez çizilmez; gruptaki öteki sayfalar durur.
    const links = () => screen.getAllByRole("link", { hidden: true }).map((a) => a.getAttribute("href"));
    expect(links().filter((x) => x === "/kurulum")).toHaveLength(1);
    expect(links()).toContain("/sistem");
    first.unmount();

    // Aynı kişi projesini ekledi: eksik adım (kural) varken öğe sürer, bitince kalkar.
    mockApi(setupBody([site], 0));
    const second = renderSidebar("/");
    await screen.findByRole("list", { name: tr.firstSteps.menu });
    second.unmount();
    mockApi(setupBody([site], 1));
    const third = renderSidebar("/");
    await header("Sistem");
    await vi.waitFor(() => expect(window.localStorage.getItem("pcc.kurulum.tamam")).toBe("1"));
    expect(finish()).toBeNull();
    // Kurulum bitince Sistem grubundaki yerine döner.
    expect(links().filter((x) => x === "/kurulum")).toHaveLength(1);
    third.unmount();

    setFirstSteps("");
    setSetupDone(false);
    mockApi();
    renderSidebar("/");
    await header("Sistem");
    await new Promise((r) => setTimeout(r, 20));
    expect(finish()).toBeNull();
  });

  it("mevcut kullanıcı (projesi var, karşılama akışından geçmemiş): adımları eksik olsa da menü aynı, ölçüm yapılmaz", async () => {
    mockApi(setupBody([site], 0));
    renderSidebar("/");
    await header("Sistem");
    await vi.waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([u]) => String(u).includes("/api/projects"))).toBe(true));
    await new Promise((r) => setTimeout(r, 30));
    expect(finish()).toBeNull();
    expect(vi.mocked(fetch).mock.calls.some(([u]) => String(u).includes("/api/setup/status"))).toBe(false);
    expect(window.localStorage.getItem("pcc.ilk-adimlar")).toBeNull();
    expect(screen.queryByRole("button", { name: new RegExp(`^${tr.hud.side.all}`) })).toBeNull();
  });

  it("yalnız mobil: mağaza hesabı bağlanınca Kurulum öğesi kalkar, proje istenmez", async () => {
    setPurposes(["mobil"]);
    setFirstSteps("acik");
    mockApi({ ...setupBody([], 0), "/api/apps": [], "/api/appstore/accounts": [] });
    const first = renderSidebar("/");
    await screen.findByRole("list", { name: tr.firstSteps.menu });
    first.unmount();
    mockApi({ ...setupBody([], 0), "/api/apps": [], "/api/appstore/accounts": [{ id: 1, last_test_ok: true }] });
    renderSidebar("/");
    await vi.waitFor(() => expect(window.localStorage.getItem("pcc.kurulum.tamam")).toBe("1"));
    expect(finish()).toBeNull();
  });

  const allPages = () => screen.findByRole("button", { name: new RegExp(`^${tr.hud.side.all}`) });
  const act = async (name: RegExp, item: string) => {
    fireEvent.contextMenu(await screen.findByRole("link", { name }));
    fireEvent.click(screen.getByRole("menuitem", { name: item }));
  };

  it("sağ tıkla gizlenen sayfa 'Tüm sayfalar'a geçer, odak onunla gider; geri alınınca yerine döner", async () => {
    mockApi();
    renderSidebar("/");
    await act(/^Gündem Radarı/, tr.command.menu.hide);
    const head = await allPages();
    expect(head.getAttribute("aria-expanded")).toBe("true");
    const list = screen.getByRole("list", { name: tr.hud.side.all });
    const link = within(list).getByRole("link", { name: "Gündem Radarı" });
    expect(document.activeElement).toBe(link);
    // Gizli öğede taşıma yok.
    fireEvent.contextMenu(link);
    expect(screen.queryByRole("menuitem", { name: tr.command.menu.up })).toBeNull();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    fireEvent.click(await header("Blog ve Yayın")); // grup kapalıyken geri alınsa da açılır
    await act(/^Gündem Radarı/, tr.command.menu.show);
    expect(screen.queryByRole("list", { name: tr.hud.side.all })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("link", { name: "Gündem Radarı" }));
    expect(workspaceNow().menu).toBeNull();
  });

  it("sağ tıkla taşınır; uçta ve gizlenemeyen sayfada komut kapalı", async () => {
    mockApi();
    renderSidebar("/");
    await act(/^Gündem Radarı/, tr.command.menu.up);
    const group = document.getElementById("menu-blog")!;
    expect(within(group).getAllByRole("link").slice(0, 2).map((a) => a.textContent)).toEqual(["Gündem Radarı", "Blog Merkezi"]);
    fireEvent.contextMenu(within(group).getAllByRole("link")[0]!);
    expect(screen.getByRole("menuitem", { name: tr.command.menu.up }).hasAttribute("disabled")).toBe(true);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    fireEvent.contextMenu(screen.getAllByRole("link").find((a) => a.getAttribute("href") === "/")!);
    expect(screen.getByRole("menuitem", { name: tr.command.menu.fixed }).hasAttribute("disabled")).toBe(true);
  });

  it("gizli sayfa adresle açılınca 'Tüm sayfalar' altında seçili; kapalıyken rozeti başlıkta", async () => {
    setMenuLayout(purposeLayout(["blog"]));
    mockApi({ "/api/calendar/summary": { today: "2026-10-16", counts: { overdue: 1, today: 2, week: 0, conditional: 0 }, due: [] } });
    const first = renderSidebar("/");
    const head = await allPages();
    expect(head.getAttribute("aria-expanded")).toBe("false");
    expect((await within(head).findByTitle(tr.calendar.navBadge(1, 2))).textContent).toBe("3");
    expect(screen.queryByRole("link", { name: /^Kontrol Takvimi/ })).toBeNull();
    first.unmount();

    renderSidebar("/takvim");
    expect((await allPages()).getAttribute("aria-expanded")).toBe("true");
    const link = within(screen.getByRole("list", { name: tr.hud.side.all })).getByRole("link", { name: /^Kontrol Takvimi/ });
    expect(link.getAttribute("aria-current")).toBe("page");
    fireEvent.click(await allPages());
    expect((await allPages()).className).toContain("hud-side-head-current");
  });
});
