// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 59: Gelen Mesajlar — liste, süzgeç isteği, mesaj penceresi (okundu sayma, durum, not) ve bağlantı penceresi
 * (anahtar üretme; anahtar yalnız gönderilir). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { InboxList, InboxMessage, InboxOverview, InboxProject } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { InboxPage, newToken } from "./InboxPage";

type Handler = (url: URL, init?: RequestInit) => { status: number; body?: unknown } | undefined;

function mockApi(handler: Handler) {
  const fn = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://pcc.test");
    if (url.pathname === "/api/auth/status")
      return Response.json({ mode: "desktop", version: "0.7.5", login_required: false, setup_done: true });
    const res = handler(url, init) ?? { status: 404, body: { detail: "yok" } };
    return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status: res.status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function renderPage(path = "/gelen-mesajlar") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            <InboxPage />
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

const host = (name: string) => name.toLowerCase().replace(/ö/g, "o").replace(/\s+/g, "");
const project = (id: number, name: string, connected: boolean, extra: Partial<InboxProject> = {}): InboxProject => ({
  id, slug: host(name), name, primary_domain: `${host(name)}.com`,
  endpoint_url: connected ? `https://${host(name)}.com/api/devkubbe/inbox` : null,
  default_url: `https://${host(name)}.com/api/devkubbe/inbox`, connected, enabled: connected,
  last_run_at: connected ? "2026-11-05T09:00:00Z" : null, last_ok_at: connected ? "2026-11-05T09:00:00Z" : null,
  last_error: null, last_new: 0, skipped_total: 0, source_updated_at: null, source_updated_by: null,
  message_count: connected ? 2 : 0, new_count: connected ? 1 : 0, ...extra,
});

const overview: InboxOverview = {
  projects: [
    project(4, "Örnek Seyahat", true),
    project(6, "Örnek Gezi", true, { last_error: "Anahtar kabul edilmedi (401)" }),
    project(9, "Örnek Rehber", false),
  ],
  counts: { total: 2, new: 1, last_day: 2, last_week: 2 },
  kinds: [{ key: "iletisim", label: "İletişim" }, { key: "talep", label: "Talep / teklif" }],
  statuses: [],
};

const msg = (id: number, extra: Partial<InboxMessage> = {}): InboxMessage => ({
  id, project_id: 4, project_name: "Örnek Seyahat", project_slug: "ornekseyahat", remote_id: `iletisim:${id}`, kind: "iletisim",
  kind_tr: "İletişim", form: "İletişim formu", name: "Ahmet Yılmaz", email: "ahmet@example.com", phone: "0555 111 22 33",
  subject: "Umre fiyatları", body: "Ocak ayı için fiyat alabilir miyim?", page: "/iletisim", site_status: null,
  extra: { "Kişi sayısı": "4" }, received_at: "2026-11-05T08:00:00Z", fetched_at: "2026-11-05T08:05:00Z", status: "yeni",
  status_tr: "Yeni", note: null, status_at: null, status_by: null, ...extra,
});

function api(state: { messages: InboxMessage[] }, posts: { path: string; body: unknown }[]): Handler {
  return (url, init) => {
    if (init?.method === "POST") {
      const body = JSON.parse(String(init.body ?? "{}")) as Record<string, unknown>;
      posts.push({ path: url.pathname, body });
      const m = /^\/api\/inbox\/messages\/(\d+)$/.exec(url.pathname);
      if (m) {
        const found = state.messages.find((x) => x.id === Number(m[1]));
        if (!found) return { status: 404 };
        Object.assign(found, { status: body.status, status_tr: String(body.status), note: "note" in body ? body.note : found.note });
        return { status: 200, body: found };
      }
      if (url.pathname.startsWith("/api/inbox/sources/")) return { status: 200, body: overview.projects[2] };
      return { status: 202, body: { job_id: 1, created: true } };
    }
    if (url.pathname === "/api/inbox") return { status: 200, body: overview };
    if (url.pathname === "/api/inbox/messages") {
      const list: InboxList = { items: state.messages, total: state.messages.length, limit: 50, offset: 0 };
      return { status: 200, body: list };
    }
    return undefined;
  };
}

describe("Gelen Mesajlar", () => {
  it("Bağlantılar sekmesi adresle açılır; adres boşsa Mesajlar", async () => {
    mockApi((url) => (url.pathname === "/api/inbox" ? { status: 200, body: overview } : { status: 200, body: { items: [], total: 0 } }));
    const views = tr.inbox.views;
    const first = renderPage("/gelen-mesajlar?sekme=sources");
    expect((await screen.findByRole("radio", { name: views.sources })).getAttribute("aria-checked")).toBe("true");
    first.unmount();
    renderPage();
    expect((await screen.findByRole("radio", { name: views.messages })).getAttribute("aria-checked")).toBe("true");
  });

  it("mesajları listeler, süzgeçleri isteğe yazar", async () => {
    const posts: { path: string; body: unknown }[] = [];
    const fetchMock = mockApi(api({ messages: [msg(1), msg(2, { status: "okundu", status_tr: "Okundu", name: null, kind: "talep", form: "Tur teklif formu" })] }, posts));
    renderPage();
    expect(await screen.findByText("Tur teklif formu", {}, { timeout: 3000 })).toBeTruthy();
    expect(screen.getAllByText("Umre fiyatları")).toHaveLength(2);
    expect(screen.getByText("Adsız")).toBeTruthy();
    expect(screen.getByText("2 / 3")).toBeTruthy(); // bağlı site
    const first = fetchMock.mock.calls.map((c) => String(c[0])).find((u) => u.includes("/api/inbox/messages"));
    expect(first).toContain("status=acik");
    fireEvent.change(screen.getByLabelText("Tüm projeler"), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("radio", { name: "Tümü" }));
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((c) => String(c[0]));
      expect(urls.some((u) => u.includes("project_id=4") && !u.includes("status="))).toBe(true);
    });
  });

  it("açılan yeni mesaj okundu sayılır; durum ve not gönderilir", async () => {
    const posts: { path: string; body: unknown }[] = [];
    mockApi(api({ messages: [msg(1)] }, posts));
    renderPage();
    fireEvent.click(await screen.findByText("Umre fiyatları", {}, { timeout: 3000 }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Ocak ayı için fiyat alabilir miyim?")).toBeTruthy();
    expect(within(dialog).getByText("Kişi sayısı")).toBeTruthy();
    expect(within(dialog).getByRole("link", { name: /WhatsApp/ }).getAttribute("href")).toBe("https://wa.me/905551112233");
    await waitFor(() => expect(posts).toContainEqual({ path: "/api/inbox/messages/1", body: { status: "okundu" } }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Yanıtlandı" }));
    await waitFor(() => expect(posts).toContainEqual({ path: "/api/inbox/messages/1", body: { status: "yanitlandi" } }));
    fireEvent.change(within(dialog).getByPlaceholderText(/Kendi notunuz/), { target: { value: "Arandı, teklif gitti" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Notu kaydet" }));
    await waitFor(() => expect(posts.at(-1)).toEqual({ path: "/api/inbox/messages/1", body: { status: "yanitlandi", note: "Arandı, teklif gitti" } }));
    // "Yeni" yapılan mesaj kendiliğinden yeniden okundu sayılmaz
    const before = posts.length;
    fireEvent.click(within(dialog).getByRole("button", { name: "Yeni" }));
    await waitFor(() => expect(posts.length).toBe(before + 1));
    await new Promise((r) => setTimeout(r, 50));
    expect(posts.length).toBe(before + 1);
  });

  it("bağlantılar: hata görünür, anahtar üretilip yalnız gönderilir", async () => {
    const posts: { path: string; body: unknown }[] = [];
    mockApi(api({ messages: [] }, posts));
    renderPage();
    expect(await screen.findByText("2 / 3", {}, { timeout: 3000 })).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "Bağlantılar" }));
    expect(await screen.findByText("Anahtar kabul edilmedi (401)")).toBeTruthy();
    expect(screen.getByText("Bağlı değil")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Bağla" }));
    const dialog = await screen.findByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "Kaydet" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true); // ilk bağlantıda anahtar gerekli
    fireEvent.click(within(dialog).getByRole("button", { name: "Anahtar üret" }));
    expect(save.disabled).toBe(false);
    fireEvent.click(save);
    await waitFor(() => expect(posts.some((p) => p.path === "/api/inbox/sources/9")).toBe(true));
    const sent = posts.find((p) => p.path === "/api/inbox/sources/9")?.body as { endpoint_url: string; token: string; enabled: boolean };
    expect(sent.endpoint_url).toBe("https://ornekrehber.com/api/devkubbe/inbox");
    expect(sent.token).toMatch(/^[A-Za-z0-9_-]{48}$/);
    expect(sent.enabled).toBe(true);
  });

  it("akış şeması: hatalı kaynak kırmızı, depo halkası durum sayıları ve süzgeç (Faz 66)", async () => {
    overview.counts.by_status = { yeni: 1, okundu: 0, yanitlandi: 1, kapandi: 0, spam: 0 };
    try {
      const fetchMock = mockApi(api({ messages: [msg(1)] }, []));
      renderPage();
      const flow = await screen.findByRole("region", { name: "AKIŞ" }, { timeout: 3000 });
      expect(within(flow).getByRole("button", { name: /Örnek Gezi/ }).getAttribute("data-state")).toBe("bad");
      expect(within(flow).getByRole("button", { name: /Örnek Seyahat/ }).getAttribute("data-state")).toBe("ok");
      expect(within(flow).queryByRole("button", { name: /Örnek Rehber/ })).toBeNull(); // bağlı olmayan şemada yok
      expect(within(flow).getByText("İŞLENDİ %50")).toBeTruthy();
      fireEvent.click(within(flow).getByRole("button", { name: /Spam/ }));
      fireEvent.click(within(flow).getByRole("button", { name: /Örnek Seyahat/ }));
      await waitFor(() => {
        const urls = fetchMock.mock.calls.map((c) => String(c[0]));
        expect(urls.some((u) => u.includes("status=spam") && u.includes("project_id=4"))).toBe(true);
      });
    } finally {
      delete overview.counts.by_status;
    }
  });

  it("eski çekirdek (durum dağılımı yok): oran uydurulmaz", async () => {
    mockApi(api({ messages: [msg(1)] }, []));
    renderPage();
    const flow = await screen.findByRole("region", { name: "AKIŞ" }, { timeout: 3000 });
    expect(within(flow).getByText("Durum dağılımı bu sunucu sürümünde yok")).toBeTruthy();
    expect(within(flow).queryByText(/İŞLENDİ/)).toBeNull();
  });

  it("anahtar URL-güvenli ve 48 karakter", () => {
    const a = newToken();
    expect(a).toMatch(/^[A-Za-z0-9_-]{48}$/);
    expect(newToken()).not.toBe(a);
  });
});
