// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Türkçe ekler (yalnız Türkçe metinlerde kullanılır; İngilizce sözlük bu ekleri yok sayar). */

const LAST_DIGIT: Record<number, string> = { 1: "de", 2: "de", 3: "te", 4: "te", 5: "te", 6: "da", 7: "de", 8: "de", 9: "da" };
const TENS: Record<number, string> = { 1: "da", 2: "de", 3: "da", 4: "ta", 5: "de", 6: "ta", 7: "te", 8: "de", 9: "da" };

/** Sayıya Türkçe bulunma eki: 2 → 'de, 4 → 'te, 9 → 'da, 40 → 'ta. */
export function bulunmaEki(n: number): string {
  const v = Math.abs(Math.trunc(n));
  if (v === 0) return "'da";
  if (v % 10) return `'${LAST_DIGIT[v % 10]}`;
  if (v % 100) return `'${TENS[Math.trunc((v % 100) / 10)]}`;
  return "'de";
}

const VOWELS = "aeıioöuüAEIİOÖUÜ";
const GENITIVE: Record<string, string> = {
  a: "ın",
  ı: "ın",
  e: "in",
  i: "in",
  o: "un",
  u: "un",
  ö: "ün",
  ü: "ün",
};

/** Özel ada Türkçe ilgi eki: Deniz → Deniz'in, Ayşe → Ayşe'nin, Murat → Murat'ın. */
export function ilgiEki(name: string): string {
  const n = name.trim();
  const last = [...n.toLocaleLowerCase("tr-TR")]
    .reverse()
    .find((ch) => VOWELS.includes(ch));
  const suffix = GENITIVE[last ?? "e"] ?? "in";
  return VOWELS.includes(n.slice(-1)) ? `${n}'n${suffix}` : `${n}'${suffix}`;
}
