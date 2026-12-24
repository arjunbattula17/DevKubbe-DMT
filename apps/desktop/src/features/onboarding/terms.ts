// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Terimlerin metinde bulunması (saf). Yazılışlar ve açıklamalar sözlüktedir: `tr.guide.terms`. */
import { tr } from "@/i18n/tr";

export type TermKey = keyof typeof tr.guide.terms.items;
export interface TermHit { key: TermKey; word: string }

const { items, suffix } = tr.guide.terms;
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** En uzun yazılış önce: "dizine ekleme", "dizin"den önce aranır. */
const WORDS = (Object.keys(items) as TermKey[])
  .flatMap((key) => items[key].words.split("|").map((word) => ({ key, word, start: new RegExp(`^${escape(word)}`, "iu") })))
  .sort((a, b) => b.word.length - a.word.length);
const ANY = new RegExp(`(?<![\\p{L}\\p{N}])(?:${WORDS.map((w) => escape(w.word)).join("|")})${suffix}`, "giu");

/** Metni parçalara böler; her terimin yalnız ilk geçişi, en çok `max` tanesi işaretlenir. */
export function splitTerms(text: string, max = Infinity): (string | TermHit)[] {
  const parts: (string | TermHit)[] = [];
  const seen = new Set<TermKey>();
  let from = 0;
  for (const m of text.matchAll(ANY)) {
    if (seen.size >= max) break;
    const key = WORDS.find((w) => w.start.test(m[0]))?.key;
    if (!key || seen.has(key)) continue;
    seen.add(key);
    if (m.index > from) parts.push(text.slice(from, m.index));
    parts.push({ key, word: m[0] });
    from = m.index + m[0].length;
  }
  if (from < text.length) parts.push(text.slice(from));
  return parts;
}

/** Metinlerde geçen terimler, ilk geçiş sırasıyla ve tekrarsız. */
export const termsIn = (texts: readonly string[]): TermHit[] =>
  splitTerms(texts.join("\n")).filter((p): p is TermHit => typeof p !== "string");
export const termText = (key: TermKey): string => items[key].text;
/** Listede gösterilen ad: sözlükteki ilk yazılış. */
export const termName = (key: TermKey): string => items[key].words.split("|")[0] ?? key;
