// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Arayüz dili (Faz 91): Türkçe ve İngilizce. Seçim bu bilgisayarda saklanır (`localStorage pcc.dil`); seçilmemişse
 * sistem dili Türkçeyse Türkçe, değilse İngilizce. Dil değişince sayfa yeniden yüklenir (sözlük açılışta seçilir).
 * Biçimlendiriciler (sayı, tarih, sıralama) `LOCALE`'i, saatler `TIME_ZONE`'u (sistemin saat dilimi) kullanır.
 */
export type Lang = "tr" | "en";

export const LANGS: readonly Lang[] = ["tr", "en"];
const KEY = "pcc.dil";

function stored(): Lang | null {
  try {
    const v = window.localStorage.getItem(KEY);
    return v === "tr" || v === "en" ? v : null;
  } catch {
    return null;
  }
}

function detect(): Lang {
  const nav = typeof navigator === "undefined" ? "" : (navigator.languages?.[0] ?? navigator.language ?? "");
  return nav.toLowerCase().startsWith("tr") ? "tr" : "en";
}

export const LANG: Lang = stored() ?? detect();
/** Intl biçimlendiricilerinin yerel ayarı. */
export const LOCALE = LANG === "tr" ? "tr-TR" : "en-GB";
/** Saatlerin gösterildiği dilim: bu bilgisayarın (tarayıcının) saat dilimi. */
export const TIME_ZONE: string = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

/** Dili kaydeder ve arayüzü yeniden yükler. */
export function setLanguage(lang: Lang): void {
  try {
    window.localStorage.setItem(KEY, lang);
  } catch {
    // Depo kapalı: seçim saklanamaz, yine de yeniden yüklenir (sistem dili kullanılır).
  }
  window.location.reload();
}

/** Dili değiştirir: önce çekirdeğin yapay zekâ yanıt dilini (`app.language`) yazmayı dener (yetki/bağlantı yoksa
 * sessizce geçer), sonra arayüzü yeniden yükler. */
export function switchLanguage(lang: Lang, persist: (lang: Lang) => Promise<unknown>): void {
  void persist(lang).catch(() => undefined).finally(() => setLanguage(lang));
}

/** Seçilmiş dil var mı (Kurulum'un ilk adımı yalnız seçilmemişse sorar). */
export function languageChosen(): boolean {
  return stored() !== null;
}
