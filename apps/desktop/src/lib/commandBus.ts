// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Komut merkezi ve kısayol penceresini açan olaylar (Faz 85). Bileşen dosyalarından ayrı: .tsx dosyası yalnız bileşen dışa
 * aktarınca geliştirmede sıcak yenileme (Fast Refresh) sayfayı baştan yüklemez.
 */
const OPEN_EVENT = "pcc:komut-merkezi";
const SHORTCUTS_EVENT = "pcc:kisayollar";

/** Komut merkezini açar (üst çubuktaki düğme, Ctrl+K, bağlam menüsü). */
export function openCommandCenter(): void {
  window.dispatchEvent(new Event(OPEN_EVENT));
}

/** Kısayol listesini açar (komut merkezi, ? tuşu, ayarlar). */
export function openShortcuts(): void {
  window.dispatchEvent(new Event(SHORTCUTS_EVENT));
}

export const COMMAND_EVENTS = { open: OPEN_EVENT, shortcuts: SHORTCUTS_EVENT } as const;
