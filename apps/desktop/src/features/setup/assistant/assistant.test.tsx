// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yapay zekâ ile kurulum akışı: yardımcı seçimi, sohbet, önizleme, onay, sonuç ve yapıştırma yolu. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { SetupApplyResult, SetupAssistantStatus, SetupPlanProject, SetupPlanView } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { AuthContext, type AuthInfo } from "@/features/auth/context";
import { helpFor } from "@/features/onboarding/helpPages";
import { tr } from "@/i18n/tr";
import { setMenuLayout, setPurposes, workspaceNow } from "@/lib/workspace";
import { purposeLayout } from "@/navLayout";
import { SetupPage } from "../SetupPage";
import { PLAN_POLL_MS } from "./api";
import { errorPlace } from "./PlanPreview";

// xterm jsdom'da çizemez; terminalin kendisi features/terminal testlerinde.
vi.mock("./AssistantTerminal", () => ({
  default: (p: { session: { id: string }; focused: boolean; onLeave: () => void }) => (
    <button type="button" data-testid="terminal" data-session={p.session.id} data-focused={p.focused} onClick={p.onLeave}>{"terminal"}</button>
  ),
}));

// Yerel çekirdek yalnız kabukta vardır; jsdom'da uç noktası elle verilir.
vi.mock("@/features/terminal/api", async (original) => {
  const ep = { baseUrl: "", token: null, kind: "local" };
  return { ...(await original<object>()), useTerminalEndpoint: () => ep };
});

const a = tr.setup.assistant;
const PATH = "/kurulum?yontem=asistan";
const A = "/api/setup/assistant";

const STATUS: SetupAssistantStatus = {
  desktop: true, folders_allowed: true, can_start: true, reason_tr: null,
  tools: [
    { id: "codex", label: "Codex", available: false, hint: "npm install -g codex", auto_start: true },
    { id: "claude", label: "Claude Code", available: true, hint: null, auto_start: true },
    { id: "aider", label: "Aider", available: true, hint: null, auto_start: false },
  ],
  session: null, first_message: "ISTEM.md metnini oku", purposes: ["site", "blog", "mobil", "gelistirme", "hepsi"], max_projects: 20,
};
const session = (over: object = {}) => ({ id: "s1", tool: "claude", label: "Claude Code", state: "running" as const, ...over });

const project = (over: Partial<SetupPlanProject> = {}): SetupPlanProject => ({
  name: "Örnek", domain: "ornek.com", folder: null, first_crawl: true, state: "new", will_crawl: true, project_id: null, project_name: null,
  problem_tr: null, notes_tr: [], ...over,
});
function plan(projects: SetupPlanProject[], over: Partial<SetupPlanView> = {}, notes = ""): SetupPlanView {
  const n = (s: string) => projects.filter((x) => x.state === s).length;
  return { state: "ready", source: "file", written_at: "2026-12-24T10:00:00Z", errors: [], digest: "d1",
    plan: { purposes: ["site"], notes, counts: { new: n("new"), exists: n("exists"), problem: n("problem") }, projects }, ...over };
}
const NONE: SetupPlanView = { state: "none", source: "file", written_at: null, errors: [], digest: null, plan: null };
const INVALID: SetupPlanView = { ...NONE, state: "invalid", errors: [{ path: "projects[0].domain", message: "Site adresi geçersiz" }] };
const TWO = plan([project(), project({ name: "İkinci", domain: "ikinci.example", first_crawl: false, will_crawl: false }),
  project({ name: "Eski", domain: "eski.example", state: "exists", project_id: 4, project_name: "Eski Site" }),
  project({ name: "Bozuk", domain: null, folder: "D:/yok", state: "problem", problem_tr: "Klasör bulunamadı" })]);
const DONE: SetupApplyResult = {
  digest: "d1", purposes: ["site"], counts: { created: 1, exists: 0, failed: 1, crawls: 1 },
  results: [
    { name: "Örnek", domain: "ornek.com", folder: null, state: "created", project_id: 7, slug: "ornek", crawl_started: true, job_id: 3, notes_tr: [], error_tr: null },
    { name: "İkinci", domain: "ikinci.example", folder: null, state: "failed", project_id: null, slug: null, crawl_started: false, job_id: null, notes_tr: [], error_tr: "Bu adres kullanılamıyor" },
  ],
};

interface Server { status: SetupAssistantStatus; plan: SetupPlanView; check: SetupPlanView; apply: () => Response | Promise<Response> }
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function serve(over: Partial<Server> = {}) {
  const s: Server = { status: STATUS, plan: NONE, check: NONE, apply: () => json(DONE), ...over };
  const calls: { method: string; path: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const { pathname } = new URL(String(input), "http://pcc.test");
    const method = init?.method ?? "GET";
    calls.push({ method, path: pathname, body: init?.body ? JSON.parse(String(init.body)) : null });
    if (pathname === "/api/auth/status") return json({ mode: "desktop", version: "0.8.0", login_required: false, setup_done: true });
    if (pathname === "/api/setup/status") return json({ desktop: true, projects: [], rules: { active_assignments: 0, quick_setup_available: true, pending: [] },
      tools: { claude: { found: false }, git: { found: true }, ollama: { found: false }, chrome: { found: true } } });
    if (pathname === A) return json(s.status);
    if (pathname === `${A}/prompt`) return json({ lang: "tr", text: "KURULUM İSTEMİ" });
    if (pathname === `${A}/plan/check`) return json(s.check);
    if (pathname === `${A}/plan`) return json(s.plan);
    if (pathname === `${A}/apply`) return s.apply();
    if (pathname === `${A}/sessions`) {
      s.status = { ...s.status, session: session({ tool: (calls.at(-1)?.body as { tool: string }).tool }) };
      return json({ session: s.status.session, reused: false, first_message: "", first_message_sent: true }, 201);
    }
    return json({ detail: "yok" }, 404);
  }));
  const count = (path: string, method = "GET") => calls.filter((c) => c.path === path && c.method === method).length;
  return { s, calls, count };
}

function Where() {
  const at = useLocation();
  return <span data-testid="where">{at.pathname + at.search}</span>;
}
const where = () => screen.getByTestId("where").textContent;

function open(path = PATH, auth: AuthInfo = { server: false, me: null, status: null }, qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  const ui = render(
    <QueryClientProvider client={qc}>
      <CoreProvider><AuthGate><AuthContext.Provider value={auth}>
        <MemoryRouter initialEntries={[path]}><SetupPage /><Where /></MemoryRouter>
      </AuthContext.Provider></AuthGate></CoreProvider>
    </QueryClientProvider>,
  );
  return { ...ui, qc };
}

const button = (name: string) => screen.findByRole("button", { name });
let copied: string[] = [];

beforeEach(() => {
  setPurposes([]);
  setMenuLayout(null);
  copied = [];
  Object.defineProperty(window.navigator, "clipboard", { configurable: true, value: { writeText: async (t: string) => void copied.push(t) } });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  setEndpoint(null);
});

describe("yapay zekâ ile kurulum", () => {
  it("projesiz kurulumda iki yol eşit görünür ve adresle aynı akış açılır; ? yardımı kendi metnini gösterir", async () => {
    serve();
    open("/kurulum");
    const ai = await button(a.ways.assistantGo);
    expect(ai.className).toBe(screen.getByRole("button", { name: a.ways.manualGo }).className);
    fireEvent.click(ai);
    expect(await screen.findByText(a.pick.title, { selector: ":not(legend)" })).toBeTruthy();
    expect(where()).toBe(PATH);
    fireEvent.click(screen.getByRole("button", { name: a.manual }));
    expect(where()).toBe("/kurulum");
    expect(JSON.stringify(helpFor("/kurulum", "?yontem=asistan"))).toContain(tr.guide.help.other["kurulum-asistan"]?.what);
  });

  it("yönetici olmayana açılmaz", async () => {
    const { count } = serve();
    open(PATH, { server: true, me: { id: 2, role: "member" } as unknown as AuthInfo["me"], status: null });
    await waitFor(() => expect(where()).toBe("/kurulum"));
    expect(screen.queryByRole("button", { name: a.entry })).toBeNull();
    expect(screen.queryByText(a.ways.title)).toBeNull();
    expect(count(A)).toBe(0);
  });

  it("kurulu yardımcı seçilir, kurulu olmayan ipucuyla kapalıdır; sohbet başlayınca odak terminaldedir", async () => {
    const { calls } = serve();
    open();
    const codex = await screen.findByRole<HTMLInputElement>("radio", { name: /Codex/ });
    expect(codex.disabled).toBe(true);
    expect(screen.getByText(a.pick.missingHint("npm install -g codex"))).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Claude Code" }).checked).toBe(true);
    for (const fact of a.pick.facts) expect(screen.getByText(fact)).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "Aider" }));
    fireEvent.click(screen.getByRole("button", { name: a.pick.start }));
    expect((await screen.findByTestId("terminal")).dataset.focused).toBe("true");
    expect(calls.find((c) => c.path === `${A}/sessions`)?.body).toMatchObject({ tool: "aider" });
    // İlk iletiyi açılışta alamayan araç: metin ve kopyala düğmesi.
    expect(screen.getByText(STATUS.first_message)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: a.chat.copyFirst }));
    expect(await screen.findByText(a.copied)).toBeTruthy();
    expect(copied).toEqual([STATUS.first_message]);
    // Terminalden çıkış kısayolu odağı durum satırına verir.
    fireEvent.click(screen.getByTestId("terminal"));
    expect(document.activeElement?.textContent).toContain(a.chat.waiting);
  });

  it("açık sohbete dönülür, odak çalınmaz; plan yalnız sohbet sürerken ve seyrek yoklanır", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { s, count } = serve({ status: { ...STATUS, session: session() } });
    open();
    expect((await screen.findByTestId("terminal")).dataset.focused).toBe("false");
    expect(screen.queryByRole("button", { name: a.pick.start })).toBeNull();
    expect(screen.queryByText(STATUS.first_message)).toBeNull();
    await waitFor(() => expect(count(`${A}/plan`)).toBe(1));
    await act(() => vi.advanceTimersByTimeAsync(PLAN_POLL_MS - 500));
    expect(count(`${A}/plan`)).toBe(1);
    s.plan = TWO;
    await act(() => vi.advanceTimersByTimeAsync(700));
    expect(count(`${A}/plan`)).toBe(2);
    expect(await screen.findByText(a.chat.ready)).toBeTruthy();
    expect(PLAN_POLL_MS).toBeGreaterThanOrEqual(3000);
  });

  it("sekme gizliyken plan yoklanmaz, yeniden görününce sürer", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const visible = vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
    try {
      const { count } = serve({ status: { ...STATUS, session: session() } });
      open();
      await waitFor(() => expect(count(`${A}/plan`)).toBe(1));
      visible.mockReturnValue("hidden");
      await act(() => vi.advanceTimersByTimeAsync(PLAN_POLL_MS * 5));
      expect(count(`${A}/plan`)).toBe(1);
      visible.mockReturnValue("visible");
      await act(() => vi.advanceTimersByTimeAsync(PLAN_POLL_MS + 200));
      expect(count(`${A}/plan`)).toBe(2);
    } finally {
      visible.mockRestore();
    }
  });

  it("bitmiş sohbette ve yardımcı seçiminde plan yoklanmaz", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { count } = serve({ status: { ...STATUS, session: session({ state: "exited" }) } });
    open();
    await button(a.pick.start);
    await waitFor(() => expect(count(`${A}/plan`)).toBe(1));
    await act(() => vi.advanceTimersByTimeAsync(PLAN_POLL_MS * 3));
    expect(count(`${A}/plan`)).toBe(1);
  });

  it("önizleme her projenin durumunu ve nedenini yazar; düğme ne yapılacağını sayıyla söyler, çift tıklama tek istektir", async () => {
    let release: (r: Response) => void = () => undefined;
    const { calls, count } = serve({ status: { ...STATUS, session: session() }, plan: TWO, apply: () => new Promise((ok) => { release = ok; }) });
    open();
    const go = await button(a.plan.apply(2, 1));
    expect(go.textContent).toBe("2 projeyi ekle, 1 taramayı başlat");
    expect(screen.getAllByText(a.plan.state.new)).toHaveLength(2);
    expect(screen.getByText(a.plan.existsAs("Eski Site"))).toBeTruthy();
    expect(screen.getByText("Klasör bulunamadı")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: a.plan.copyFix }));
    await waitFor(() => expect(copied).toEqual([`${a.plan.fixIntro}\n- Bozuk: Klasör bulunamadı`]));
    expect(count(`${A}/apply`, "POST")).toBe(0);
    fireEvent.click(go);
    fireEvent.click(go);
    await waitFor(() => expect(count(`${A}/apply`, "POST")).toBe(1));
    expect(calls.find((c) => c.path === `${A}/apply`)?.body).toEqual({ source: "file", digest: "d1" });
    release(json(DONE));
    expect(await screen.findByText(a.result.titlePartial)).toBeTruthy();
    expect(count(`${A}/apply`, "POST")).toBe(1);
    expect(screen.getByText("1 proje eklendi, 1 proje eklenemedi, 1 tarama başladı.")).toBeTruthy();
    expect(screen.getByText("Bu adres kullanılamıyor")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Örnek" }).getAttribute("href")).toBe("/projeler/7");
    // Amaç kaydedildi ve menü ona göre sadeleşti.
    expect(workspaceNow().purposes).toEqual(["site"]);
    expect(workspaceNow().menu).toEqual(purposeLayout(["site"]));
    fireEvent.click(screen.getByRole("button", { name: a.result.home }));
    expect(where()).toBe("/?gorunum=brifing");
    expect(workspaceNow().firstSteps).toBe("acik");
  });

  it("elle düzenlenmiş menü ezilmez", async () => {
    setMenuLayout({ v: 1, hidden: ["/terminaller"], order: {} });
    const before = workspaceNow().menu;
    serve({ status: { ...STATUS, session: session() }, plan: TWO });
    open();
    fireEvent.click(await button(a.plan.apply(2, 1)));
    expect(await screen.findByText((t) => t.includes(a.result.menuKept))).toBeTruthy();
    expect(workspaceNow().menu).toEqual(before);
    expect(workspaceNow().purposes).toEqual(["site"]);
  });

  it("409: hiçbir şey uygulanmaz, 'Plan değişti' yazar ve yeni plan gelir", async () => {
    const srv = serve({ status: { ...STATUS, session: session() }, plan: TWO });
    srv.s.apply = () => {
      srv.s.plan = plan([project({ name: "Yeni öneri" })], { digest: "d2" });
      return json({ detail: "Plan değişti" }, 409);
    };
    open();
    fireEvent.click(await button(a.plan.apply(2, 1)));
    expect(await screen.findByText("Yeni öneri")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe(a.plan.changed);
    const go = await button(a.plan.apply(1, 1));
    // Eskiyi onaylamak için basan yenisini onaylamış olmasın: düğme kısa süre bekler.
    expect((go as HTMLButtonElement).disabled).toBe(true);
    await waitFor(() => expect((go as HTMLButtonElement).disabled).toBe(false), { timeout: 2000 });
    srv.s.apply = () => json(DONE);
    fireEvent.click(go);
    expect(await screen.findByText(a.result.titlePartial)).toBeTruthy();
    expect(srv.calls.filter((c) => c.path === `${A}/apply`).map((c) => (c.body as { digest: string }).digest)).toEqual(["d1", "d2"]);
  });

  it("geçersiz planda onay düğmesi yok; yer ve neden yazar, düzeltme metni kopyalanır", async () => {
    serve({ status: { ...STATUS, session: session() }, plan: INVALID });
    open();
    expect(await screen.findByText(a.plan.invalidTitle)).toBeTruthy();
    expect(screen.getByText((_t, el) => el?.tagName === "LI" && el.textContent === "1. proje · site adresi: Site adresi geçersiz")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /projeyi ekle/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: a.plan.copyFix }));
    await waitFor(() => expect(copied[0]).toContain("projects[0].domain: Site adresi geçersiz"));
    expect(errorPlace("purposes[1]")).toBe(a.plan.fields.purposes);
    expect(errorPlace("(belge)")).toBe(a.plan.whole);
    expect(errorPlace("satır 1, sütun 1")).toBe(a.plan.whole);
  });

  it("yardımcının metni düz yazıdır: HTML, biçim ve adres işlenmez", async () => {
    const evil = `<img src=x onerror="alert(1)"> **kalın** https://kotu.example`;
    serve({ status: { ...STATUS, session: session() }, plan: plan([project({ name: evil, notes_tr: [evil] })], {}, evil) });
    const { container } = open();
    expect(await screen.findAllByText(evil)).toHaveLength(3);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector('a[href*="kotu"]')).toBeNull();
  });

  it("sohbet açılamıyorsa yapıştırma yolu açıktır; aynı önizleme ve onay; sayfadan çıkıp dönünce metin durur", async () => {
    const reason = "Sohbet yalnız bilgisayar uygulamasında açılır.";
    const { calls, count } = serve({ status: { ...STATUS, desktop: false, can_start: false, reason_tr: reason }, check: { ...TWO, source: "text", digest: "t1" } });
    const first = open();
    expect(await screen.findByText((t) => t.includes(reason))).toBeTruthy();
    expect(screen.queryByRole("button", { name: a.pick.start })).toBeNull();
    await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: a.paste.copy }).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: a.paste.copy }));
    await waitFor(() => expect(copied).toEqual(["KURULUM İSTEMİ"]));
    fireEvent.change(screen.getByLabelText(a.paste.label), { target: { value: "{plan}" } });
    fireEvent.click(screen.getByRole("button", { name: a.paste.check }));
    expect(await button(a.plan.apply(2, 1))).toBeTruthy();
    // Önizleme kutunun üstünde açılır; aşağıdaki kullanıcı oraya götürülür.
    await waitFor(() => expect(document.activeElement?.textContent).toBe(a.plan.title));
    first.unmount();
    open(PATH, undefined, first.qc);
    expect((await screen.findByLabelText<HTMLTextAreaElement>(a.paste.label)).value).toBe("{plan}");
    fireEvent.click(await button(a.plan.apply(2, 1)));
    expect(await screen.findByText(a.result.titlePartial)).toBeTruthy();
    expect(calls.find((c) => c.path === `${A}/apply`)?.body).toEqual({ source: "text", digest: "t1", text: "{plan}" });
    expect(count(`${A}/plan`)).toBe(0);
  });

  it("metin değişince eski önizleme kalkar", async () => {
    serve({ status: { ...STATUS, can_start: false }, check: { ...TWO, source: "text" } });
    open();
    const box = await screen.findByLabelText(a.paste.label);
    fireEvent.change(box, { target: { value: "bir" } });
    fireEvent.click(screen.getByRole("button", { name: a.paste.check }));
    await button(a.plan.apply(2, 1));
    fireEvent.change(box, { target: { value: "iki" } });
    expect(screen.queryByRole("button", { name: a.plan.apply(2, 1) })).toBeNull();
  });

  it("sohbet varken yapıştırma yolu kapalı durur, düğmeyle açılır", async () => {
    serve();
    open();
    const card = (await screen.findByText(a.paste.title)).closest("section, div")!;
    expect(screen.queryByLabelText(a.paste.label)).toBeNull();
    const toggle = await button(a.paste.open);
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(await screen.findByLabelText(a.paste.label)).toBeTruthy();
    expect(within(card as HTMLElement).queryByText(a.paste.title)).toBeTruthy();
  });
});
