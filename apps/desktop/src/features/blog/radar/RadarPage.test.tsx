// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 69: Gündem Radarı sayfası. Değerlendirilmemiş konu "düşük" gösterilmez (kural 6), konu ayrıntısından makale
 * yazdırılır, izleyici değiştiren düğmeleri görmez, ayarlar yalnız yöneticide kaydedilir. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { Me, RadarMatch, RadarOverview, RadarProject, RadarTopic } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { AuthContext, type AuthInfo } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { RadarPage } from "./RadarPage";

const r = tr.radar;
type Reply = { status: number; body?: unknown } | undefined;
type Handler = (url: URL, init?: RequestInit) => Reply | Promise<Reply>;

function mockApi(handler: Handler) {
  const fn = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(String(input), "http://pcc.test");
    if (url.pathname === "/api/auth/status")
      return Response.json({ mode: "desktop", version: "0.5.0", login_required: false, setup_done: true });
    const res = (await handler(url, init)) ?? { status: 404, body: { detail: "yok" } };
    return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status: res.status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function renderPage(path = "/gundem", auth?: AuthInfo) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const page = <MemoryRouter initialEntries={[path]}><RadarPage /></MemoryRouter>;
  return render(
    <QueryClientProvider client={qc}>
      <CoreProvider>
        <AuthGate>{auth ? <AuthContext.Provider value={auth}>{page}</AuthContext.Provider> : page}</AuthGate>
      </CoreProvider>
    </QueryClientProvider>,
  );
}

const serverAs = (role: Me["role"]): AuthInfo => ({ server: true, status: null, me: { id: 2, username: "deniz", role } as Me });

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

const OVERVIEW: RadarOverview = {
  counts: { total: 2, last_day: 2, last_week: 2, unevaluated: 1, important_week: 1, open: 2,
    by_status: { yeni: 2, izleniyor: 0, yoksayildi: 0, yaziliyor: 0, taslak: 0, yayinda: 0 } },
  runs: {
    fetch: { started_at: "2026-11-09T07:00:00Z", finished_at: "2026-11-09T07:01:00Z", ok: true, summary_tr: "12 kaynak okundu, 3 yeni haber", error_tr: null },
    evaluate: null,
    digest: null,
  },
  sources: { total: 12, enabled: 10, failing: 1 },
  projects_enabled: 1,
  claude_ready: true,
  settings: { enabled: true, fetch_minutes: 60, evaluate_at: "07:30", report_at: "08:00", model: "sonnet", hot_enabled: true, hot_threshold: 80 },
  statuses: [{ key: "yeni", label: "Yeni" }, { key: "izleniyor", label: "İzleniyor" }, { key: "taslak", label: "Taslak hazır" }],
  categories: [],
  urgencies: [],
  default_keywords: ["umre"],
};

const match = (over: Partial<RadarMatch>): RadarMatch => ({
  topic_id: 1, project_id: 3, project_name: "Örnek Seyahat", project_slug: "ornekseyahat", primary_domain: "ornekseyahat.com",
  matched: ["umre"], fit: null, action: null, action_tr: null, angle_tr: null, title_suggestion: null, keyword: null,
  outline: [], existing_url: null, existing_title: null, status: "yeni", status_tr: "Yeni", status_at: null, status_by: null,
  note: null, claude_run_id: null, post_slug: null, ...over,
});

const TOPICS: RadarTopic[] = [
  {
    id: 1, title: "Umre vizesinde yeni dönem", title_original: "Umrah visa enters new period", title_lang: null, first_seen_at: "2026-11-09T06:00:00Z", last_seen_at: "2026-11-09T06:00:00Z",
    item_count: 3, source_count: 2, official: true, eval_state: "degerlendirildi", eval_state_tr: "Değerlendirildi", eval_error: null,
    summary_tr: "Suudi Arabistan umre vizesi süresini uzattı.", relevance: 86, urgency: "son_dakika", urgency_tr: "Son dakika",
    category: "vize", category_tr: "Vize",
    projects: [match({ fit: 90, action: "yeni", action_tr: "Yeni yazı", title_suggestion: "Umre Vizesi 2026: Yeni Süre", keyword: "umre vizesi süresi",
      angle_tr: "Vize başvurusu yapanlar için adım adım", outline: ["Ne değişti?", "Kimleri etkiler?"] })],
  },
  {
    id: 2, title: "Mescid-i Nebevi'de yeni düzenleme", title_original: null, title_lang: "en", first_seen_at: "2026-11-09T05:00:00Z", last_seen_at: "2026-11-09T05:00:00Z",
    item_count: 1, source_count: 1, official: false, eval_state: "bekliyor", eval_state_tr: "Bekliyor", eval_error: null,
    summary_tr: null, relevance: null, urgency: null, urgency_tr: null, category: null, category_tr: null,
    projects: [match({ topic_id: 2 })],
  },
];

const PROJECTS: RadarProject[] = [
  { id: 3, name: "Örnek Seyahat", slug: "ornekseyahat", primary_domain: "ornekseyahat.com", enabled: true, custom_keywords: false, keywords: ["umre"], focus_tr: "Umre rezervasyonu",
    topic_count: 2, new_count: 2, updated_at: null, updated_by: null },
];

function api(extra?: Handler) {
  return mockApi(async (url, init) => {
    const own = extra ? await extra(url, init) : undefined;
    if (own) return own;
    if (url.pathname === "/api/radar") return { status: 200, body: OVERVIEW };
    if (url.pathname === "/api/radar/projects") return { status: 200, body: PROJECTS };
    if (url.pathname === "/api/radar/topics") return { status: 200, body: { items: TOPICS, total: 2, limit: 50, offset: 0 } };
    if (url.pathname === "/api/radar/topics/1") return { status: 200, body: { ...TOPICS[0], items: [
      { id: 9, url: "https://www.spa.gov.sa/x", title: "Umre vizesi uzatıldı", summary: null, published_at: "2026-11-09T05:30:00Z",
        fetched_at: "2026-11-09T06:00:00Z", publisher: null, source_name: "SPA", official: true },
    ] } };
    return undefined;
  });
}

describe("Gündem Radarı", () => {
  it("özet ve konular: değerlendirilmemiş konu puansız gösterilir", async () => {
    api();
    renderPage();
    expect(await screen.findByText("Umre vizesinde yeni dönem")).toBeTruthy();
    expect(screen.getByText(r.topic.relevance(86))).toBeTruthy();
    expect(screen.getByText(r.topic.unevaluated)).toBeTruthy();
    expect(screen.getByText("12 kaynak okundu, 3 yeni haber")).toBeTruthy();
    expect(screen.getAllByText(r.runs.never).length).toBe(2);
    expect(screen.getAllByText(r.topic.foreignTitle("İngilizce")).length).toBe(1);
  });

  it("Faz 72: yeni makale yazılabilir rozeti ve süzgeci", async () => {
    const writable = { ...TOPICS[0], write_new: true, projects: (TOPICS[0]?.projects ?? []).map((m) => ({ ...m, write_new: true })) };
    const fn = api((url) => {
      if (url.pathname === "/api/radar") return { status: 200, body: { ...OVERVIEW, counts: { ...OVERVIEW.counts, write_new: 1 } } };
      if (url.pathname === "/api/radar/topics") return { status: 200, body: { items: [writable, TOPICS[1]], total: 2, limit: 50, offset: 0 } };
      return undefined;
    });
    renderPage();
    expect(await screen.findByText("Umre vizesinde yeni dönem")).toBeTruthy();
    // Yalnız yeni yazı önerilen konuda rozet var; değerlendirilmemiş konuda yok.
    expect(screen.getAllByText(r.topic.writeNew).length).toBe(1);
    fireEvent.change(screen.getByLabelText(r.filters.status), { target: { value: "yazilabilir" } });
    await waitFor(() => expect(fn.mock.calls.some(([u]) => String(u).includes("status=yazilabilir"))).toBe(true));
    expect(screen.getByRole("option", { name: `${r.filters.writeNew} (1)` })).toBeTruthy();
  });

  it("Faz 72: eski çekirdekte (write_new yok) süzgeç seçeneği çıkmaz", async () => {
    api();
    renderPage();
    expect(await screen.findByText("Umre vizesinde yeni dönem")).toBeTruthy();
    expect(screen.queryByText(r.topic.writeNew)).toBeNull();
    expect(screen.queryByRole("option", { name: new RegExp(r.filters.writeNew) })).toBeNull();
  });

  it("konu ayrıntısından makale yazdırılır", async () => {
    const fn = api((url, init) => {
      if (url.pathname === "/api/radar/topics/1/article" && init?.method === "POST") return { status: 200, body: { run_id: 41, skipped_tr: null } };
      return undefined;
    });
    renderPage();
    fireEvent.click(await screen.findByText("Umre vizesinde yeni dönem"));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("Umre Vizesi 2026: Yeni Süre")).toBeTruthy();
    expect(within(dialog).getByText("Umre vizesi uzatıldı")).toBeTruthy();
    expect(within(dialog).getByText(r.detail.originalTitle("Umrah visa enters new period"))).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: r.detail.write }));
    expect(await within(dialog).findByText(r.detail.started(41))).toBeTruthy();
    const call = fn.mock.calls.find((c) => String(c[0]).includes("/api/radar/topics/1/article"));
    expect(JSON.parse(String((call?.[1] as RequestInit).body))).toEqual({ project_id: 3 });
  });

  it("izleyici değiştiren düğmeleri görmez", async () => {
    api();
    renderPage("/gundem", serverAs("viewer"));
    fireEvent.click(await screen.findByText("Umre vizesinde yeni dönem"));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByText("Umre Vizesi 2026: Yeni Süre");
    expect(within(dialog).queryByRole("button", { name: r.detail.write })).toBeNull();
    expect(screen.queryByRole("button", { name: r.fetchNow })).toBeNull();
    expect(screen.queryByRole("button", { name: r.evaluateNow })).toBeNull();
    expect(screen.queryByRole("button", { name: r.topic.dismiss })).toBeNull();
  });

  it("konu listeden kaldırılır (silinmez), kaldırılanlar süzgeci ayrı", async () => {
    const fn = api((url, init) => {
      if (url.pathname === "/api/radar/topics/1/dismiss" && init?.method === "POST")
        return { status: 200, body: { ...TOPICS[0], dismissed_at: "2026-11-10T08:00:00Z", dismissed_by: "murat" } };
      return undefined;
    });
    renderPage();
    const card = (await screen.findByText("Umre vizesinde yeni dönem")).closest("li") as HTMLElement;
    fireEvent.click(within(card).getByRole("button", { name: r.topic.dismiss }));
    await waitFor(() => expect(fn.mock.calls.some((c) => String(c[0]).includes("/api/radar/topics/1/dismiss"))).toBe(true));
    const call = fn.mock.calls.find((c) => String(c[0]).includes("/api/radar/topics/1/dismiss"));
    expect(JSON.parse(String((call?.[1] as RequestInit).body))).toEqual({ dismissed: true });
    fireEvent.change(screen.getByLabelText(r.filters.status), { target: { value: "kaldirildi" } });
    await waitFor(() => expect(fn.mock.calls.some((c) => String(c[0]).includes("status=kaldirildi"))).toBe(true));
  });

  it("kaldırma hatası düğmenin yanında görünür; eski sunucunun 404'ü Türkçe anlatılır", async () => {
    api((url, init) => {
      if (url.pathname === "/api/radar/topics/1/dismiss" && init?.method === "POST") return { status: 404, body: { detail: "Not Found" } };
      return undefined;
    });
    renderPage();
    const card = (await screen.findByText("Umre vizesinde yeni dönem")).closest("li") as HTMLElement;
    fireEvent.click(within(card).getByRole("button", { name: r.topic.dismiss }));
    expect((await within(card).findByRole("alert")).textContent).toBe(tr.errors.unknownRoute);
  });

  it("taslak eşleşmesinde görsel gerekli uyarısı ve Blog Merkezi bağlantısı", async () => {
    const drafted = { ...TOPICS[0]!, projects: [match({ status: "taslak", status_tr: "Taslak hazır", post_slug: "umre-vizesi", image_state: "gerekli" })] };
    api((url) => {
      if (url.pathname === "/api/radar/topics") return { status: 200, body: { items: [drafted], total: 1, limit: 50, offset: 0 } };
      if (url.pathname === "/api/radar/topics/1") return { status: 200, body: { ...drafted, items: [] } };
      return undefined;
    });
    renderPage();
    const card = (await screen.findByText("Umre vizesinde yeni dönem")).closest("li") as HTMLElement;
    expect(within(card).getByText(r.detail.image.gerekli)).toBeTruthy();
    fireEvent.click(within(card).getByText("Umre vizesinde yeni dönem"));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText(r.detail.imageHint)).toBeTruthy();
    expect(within(dialog).getByRole("link", { name: r.detail.openInBlog }).getAttribute("href")).toBe("/blog?site=3");
  });

  it("Faz 75: yazılan yazılar görünür, Yazıldı süzgeci, yazı bağlanır ve bağlantı kaldırılır", async () => {
    const written = { ...TOPICS[0]!, projects: [match({ status: "yayinda", status_tr: "Yazıldı · yayında", post_slug: "umre-vizesi",
      posts: [{ slug: "umre-vizesi", kind: "yeni", kind_tr: "Yeni yazı", source: "dosya", source_tr: "Depodaki kayıt",
        linked_at: "2026-11-12T08:00:00Z", linked_by: "sistem", title: "Umre Vizesi 2027", post_status: "published",
        url_path: "/blog/umre-vizesi", url: "https://ornekseyahat.com/blog/umre-vizesi" }] })] };
    const blogPosts = { project: { id: 3, name: "Örnek Seyahat", domain: "ornekseyahat.com" }, posts: [
      { slug: "eski-umre", title: "Eski umre rehberi", status: "published", first_seen_at: "2026-10-01T00:00:00Z", removed_at: null },
      { slug: "vize-rehberi", title: "Vize rehberi", status: "draft", first_seen_at: "2026-11-12T00:00:00Z", removed_at: null },
    ] };
    const fn = api((url, init) => {
      if (url.pathname === "/api/radar") return { status: 200, body: { ...OVERVIEW, counts: { ...OVERVIEW.counts, written: 1 },
        post_files: { files: 1, linked: 1, errors: ["Örnek Seyahat: konu bulunamadı (#999, yazı x)"] } } };
      if (url.pathname === "/api/radar/topics") return { status: 200, body: { items: [written], total: 1, limit: 50, offset: 0 } };
      if (url.pathname === "/api/radar/topics/1") return { status: 200, body: { ...written, items: [] } };
      if (url.pathname === "/api/blog/3/posts") return { status: 200, body: blogPosts };
      if (url.pathname === "/api/radar/topics/1/posts" && init?.method === "POST") return { status: 200, body: written };
      if (url.pathname === "/api/radar/topics/1/posts/remove" && init?.method === "POST") return { status: 200, body: written };
      return undefined;
    });
    renderPage();
    const card = (await screen.findByText("Umre vizesinde yeni dönem")).closest("li") as HTMLElement;
    expect(within(card).getByText(/Yazıldı · yayında/)).toBeTruthy();
    expect(within(card).getByText(r.topic.number(1))).toBeTruthy();
    expect(screen.getByText("Örnek Seyahat: konu bulunamadı (#999, yazı x)")).toBeTruthy();
    fireEvent.change(screen.getByLabelText(r.filters.status), { target: { value: "yazildi" } });
    await waitFor(() => expect(fn.mock.calls.some(([u]) => String(u).includes("status=yazildi"))).toBe(true));
    // Sayı tüm zamanlarındır: dönem süzgeci "Hepsi"ye geçer, eski konular gizlenmez.
    expect(fn.mock.calls.some(([u]) => String(u).includes("status=yazildi") && String(u).includes("days="))).toBe(false);
    expect((screen.getByLabelText(r.filters.period) as HTMLSelectElement).value).toBe("0");
    fireEvent.click(within(card).getByText("Umre vizesinde yeni dönem"));
    const dialog = await screen.findByRole("dialog");
    const link = await within(dialog).findByRole("link", { name: "Umre Vizesi 2027" });
    expect(link.getAttribute("href")).toBe("https://ornekseyahat.com/blog/umre-vizesi");
    expect(within(dialog).getByText(r.detail.postStatus.published)).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: r.detail.unlink }));
    await waitFor(() => expect(fn.mock.calls.some((c) => String(c[0]).includes("/posts/remove"))).toBe(true));
    const rm = fn.mock.calls.find((c) => String(c[0]).includes("/posts/remove"));
    expect(JSON.parse(String((rm?.[1] as RequestInit).body))).toEqual({ project_id: 3, slug: "umre-vizesi" });
    fireEvent.click(within(dialog).getByRole("button", { name: r.detail.link }));
    const select = await within(dialog).findByLabelText(r.detail.linkPost);
    // Yeni görülen yazı üstte.
    expect((select as HTMLSelectElement).options[1]?.value).toBe("vize-rehberi");
    fireEvent.change(select, { target: { value: "eski-umre" } });
    fireEvent.change(within(dialog).getByLabelText(r.detail.linkKind), { target: { value: "guncelleme" } });
    fireEvent.click(within(dialog).getByRole("button", { name: r.detail.linkSave }));
    await waitFor(() => expect(fn.mock.calls.some((c) => String(c[0]).endsWith("/api/radar/topics/1/posts") && (c[1] as RequestInit | undefined)?.method === "POST")).toBe(true));
    const add = fn.mock.calls.find((c) => String(c[0]).endsWith("/api/radar/topics/1/posts"));
    expect(JSON.parse(String((add?.[1] as RequestInit).body))).toEqual({ project_id: 3, slug: "eski-umre", kind: "guncelleme" });
  });

  it("makale stratejileri: denetim listesi, şablonla başla ve kaydet", async () => {
    const sections = ["Site ve hedef kitle", "Yasaklar"];
    const row = { project_id: 3, name: "Örnek Seyahat", slug: "ornekseyahat", domain: "ornekseyahat.com", state: "yok", pending: false, pending_at: null,
      pending_by: null, source: "yerel", can_edit: true, missing: null, words: null, updated: null };
    const fn = api((url, init) => {
      if (url.pathname === "/api/blog-strategies") return { status: 200, body: [row] };
      if (url.pathname === "/api/blog-strategies/3" && init?.method === "PUT") {
        const body = JSON.parse(String(init.body)) as { content: string };
        return { status: 200, body: { ...row, state: "eksik", content: body.content, check: null, filename: "MAKALE-STRATEJISI.md", sections, min_words: 3, template: "" } };
      }
      if (url.pathname === "/api/blog-strategies/3")
        return { status: 200, body: { ...row, content: null, check: null, filename: "MAKALE-STRATEJISI.md", sections, min_words: 3,
          template: "# Örnek Seyahat — Makale Stratejisi\n\n## Site ve hedef kitle\n\n## Yasaklar\n" } };
      return undefined;
    });
    renderPage("/gundem?sekme=stratejiler");
    expect(await screen.findByText(r.strategy.states.yok)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: r.strategy.create }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(await within(dialog).findByRole("button", { name: r.strategy.useTemplate }));
    const editor = within(dialog).getByLabelText(r.strategy.editorLabel) as HTMLTextAreaElement;
    expect(editor.value).toContain("## Yasaklar");
    expect(within(dialog).getByText("Yasaklar").closest("li")?.className).toContain("text-ok");
    fireEvent.change(editor, { target: { value: "# Örnek Seyahat\n\n## Site ve hedef kitle\nmetin\n" } });
    expect(within(dialog).getByText("Yasaklar").closest("li")?.className).toContain("text-bad");
    fireEvent.click(within(dialog).getByRole("button", { name: r.strategy.save }));
    expect(await within(dialog).findByText(r.strategy.saved)).toBeTruthy();
    const call = fn.mock.calls.find((c) => String(c[0]).includes("/api/blog-strategies/3") && (c[1] as RequestInit | undefined)?.method === "PUT");
    expect(JSON.parse(String((call?.[1] as RequestInit).body))).toEqual({ content: "# Örnek Seyahat\n\n## Site ve hedef kitle\nmetin\n" });
  });

  it("makale stratejisi: kaydedilmemiş düzenleme Esc ya da Vazgeç ile sorulmadan silinmez", async () => {
    const row = { project_id: 3, name: "Örnek Seyahat", slug: "ornekseyahat", domain: "ornekseyahat.com", state: "eksik", pending: false, pending_at: null,
      pending_by: null, source: "yerel", can_edit: true, missing: 1, words: 2, updated: null };
    api((url) => {
      if (url.pathname === "/api/blog-strategies") return { status: 200, body: [row] };
      if (url.pathname === "/api/blog-strategies/3")
        return { status: 200, body: { ...row, content: "# Örnek Seyahat\n", check: null, filename: "MAKALE-STRATEJISI.md", sections: ["Yasaklar"],
          min_words: 3, template: "" } };
      return undefined;
    });
    renderPage("/gundem?sekme=stratejiler");
    fireEvent.click(await screen.findByRole("button", { name: r.strategy.edit }));
    const dialog = await screen.findByRole("dialog");
    const editor = await within(dialog).findByLabelText(r.strategy.editorLabel);
    fireEvent.change(editor, { target: { value: "# Örnek Seyahat\n\nuzun düzenleme\n" } });
    // Esc: tarayıcının `cancel` olayı. Pencere kapanmaz, onay sorulur.
    fireEvent(dialog, new Event("cancel", { cancelable: true }));
    expect(await within(dialog).findByText(r.strategy.discardConfirm)).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: r.strategy.keepEditing }));
    expect(within(dialog).queryByText(r.strategy.discardConfirm)).toBeNull();
    expect((within(dialog).getByLabelText(r.strategy.editorLabel) as HTMLTextAreaElement).value).toContain("uzun düzenleme");
    fireEvent.click(within(dialog).getByRole("button", { name: r.strategy.cancel }));
    fireEvent.click(await within(dialog).findByRole("button", { name: r.strategy.discard }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("ayarlar radar.* anahtarlarıyla kaydedilir", async () => {
    const fn = api((url, init) => {
      if (url.pathname === "/api/settings" && init?.method === "PATCH") return { status: 200, body: {} };
      return undefined;
    });
    renderPage("/gundem?sekme=ayarlar");
    const model = await screen.findByLabelText(r.settings.model);
    fireEvent.change(model, { target: { value: "haiku" } });
    fireEvent.click(screen.getByRole("button", { name: r.settings.save }));
    await waitFor(() => expect(screen.getByText(r.settings.saved)).toBeTruthy());
    const call = fn.mock.calls.find((c) => String(c[0]).includes("/api/settings"));
    const body = JSON.parse(String((call?.[1] as RequestInit).body)) as { changes: Record<string, unknown> };
    expect(body.changes["radar.model"]).toBe("haiku");
    expect(body.changes["radar.fetch_minutes"]).toBe(60);
  });

  it("site odağı tabloda görünür ve kelimelerle birlikte kaydedilir", async () => {
    const fn = api((url, init) => {
      if (url.pathname === "/api/radar/projects/3" && init?.method === "POST") return { status: 200, body: PROJECTS[0] };
      return undefined;
    });
    renderPage("/gundem?sekme=siteler");
    expect(await screen.findByText(r.projects.focusLine("Umre rezervasyonu"))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: r.projects.edit }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(r.projects.focus), { target: { value: "Umre ve hac rezervasyonu" } });
    fireEvent.click(within(dialog).getByRole("button", { name: r.projects.save }));
    await waitFor(() => expect(fn.mock.calls.some((c) => String(c[0]).includes("/api/radar/projects/3"))).toBe(true));
    const call = fn.mock.calls.find((c) => String(c[0]).includes("/api/radar/projects/3"));
    expect(JSON.parse(String((call?.[1] as RequestInit).body))).toEqual({ keywords: ["umre"], focus: "Umre ve hac rezervasyonu" });
  });
});
