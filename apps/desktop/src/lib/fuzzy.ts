// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Komut merkezi araması (Faz 85): Türkçe harf duyarsız, kelime başı öncelikli, sıralı harf eşleşmeli puanlama.
 * "ayr" → "Ayarlar", "gsc" → "İndeksleme ve GSC", "blg" → "Bulgular" / "Blog". Saf fonksiyonlar, test edilir.
 */
import { LOCALE } from "@/i18n/lang";

const FOLD: Record<string, string> = { ç: "c", ğ: "g", ı: "i", ö: "o", ş: "s", ü: "u", â: "a", î: "i", û: "u" };

/** Türkçe küçük harfe çevirip aksanları atar: "İndeksleme" → "indeksleme", "Gündem" → "gundem". */
export function foldTr(s: string): string {
  return s
    .toLocaleLowerCase(LOCALE)
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[çğıöşüâîû]/g, (ch) => FOLD[ch] ?? ch);
}

/** Sorgunun tek kelimesi metinde nasıl geçiyor: 3 kelime başı, 2 metin içi, 1 sıralı harfler (boşluksuz), 0 hiç.
 * Sıralı harf yalnız başlıkta aranır: uzun açıklama/ek sözcük metninde hemen her kısa sorgu bir yerde sırayla geçer. */
function tokenScore(token: string, text: string, words: readonly string[], title: string): number {
  if (words.some((w) => w.startsWith(token))) return 3;
  if (text.includes(token)) return 2;
  // Sıralı harf: her harf bir öncekinden sonra (kısaltma: "blg" → "bulgular"); çok kısa sorguda gürültü olur.
  if (token.length < 2) return 0;
  let i = 0;
  for (const ch of title) {
    if (ch === token[i]) i += 1;
    if (i === token.length) return 1;
  }
  return 0;
}

/**
 * Sorgu metinle ne kadar eşleşiyor; eşleşmiyorsa `null`. Boş sorgu her şeyle 0 puanla eşleşir.
 * Her sorgu kelimesi eşleşmeli; tümü metnin başındaysa ek puan; kısa metin hafifçe önde.
 */
export function matchScore(query: string, text: string, extra = ""): number | null {
  const q = foldTr(query).trim();
  if (!q) return 0;
  const main = foldTr(text);
  const all = extra ? `${main} ${foldTr(extra)}` : main;
  const words = all.split(/[\s›/·,.()\-–—]+/).filter(Boolean);
  let score = 0;
  for (const token of q.split(/\s+/)) {
    const s = tokenScore(token, all, words, main);
    if (s === 0) return null;
    score += s * 10;
  }
  if (main.startsWith(q)) score += 15;
  else if (main.includes(q)) score += 5;
  return score - Math.min(main.length, 60) / 20;
}

/** Puanlayıp sıralar; eşleşmeyenler düşer. Eşit puanda özgün sıra korunur. */
export function rank<T>(items: readonly T[], query: string, text: (t: T) => string, extra?: (t: T) => string): T[] {
  return items
    .map((item, i) => ({ item, i, s: matchScore(query, text(item), extra?.(item)) }))
    .filter((x): x is { item: T; i: number; s: number } => x.s !== null)
    .sort((a, b) => b.s - a.s || a.i - b.i)
    .map((x) => x.item);
}
