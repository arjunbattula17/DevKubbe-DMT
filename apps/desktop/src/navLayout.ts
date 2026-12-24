// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Menü düzeni: `nav.ts`'teki tam listeden, kişinin kaydıyla (`pcc.menu.duzen`) çizilecek menü. `NAV` ve `pageCatalog`
 * değişmez: gizlenen sayfa "Tüm sayfalar" altında, komut merkezinde ve adresinde durur. Kayıt yoksa menü `NAV` ile
 * aynıdır. Yetki süzgeci (`visible`) hep önce uygulanır; düzen kaydı yetkisiz sayfayı görünür yapamaz.
 */
import { stepKeys } from "@/features/onboarding/firstSteps";
import { type MenuLayout, type Purpose, setFirstSteps, setMenuLayout, setPurposes, setSetupDone, workspaceNow } from "@/lib/workspace";
import { NAV, type NavGroup, type NavItem } from "./nav";

/** Gizlenemeyenler: ana sayfa, kurulum ve düzenin geri alındığı yer. */
const FIXED: readonly string[] = ["/", "/kurulum", "/ayarlar"];
export const canHide = (path: string): boolean => !FIXED.includes(path);

const KEEP: Record<Exclude<Purpose, "hepsi">, readonly string[]> = {
  site: ["/trafik", "/indeksleme", "/kontroller", "/degisiklikler", "/bulgular", "/raporlar"],
  blog: ["/blog", "/trafik", "/indeksleme", "/gorseller", "/seo-calismalari"],
  mobil: ["/uygulamalar", "/takvim"],
  gelistirme: ["/yayin", "/terminaller", "/bulgular", "/degisiklikler", "/kontrol-kuyrugu", "/takvim", "/isler"],
};

/** Amacın menüsü: seçilenlerin birleşimi kalır. Seçim yoksa ya da "hepsi" ise varsayılan menü (null). */
export function purposeLayout(purposes: readonly Purpose[]): MenuLayout | null {
  if (!purposes.length || purposes.includes("hepsi")) return null;
  const keep = new Set([...FIXED, "/bildirimler", ...purposes.flatMap((p) => (p === "hepsi" ? [] : KEEP[p]))]);
  return { v: 1, hidden: NAV.flatMap((g) => g.items).map((i) => i.path).filter((p) => !keep.has(p)), order: {} };
}

/** Grubun kayıtlı sırası. Kayıtta olmayan (sonradan eklenen) sayfa, varsayılan listedeki komşusunun ardına girer. */
export function orderItems(group: NavGroup, layout: MenuLayout | null): NavItem[] {
  const saved = layout?.order[group.key];
  if (!saved) return group.items;
  const out = saved.flatMap((p) => group.items.find((i) => i.path === p) ?? []);
  group.items.forEach((item, i) => {
    const before = group.items[i - 1];
    if (!out.includes(item)) out.splice(before ? out.indexOf(before) + 1 : 0, 0, item);
  });
  return out;
}

export interface ArrangedNav {
  /** Menüde çizilen gruplar; bütün sayfaları gizlenen grup çizilmez. */
  groups: NavGroup[];
  /** "Tüm sayfalar" altındakiler, varsayılan sırayla. */
  hidden: NavItem[];
}

export function arrangeNav(nav: readonly NavGroup[], layout: MenuLayout | null, visible: (item: NavItem) => boolean): ArrangedNav {
  const isHidden = (i: NavItem) => canHide(i.path) && (layout?.hidden.includes(i.path) ?? false);
  return {
    groups: nav
      .map((g) => ({ ...g, items: orderItems(g, layout).filter((i) => visible(i) && !isHidden(i)) }))
      .filter((g) => g.items.length > 0),
    hidden: nav.flatMap((g) => g.items).filter((i) => visible(i) && isHidden(i)),
  };
}

const EMPTY: MenuLayout = { v: 1, hidden: [], order: {} };

export function withHidden(layout: MenuLayout | null, path: string, hide: boolean): MenuLayout {
  const base = layout ?? EMPTY;
  const rest = base.hidden.filter((p) => p !== path);
  return { ...base, hidden: hide && canHide(path) ? [...rest, path] : rest };
}

/** Sayfayı grubunda, `among` içindeki (ekranda görünen) komşusuyla yer değiştirir; kenardaysa null. */
export function withMove(layout: MenuLayout | null, path: string, dir: 1 | -1, among: readonly string[]): MenuLayout | null {
  const group = NAV.find((g) => g.items.some((i) => i.path === path));
  if (!group) return null;
  const list = orderItems(group, layout).map((i) => i.path);
  const shown = list.filter((p) => among.includes(p));
  const other = shown.includes(path) ? shown[shown.indexOf(path) + dir] : undefined;
  if (other === undefined) return null;
  const next = list.map((p) => (p === path ? other : p === other ? path : p));
  const base = layout ?? EMPTY;
  const order = { ...base.order, [group.key]: next };
  if (next.every((p, i) => p === group.items[i]?.path)) delete order[group.key];
  return { ...base, order };
}

/** Menü, amacın hazır düzeninden farklı mı: kullanıcı elle düzenlemiş demektir. */
export function isEdited(layout: MenuLayout | null, purposes: readonly Purpose[]): boolean {
  if (layout && Object.keys(layout.order).length > 0) return true;
  const now = new Set(layout?.hidden);
  const base = purposeLayout(purposes)?.hidden ?? [];
  return now.size !== base.length || base.some((p) => !now.has(p));
}

/** Amaç seçimi. Menü yalnız elle düzenlenmemişse yeni amaca göre sadeleşir; düzenlenmişse dokunulmaz ve false döner.
 * İlk adımlar listesi değişiyorsa kurulum yeniden ölçülür, bitmiş liste yeni adımlar için yeniden açılır. */
export function choosePurposes(next: readonly Purpose[]): boolean {
  const { purposes, menu, firstSteps } = workspaceNow();
  const edited = isEdited(menu, purposes);
  const stepsChange = stepKeys(purposes).join() !== stepKeys(next).join();
  setPurposes(next);
  if (!edited) setMenuLayout(purposeLayout(next));
  if (stepsChange) {
    setSetupDone(false);
    if (firstSteps === "bitti") setFirstSteps("acik");
  }
  return !edited;
}
