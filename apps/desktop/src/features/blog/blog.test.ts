// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { describe, expect, it } from "vitest";
import type { BlogCounts, BlogLive, BlogOverviewRow, BlogPost } from "@/api/types";
import { brokenCount, firstDrafts, images, matches, rowIssues, sortPosts, sourceUnknown, totals, words } from "./blog";

const live = (over: Partial<BlogLive> = {}): BlogLive => ({
  page_id: 1, url: "https://ornek.com/blog/a", state: "ok", status: 200, last_checked_at: "2026-10-15T10:00:00Z",
  first_seen_at: "2026-10-01T10:00:00Z", inlinks: 3, in_sitemap: true, in_gsc: true, error: null, word_count: 1200,
  images: 3, images_missing_alt: 0, internal_links: 8, external_links: 1, broken_links: 0, title: "A", description: "d",
  h1: "A", canonical: null, date_published: null, noindex: false, headings: 6, ...over,
});

const post = (over: Partial<BlogPost> = {}): BlogPost => ({
  slug: "a", title: "Yazı", status: "published", published_at: "2026-10-01", updated_at: null, url_path: "/blog/a",
  url: "https://ornek.com/blog/a", source_file: "blogs/a.md", cover_image: null, first_seen_at: null, status_changed_at: null,
  removed_at: null, notes: [], source: null, live: null, published_by_pcc_at: null, state: "live", flags: [], ...over,
});

describe("Blog Merkezi", () => {
  it("filtre grupları çekirdekten gelir (kart, kutucuk ve tablo aynı tanım)", () => {
    const p = post({ flags: ["live", "broken", "problem"] });
    expect(matches(p, "all")).toBe(true);
    expect(matches(p, "broken")).toBe(true);
    expect(matches(p, "problem")).toBe(true);
    expect(matches(p, "short")).toBe(false);
  });

  it("ölçülmemiş değer gösterimde null kalır", () => {
    const p = post({ live: null, source: null, state: "unchecked" });
    expect(words(p)).toBeNull();
    expect(images(p)).toBeNull();
    expect(brokenCount(p)).toBeNull();
  });

  it("içerik sayıları kaynaktan gelir (yoksa canlı); kırık bağlantı ikisinin büyüğü", () => {
    const p = post({
      live: live({ word_count: 400, broken_links: 1 }),
      source: { word_count: 900, image_count: 2, internal_links: 5, broken_links: 3, images_missing_alt: 0, images_missing_file: 0,
        broken_uncertain: 0, pending_links: 0, external_links: 0, headings: 4, has_faq: true, title_len: 40, description_len: 150 },
    });
    expect(words(p)).toBe(900);
    expect(words(post({ live: live({ word_count: 400 }), source: null }))).toBe(400);
    expect(brokenCount(p)).toBe(3);
  });

  it("klasörü tanımsız sitede yazı kaynağı bilinmiyor sayılır; elle seçilmişse ya da klasör varsa sayılmaz", () => {
    const src = { adapter: "crawl_only", mode: "auto", repo_path: null };
    expect(sourceUnknown(src)).toBe(true);
    expect(sourceUnknown({ ...src, mode: "manual" })).toBe(false);
    expect(sourceUnknown({ ...src, repo_path: "C:/ornek" })).toBe(false);
  });

  it("ilk N taslak planlanan tarihe göre seçilir", () => {
    const posts = [
      post({ slug: "c", status: "draft", published_at: null, state: "draft" }),
      post({ slug: "b", status: "draft", published_at: "2026-09-02", state: "draft" }),
      post({ slug: "x", status: "published", published_at: "2026-01-01" }),
      post({ slug: "a", status: "draft", published_at: "2026-09-01", state: "draft" }),
    ];
    expect(firstDrafts(posts, 2)).toEqual(["a", "b"]);
    expect(firstDrafts(posts, 10)).toEqual(["a", "b", "c"]);
  });

  it("sıralama: en yeni önce", () => {
    const s = sortPosts([post({ slug: "e", published_at: "2026-01-01" }), post({ slug: "y", published_at: "2026-10-01" })], "newest");
    expect(s.map((p) => p.slug)).toEqual(["y", "e"]);
  });

  it("satır uyarıları yalnız ayrı sütunu olmayan bayraklar", () => {
    expect(rowIssues(post({ flags: ["live", "broken", "problem", "short", "orphan"] }))).toEqual(["short", "orphan"]);
    expect(rowIssues(post({ flags: ["live"] }))).toEqual([]);
  });

  it("özet tüm sitelerin toplamı; taslağı görünmeyen site ayrıca sayılır", () => {
    const c = (over: Partial<BlogCounts>): BlogCounts => ({
      all: 0, published: 0, live: 0, draft: 0, problem: 0, push_pending: 0, missing_live: 0, broken: 0, images: 0, short: 0,
      orphan: 0, unchecked: 0, needs_image: 0, ...over,
    });
    const row = (id: number, counts: BlogCounts, drafts_visible = true): BlogOverviewRow => ({
      project_id: id, name: `s${id}`, domain: null, adapter: null, can_publish: true, last_scan_at: null, last_error: null,
      last_live_check_at: null, drafts_visible, counts, staging: null,
    });
    const t = totals([row(1, c({ all: 4, live: 2, draft: 2, problem: 1 })), row(2, c({ all: 3, live: 3, push_pending: 2 }), false)]);
    expect(t).toMatchObject({ sites: 2, all: 7, live: 5, draft: 2, problem: 1, push_pending: 2, problemSites: 1, pushSites: 1, hiddenDrafts: 1 });
    expect(totals([])).toMatchObject({ sites: 0, all: 0 });
  });
});
