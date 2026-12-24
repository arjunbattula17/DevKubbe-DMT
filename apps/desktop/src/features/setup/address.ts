// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors

/** Kullanıcının yazdığı site adresinden alan adı ("https://Ornek.com/hakkimizda" → "ornek.com"); site adresi değilse null.
 * Türkçe harfli alan adı tarayıcının yaptığı gibi çevrilir. Çekirdek adresi ayrıca doğrular. */
export function siteHost(input: string): string | null {
  const raw = input.trim();
  if (!raw || /\s/.test(raw)) return null;
  const hasScheme = /^[a-z][a-z0-9+.-]*:\/\//i.test(raw);
  if (hasScheme && !/^https?:\/\//i.test(raw)) return null;
  try {
    const url = new URL(hasScheme ? raw : `https://${raw}`);
    if (url.username || url.password) return null; // e-posta ya da parolalı adres
    const host = url.hostname.replace(/\.$/, "");
    // En az bir nokta ve harfli uzantı: "localhost" ve IP adresi internet sitesi değildir.
    return /^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}$/.test(host) ? host : null;
  } catch {
    return null;
  }
}
