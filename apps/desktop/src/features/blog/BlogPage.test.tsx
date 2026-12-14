// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 64: Blog Merkezi yeni düzeni. Üstte tüm sitelerin özeti, solda siteler, sağda seçilen sitenin yazıları;
 * süzgeç çipleri tabloyu daraltır, seçilen taslak onay penceresinden (önce önizleme) yayına alınır; hazırlık
 * taslakları ve kaynak ayarları ayrı sekmededir. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setEndpoint } from "@/api/client";
import { CoreProvider } from "@/api/core";
import type { BlogCounts, BlogOverviewRow, BlogPost, BlogPostsResponse, Me } from "@/api/types";
import { AuthGate } from "@/features/auth/AuthGate";
import { AuthContext, type AuthInfo } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { BlogPage } from "./BlogPage";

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

function renderPage(path = "/blog", auth?: AuthInfo) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const page = <MemoryRouter initialEntries={[path]}><BlogPage /></MemoryRouter>;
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

const zero: BlogCounts = {
  all: 0, published: 0, live: 0, draft: 0, problem: 0, push_pending: 0, missing_live: 0, broken: 0, images: 0, short: 0,
  orphan: 0, unchecked: 0, needs_image: 0,
};
const counts = (over: Partial<BlogCounts>): BlogCounts => ({ ...zero, ...over });

const ROWS: BlogOverviewRow[] = [
  {
    project_id: 3, name: "Örnek Seyahat", domain: "ornekseyahat.com", adapter: "frontmatter_md", can_publish: true, last_scan_at: null,
    last_error: null, last_live_check_at: null, drafts_visible: true,
    counts: counts({ all: 3, published: 2, live: 1, draft: 1, problem: 1, missing_live: 1, short: 1 }),
    staging: { all: 1, new: 0, similar: 1, same_slug: 0, unchecked: 0 },
  },
  {
    project_id: 4, name: "Örnek Bağış", domain: "ornekbagis.com", adapter: "crawl_only", can_publish: false, last_scan_at: null,
    last_error: null, last_live_check_at: null, drafts_visible: false,
    counts: counts({ all: 5, published: 5, live: 5, push_pending: 0 }), staging: null,
  },
];

const post = (over: Partial<BlogPost>): BlogPost => ({
  slug: "a", title: "Yazı", status: "published", published_at: "2026-10-01", updated_at: null, url_path: "/blog/a",
  url: null, source_file: "blogs/a.md", cover_image: null, first_seen_at: null, status_changed_at: null, removed_at: null,
  notes: [], source: null, live: null, published_by_pcc_at: null, state: "live", flags: ["live"], ...over,
});

const POSTS: BlogPost[] = [
  post({ slug: "umre-rehberi", title: "Umre rehberi" }),
  post({ slug: "kayip-yazi", title: "Kayıp yazı", state: "missing_live", flags: ["missing_live", "problem", "short"] }),
  post({ slug: "hac-taslak", title: "Hac taslağı", status: "draft", state: "draft", flags: ["draft"], published_at: "2026-12-01" }),
];

const SITE: BlogPostsResponse = {
  project: { id: 3, name: "Örnek Seyahat", domain: "ornekseyahat.com" },
  source: {
    adapter: "frontmatter_md", mode: "auto", repo_path: "C:/depo/ornekseyahat", last_scan_at: null, last_error: null,
    last_live_check_at: null, last_live_job_id: null, can_publish: true, label: "md",
  },
  live_job: null,
  git: { dirty_count: 0, ahead: 0 },
  counts: ROWS[0]!.counts,
  posts: POSTS,
  staging: {
    dirs: ["taslaklar"], counts: { all: 1, new: 0, similar: 1, same_slug: 0, unchecked: 0 },
    items: [{
      slug: "medine-gezisi", title: "Medine gezisi", titles: {}, langs: ["tr"], files: ["taslaklar/medine.md"], word_count: 900,
      keyword: null, notes: [], modified_at: null,
      check: { kind: "similar", matches: [{ url: null, path: "/blog/medine", title: "Medine", score: 0.7, same_slug: false, kind: "live" }] },
    }],
  },
};

function blogApi(extra?: Handler) {
  return mockApi((url, init) => {
    if (url.pathname === "/api/blog/refresh-all") return { status: 200, body: [] };
    if (url.pathname === "/api/blog/overview") return { status: 200, body: ROWS };
    if (url.pathname === "/api/blog/3/posts") return { status: 200, body: SITE };
    return extra?.(url, init);
  });
}

const posted = (fetch: ReturnType<typeof mockApi>, path: string) => fetch.mock.calls.filter(([u, init]) =>
  String(u).endsWith(path) && (init as RequestInit | undefined)?.method === "POST");

describe("Blog Merkezi düzeni", () => {
  it("yüklenirken boş ekran değil iskelet", async () => {
    mockApi((url) => (url.pathname === "/api/blog/overview" ? new Promise<Reply>(() => undefined) : { status: 200, body: [] }));
    const { container } = renderPage();
    await waitFor(() => expect(container.querySelectorAll("[aria-busy='true']").length).toBeGreaterThanOrEqual(2));
    expect(screen.queryByText("Toplam yazı")).toBeNull();
  });

  it("özet, site listesi ve seçilen sitenin yazıları", async () => {
    blogApi();
    renderPage();
    expect(await screen.findByText("Umre rehberi")).toBeTruthy();
    const summary = screen.getByRole("region", { name: "Tüm sitelerin özeti" });
    expect(within(summary).getByText("Toplam yazı").parentElement?.textContent).toContain("8");
    expect(within(summary).getByText("Yayın sorunu").parentElement?.textContent).toContain("1 sitede");
    expect(within(summary).getByText("Push bekliyor").parentElement?.textContent).toContain("Hiçbir sitede yok");
    expect(within(summary).getByText("1 sitenin taslakları görünmez (veritabanlı)")).toBeTruthy();

    const sites = screen.getByRole("complementary", { name: "Siteler" });
    expect(within(sites).getByText("1 sorun")).toBeTruthy();
    expect(within(sites).getByText("5 yayında"), "taslağı görünmeyen sitede taslak sayısı yazılmaz").toBeTruthy();
    expect(within(sites).getByRole("button", { name: /Örnek Seyahat/ }).getAttribute("aria-current")).toBe("true");

    const row = screen.getByText("Kayıp yazı").closest("tr") as HTMLElement;
    expect(within(row).getByText("Canlıda yok")).toBeTruthy();
    expect(within(row).getByText("Kısa içerik"), "ayrı sütunu olmayan uyarı satırda rozet").toBeTruthy();
  });

  it("süzgeç çipi tabloyu daraltır; sıfır sayılı uyarı çipi gösterilmez", async () => {
    blogApi();
    renderPage();
    await screen.findByText("Umre rehberi");
    expect(screen.queryByRole("button", { name: /Kırık bağlantılı/ }), "sayısı 0 olan uyarı gizli").toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Canlıda yok/ }));
    expect(screen.queryByText("Umre rehberi")).toBeNull();
    expect(screen.getByText("Kayıp yazı")).toBeTruthy();
    expect(screen.getByText("1 yazı gösteriliyor")).toBeTruthy();
  });

  it("taslak seçilip yayına alınır: önce önizleme, onaydan sonra dosyaya yazılır", async () => {
    const fetch = blogApi((url, init) => {
      if (url.pathname !== "/api/blog/3/publish") return undefined;
      const body = JSON.parse(String(init?.body)) as { slugs: string[]; confirm: boolean };
      return { status: 200, body: { project_id: 3, date: "2026-11-06", publishable: body.slugs, refused: {}, files: [{ path: "blogs/hac.md", dirty: false }], applied: body.confirm } };
    });
    renderPage();
    await screen.findByText("Hac taslağı");
    const publish = screen.getByRole("button", { name: "Yayına al (0)" }) as HTMLButtonElement;
    expect(publish.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: "Hac taslağı" }));
    fireEvent.click(screen.getByRole("button", { name: "Yayına al (1)" }));

    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("blogs/hac.md")).toBeTruthy();
    expect(JSON.parse(String((posted(fetch, "/api/blog/3/publish")[0]?.[1] as RequestInit).body))).toEqual({ slugs: ["hac-taslak"], confirm: false, allow_no_image: false });
    fireEvent.click(within(dialog).getByRole("button", { name: "1 yazıyı dosyada yayına al" }));
    await waitFor(() => expect(posted(fetch, "/api/blog/3/publish")).toHaveLength(2));
    expect(JSON.parse(String((posted(fetch, "/api/blog/3/publish")[1]?.[1] as RequestInit).body))).toEqual({ slugs: ["hac-taslak"], confirm: true, allow_no_image: false });
    expect(await screen.findByText(/1 yazı yerel dosyada yayına alındı/)).toBeTruthy();
  });

  it("yazı ayrıntısı pencerede; taslak oradan da yayına alınır, uzun listeler katlanır", async () => {
    const fetch = blogApi((url, init) => {
      if (url.pathname === "/api/blog/3/posts/hac-taslak")
        return { status: 200, body: { ...POSTS[2], analysis: { broken_links: [{ target: "/blog/yok", reason: "Hedef yok", certain: true, pending: false }] },
          outlinks: [], inlinks: [{ url: "https://ornekseyahat.com/blog/x", anchor: null, in_content: 1 }], images: [], publish_log: [] } };
      if (url.pathname === "/api/blog/3/publish") {
        const body = JSON.parse(String(init?.body)) as { slugs: string[] };
        return { status: 200, body: { project_id: 3, date: "2026-11-06", publishable: body.slugs, refused: {}, files: [], applied: false } };
      }
      return undefined;
    });
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Hac taslağı" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("/blog/yok")).toBeTruthy();
    expect(within(dialog).getByText("Bu yazıya bağlantı veren sayfalar").closest("details")?.open).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "Yayına al (1)" }));
    await waitFor(() => expect(posted(fetch, "/api/blog/3/publish")).toHaveLength(1));
    expect(JSON.parse(String((posted(fetch, "/api/blog/3/publish")[0]?.[1] as RequestInit).body))).toEqual({ slugs: ["hac-taslak"], confirm: false, allow_no_image: false });
  });

  it("görsel gerekli taslak: uyarı, rozet, görsel ekleme alanı; yayına alma engeli yalnız açık seçimle kalkar", async () => {
    const image = { state: "gerekli" as const, reason: "paylasilan" as const, reason_tr: "Kapak başka yazıyla ortak", cover_file: "public/ortak.webp", ext: ".webp", uploaded: null };
    const needy = { ...POSTS[2]!, flags: ["draft", "needs_image"] as BlogPost["flags"], image };
    const site = { ...SITE, counts: counts({ ...ROWS[0]!.counts, needs_image: 1 }), posts: [POSTS[0]!, POSTS[1]!, needy] };
    const fetch = mockApi((url, init) => {
      if (url.pathname === "/api/blog/refresh-all") return { status: 200, body: [] };
      if (url.pathname === "/api/blog/overview") return { status: 200, body: ROWS };
      if (url.pathname === "/api/blog/3/posts") return { status: 200, body: site };
      if (url.pathname === "/api/blog/3/posts/hac-taslak")
        return { status: 200, body: { ...needy, analysis: {}, outlinks: [], inlinks: [], images: [], publish_log: [] } };
      if (url.pathname === "/api/blog/3/publish") {
        const body = JSON.parse(String(init?.body)) as { slugs: string[]; allow_no_image: boolean };
        const blocked = body.allow_no_image ? [] : body.slugs;
        return { status: 200, body: { project_id: 3, date: "2026-11-06", publishable: body.slugs.filter((s) => !blocked.includes(s)),
          refused: Object.fromEntries(blocked.map((s) => [s, "Görsel gerekli: ortak"])), files: [], applied: false, image_blocked: blocked } };
      }
      return undefined;
    });
    renderPage();
    expect(await screen.findByText(tr.blog.needsImageNote(1))).toBeTruthy();
    const row = screen.getByText("Hac taslağı").closest("tr") as HTMLElement;
    expect(within(row).getByText("Görsel gerekli")).toBeTruthy();

    fireEvent.click(within(row).getByRole("button", { name: "Hac taslağı" }));
    let dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("Kapak başka yazıyla ortak")).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: tr.blog.image.add })).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Kapat" }));

    fireEvent.click(screen.getByRole("checkbox", { name: "Hac taslağı" }));
    fireEvent.click(screen.getByRole("button", { name: "Yayına al (1)" }));
    dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText(tr.blog.publishImageBlocked(1))).toBeTruthy();
    expect((within(dialog).getByRole("button", { name: "0 yazıyı dosyada yayına al" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(within(dialog).getByRole("checkbox", { name: new RegExp(tr.blog.publishNoImage.replace(/[()]/g, "\\$&")) }));
    await waitFor(() => expect(posted(fetch, "/api/blog/3/publish")).toHaveLength(2));
    expect(JSON.parse(String((posted(fetch, "/api/blog/3/publish")[1]?.[1] as RequestInit).body)).allow_no_image).toBe(true);
    const go = await within(dialog).findByRole("button", { name: "1 yazıyı dosyada yayına al" });
    fireEvent.click(go);
    await waitFor(() => expect(posted(fetch, "/api/blog/3/publish")).toHaveLength(3));
    expect(JSON.parse(String((posted(fetch, "/api/blog/3/publish")[2]?.[1] as RequestInit).body))).toEqual({ slugs: ["hac-taslak"], confirm: true, allow_no_image: true });
  });

  it("hazırlık taslakları ve kaynak ayarları ayrı sekmede", async () => {
    blogApi();
    renderPage();
    await screen.findByText("Umre rehberi");
    expect(screen.queryByText("Medine gezisi")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: /Hazırlık taslakları/ }));
    expect(await screen.findByText("Medine gezisi")).toBeTruthy();
    expect(screen.queryByText("Umre rehberi")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: /Kaynak ayarları/ }));
    expect(screen.getByRole("combobox", { name: "Kaynak biçimi" })).toBeTruthy();
    expect(screen.getByText("C:/depo/ornekseyahat")).toBeTruthy();
  });
  it("sunucuda: düzenleyici yeniler; ajanı yoksa yayına alma yerine nedeni görür (Faz 67)", async () => {
    const snapshot = { ...SITE, source: { ...SITE.source, repo_path: "/srv/pcc/data/git-snapshot/ornekseyahat", can_publish: false } };
    const fetch = mockApi((url) => {
      if (url.pathname === "/api/blog/refresh-all") return { status: 200, body: [] };
      if (url.pathname === "/api/blog/overview") return { status: 200, body: ROWS };
      if (url.pathname === "/api/blog/3/posts") return { status: 200, body: snapshot };
      return undefined;
    });
    renderPage("/blog?site=3", serverAs("editor"));
    expect(await screen.findByText(tr.blog.publishNeedsAgent)).toBeTruthy();
    expect(screen.getByRole("button", { name: tr.blog.refresh })).toBeTruthy();
    await waitFor(() => expect(posted(fetch, "/api/blog/refresh-all")).toHaveLength(1));
  });

  it("sunucuda izleyici: açılışta yenileme isteği yok, değiştirme düğmeleri yok", async () => {
    const fetch = blogApi();
    renderPage("/blog?site=3", serverAs("viewer"));
    expect(await screen.findByText("Hac taslağı")).toBeTruthy();
    expect(screen.queryByRole("button", { name: tr.blog.refresh })).toBeNull();
    expect(screen.queryByRole("button", { name: tr.blog.recheckAll })).toBeNull();
    expect(posted(fetch, "/api/blog/refresh-all")).toHaveLength(0);
  });
});
