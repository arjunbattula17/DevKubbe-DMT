// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 83: Kurulum sayfası — ölçülmüş durum hesabı (steps.ts) ve klasörden proje ekleme akışı. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { SetupFolderInfo, SetupStatus } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { AuthContext } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { setFirstSteps } from "@/lib/workspace";
import { siteHost } from "./address";
import { ProjectsStep } from "./ProjectsStep";
import { SetupPage } from "./SetupPage";
import { computeSteps, nextStep, type SetupInputs } from "./steps";

const s = tr.setup;

const RULES = { active_assignments: 0, quick_setup_available: true, pending: ["genel-seo"] };
const TOOLS = { claude: { found: false }, git: { found: true }, ollama: { found: false }, chrome: { found: true } };

function status(over: Partial<SetupStatus> = {}): SetupStatus {
  return { desktop: true, projects: [], rules: RULES, tools: TOOLS, ...over };
}

const base = (over: Partial<SetupInputs> = {}): SetupInputs => ({ updateSource: false, appVersion: "0.8.0", ...over });
const byKey = (steps: ReturnType<typeof computeSteps>, key: string) => steps.find((x) => x.key === key)!;

describe("Kurulum durumu (ölçülmüş veriden)", () => {
  it("veri yokken hiçbir başlık tamam ya da kurulmadı sayılmaz", () => {
    const steps = computeSteps(base({ updateSource: true }));
    for (const key of ["projects", "rules", "gsc", "hosting", "server", "tools", "updates"]) expect(byKey(steps, key).state).toBe("unknown");
    expect(nextStep(steps)).toBeNull();
  });

  it("proje yoksa kurulmadı; analiz edilmeyen proje yarım; hepsi analiz edilince tamam", () => {
    const proj = (analysis: "done" | "not_crawled") => ({ id: 1, name: "A", domain: "a.com", repo: true, analysis, pages: 3,
      open_findings: 1, last_crawl_at: null });
    expect(byKey(computeSteps(base({ status: status() })), "projects").state).toBe("todo");
    expect(byKey(computeSteps(base({ status: status({ projects: [proj("not_crawled")] }) })), "projects").state).toBe("partial");
    expect(byKey(computeSteps(base({ status: status({ projects: [proj("done")] }) })), "projects").state).toBe("done");
    // Sunucu kipinde klasör analizi aranmaz: proje varlığı yeter.
    expect(byKey(computeSteps(base({ status: status({ desktop: false, projects: [proj("not_crawled")] }) })), "projects").state).toBe("done");
  });

  it("kurallar etkin atama sayısından, GSC eşleşen mülklerden, Coolify son başarılı bağlantıdan gelir", () => {
    const steps = computeSteps(base({
      status: status({ rules: { ...RULES, active_assignments: 2 } }),
      indexing: { google: { connected: true, email: "a@b.c" }, chrome: { login: null }, sites: [] } as never,
      coolify: { servers: [{ id: 1, name: "x", base_url: "https://c", enabled: true, insecure: false, version: "4", last_ok_at: null,
        last_error: "zaman aşımı", app_count: 0 }], apps: 0 },
    }));
    expect(byKey(steps, "rules").state).toBe("done");
    expect(byKey(steps, "gsc").state).toBe("partial");
    expect(byKey(steps, "hosting").state).toBe("partial");
  });

  it("sıradaki adım: önce eksik temel adım, sonra isteğe bağlı; ölçülemeyen sıradaki olmaz", () => {
    const steps = computeSteps(base({ status: status(), connection: { mode: "local", server_url: null } }));
    expect(nextStep(steps)).toBe("projects");
    const doneProjects = computeSteps(base({
      status: status({ rules: { ...RULES, active_assignments: 1 }, projects: [{ id: 1, name: "A", domain: "a.com", repo: false,
        analysis: "done", pages: 1, open_findings: 0, last_crawl_at: null }] }),
      connection: { mode: "remote", server_url: "https://pcc.ornek.com" },
    }));
    expect(byKey(doneProjects, "server").state).toBe("done");
    expect(nextStep(doneProjects)).toBe("tools"); // gsc ölçülemedi (sıradaki değil), araçlardan Claude eksik
  });

  it("hosting: Coolify yoksa kurulmadı; yalnız hosting paneli kayıtlıysa tamam; yönetici değilse ölçülemedi", () => {
    const server = (over: object) => ({ id: 1, name: "x", base_url: "https://c", enabled: true, insecure: false, version: "4",
      last_ok_at: "2026-11-26T10:00:00Z", last_error: null, app_count: 0, ...over });
    expect(byKey(computeSteps(base({ coolify: { servers: [], apps: 0 }, hostingPanels: 0 })), "hosting").state).toBe("todo");
    expect(byKey(computeSteps(base({ coolify: { servers: [], apps: 0 }, hostingPanels: 2 })), "hosting").detail).toBe(s.detail.hostingPanels(2));
    expect(byKey(computeSteps(base({ coolify: { servers: [], apps: 0 }, hostingPanels: 1 })), "hosting").state).toBe("done");
    expect(byKey(computeSteps(base({ coolify: { servers: [server({})], apps: 3 }, hostingPanels: 0 })), "hosting").state).toBe("done");
    expect(byKey(computeSteps(base({ coolify: { servers: [server({ last_error: "x" })], apps: 0 }, hostingPanels: 0 })), "hosting").state).toBe("partial");
    expect(byKey(computeSteps(base()), "hosting").state).toBe("unknown");
  });

  it("araçlar: yalnız git ve claude birlikte bulunursa tamam", () => {
    expect(byKey(computeSteps(base({ status: status() })), "tools").state).toBe("partial");
    const all = { ...TOOLS, claude: { found: true } };
    expect(byKey(computeSteps(base({ status: status({ tools: all }) })), "tools").state).toBe("done");
  });

  it("güncelleme: kaynak tanımsız kurulmadı, yeni sürüm yarım, güncel tamam, bilgi yok ölçülemedi", () => {
    expect(byKey(computeSteps(base()), "updates").state).toBe("todo");
    const src = { updateSource: true };
    expect(byKey(computeSteps(base({ ...src, updateOffer: { known: true, newer: "0.9.0" } })), "updates").state).toBe("partial");
    expect(byKey(computeSteps(base({ ...src, updateOffer: { known: true, newer: null } })), "updates").state).toBe("done");
    expect(byKey(computeSteps(base({ ...src, updateOffer: { known: false, newer: null } })), "updates").state).toBe("unknown");
  });
});

type Call = { url: URL; init?: RequestInit };

function mockApi(statusBody: SetupStatus, folder?: SetupFolderInfo, crawlOk = true) {
  const calls: Call[] = [];
  const added = { project_id: 7, slug: "ornek", name: "Örnek Site", job_id: 11, crawl_started: true, git: true, notes_tr: [] };
  const fn = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://pcc.test");
    calls.push({ url, init });
    const json = (body: unknown, code = 200) => new Response(JSON.stringify(body), { status: code, headers: { "Content-Type": "application/json" } });
    if (url.pathname === "/api/auth/status") return json({ mode: "desktop", version: "0.8.0", login_required: false, setup_done: true });
    if (url.pathname === "/api/setup/status") return json(statusBody);
    if (url.pathname === "/api/setup/inspect-folder") return json(folder);
    if (url.pathname === "/api/setup/add-project") return json(added, 201);
    if (url.pathname === "/api/projects" && init?.method === "POST") return json({ id: 8, name: JSON.parse(String(init.body)).name }, 201);
    if (url.pathname === "/api/projects/8/crawl") return crawlOk ? json({ job_id: 3, created: true }, 202) : json({ detail: "kapalı" }, 400);
    if (url.pathname === "/api/indexing/status" || url.pathname === "/api/coolify/overview") return json({ detail: "yok" }, 404);
    return json({ detail: "yok" }, 404);
  });
  vi.stubGlobal("fetch", fn);
  return calls;
}

function renderPage(path = "/kurulum") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>
          <MemoryRouter initialEntries={[path]}>
            <SetupPage />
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

describe("Kurulum sayfası", () => {
  it("başlıkları sırayla gösterir; sıradaki (projeler) açık gelir", async () => {
    mockApi(status());
    renderPage();
    expect(await screen.findByText(`1. ${s.projects.title}`)).toBeTruthy();
    for (const [i, t] of [s.rules.title, s.gsc.title, s.hosting.title, s.server.title, s.tools.title, s.updates.title].entries()) {
      expect(screen.getByText(`${i + 2}. ${t}`)).toBeTruthy();
    }
    expect(await screen.findByText(s.projects.intro)).toBeTruthy();
    expect(screen.getByText(s.nextBadge)).toBeTruthy();
    expect(screen.queryByText(s.hosting.intro)).toBeNull(); // sıradaki olmayan başlık kapalı
    expect(screen.getByText(s.detail.projectsNone)).toBeTruthy();
  });

  it("kapatılan 'İlk adımlarınız' listesi buradan yeniden açılır", async () => {
    setFirstSteps("kapali");
    mockApi(status());
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: tr.firstSteps.showOnHome }));
    expect(window.localStorage.getItem("pcc.ilk-adimlar")).toBe("acik");
  });

  it("klasör yolu → incele → ekle: alan adı önerilir ve proje ekleme isteği gider", async () => {
    const folder: SetupFolderInfo = { path: "C:\\projeler\\ornek", folder: "ornek", name: "Örnek Site", is_git: true, remote_url: null,
      branch: null, dirty: 0, stack: null, domains: [{ host: "ornek.com", hits: 5, exists_in: null }], suggested_domain: "ornek.com" };
    const calls = mockApi(status(), folder);
    renderPage();
    fireEvent.change(await screen.findByPlaceholderText(s.projects.pathPlaceholder), { target: { value: "C:\\projeler\\ornek" } });
    fireEvent.click(screen.getByRole("button", { name: s.projects.inspect }));
    const domain = (await screen.findByDisplayValue("ornek.com")) as HTMLInputElement;
    expect(domain.value).toBe("ornek.com");
    expect(screen.getByDisplayValue("Örnek Site")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: s.projects.add }));
    await waitFor(() => expect(screen.getByText(s.projects.added("Örnek Site"))).toBeTruthy());
    expect(screen.getByText(s.projects.crawlStarted)).toBeTruthy();
    const post = calls.find((c) => c.url.pathname === "/api/setup/add-project")!;
    expect(JSON.parse(String(post.init?.body))).toEqual({ path: "C:\\projeler\\ornek", name: "Örnek Site", domain: "ornek.com" });
  });

  it("?adim= ilgili başlığı açar; tanınmayan değer yok sayılır", async () => {
    mockApi(status());
    const first = renderPage("/kurulum?adim=hosting");
    expect(await screen.findByText(s.hosting.intro)).toBeTruthy();
    expect(screen.queryByText(s.projects.intro)).toBeNull();
    first.unmount();
    renderPage("/kurulum?adim=yok");
    expect(await screen.findByText(s.projects.intro)).toBeTruthy();
    expect(screen.queryByText(s.hosting.intro)).toBeNull();
  });

  it("yalnız site adresiyle: adres doğrulanır, proje eklenir, ilk tarama kuyruğa girer, bekleme anlatılır", async () => {
    const calls = mockApi(status());
    renderPage();
    const a = s.projects.address;
    const input = await screen.findByRole("textbox", { name: new RegExp(`^${a.label}`) });
    expect(screen.getByRole("heading", { name: s.projects.folderTitle })).toBeTruthy(); // iki yol yan yana
    fireEvent.change(input, { target: { value: "sitem" } });
    fireEvent.click(screen.getByRole("button", { name: a.add }));
    expect(await screen.findByText(a.invalid)).toBeTruthy();
    expect(calls.some((c) => c.init?.method === "POST")).toBe(false);
    fireEvent.change(input, { target: { value: "https://www.Ornek.com/hakkimizda" } });
    fireEvent.click(screen.getByRole("button", { name: a.add }));
    expect(await screen.findByText(s.projects.added("ornek.com"))).toBeTruthy();
    expect(screen.getByText(s.projects.crawlWait)).toBeTruthy();
    const posts = calls.filter((c) => c.init?.method === "POST").map((c) => [c.url.pathname, JSON.parse(String(c.init?.body))]);
    expect(posts).toEqual([
      ["/api/projects", { name: "ornek.com", primary_domain: "www.ornek.com" }],
      ["/api/projects/8/crawl", { mode: "full" }],
    ]);
  });

  it("tarama başlatılamazsa proje eklendi denir ve proje sayfasına bağlantı verilir", async () => {
    mockApi(status(), undefined, false);
    renderPage();
    fireEvent.change(await screen.findByRole("textbox", { name: new RegExp(`^${s.projects.address.label}`) }), { target: { value: "ornek.com" } });
    fireEvent.click(screen.getByRole("button", { name: s.projects.address.add }));
    expect(await screen.findByText(s.projects.crawlFailedToStart)).toBeTruthy();
    expect(screen.getByText(s.projects.added("ornek.com"))).toBeTruthy();
    expect(screen.getByText(s.projects.crawlReason("kapalı"))).toBeTruthy();
    expect(screen.queryByText(s.projects.crawlWait)).toBeNull();
    expect(screen.getByRole("link", { name: s.projects.startCrawl }).getAttribute("href")).toBe("/projeler/8?sekme=pages");
  });

  it("aynı site zaten ekliyse istek atılmaz, var olan projeye bağlantı verilir (www farkı sayılmaz)", async () => {
    const calls = mockApi(status({ projects: [{ id: 4, name: "Sitem", domain: "ornek.com", repo: false, analysis: "done", pages: 3, open_findings: 0, last_crawl_at: null }] }));
    renderPage("/kurulum?adim=projects");
    await screen.findByText("Sitem");
    fireEvent.change(screen.getByRole("textbox", { name: new RegExp(`^${s.projects.address.label}`) }), { target: { value: "www.ornek.com" } });
    fireEvent.click(screen.getByRole("button", { name: s.projects.address.add }));
    const note = (await screen.findByText(new RegExp(s.projects.address.taken("Sitem")))).closest("[role=alert]")!;
    expect(note.querySelector("a")!.getAttribute("href")).toBe("/projeler/4");
    expect(calls.some((c) => c.init?.method === "POST")).toBe(false);
  });

  it("alan adı boş kalan projede düzeltme bağlantısı var", async () => {
    mockApi(status({ projects: [{ id: 4, name: "Adressiz", domain: null, repo: true, analysis: "no_domain", pages: 0, open_findings: 0, last_crawl_at: null }] }));
    renderPage();
    expect((await screen.findByRole("link", { name: s.projects.fixDomain })).getAttribute("href")).toBe("/projeler/4?sekme=settings");
  });

  it("site adresi ayrıştırma", () => {
    for (const [raw, host] of [["ornek.com", "ornek.com"], [" HTTPS://Ornek.com:443/a?b ", "ornek.com"], ["http://blog.ornek.com.tr", "blog.ornek.com.tr"], ["örnek.com", "xn--rnek-4qa.com"]])
      expect(siteHost(raw!), raw).toBe(host);
    for (const raw of ["", "sitem", "localhost", "127.0.0.1", "ad@ornek.com", "ftp://ornek.com", "ornek com", "C:\\site", "javascript:alert(1)"]) expect(siteHost(raw), raw).toBeNull();
  });

  it("sunucu kipinde klasör ekleme yerine Ayarlar yönlendirmesi gösterilir", async () => {
    mockApi(status({ desktop: false }));
    renderPage();
    expect(await screen.findByText(s.projects.serverHint)).toBeTruthy();
    expect(screen.queryByRole("button", { name: s.projects.pick })).toBeNull();
    expect(screen.getByRole("button", { name: s.projects.address.add })).toBeTruthy(); // adresle ekleme sunucuda da çalışır
  });

  it("sunucuda adres formunu yalnız yönetici görür", () => {
    mockApi(status({ desktop: false }));
    const show = (role: string) => render(
      <QueryClientProvider client={new QueryClient()}>
        <AuthContext.Provider value={{ server: true, me: { id: 1, role } as never, status: null }}>
          <MemoryRouter><ProjectsStep status={status({ desktop: false })} /></MemoryRouter>
        </AuthContext.Provider>
      </QueryClientProvider>,
    );
    show("editor");
    expect(screen.queryByRole("button", { name: s.projects.address.add })).toBeNull();
    cleanup();
    show("admin");
    expect(screen.getByRole("button", { name: s.projects.address.add })).toBeTruthy();
  });
});
