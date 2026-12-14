// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 70: makale stratejisi metninin anlık denetimi (çekirdekteki `pcc.blog.strategy.check` ile aynı kural). Kayıtta
 * çekirdek yeniden denetler; burası yalnız düzenlerken eksik bölümü göstermek içindir. */

const HEADING = /^##[ \t]+(.+?)[ \t]*#*[ \t]*$/gm;

/** Başlık karşılaştırma anahtarı: büyük/küçük harf, Türkçe harf ve noktalama farkına bakmaz. */
export function headingKey(text: string): string {
  return text
    .replace(/ı/g, "i")
    .replace(/İ/g, "i")
    .toLowerCase()
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/[^a-z0-9]+/g, "");
}

export interface StrategyCheck {
  sections: { title: string; present: boolean }[];
  missing: string[];
  words: number;
  ok: boolean;
}

export function checkStrategy(text: string, sections: string[], minWords: number): StrategyCheck {
  const found = new Set([...text.matchAll(HEADING)].map((m) => headingKey(m[1] ?? "")));
  const rows = sections.map((title) => ({ title, present: found.has(headingKey(title)) }));
  const missing = rows.filter((s) => !s.present).map((s) => s.title);
  const words = text.match(/[\p{L}\p{N}_]+/gu)?.length ?? 0;
  return { sections: rows, missing, words, ok: missing.length === 0 && words >= minWords };
}
