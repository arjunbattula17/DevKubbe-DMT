// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kontrol Kuyruğu (Faz 64): özet ve gruplu liste, bakılmamış hücre "tamam" görünmez (kural 6), hücre işaretleme
 *  isteği, "Kontrol kuyruğuna ekle" düğmesi. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import { AuthGate } from "@/features/auth/AuthGate";
import { QueuePage } from "@/features/findings/QueuePage";
import { AddToQueueButton } from "./AddToQueueButton";
import { CELL_KEYS, type ReviewCell, type ReviewItemDetail, type ReviewTemplate } from "./api";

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

function renderUi(node: ReactNode, path = "/kontrol-kuyrugu") {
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

const WAITING: ReviewCell = { state: "bekliyor", by: null, at: null, source: null, note: null };

function makeItem(over: Partial<ReviewItemDetail> = {}): ReviewItemDetail {
  const cells = Object.fromEntries(CELL_KEYS.map((k) => [k, WAITING])) as ReviewItemDetail["cells"];
  return {
    id: 7, project_id: 1, project_name: "Örnek Umre", page_id: 42, url: "https://ornek.com/umre-turlari", path: "/umre-turlari",
    source: "change", reason_tr: "H1 değişti", change_kind: "changed", fields: ["h1"], fields_tr: "H1", change_count: 1,
    last_change_at: "2026-11-06T08:00:00Z", status: "bekliyor", open: true, cells, cell_counts: { bekliyor: 6, tamam: 0, sorun: 0 },
    note_tr: null, claude_run_id: null, claude_note_tr: null, claude_at: null, claude_run: null, uitest: null, prev_item_id: null,
    created_at: "2026-11-06T08:00:00Z", created_by: "tarama", updated_at: "2026-11-06T08:00:00Z", closed_at: null, closed_by: null,
    events: [], history: [], ...over,
  };
}

const SUMMARY = { open: 2, bekliyor: 1, inceleniyor: 0, sorunlu: 1, today: 2, closed_today: 0, in_claude: 0, projects: [] };

function queueApi(item: ReviewItemDetail, extra?: Handler): Handler {
  const second = makeItem({ id: 8, path: "/hakkimizda", url: "https://ornek.com/hakkimizda", status: "sorunlu", reason_tr: "Elle eklendi", source: "manual" });
  return (url, init) => {
    const res = extra?.(url, init);
    if (res) return res;
    if (url.pathname === "/api/review/summary") return { status: 200, body: SUMMARY };
    if (url.pathname === "/api/review/items") return { status: 200, body: { items: [item, second], total: 2, limit: 500, offset: 0 } };
    if (url.pathname === `/api/review/items/${item.id}`) return { status: 200, body: item };
    if (url.pathname === "/api/projects") return { status: 200, body: [] };
    return undefined;
  };
}

describe("Kontrol Kuyruğu", () => {
  it("özet, projeye göre gruplu liste ve bakılmamış hücreler 'tamam' görünmez", async () => {
    mockApi(queueApi(makeItem()));
    renderUi(<QueuePage />);
    expect(await screen.findByText("/umre-turlari")).toBeTruthy();
    expect(screen.getByText("İncelenmeyi bekleyen")).toBeTruthy();
    expect(screen.getByText("Örnek Umre")).toBeTruthy();
    const row = screen.getByText("/umre-turlari").closest("tr") as HTMLElement;
    expect(within(row).getByText("H1 değişti")).toBeTruthy();
    const cells = row.querySelectorAll("[data-cell]");
    expect(cells.length).toBe(6);
    cells.forEach((c) => expect(c.getAttribute("data-state")).toBe("bekliyor"));
    const other = screen.getByText("/hakkimizda").closest("tr") as HTMLElement;
    expect(within(other).getByText("Sorunlu")).toBeTruthy();
  });

  it("boş kuyrukta açıklama ve 'Sayfa ekle' görünür", async () => {
    mockApi((url) => {
      if (url.pathname === "/api/review/summary") return { status: 200, body: { ...SUMMARY, open: 0, bekliyor: 0, sorunlu: 0, today: 0 } };
      if (url.pathname === "/api/review/items") return { status: 200, body: { items: [], total: 0, limit: 500, offset: 0 } };
      if (url.pathname === "/api/projects") return { status: 200, body: [] };
      return undefined;
    });
    renderUi(<QueuePage />);
    expect(await screen.findByText("Kuyrukta incelenecek sayfa yok")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Sayfa ekle" }).length).toBeGreaterThan(0);
  });

  it("satıra tıklayınca ayrıntı açılır; hücre işaretleme isteği gider", async () => {
    const posts: { path: string; body: unknown }[] = [];
    const fetchMock = mockApi(queueApi(makeItem(), (url, init) => {
      if (init?.method === "POST") {
        posts.push({ path: url.pathname, body: JSON.parse(String(init.body)) });
        return { status: 200, body: makeItem({ status: "inceleniyor" }) };
      }
      return undefined;
    }));
    renderUi(<QueuePage />);
    fireEvent.click(await screen.findByText("/umre-turlari"));
    const row = (await screen.findAllByText("Mobil")).map((el) => el.closest("[data-row]")).find((el) => el?.getAttribute("data-row") === "light.mobile") as HTMLElement;
    expect(row).toBeTruthy();
    fireEvent.click(within(row).getByRole("radio", { name: "Tamam" }));
    await waitFor(() => expect(posts.some((p) => p.path === "/api/review/items/7/cells")).toBe(true));
    expect(posts.find((p) => p.path === "/api/review/items/7/cells")?.body).toEqual({ cells: { "light.mobile": "tamam" } });
    expect(fetchMock).toHaveBeenCalled();
    // UI testi yoksa "yapılmadı" yazar, sonuç uydurulmaz
    expect(screen.getByText("Bu sayfa için UI testi yapılmadı.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Claude'a incelet" })).toBeTruthy();
  });

  it("'Kontrol kuyruğuna ekle' sayfa kimliğiyle ekler; açık kayıt varsa kuyruğa bağlantı gösterir", async () => {
    const posts: unknown[] = [];
    mockApi((url, init) => {
      if (url.pathname === "/api/review/items" && init?.method === "POST") {
        posts.push(JSON.parse(String(init.body)));
        return { status: 200, body: { item: makeItem(), created: true } };
      }
      if (url.pathname === "/api/review/items") return { status: 200, body: { items: [], total: 0, limit: 500, offset: 0 } };
      return undefined;
    });
    renderUi(<AddToQueueButton projectId={1} pageId={42} url="https://ornek.com/umre-turlari" />);
    fireEvent.click(await screen.findByRole("button", { name: "Kontrol kuyruğuna ekle" }));
    await waitFor(() => expect(posts).toEqual([{ page_id: 42 }]));
    cleanup();

    mockApi((url) => (url.pathname === "/api/review/items" ? { status: 200, body: { items: [makeItem()], total: 1, limit: 500, offset: 0 } } : undefined));
    renderUi(<AddToQueueButton projectId={1} pageId={42} />);
    const link = await screen.findByRole("link", { name: /Kuyrukta: Bekliyor/ });
    expect(link.getAttribute("href")).toBe("/kontrol-kuyrugu?kayit=7");
  });

  it("şablon grubu: temsilciler görünür, tek tıkla Claude'a gider, 'Grubu tamamla' önizleyip onayla kapatır", async () => {
    const member = (id: number, slug: string, rep: boolean, ready: boolean, text: string | null) => makeItem({
      id, path: `/hizmet-bolgeleri/${slug}`, url: `https://ornek.com/hizmet-bolgeleri/${slug}`,
      template: { key: "/hizmet-bolgeleri/", variant: rep ? "table" : "-", variant_tr: rep ? "tablo" : "düz metin", representative: rep, ready, text_tr: text },
    });
    const items = [
      member(21, "gemlik", true, false, "Temsilci: bu sayfayı 6 bileşimde kontrol edin (ya da Claude'a incelettirin)"),
      member(22, "keles", true, true, null),
      member(23, "orhaneli", false, true, null),
      member(24, "gursu", false, false, "UI testi yapılmadı"),
    ];
    const group: ReviewTemplate = {
      project_id: 1, key: "/hizmet-bolgeleri/", open: 4, done: 0, ready_ids: [22, 23], inspect_ids: [21], uitest_ids: [24], open_ids: [21, 22, 23, 24],
      variants: [
        { key: "table", label_tr: "tablo", count: 2, open: 2, rep_id: 21, rep_path: "/hizmet-bolgeleri/gemlik", rep_open: true, rep_state: "waiting" },
        { key: "-", label_tr: "düz metin", count: 2, open: 2, rep_id: 22, rep_path: "/hizmet-bolgeleri/keles", rep_open: true, rep_state: "checked" },
      ],
    };
    const posts: { path: string; body: unknown }[] = [];
    mockApi((url, init) => {
      if (init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as { confirm?: boolean };
        posts.push({ path: url.pathname, body });
        if (url.pathname === "/api/review/inspect")
          return { status: 200, body: { started: [{ project_id: 1, project_name: "Örnek Umre", items: 1, run_id: 5 }], skipped: [] } };
        if (url.pathname === "/api/review/templates/complete")
          return { status: 200, body: { key: group.key, ready: [{ id: 22, path: "/hizmet-bolgeleri/keles" }, { id: 23, path: "/hizmet-bolgeleri/orhaneli" }],
            blocked: [{ id: 24, path: "/hizmet-bolgeleri/gursu", text_tr: "UI testi yapılmadı" }], closed: body.confirm ? [22, 23] : [] } };
      }
      if (url.pathname === "/api/review/summary") return { status: 200, body: SUMMARY };
      if (url.pathname === "/api/review/items") return { status: 200, body: { items, total: 4, limit: 500, offset: 0, templates: [group] } };
      if (url.pathname === "/api/projects") return { status: 200, body: [] };
      return undefined;
    });
    renderUi(<QueuePage />);
    expect(await screen.findByText("Şablon grubu: /hizmet-bolgeleri/")).toBeTruthy();
    // grup kapalıyken yalnız temsilciler görünür
    expect(screen.getByText("/hizmet-bolgeleri/gemlik")).toBeTruthy();
    expect(screen.queryByText("/hizmet-bolgeleri/gursu")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Tüm sayfaları göster (4)" }));
    expect(screen.getByText("/hizmet-bolgeleri/gursu")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Temsilcileri Claude'a incelet (1)" }));
    await waitFor(() => expect(posts.find((p) => p.path === "/api/review/inspect")?.body).toEqual({ item_ids: [21] }));
    expect(await screen.findByText(/1 projede Claude incelemesi başladı/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Grubu tamamla (2)" }));
    expect(await screen.findByText('2 kayıt "Tamam (sorun yok)" olarak kapanacak')).toBeTruthy();
    expect(screen.getByText("1 kayıt açık kalacak")).toBeTruthy();
    expect(posts.filter((p) => p.path === "/api/review/templates/complete").map((p) => p.body)).toEqual([
      { project_id: 1, key: "/hizmet-bolgeleri/", confirm: false },
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Kapat" }));
    await waitFor(() => expect(posts.some((p) => (p.body as { confirm?: boolean }).confirm === true)).toBe(true));
    expect(await screen.findByText("2 kayıt şablon grubuyla kapatıldı.")).toBeTruthy();
  });
});
