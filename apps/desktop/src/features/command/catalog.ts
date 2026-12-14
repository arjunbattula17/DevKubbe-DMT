// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Gidilebilir sayfaların tek listesi (Faz 85): sol menü (nav.ts) + sayfa sekmeleri + Ayarlar bölümleri. Komut merkezi,
 * sabitlenenler ve son kullanılanlar bu listeyle ad/simge bulur; menüde olmayan bir sayfa için ayrıca liste tutulmaz.
 */
import type { LucideIcon } from "lucide-react";
import type { AuthInfo } from "@/features/auth/context";
import { SETTINGS_MENU } from "@/features/system/settingsMenu";
import { tr } from "@/i18n/tr";
import { NAV, type NavItem, navVisible, subSearch } from "@/nav";

export interface PageEntry {
  /** Gidilecek yol (sekme sorgusu dahil): "/trafik?sekme=sorgular". Sabitleme ve son kullanılanlar bununla eşleşir. */
  href: string;
  label: string;
  /** Üst başlık: menü grubu, sekmede sayfa adı, ayar bölümünde "Ayarlar". */
  group: string;
  icon: LucideIcon;
  /** Kısa açıklama (menüdeki ipucu). */
  hint?: string;
  /** Aramada eşleşen ama gösterilmeyen sözcükler. */
  keywords?: string;
}

export function pageCatalog(auth: AuthInfo): PageEntry[] {
  const visible = (scope?: NavItem["scope"]) => navVisible(scope, auth);
  const out: PageEntry[] = [];
  const seen = new Set<string>();
  const add = (e: PageEntry) => {
    if (seen.has(e.href)) return;
    seen.add(e.href);
    out.push(e);
  };
  for (const group of NAV) {
    for (const item of group.items) {
      if (!visible(item.scope)) continue;
      add({ href: item.path, label: item.label, group: group.label, icon: item.icon, hint: tr.hud.navHints[item.path], keywords: tr.command.keywords[item.path] });
      // İlk sekme sayfanın kendisidir (adreste parametre yokken açılan); diğerleri ayrı hedef.
      for (const s of item.sub?.items.slice(1) ?? []) {
        add({ href: `${item.path}${subSearch(item.sub!, "", s.value)}`, label: `${item.label} › ${s.label}`, group: item.label, icon: item.icon });
      }
    }
  }
  for (const group of SETTINGS_MENU) {
    for (const item of group.items) {
      if (item.show && !item.show(auth)) continue;
      add({ href: item.path, label: tr.settings.menu.items[item.key], group: tr.nav.settings, icon: item.icon, keywords: tr.command.keywords[item.path] });
    }
  }
  return out;
}

/** Proje ayrıntısı yolundaki proje kimliği ("/projeler/5", "/projeler/5?sekme=bulgular"); değilse null. */
export function projectIdOf(href: string): number | null {
  const m = /^\/projeler\/(\d+)(?:[?#]|$)/.exec(href);
  return m ? Number(m[1]) : null;
}

/**
 * Sabitleme ve son kullanılanlar için tek anahtar: katalogda tam karşılığı olan yol (sekme dahil) olduğu gibi; proje
 * ayrıntısı sekmesiz "/projeler/<id>"; menüdeki bir sayfanın ayrıntı sorgusu (ör. /trafik?site=5) sayfanın kendisi.
 * Çözülemeyen yol (yönlendirme adresi, sayfa ayrıntısı) null: listelere yazılmaz.
 */
export function canonicalHref(catalog: readonly PageEntry[], href: string): string | null {
  if (catalog.some((e) => e.href === href)) return href;
  const id = projectIdOf(href);
  if (id !== null) return `/projeler/${id}`;
  const path = href.split(/[?#]/)[0] ?? href;
  return catalog.some((e) => e.href === path) ? path : null;
}

/** Yolun katalogdaki karşılığı: önce tam (sekme dahil), yoksa yalnız sayfa yolu. */
export function findEntry(catalog: readonly PageEntry[], href: string): PageEntry | undefined {
  const exact = catalog.find((e) => e.href === href);
  if (exact) return exact;
  const path = href.split("?")[0];
  return catalog.find((e) => e.href === path);
}
