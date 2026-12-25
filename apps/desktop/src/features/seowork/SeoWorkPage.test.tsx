// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 56: SEO Çalışmaları çizelgesi — hücre durumu, hücre düzenleme gövdesi, çalışma ayrıntısı ve süzgeç.
 * Faz 56b: yayın yerleri (sitelere göre özet, hücrede liste ve ekleme). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { SeoWorkBoard, SeoWorkDetail, SeoWorkLink } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { SeoWorkPage } from "./SeoWorkPage";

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

function renderPage(entry = "/seo-calismalari") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[entry]}>
            <SeoWorkPage />
          </MemoryRouter>
        </AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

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

const counts = (done: number, missing: number) => ({ yapilmadi: missing, planlandi: 0, suruyor: 0, yapildi: done, gerekmez: 0, total: 3, applicable: 3 });
const work = (id: number, title: string, category: "backlink" | "hiz", done: number, missing: number) => ({
  id, title, category, category_tr: "", description: id === 1 ? "Bot ile uçtan uca" : null, reference: null, sort_order: id,
  archived_at: null, archived_by: null, created_at: "2026-11-04T00:00:00Z", created_by: "içe aktarma",
  updated_at: "2026-11-04T00:00:00Z", updated_by: null, counts: counts(done, missing),
  links: id === 1 ? { active: 3, hosts: 2 } : { active: 0, hosts: 0 },
});

const board: SeoWorkBoard = {
  works: [work(1, "Backlink çalışması", "backlink", 2, 1), work(2, "Görsel sıkıştırma", "hiz", 0, 3)],
  projects: [
    { id: 12, slug: "ornekbagis", name: "ornekbagis", status: "active", primary_domain: "ornekbagis.com" },
    { id: 4, slug: "ornekseyahat", name: "Örnek Seyahat", status: "active", primary_domain: "www.ornekseyahat.com" },
    { id: 6, slug: "ornekgezi", name: "Örnek Gezi", status: "active", primary_domain: "ornekgezi.example.com" },
  ],
  cells: [
    { work_id: 1, project_id: 12, status: "yapildi", status_tr: "Yapıldı", work_date: "2026-10-28", note: "29 bağlantı", evidence: null, updated_at: "2026-11-04T00:00:00Z", updated_by: "içe aktarma" },
    { work_id: 1, project_id: 6, status: "yapildi", status_tr: "Yapıldı", work_date: "2026-11-03", note: null, evidence: null, updated_at: "2026-11-04T00:00:00Z", updated_by: "içe aktarma" },
  ],
  link_counts: [
    { work_id: 1, project_id: 12, active: 2, followed: 2, verified: 2 },
    { work_id: 1, project_id: 6, active: 1, followed: 1, verified: 1 },
  ],
};

const link = (id: number, projectId: number, url: string, platform: string, status: SeoWorkLink["status"] = "dogrulandi"): SeoWorkLink => ({
  id, work_id: 1, project_id: projectId, url, host: new URL(url).hostname, platform, kind: "yazi", title: null, target_url: null, anchor: null,
  rel: "takipli", status, published_on: "2026-10-28", verified_on: null, note: null, source: "backlink_bot", kind_tr: "", status_tr: "",
  rel_tr: "", source_tr: "", created_at: "2026-11-04T00:00:00Z", created_by: "içe aktarma", updated_at: "2026-11-04T00:00:00Z", updated_by: "içe aktarma",
});
const links: SeoWorkLink[] = [
  link(1, 12, "https://ornekbagis.wordpress.com/2026/10/28/a/", "WordPress.com"),
  link(2, 6, "https://ornekgeziotravel.wordpress.com/2026/11/03/b/", "WordPress.com"),
  link(3, 12, "https://about.me/ornekbagis", "About.me"),
  link(4, 6, "https://eski.test/x", "Eski", "kaldirildi"),
];
const detail: SeoWorkDetail = {
  work: board.works[0]!, projects: board.projects, cells: board.cells, links,
  history: [{ id: 1, project_id: 12, project_name: "ornekbagis", from_status: null, to_status: "yapildi", from_status_tr: null, to_status_tr: "Yapıldı", work_date: "2026-10-28", note: "Backlink botu kayıtlarından içe aktarıldı", actor: "içe aktarma", created_at: "2026-11-04T00:00:00Z" }],
};

describe("SEO Çalışmaları", () => {
  it("çizelgede yapılan ve eksik projeleri gösterir, hücreyi kaydeder", async () => {
    const fetchFn = mockApi((url, init) => {
      if (url.pathname === "/api/seo-works" && init?.method !== "POST") return { status: 200, body: board };
      if (url.pathname === "/api/seo-works/1" && init?.method !== "POST") return { status: 200, body: detail };
      if (url.pathname === "/api/seo-works/1/projects/4" && init?.method === "POST")
        return { status: 200, body: { ...board.cells[0], project_id: 4 } };
      return undefined;
    });
    renderPage();
    const row = (await screen.findByRole("button", { name: "Backlink çalışması" })).closest("tr")!;
    expect(within(row).getByText("1 projede yapılmadı")).toBeTruthy();
    expect(within(row).getByText("2 / 3 projede yapıldı")).toBeTruthy();
    // Örnek Seyahat hücresi "Yapılmadı"; tıklanınca düzenleme penceresi açılır.
    const cell = within(row).getByTitle(/^Örnek Seyahat · Backlink çalışması: Yapılmadı/);
    fireEvent.click(cell);
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByPlaceholderText(/Bu projede ne yapıldı/), { target: { value: "  12 bağlantı  " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Kaydet" }));
    await waitFor(() => expect(fetchFn.mock.calls.some(([u, i]) => String(u).endsWith("/api/seo-works/1/projects/4") && i?.method === "POST")).toBe(true));
    const call = fetchFn.mock.calls.find(([u, i]) => String(u).endsWith("/api/seo-works/1/projects/4") && i?.method === "POST")!;
    expect(JSON.parse(String(call[1]!.body))).toEqual({ status: "yapildi", work_date: null, note: "12 bağlantı", evidence: null });
  });

  it("tür süzgeci", async () => {
    mockApi((url) => (url.pathname === "/api/seo-works" ? { status: 200, body: board } : undefined));
    renderPage();
    await screen.findByRole("button", { name: "Backlink çalışması" });
    fireEvent.change(screen.getByLabelText("Tüm türler"), { target: { value: "hiz" } });
    expect(screen.queryByRole("button", { name: "Backlink çalışması" })).toBeNull();
    expect(screen.getByRole("button", { name: "Görsel sıkıştırma" })).toBeTruthy();
  });

  it("adresteki çalışma ayrıntıyı (not, projeler, geçmiş) açar", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/seo-works") return { status: 200, body: board };
      if (url.pathname === "/api/seo-works/1") return { status: 200, body: detail };
      return undefined;
    });
    renderPage("/seo-calismalari?calisma=1");
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("Bot ile uçtan uca")).toBeTruthy();
    expect(within(dialog).getByText(/Yapıldı · 28 Eki 2026 · Backlink botu/)).toBeTruthy();
    expect(within(dialog).getAllByText("Yapılmadı").length).toBe(1); // Örnek Seyahat
  });

  it("yayın yerlerini sitelere göre toplar; alt alan adları aynı platform sayılır, kaldırılan sayılmaz", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/seo-works") return { status: 200, body: board };
      if (url.pathname === "/api/seo-works/1") return { status: 200, body: detail };
      return undefined;
    });
    renderPage("/seo-calismalari?calisma=1");
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("3 yayın yeri · 2 farklı site · 2 projede")).toBeTruthy();
    const wp = within(dialog).getByText("WordPress.com").closest("tr")!;
    expect(within(wp).getByText("2 / 3 projede")).toBeTruthy();
    expect(within(wp).getByRole("link", { name: "Örnek Gezi" }).getAttribute("href")).toBe("https://ornekgeziotravel.wordpress.com/2026/11/03/b/");
    expect(within(dialog).queryByText("Eski")).toBeNull();
    fireEvent.click(within(dialog).getByRole("radio", { name: "Tüm bağlantılar" }));
    expect(within(dialog).getByText("Eski")).toBeTruthy(); // tüm listede kaldırılan da görünür
  });

  it("hücre penceresinde projenin yayın yerleri listelenir ve yenisi eklenir", async () => {
    const fetchFn = mockApi((url, init) => {
      if (url.pathname === "/api/seo-works" && init?.method !== "POST") return { status: 200, body: board };
      if (url.pathname === "/api/seo-works/1" && init?.method !== "POST") return { status: 200, body: detail };
      if (url.pathname === "/api/seo-works/1/projects/12/links" && init?.method === "POST") return { status: 200, body: links[0] };
      return undefined;
    });
    renderPage();
    const row = (await screen.findByRole("button", { name: "Backlink çalışması" })).closest("tr")!;
    expect(within(row).getByText("3 yayın yeri · 2 site")).toBeTruthy();
    fireEvent.click(within(row).getByTitle(/^ornekbagis · Backlink çalışması: Yapıldı · 28 Eki 2026 · 2 yayın yeri/));
    const cellDialog = await screen.findByRole("dialog");
    expect(await within(cellDialog).findByText("About.me")).toBeTruthy();
    expect(within(cellDialog).queryByText("Eski")).toBeNull(); // başka projenin kaydı
    fireEvent.click(within(cellDialog).getByRole("button", { name: "Yayın yeri ekle" }));
    const linkDialog = (await screen.findAllByRole("dialog")).at(-1)!;
    fireEvent.change(within(linkDialog).getByPlaceholderText("https://"), { target: { value: " https://haber.test/kurban " } });
    fireEvent.change(within(linkDialog).getByPlaceholderText(/Blogger, WordPress/), { target: { value: "Haber Sitesi" } });
    fireEvent.change(within(linkDialog).getByDisplayValue("Yazı"), { target: { value: "tanitim" } });
    fireEvent.click(within(linkDialog).getByRole("button", { name: "Kaydet" }));
    await waitFor(() => expect(fetchFn.mock.calls.some(([u, i]) => String(u).endsWith("/api/seo-works/1/projects/12/links") && i?.method === "POST")).toBe(true));
    const call = fetchFn.mock.calls.find(([u, i]) => String(u).endsWith("/api/seo-works/1/projects/12/links") && i?.method === "POST")!;
    expect(JSON.parse(String(call[1]!.body))).toMatchObject({
      url: "https://haber.test/kurban", platform: "Haber Sitesi", kind: "tanitim", status: "yayinda", rel: "bilinmiyor", target_url: "https://ornekbagis.com",
    });
  });
});
