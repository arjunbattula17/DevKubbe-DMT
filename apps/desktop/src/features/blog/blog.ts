// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Blog Merkezi saf mantığı: gösterilecek sayılar, sıralama ve "ilk N taslağı seç". Ölçülmemiş değer (null)
 * gösterimde "—" olur; filtre grupları çekirdekten gelir. */
import type { BlogCounts, BlogFlag, BlogOverviewRow, BlogPost, BlogState } from "@/api/types";
import type { Tone } from "@/components/ui";
import { LOCALE } from "@/i18n/lang";

export type BlogFilter = "all" | BlogFlag;

export const STATE_TONE: Record<BlogState, Tone> = {
  live: "ok",
  draft: "neutral",
  push_pending: "warn",
  missing_live: "bad",
  live_but_draft: "bad",
  unchecked: "info",
  redirect: "warn",
  live_error: "bad",
  removed: "neutral",
};

/** Yazı listesinin süzgeçleri: ana gruplar her zaman, uyarılar yalnız sayısı varsa (ya da seçiliyse) görünür. */
export const MAIN_FILTERS: BlogFilter[] = ["all", "live", "draft", "problem", "push_pending"];
export const ISSUE_FILTERS: BlogFlag[] = ["needs_image", "missing_live", "broken", "images", "short", "orphan", "unchecked"];

/** Satırda ayrı sütunu olmayan içerik uyarıları (kırık bağlantı kendi sütununda, canlıda yok durum rozetinde). */
const ROW_ISSUES: BlogFlag[] = ["needs_image", "images", "short", "orphan"];
export const rowIssues = (p: BlogPost): BlogFlag[] => ROW_ISSUES.filter((f) => p.flags.includes(f));

/** Tüm sitelerin toplamı (üst özet şeridi). Taslakları görünmeyen (veritabanlı) siteler ayrıca sayılır. */
export interface BlogTotals {
  sites: number;
  all: number;
  live: number;
  draft: number;
  problem: number;
  push_pending: number;
  problemSites: number;
  pushSites: number;
  hiddenDrafts: number;
}

export function totals(rows: BlogOverviewRow[]): BlogTotals {
  const t: BlogTotals = { sites: rows.length, all: 0, live: 0, draft: 0, problem: 0, push_pending: 0, problemSites: 0, pushSites: 0, hiddenDrafts: 0 };
  for (const r of rows) {
    t.all += r.counts.all;
    t.live += r.counts.live;
    t.draft += r.counts.draft;
    t.problem += r.counts.problem;
    t.push_pending += r.counts.push_pending;
    if (r.counts.problem > 0) t.problemSites += 1;
    if (r.counts.push_pending > 0) t.pushSites += 1;
    if (!r.drafts_visible) t.hiddenDrafts += 1;
  }
  return t;
}

/** Site listesinde sorun rozetinin açıklaması için gösterilecek bayraklar (öncelik sırasıyla). */
const PROBLEM_FLAGS: BlogFlag[] = ["missing_live", "broken", "images", "short", "orphan", "push_pending"];

export function problemSummary(counts: BlogCounts): { key: BlogFlag; n: number }[] {
  return PROBLEM_FLAGS.map((key) => ({ key, n: counts[key] })).filter((x) => x.n > 0);
}

export type BlogSort = "newest" | "oldest" | "words" | "images" | "links" | "title";

/** Yazının kendi içeriği: kaynak dosyadan sayılan değer (canlı sayım sayfa şablonunu da içerir ve günlerce eski
 * olabilir); kaynağı olmayan (veritabanlı) sitelerde canlı değer. */
export const words = (p: BlogPost): number | null => p.source?.word_count ?? p.live?.word_count ?? null;
export const images = (p: BlogPost): number | null => p.source?.image_count ?? p.live?.images ?? null;
export const internalLinks = (p: BlogPost): number | null => p.source?.internal_links ?? p.live?.internal_links ?? null;

export function brokenCount(p: BlogPost): number | null {
  const a = p.source?.broken_links ?? null;
  const b = p.live?.broken_links ?? null;
  if (a === null && b === null) return null;
  return Math.max(a ?? 0, b ?? 0);
}

/** Filtre grupları çekirdekte hesaplanır (post_flags): site kartı, kutucuklar ve tablo aynı tanımı kullanır. */
export function matches(p: BlogPost, f: BlogFilter): boolean {
  return f === "all" || p.flags.includes(f);
}

const dateKey = (p: BlogPost) => p.published_at ?? p.first_seen_at ?? "";
const num = (n: number | null) => n ?? -1;

export function sortPosts(posts: BlogPost[], s: BlogSort): BlogPost[] {
  const out = [...posts];
  const by: Record<BlogSort, (a: BlogPost, b: BlogPost) => number> = {
    newest: (a, b) => dateKey(b).localeCompare(dateKey(a)),
    oldest: (a, b) => dateKey(a).localeCompare(dateKey(b)),
    words: (a, b) => num(words(b)) - num(words(a)),
    images: (a, b) => num(images(b)) - num(images(a)),
    links: (a, b) => num(internalLinks(b)) - num(internalLinks(a)),
    title: (a, b) => a.title.localeCompare(b.title, LOCALE),
  };
  return out.sort((a, b) => by[s](a, b) || a.slug.localeCompare(b.slug));
}

/** Yayına alınacak ilk N taslak: planlanan tarihi en eski olandan başlayarak (tarihsizler sonda). */
export function firstDrafts(posts: BlogPost[], n: number): string[] {
  return posts
    .filter((p) => p.status === "draft" && !p.removed_at)
    .sort((a, b) => (a.published_at ?? "9999").localeCompare(b.published_at ?? "9999") || a.title.localeCompare(b.title, LOCALE))
    .slice(0, Math.max(0, n))
    .map((p) => p.slug);
}

export function searchMatch(p: BlogPost, q: string): boolean {
  const s = q.trim().toLocaleLowerCase("tr");
  if (!s) return true;
  return p.title.toLocaleLowerCase("tr").includes(s) || p.slug.includes(s);
}

/** Yazıların nerede tutulduğu bilinmiyor: klasör yok ve kaynak elle seçilmemiş. "Veritabanında" hükmü verilmez. */
export const sourceUnknown = (src: { adapter: string; mode: string; repo_path: string | null }): boolean =>
  src.adapter === "crawl_only" && src.mode !== "manual" && !src.repo_path;
