// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Uygulama geneli klavye kısayolları (Faz 85): işleyici ve tablo verisi. Pencere ve tablo bileşenleri components/Shortcuts.tsx.
 *
 * - Ctrl+K komut merkezi, Ctrl+B dar menü, Ctrl+, Ayarlar: yazı alanında da çalışır; terminalde (xterm) çalışmaz —
 *   orada bu tuşlar kabuğundur (Ctrl+K satır sil, Ctrl+B imleç geri).
 * - Tek harfliler (?, "G sonra harf"): yalnız yazı alanı, terminal ya da açık bir pencere yokken ve Ayarlar › Genel'den
 *   kapatılmadıysa (WCAG 2.1.4: tek karakterli kısayol kapatılabilir olmalı).
 * - Alt+←/→ (geri/ileri) tarayıcı motorunun kendisinindir; burada yeniden tanımlanmaz (iki kez geri gidilirdi).
 * - Ctrl+Alt+P ve Ctrl+Alt+G Windows genelinde kabuk (Rust) tarafından kaydedilir; listede bilgi olarak görünür.
 */
import { useEffect } from "react";
import { useNavigate } from "react-router";
import { tr } from "@/i18n/tr";
import { openCommandCenter, openShortcuts } from "./commandBus";
import { setNarrow, workspaceNow } from "./workspace";
import { LOCALE } from "@/i18n/lang";

const s = tr.shortcuts;
const K = s.keys;

/** "G, ardından harf" hedefleri. Türkçe klavyede I tuşu "ı" verir; ikisi de İşler'e gider. */
export const GO_TARGETS: Record<string, string> = {
  a: "/",
  t: "/takvim",
  b: "/bulgular",
  r: "/trafik",
  n: "/bildirimler",
  s: "/sistem",
  i: "/isler",
  ı: "/isler",
  y: "/ayarlar",
};
const GO_WINDOW_MS = 1200;

function inTerminal(el: Element | null): boolean {
  return Boolean(el?.closest?.(".xterm"));
}

/** Yazı alanında mı (tek harfli kısayollar orada çalışmaz). */
export function isTypingTarget(el: Element | null): boolean {
  if (!el) return false;
  if (inTerminal(el)) return true;
  if (el instanceof HTMLElement && el.isContentEditable) return true;
  return Boolean(el.closest?.("input, textarea, select, [contenteditable='true'], .cm-editor"));
}

/** Kısayol işleyicisi (Layout). Tercihler olay anında okunur: depoya abone olmak her sayfa geçişinde (son kullanılanlar
 * yazılınca) bütün kabuğu yeniden çizdiriyordu. */
export function useGlobalShortcuts(): void {
  const navigate = useNavigate();

  useEffect(() => {
    let goUntil = 0;
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.isComposing) return;
      const target = e.target instanceof Element ? e.target : null;
      const key = e.key.toLocaleLowerCase(LOCALE);
      const ctrl = e.ctrlKey || e.metaKey;

      if (ctrl && !e.altKey && !e.shiftKey) {
        if (inTerminal(target)) return;
        if (key === "k") {
          e.preventDefault();
          openCommandCenter();
        } else if (key === "b") {
          e.preventDefault();
          setNarrow(!workspaceNow().narrow);
        } else if (key === ",") {
          e.preventDefault();
          navigate("/ayarlar");
        }
        return;
      }
      if (ctrl || e.altKey || !workspaceNow().singleKey || isTypingTarget(target) || document.querySelector("dialog[open]")) {
        goUntil = 0;
        return;
      }
      if (e.key === "?") {
        e.preventDefault();
        openShortcuts();
        return;
      }
      const now = performance.now();
      if (goUntil > now && GO_TARGETS[key]) {
        e.preventDefault();
        goUntil = 0;
        navigate(GO_TARGETS[key]);
        return;
      }
      goUntil = key === "g" && !e.shiftKey ? now + GO_WINDOW_MS : 0;
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);
}

/** Kısayol tablosu: pencere ve Ayarlar > Genel aynı listeyi gösterir. */
export const SHORTCUT_GROUPS: { title: string; rows: { keys: string[]; label: string }[] }[] = [
  {
    title: s.groups.general,
    rows: [
      { keys: [K.ctrl, K.k], label: s.items.command },
      { keys: [K.question], label: s.items.help },
      { keys: [K.ctrl, K.b], label: s.items.narrow },
      { keys: [K.ctrl, K.comma], label: s.items.settings },
      { keys: [K.alt, K.left, K.right], label: s.items.back },
      { keys: [K.esc], label: s.items.esc },
    ],
  },
  {
    title: s.groups.go,
    rows: Object.entries(s.go).map(([k, label]) => ({ keys: [s.goPrefix, s.then, k.toLocaleUpperCase(LOCALE)], label })),
  },
  {
    title: s.groups.page,
    rows: [
      { keys: [K.space], label: s.items.space },
      { keys: [K.ctrl, K.shift, K.p], label: s.items.terminal },
    ],
  },
  {
    title: s.groups.system,
    rows: [
      { keys: [K.ctrl, K.alt, K.p], label: s.items.toggleWin },
      { keys: [K.ctrl, K.alt, K.g], label: s.items.widget },
    ],
  },
];
