// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Arayüzün TÜM metinleri `tr` nesnesinden okunur (ad tarihseldir; seçili dilin sözlüğüdür). Bileşenlerde sabit metin
 * yazılmaz (ESLint: react/jsx-no-literals). Sözlükler `locales/` altında; yalnız seçili dil yüklenir (Faz 91).
 */
import { LANG } from "./lang";
import type { Messages } from "./messages";

export { bulunmaEki, ilgiEki } from "./suffix";
export type Tr = Messages;

export const tr: Messages = LANG === "en" ? (await import("./locales/en")).en : (await import("./locales/tr")).trDict;
