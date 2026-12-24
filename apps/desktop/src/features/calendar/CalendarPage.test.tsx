// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 51/51b: "Görevi yap" yalnız zamanı gelmiş kod işi ya da canlı kontrolde görünür; tıklayınca Claude çalışması
 * başlatılır. Üstteki "Zamanı gelen tüm görevleri yap" onay penceresinden sonra toplu uç noktaya gider. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { CalendarItem, Me } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { AuthContext, type AuthInfo } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { CalendarPage } from "./CalendarPage";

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

function renderUi(node: ReactNode, auth?: AuthInfo) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const page = <MemoryRouter>{node}</MemoryRouter>;
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          {auth ? <AuthContext.Provider value={auth}>{page}</AuthContext.Provider> : page}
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

const base: CalendarItem = {
  id: 1, project_id: 3, project_name: "Örnek Umre", source: "file", ext_id: "a", title: "", description: null,
  kind: "kontrol", due_date: "2026-10-26", deadline: null, condition: null, deps: [], file_status: "bekliyor",
  file_added: null, file_closed: null, result: null, source_path: "C:/depo/.claude/takvim.json", in_file: true,
  override_status: null, override_due: null, override_note: null, override_at: null, created_at: "x", updated_at: "x",
  status: "bekliyor", closed_by: null, due: "2026-10-26", late: true, group: "overdue",
  mode: "kod", mode_source: "guess", prompt_hint: null, claude_ready: true, claude_run: null,
  claude_verdict: null, claude_note: null, claude_next: null, claude_at: null, claude_waiting: false,
};
const ITEMS: CalendarItem[] = [
  { ...base, id: 1, ext_id: "kod", title: "Makkah Towers yazısını güncelle" },
  { ...base, id: 2, ext_id: "olcum", title: "28 günlük GSC ölçümü", kind: "olcum", mode: "yok", claude_ready: false },
  { ...base, id: 3, ext_id: "ileri", title: "Başlıkları 2027'ye çevir", due: "2026-11-20", due_date: "2026-11-20", late: false, group: "later", claude_ready: false },
  { ...base, id: 4, ext_id: "canli", title: "Deploy sonrası canlı kontrol", mode: "kontrol", mode_source: "file" },
  // Faz 77: Claude "sizin işiniz" dedi — toplu başlatmaya girmez, rozet ve Claude'un notu görünür.
  { ...base, id: 5, ext_id: "bekleyen", title: "Yayın adresi gereken iş", claude_run: { id: 9, status: "tamam", review_state: "bekliyor" },
    claude_verdict: "kullanici", claude_note: "kullanıcı — yayın adresini vermeli.", claude_waiting: true },
  // Faz 77: biten çalışmanın incelemesi beklenmez — yeniden gönderilir.
  { ...base, id: 6, ext_id: "incelenmemis", title: "İncelenmemiş çalışmalı iş", claude_run: { id: 10, status: "tamam", review_state: "bekliyor" } },
  { ...base, id: 7, ext_id: "suren", title: "Çalışması süren iş", claude_run: { id: 11, status: "kuyrukta", review_state: "bekliyor" } },
];

function calendarApi(extra?: Handler) {
  return mockApi((url, init) => {
    if (url.pathname === "/api/calendar/items")
      return { status: 200, body: { today: "2026-10-27", items: ITEMS, sources: [], counts: { overdue: 4, today: 0, week: 0, conditional: 0 } } };
    if (url.pathname === "/api/projects") return { status: 200, body: [] };
    return extra?.(url, init);
  });
}

/** Faz 86: sayfa "Sizin işleriniz" ile açılır; eski testler tüm maddeleri "Tümü"nde görür. */
async function showAll() {
  fireEvent.click(await screen.findByRole("radio", { name: "Tümü" }));
}

const posted = (fetch: ReturnType<typeof mockApi>, path: string) => fetch.mock.calls.find(([u, init]) =>
  String(u).endsWith(path) && (init as RequestInit | undefined)?.method === "POST");

describe("Kontrol Takvimi: Görevi yap", () => {
  it("düğme yalnız zamanı gelmiş kod işi ya da canlı kontrolde; tıklayınca Claude çalışması başlar", async () => {
    const fetch = calendarApi((url) => url.pathname === "/api/claude/calendar-items/1/fix-runs"
      ? { status: 200, body: { run_id: 7, skipped_tr: null } } : undefined);
    renderUi(<CalendarPage />);
    await showAll();

    const codeRow = (await screen.findByText("Makkah Towers yazısını güncelle")).closest("li") as HTMLElement;
    const button = within(codeRow).getByRole("button", { name: "Görevi yap" });
    expect((within(codeRow).getByRole("combobox", { name: "Claude bu maddeyi nasıl yapar" }) as HTMLSelectElement).value).toBe("kod");
    expect(within(codeRow).getByText("başlıktan tahmin")).toBeTruthy();

    const liveRow = screen.getByText("Deploy sonrası canlı kontrol").closest("li") as HTMLElement;
    expect(within(liveRow).getByRole("button", { name: "Görevi yap" }).getAttribute("title")).toMatch(/canlı siteyi kendisi kontrol eder/);
    expect(within(liveRow).queryByRole("combobox"), "dosyada yazılı kip PCC'den değişmez").toBeNull();

    const measureRow = screen.getByText("28 günlük GSC ölçümü").closest("li") as HTMLElement;
    expect(within(measureRow).queryByRole("button", { name: "Görevi yap" }), "Claude işi olmayan maddede düğme yok").toBeNull();

    const laterRow = screen.getByText("Başlıkları 2027'ye çevir").closest("li") as HTMLElement;
    expect(within(laterRow).queryByRole("button", { name: "Görevi yap" }), "zamanı gelmeyen maddede düğme yok").toBeNull();

    fireEvent.click(button);
    await waitFor(() => expect(posted(fetch, "/api/claude/calendar-items/1/fix-runs")).toBeTruthy());
    expect(await within(codeRow).findByText(/terminal penceresi açılıyor/)).toBeTruthy();
  });

  it("izleyici değiştiren düğmeleri görmez (sunucu 403 döndürür)", async () => {
    calendarApi();
    renderUi(<CalendarPage />, { server: true, status: null, me: { id: 2, username: "deniz", role: "viewer" } as Me });
    await showAll();
    const codeRow = (await screen.findByText("Makkah Towers yazısını güncelle")).closest("li") as HTMLElement;
    for (const name of [tr.calendar.claude.run, tr.calendar.done, tr.calendar.postpone, tr.calendar.cancel])
      expect(within(codeRow).queryByRole("button", { name }), name).toBeNull();
    expect(screen.queryByRole("button", { name: tr.calendar.rescan })).toBeNull();
    expect(screen.queryByRole("button", { name: tr.calendar.newItem })).toBeNull();
  });

  it("kip seçilince PCC'ye kaydedilir", async () => {
    const fetch = calendarApi((url) => url.pathname === "/api/calendar/items/2/mode" ? { status: 200, body: ITEMS[1] } : undefined);
    renderUi(<CalendarPage />);
    await showAll();
    const measureRow = (await screen.findByText("28 günlük GSC ölçümü")).closest("li") as HTMLElement;
    fireEvent.change(within(measureRow).getByRole("combobox", { name: "Claude bu maddeyi nasıl yapar" }), { target: { value: "kontrol" } });
    await waitFor(() => expect(posted(fetch, "/api/calendar/items/2/mode")).toBeTruthy());
    expect(JSON.parse(String((posted(fetch, "/api/calendar/items/2/mode")?.[1] as RequestInit).body))).toEqual({ mode: "kontrol" });
  });

  it("zamanı gelen tüm görevleri yap: onaydan sonra toplu uç nokta, sonuç listesi", async () => {
    const fetch = calendarApi((url) => url.pathname === "/api/claude/calendar/run-all" ? {
      status: 200, body: {
        started: [{ project_id: 3, project_name: "Örnek Umre", items: 3, run_id: 11, sessions: 1 }],
        skipped: [{ project_id: 4, project_name: "Örnek Ziyaret", items: 1, run_id: null, text_tr: "Ana dalda değil" }],
      },
    } : undefined);
    renderUi(<CalendarPage />);
    // "Sizin işiniz" ve çalışması süren madde sayılmaz; incelemesi beklenen sayılır: kod + canlı + incelenmemiş = 3.
    // Faz 86: ölçüm "sizin işiniz" sayılmaz; yalnız Claude'un "sizin işiniz" dediği madde, notu "Yapmanız gereken" olarak.
    expect((await screen.findAllByText("Sizin işiniz")).length).toBe(1);
    expect(screen.getByText("kullanıcı — yayın adresini vermeli.")).toBeTruthy();
    expect(screen.queryByText(/^Claude sizin işiniz/), "aynı not ikinci kez yazılmaz").toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Zamanı gelen tüm görevleri yap (3)" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Örnek Umre: 3 madde")).toBeTruthy();
    expect(posted(fetch, "/api/claude/calendar/run-all"), "onaysız gönderilmez").toBeUndefined();
    fireEvent.click(within(dialog).getByRole("button", { name: "Başlat" }));
    expect(await within(dialog).findByText("Örnek Umre: 3 madde kuyruğa alındı")).toBeTruthy();
    expect(within(dialog).getByText("Örnek Ziyaret: başlatılmadı — Ana dalda değil")).toBeTruthy();
    expect(JSON.parse(String((posted(fetch, "/api/claude/calendar/run-all")?.[1] as RequestInit).body))).toEqual({ project_id: null, waiting: false });
  });

  it("Faz 78: \"sizin işiniz\" olanların hepsi tek düğmeyle yeniden denenir", async () => {
    const fetch = calendarApi((url) => url.pathname === "/api/claude/calendar/run-all" ? {
      status: 200, body: { started: [{ project_id: 3, project_name: "Örnek Umre", items: 1, run_id: 12, sessions: 1 }], skipped: [] },
    } : undefined);
    renderUi(<CalendarPage />);
    fireEvent.click(await screen.findByRole("button", { name: "\"Sizin işiniz\" olanları yeniden dene (1)" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Örnek Umre: 1 madde")).toBeTruthy();
    expect(within(dialog).getByText(/Yayın adresi gereken iş/)).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Başlat" }));
    expect(await within(dialog).findByText("Örnek Umre: 1 madde kuyruğa alındı")).toBeTruthy();
    expect(JSON.parse(String((posted(fetch, "/api/claude/calendar/run-all")?.[1] as RequestInit).body))).toEqual({ project_id: null, waiting: true });
  });
});

describe("Kontrol Takvimi: İptal", () => {
  it("iptal edilen madde liste yeniden gelmeden kapanır; istek sürerken düğmeler kilitli", async () => {
    // Sunucuda tam liste saniyeler sürebilir: ilk okumadan sonraki liste istekleri hiç yanıtlanmaz.
    let listCalls = 0;
    let answer: (() => void) | null = null;
    const fn = vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(String(input), "http://pcc.test");
      const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
      if (url.pathname === "/api/auth/status")
        return json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
      if (url.pathname === "/api/projects") return json([]);
      if (url.pathname === "/api/calendar/items") {
        listCalls += 1;
        if (listCalls > 1) return new Promise<Response>(() => {});
        return json({ today: "2026-10-27", items: ITEMS, sources: [], counts: { overdue: 4, today: 0, week: 0, conditional: 0 } });
      }
      if (url.pathname === "/api/calendar/items/3/status" && init?.method === "POST")
        return new Promise<Response>((resolve) => {
          answer = () => resolve(json({ ...ITEMS[2], status: "iptal", closed_by: "pcc", override_status: "iptal", group: "closed" }));
        });
      return new Response("", { status: 404 });
    });
    vi.stubGlobal("fetch", fn);
    renderUi(<CalendarPage />);
    await showAll();

    const row = (await screen.findByText("Başlıkları 2027'ye çevir")).closest("li") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: "İptal" }));
    await waitFor(() => expect(answer).not.toBeNull());
    expect((within(row).getByRole("button", { name: "Yapıldı" }) as HTMLButtonElement).disabled).toBe(true);
    expect((within(row).getByRole("button", { name: "İptal" }) as HTMLButtonElement).disabled).toBe(true);

    answer!();
    await waitFor(() => expect(screen.queryByText("Başlıkları 2027'ye çevir")).toBeNull());
    expect(await screen.findByRole("button", { name: "Kapananları göster (1)" })).toBeTruthy();
  });
});

describe("Kontrol Takvimi: kimin işi (Faz 86)", () => {
  it("sayfa \"Sizin işleriniz\" ile açılır; ölçüm ve Claude işi orada görünmez, adım cümlesi öne çıkar", async () => {
    const long = "Teknik ayrıntı ".repeat(20);
    const items: CalendarItem[] = [
      ...ITEMS,
      { ...base, id: 20, ext_id: "anahtar", title: "Apple anahtarını gir", kind: "hatirlatma", mode: "yok", claude_ready: false,
        owner: "kullanici", user_step: "Coolify'da APPLE_PRIVATE_KEY değişkenini .p8 dosyasının içeriğiyle ekle.", description: long },
      { ...base, id: 21, ext_id: "karar", title: "Kampanya kararı", kind: "kontrol", mode: "yok", claude_ready: false },
    ];
    mockApi((url) => {
      if (url.pathname === "/api/calendar/items")
        return { status: 200, body: { today: "2026-10-27", items, sources: [], counts: { overdue: 0, today: 0, week: 0, conditional: 0 } } };
      if (url.pathname === "/api/projects") return { status: 200, body: [] };
      return undefined;
    });
    renderUi(<CalendarPage />);

    const tab = await screen.findByRole("radio", { name: "Sizin işleriniz (3)" });
    expect(tab.getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("radio", { name: "Ölçümler (1)" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Claude'un işleri (5)" })).toBeTruthy();
    expect(screen.queryByText("28 günlük GSC ölçümü"), "ölçüm sizin işiniz değil").toBeNull();
    expect(screen.queryByText("Makkah Towers yazısını güncelle"), "Claude işi ayrı sekmede").toBeNull();

    const row = screen.getByText("Apple anahtarını gir").closest("li") as HTMLElement;
    expect(within(row).getByText("Coolify'da APPLE_PRIVATE_KEY değişkenini .p8 dosyasının içeriğiyle ekle.")).toBeTruthy();
    const more = within(row).getByRole("button", { name: "Ayrıntıyı göster" });
    fireEvent.click(more);
    expect(within(row).getByRole("button", { name: "Ayrıntıyı gizle" })).toBeTruthy();

    const decision = screen.getByText("Kampanya kararı").closest("li") as HTMLElement;
    expect(within(decision).getByText(tr.calendar.userStepMissing)).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "Ölçümler (1)" }));
    expect(await screen.findByText("28 günlük GSC ölçümü")).toBeTruthy();
    expect(screen.queryByText("Apple anahtarını gir")).toBeNull();
    expect(screen.queryByText("Sizin işiniz")).toBeNull();
  });
});

describe("Kontrol Takvimi: Otomatik yap (Faz 98)", () => {
  const AUTO = { enabled: false, at: "11:30", user_id: null, user_name: null, next_run_at: null, last_run_at: null };

  it("anahtar açılınca ve saat değişince kaydedilir", async () => {
    const fetch = calendarApi((url, init) => url.pathname === "/api/claude/calendar/auto"
      ? { status: 200, body: init?.method === "POST" ? { ...AUTO, ...JSON.parse(String(init.body)), next_run_at: "2026-10-28T08:30:00Z" } : AUTO }
      : undefined);
    renderUi(<CalendarPage />);
    const sw = await screen.findByRole("switch", { name: tr.calendar.claude.autoLabel });
    expect(sw.getAttribute("aria-checked")).toBe("false");
    expect(screen.getByText(tr.calendar.claude.autoOff)).toBeTruthy();
    fireEvent.click(sw);
    await waitFor(() => expect(JSON.parse(String((posted(fetch, "/api/claude/calendar/auto")?.[1] as RequestInit).body))).toEqual({ enabled: true }));
    const time = screen.getByLabelText(tr.calendar.claude.autoTime);
    fireEvent.change(time, { target: { value: "09:45" } });
    fireEvent.blur(time);
    await waitFor(() => expect(fetch.mock.calls.some(([u, i]) => String(u).endsWith("/api/claude/calendar/auto")
      && (i as RequestInit | undefined)?.body === JSON.stringify({ at: "09:45" }))).toBe(true));
  });

  it("izleyici anahtarı değiştiremez; eski sunucuda şerit görünmez", async () => {
    calendarApi((url) => url.pathname === "/api/claude/calendar/auto" ? { status: 200, body: { ...AUTO, enabled: true } } : undefined);
    renderUi(<CalendarPage />, { server: true, status: null, me: { id: 2, username: "deniz", role: "viewer" } as Me });
    const sw = await screen.findByRole("switch", { name: tr.calendar.claude.autoLabel });
    expect((sw as HTMLButtonElement).disabled).toBe(true);
    cleanup();
    calendarApi();
    renderUi(<CalendarPage />);
    await screen.findByRole("radio", { name: "Tümü" });
    expect(screen.queryByRole("switch", { name: tr.calendar.claude.autoLabel })).toBeNull();
  });
});
