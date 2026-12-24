// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sayfa yardımı: menüdeki ve Ayarlar'daki her sayfanın metni var; pencere aynı metni gösterir; terimler açıklanır. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { PageHeader } from "@/components/ui";
import { AuthGate } from "@/features/auth/AuthGate";
import { SETTINGS_MENU } from "@/features/system/settingsMenu";
import { en } from "@/i18n/locales/en";
import { tr } from "@/i18n/tr";
import { NAV } from "@/nav";
import { HELP_PAGES, helpFor, helpOf } from "./helpPages";
import { PageHelp } from "./PageHelp";
import { guideId, HOME_VIEW_GUIDES, NEVER_LOCKED, PAGE_GUIDES } from "./requirements";
import { splitTerms, termsIn } from "./terms";

const h = tr.guide.help;
const ROUTES: Record<string, unknown> = {
  "/api/auth/status": { mode: "desktop", version: "0.9.5", login_required: false, setup_done: true },
  "/api/projects": [],
  "/api/setup/status": { desktop: true, rules: { active_assignments: 0, quick_setup_available: true, pending: [] }, tools: {}, projects: [] },
};
const split = (address: string) => address.split("?") as [string, string?];

describe("her sayfanın yardım metni var", () => {
  it("menüdeki sayfalar ve sekmeleri: yardım metni ve menü ipucu", () => {
    for (const item of NAV.flatMap((g) => g.items)) {
      expect(tr.hud.navHints[item.path], `navHints ${item.path}`).toBeTruthy();
      expect(en.hud.navHints[item.path], `en navHints ${item.path}`).toBeTruthy();
      expect(helpFor(item.path), `yardım ${item.path}`).not.toBeNull();
      for (const tab of item.sub?.items ?? []) {
        const search = `?${item.sub?.param}=${tab.value}`;
        expect(helpFor(item.path, search), `yardım ${item.path}${search}`).not.toBeNull();
      }
    }
  });

  it("Ayarlar bölümleri, hiç kilitlenmeyen adresler ve ayrıntı sayfaları", () => {
    const addresses = [
      ...SETTINGS_MENU.flatMap((g) => g.items.map((i) => i.path)), ...NEVER_LOCKED, ...Object.keys(HELP_PAGES),
      "/projeler/7", "/sayfalar/12", "/uygulamalar/3", "/stratejiler/genel", "/kurallar/BLOG-001", "/trafik?site=1",
    ];
    for (const a of addresses) expect(helpFor(...split(a)), a).not.toBeNull();
    // Sekme kendi metnini alır, sayfanın ilk sekmesininkini değil.
    expect(helpFor("/gundem", "?sekme=kaynaklar")?.id).toBe("gundem-kaynaklar");
    expect(helpFor("/projeler/kesif")?.id).toBe("projeler-kesif");
    expect(helpFor("/olmayan-sayfa")).toBeNull();
  });

  it("tanıtımı olan sayfada metin tanıtımla aynı yerden gelir; ilk iş iki dilde de yazılı", () => {
    const guides = [...PAGE_GUIDES, ...Object.values(HOME_VIEW_GUIDES)];
    for (const guide of guides) {
      const id = guideId(guide);
      expect(helpOf(guide)?.what, id).toBe((tr.guide.pages as Record<string, { what: string }>)[id]?.what);
      expect(en.guide.help.first[id], `en ${id}`).toBeTruthy();
    }
    // Artık kullanılmayan metin kalmaz, iki dilin anahtarları aynıdır.
    expect(Object.keys(h.first).sort()).toEqual(guides.map(guideId).sort());
    expect(Object.keys(en.guide.help.first).sort()).toEqual(Object.keys(h.first).sort());
    expect(Object.keys(en.guide.help.other).sort()).toEqual(Object.keys(h.other).sort());
  });
});

describe("terimler", () => {
  it("ilk geçiş işaretlenir; ek alan ve büyük İ ile başlayan yazılış bulunur, kelimenin ortası bulunmaz", () => {
    expect(splitTerms("Kuralları aç, kural yaz.")).toEqual([{ key: "rule", word: "Kuralları" }, " aç, kural yaz."]);
    expect(splitTerms("İndeksleme ve dizine ekleme").filter((p) => typeof p !== "string")).toEqual([{ key: "index", word: "İndeksleme" }]);
    expect(termsIn(["alttarama"])).toEqual([]);
    expect(splitTerms("SEO, GEO, commit ve push", 2).filter((p) => typeof p !== "string")).toHaveLength(2);
    expect(termsIn(["SEO", "Yine SEO ve Search Console"]).map((t) => t.key)).toEqual(["seo", "gsc"]);
  });
});

describe("başlıktaki düğme", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.stubGlobal("fetch", vi.fn(async (u: string) => {
      const { pathname } = new URL(String(u), "http://pcc.test");
      const body = ROUTES[pathname];
      return body === undefined ? Response.json({ detail: "yok" }, { status: 404 }) : Response.json(body);
    }));
    // jsdom'da <dialog> açılıp kapanmaz.
    HTMLDialogElement.prototype.showModal = function () { this.open = true; };
    HTMLDialogElement.prototype.close = function () { this.open = false; };
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    setEndpoint(null);
  });

  const show = (path: string, ui = <PageHeader title="Başlık" subtitle="SEO çalışmaları" />) =>
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <CoreProvider><AuthGate><MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter></AuthGate></CoreProvider>
      </QueryClientProvider>,
    );

  it("şartı olan sayfada ne işe yaradığı, ilk iş, gerekenler ve terimler görünür; kapanınca gider", async () => {
    show("/raporlar");
    fireEvent.click(await screen.findByRole("button", { name: h.button }));
    const box = screen.getByRole("dialog", { name: h.button });
    expect(within(box).getByText(tr.guide.pages.raporlar.what)).toBeTruthy();
    expect(within(box).getByText(h.first.raporlar ?? "")).toBeTruthy();
    expect(await within(box).findByText(tr.guide.reqState.missing)).toBeTruthy();
    expect(within(box).getByText(tr.guide.terms.items.seo.text)).toBeTruthy();
    fireEvent.click(within(box).getByRole("button", { name: tr.common.close }));
    expect(screen.queryByText(tr.guide.pages.raporlar.what)).toBeNull();
  });

  it("şartı olmayan sayfada kurulacak bir şey olmadığı yazar; tanınmayan adreste düğme yok", async () => {
    const { unmount } = show("/ayarlar/menu", <PageHelp />);
    fireEvent.click(await screen.findByRole("button", { name: h.button }));
    expect(screen.getByText(tr.settings.pageIntro.menu)).toBeTruthy();
    expect(screen.getByText(h.noNeeds)).toBeTruthy();
    unmount();
    show("/olmayan-sayfa");
    expect(await screen.findByText("Başlık")).toBeTruthy();
    expect(screen.queryByRole("button", { name: h.button })).toBeNull();
  });

  it("terim odakla açılır, Esc kapatır; ayrıntı sayfasının alt başlığında terim aranmaz", async () => {
    const { unmount } = show("/seo-calismalari");
    const term = await screen.findByRole("button", { name: "SEO" });
    const tip = document.getElementById(term.getAttribute("aria-describedby") ?? "");
    expect(tip?.textContent).toBe(tr.guide.terms.items.seo.text);
    expect(tip?.hidden).toBe(true);
    fireEvent.focus(term);
    expect(tip?.hidden).toBe(false);
    fireEvent.keyDown(term, { key: "Escape" });
    expect(tip?.hidden).toBe(true);
    unmount();
    show("/projeler/7");
    expect(await screen.findByText("SEO çalışmaları")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "SEO" })).toBeNull();
  });
});
