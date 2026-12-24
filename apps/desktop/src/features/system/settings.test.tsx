// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ayarlar düzeni: bölüm menüsü, eski adreslerin yönlenmesi ve bölümler arasında korunan kaydedilmemiş taslak. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { ClaudePage } from "@/features/claude/ClaudePage";
import { tr } from "@/i18n/tr";
import { SettingsLayout } from "./SettingsLayout";
import { CrawlSettings, GeneralSettings, IndexingSettings } from "./SettingsPage";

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

function Where() {
  const { pathname } = useLocation();
  return <output aria-label="adres">{pathname}</output>;
}

function renderSettings(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route element={<SettingsLayout />}>
                <Route path="/ayarlar" element={null} />
                <Route path="/ayarlar/genel" element={<GeneralSettings />} />
                <Route path="/ayarlar/tarama" element={<CrawlSettings />} />
                <Route path="/ayarlar/indeksleme" element={<IndexingSettings />} />
              </Route>
            </Routes>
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
});

const where = () => screen.getByLabelText("adres").textContent;

describe("Ayarlar", () => {
  it("/ayarlar genel bölüme, eski #tarama bağlantısı tarama bölümüne gider", async () => {
    mockApi((url) => (url.pathname === "/api/settings" ? { status: 200, body: { "appearance.theme": "light" } } : undefined));
    renderSettings("/ayarlar");
    await waitFor(() => expect(where()).toBe("/ayarlar/genel"));
    cleanup();
    renderSettings("/ayarlar#tarama");
    await waitFor(() => expect(where()).toBe("/ayarlar/tarama"));
    expect(screen.getByRole("link", { name: "Tarama ve izleme" }).getAttribute("aria-current")).toBe("page");
  });

  it("menü grupları gösterilir; sunucuya bağlı değilken hesap ve kullanıcılar görünmez", async () => {
    mockApi((url) => (url.pathname === "/api/settings" ? { status: 200, body: { "appearance.theme": "light" } } : undefined));
    renderSettings("/ayarlar/genel");
    expect(await screen.findByRole("link", { name: "Projeler" })).toBeTruthy();
    for (const name of ["Claude", "Kurallar", "Yedekler ve taşıma", "Denetim kaydı", "Hakkında"]) expect(screen.getByRole("link", { name })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Hesabım" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Kullanıcılar ve ajanlar" })).toBeNull();
  });

  it("bölüm değişince kaydedilmemiş değişiklikler kaybolmaz; tema seçeneği yok (her zaman koyu)", async () => {
    const state: Record<string, unknown> = { "crawl.uptime_minutes": 5, "crawl.max_depth": 2 };
    mockApi((url) => (url.pathname === "/api/settings" ? { status: 200, body: { ...state } } : undefined));
    renderSettings("/ayarlar/tarama");

    const uptime = () => screen.getByLabelText("Erişilebilirlik kontrolü (dakika)") as HTMLInputElement;
    fireEvent.change(await screen.findByLabelText("Erişilebilirlik kontrolü (dakika)"), { target: { value: "10" } });
    expect(screen.getByText("Kaydedilmemiş değişiklikler var")).toBeTruthy();

    // Genel bölüme geç (tema seçeneği yok), tarama bölümüne dön.
    fireEvent.click(screen.getByRole("link", { name: "Genel" }));
    await screen.findByText("Bölge ve takvim");
    expect(screen.queryByLabelText("Tema")).toBeNull();
    expect(screen.getByText("Kaydedilmemiş değişiklikler var")).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Tarama ve izleme" }));
    await waitFor(() => expect((screen.getByLabelText("İç bağlantı takip derinliği") as HTMLInputElement).value).toBe("2"));
    expect(uptime().value).toBe("10");

    // Vazgeç: taslak sunucudaki değerlere döner, çubuk kalkar.
    fireEvent.click(screen.getByRole("button", { name: "Vazgeç" }));
    expect(uptime().value).toBe("5");
    expect(screen.queryByText("Kaydedilmemiş değişiklikler var")).toBeNull();
  });

  it("eski GSC kutusu yalnız eski araç kullanılmışsa görünür", async () => {
    const legacy = { source_path: "C:/veri/gsc.db", source_exists: false, latest: null, history_rows: 0 };
    let body: Record<string, unknown> = { ...legacy, configured: false };
    const fn = mockApi((url) =>
      url.pathname === "/api/settings" ? { status: 200, body: { "legacy.gsc_db_path": "" } }
        : url.pathname === "/api/legacy/gsc" ? { status: 200, body } : undefined);
    renderSettings("/ayarlar/indeksleme");
    await waitFor(() => expect(fn.mock.calls.some(([u]) => String(u).includes("/api/legacy/gsc"))).toBe(true));
    expect(await screen.findByText(tr.settings.inspectDailyLimit)).toBeTruthy();
    expect(screen.queryByText(tr.settings.sections.legacy)).toBeNull();
    // Kullanılan kurulumda ve alanı bilmeyen eski çekirdekte kutu yerinde.
    for (body of [{ ...legacy, configured: true }, legacy]) {
      cleanup();
      renderSettings("/ayarlar/indeksleme");
      expect(await screen.findByText(tr.settings.sections.legacy)).toBeTruthy();
    }
  });

  it("ayarlar okunamazsa bölüm süresiz beklemez, hatayı gösterir", async () => {
    mockApi((url) => (url.pathname === "/api/settings" ? { status: 500, body: { detail: "Ayarlar okunamadı (test)" } } : undefined));
    renderSettings("/ayarlar/genel");
    expect(await screen.findByText("Ayarlar okunamadı (test)")).toBeTruthy();
  });
});

describe("Claude ayarları", () => {
  it("otomasyon anahtarı okunamazsa kutu ve 'otomasyon açık' ipucu çizilmez; onay listesi hatası 'bekleyen yok' sayılmaz", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/claude/kill-switch") return { status: 500, body: { detail: "anahtar okunamadı" } };
      if (url.pathname === "/api/claude/approvals") return { status: 500, body: { detail: "onaylar okunamadı" } };
      return undefined;
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <CoreProvider>
          <AuthGate>
            <MemoryRouter><ClaudePage /></MemoryRouter>
          </AuthGate>
        </CoreProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("anahtar okunamadı")).toBeTruthy();
    expect(await screen.findByText("onaylar okunamadı")).toBeTruthy();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByText(tr.claude.killSwitch.hintOff)).toBeNull();
    expect(screen.queryByText(tr.claude.approvals.empty)).toBeNull();
  });
});
