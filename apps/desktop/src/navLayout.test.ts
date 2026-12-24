// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Menü düzeni: kayıt yokken menü aynı, gizleme ve sıralama yetkiyi aşmaz, elle yapılan düzen sessizce ezilmez. */
import { beforeEach, describe, expect, it } from "vitest";
import { type MenuLayout, parseMenu, PURPOSES, setFirstSteps, setMenuLayout, setPurposes, setSetupDone, workspaceNow } from "@/lib/workspace";
import { NAV, type NavGroup } from "./nav";
import { arrangeNav, canHide, choosePurposes, isEdited, purposeLayout, withHidden, withMove } from "./navLayout";

const all = () => true;
const ALL = NAV.flatMap((g) => g.items.map((i) => i.path));
const flat = (groups: NavGroup[]) => groups.flatMap((g) => g.items.map((i) => i.path));
const shown = (layout: MenuLayout | null) => flat(arrangeNav(NAV, layout, all).groups);
const group = (layout: MenuLayout | null, key: string) => arrangeNav(NAV, layout, all).groups.find((g) => g.key === key)?.items.map((i) => i.path);
const blog = group(null, "blog")!;

beforeEach(() => {
  setPurposes([]);
  setMenuLayout(null);
  setFirstSteps("");
  setSetupDone(false);
  window.localStorage.clear();
});

describe("menü düzeni", () => {
  it("kayıt yokken ya da kayıt bozuk / başka sürümken menü birebir aynı", () => {
    for (const raw of ["", "{bozuk", "null", "[]", "5", '{"hidden":["/blog"]}', '{"v":2,"hidden":["/blog"]}', '{"v":1,"hidden":"x","order":[]}', '{"v":1,"hidden":[],"order":{}}']) {
      expect(parseMenu(raw), raw).toBeNull();
    }
    const plain = arrangeNav(NAV, null, all);
    expect(plain.groups).toEqual(NAV);
    expect(plain.hidden).toEqual([]);
  });

  it("kayıttaki tanınmayan yol ve grup yok sayılır", () => {
    const layout = parseMenu('{"v":1,"hidden":["/kalkmis-sayfa",7,"/blog","/blog"],"order":{"yok":["/x"],"seo":["/kalkmis-sayfa","/raporlar"]}}');
    expect(layout?.hidden).toEqual(["/kalkmis-sayfa", "/blog"]);
    expect(shown(layout).sort()).toEqual(ALL.filter((p) => p !== "/blog").sort());
  });

  it("gizlenen sayfa silinmez, 'Tüm sayfalar'a geçer; ana sayfa, Kurulum ve Ayarlar gizlenemez", () => {
    const layout = parseMenu(JSON.stringify({ v: 1, hidden: ["/", "/kurulum", "/ayarlar", "/blog"], order: {} }));
    const { groups, hidden } = arrangeNav(NAV, layout, all);
    expect(hidden.map((i) => i.path)).toEqual(["/blog"]);
    expect(flat(groups)).toEqual(expect.arrayContaining(["/", "/kurulum", "/ayarlar"]));
    expect(withHidden(null, "/ayarlar", true).hidden).toEqual([]);
    expect(shown(withHidden(layout, "/blog", false))).toEqual(ALL);
  });

  it("yetkisiz sayfa ne menüde ne 'Tüm sayfalar'da görünür", () => {
    const noTeam = (i: { scope?: string }) => i.scope !== "server";
    for (const layout of [null, withHidden(null, "/ekip", true), { v: 1 as const, hidden: [], order: { work: ["/ekip", "/bulgular"] } }]) {
      const { groups, hidden } = arrangeNav(NAV, layout, noTeam);
      expect([...flat(groups), ...hidden.map((i) => i.path)]).not.toContain("/ekip");
    }
  });

  it("sıralama grup içinde; gizli komşu atlanır, kenarda durur, varsayılana dönünce kayıt kalmaz", () => {
    const one = withMove(null, blog[0]!, 1, blog);
    expect(group(one, "blog")).toEqual([blog[1], blog[0], ...blog.slice(2)]);
    expect(withMove(one, blog[0]!, -1, blog)?.order).toEqual({});
    expect(withMove(null, blog[0]!, -1, blog)).toBeNull();
    expect(withMove(null, blog.at(-1)!, 1, blog)).toBeNull();
    // İkinci sayfa gizliyken ilk sayfa bir basışta üçüncünün ardına geçer.
    const hidden = withHidden(null, blog[1]!, true);
    expect(group(withMove(hidden, blog[0]!, 1, blog.filter((p) => p !== blog[1])), "blog")).toEqual([blog[2], blog[0], ...blog.slice(3)]);
  });

  it("sonradan eklenen sayfa kayıtlı sırada varsayılan komşusunun ardında, en başa eklenen en başta görünür", () => {
    const [a, b, c, ...rest] = blog as [string, string, string, ...string[]];
    // Kayıt, `b` henüz yokken yazılmış ve sıra ters çevrilmiş.
    const old: MenuLayout = { v: 1, hidden: [], order: { blog: [...rest, c, a] } };
    expect(group(old, "blog")).toEqual([...rest, c, a, b]);
    expect(group({ v: 1, hidden: [], order: { blog: [c, b, ...rest] } }, "blog")).toEqual([a, c, b, ...rest]);
  });

  it("amaç menüyü sadeleştirir: çoklu seçim birleşir, seçim yoksa ya da 'hepsi' ise değişmez", () => {
    expect(purposeLayout([])).toBeNull();
    expect(purposeLayout(["hepsi"])).toBeNull();
    expect(shown(purposeLayout(["mobil"]))).toEqual(["/", "/takvim", "/bildirimler", "/uygulamalar", "/kurulum", "/ayarlar"]);
    expect(shown(purposeLayout(["blog"])).sort()).toEqual(
      ["/", "/bildirimler", "/blog", "/indeksleme", "/gorseller", "/trafik", "/seo-calismalari", "/kurulum", "/ayarlar"].sort());
    const both = shown(purposeLayout(["blog", "mobil"]));
    for (const p of ["blog", "mobil"] as const) expect(both).toEqual(expect.arrayContaining(shown(purposeLayout([p]))));
    // Amaç listelerindeki her sayfa menüde vardır (yazım hatası sessizce kaybolmaz).
    const sizes = { site: 6, blog: 5, mobil: 2, gelistirme: 7 };
    for (const p of PURPOSES) if (p !== "hepsi") expect(shown(purposeLayout([p])), p).toHaveLength(4 + sizes[p]);
    expect(ALL.filter((p) => !canHide(p))).toEqual(["/", "/kurulum", "/ayarlar"]);
  });

  it("amaç değişince düzen yenilenir; elle düzenlenmişse dokunulmaz", () => {
    expect(choosePurposes(["blog"])).toBe(true);
    expect(workspaceNow().menu).toEqual(purposeLayout(["blog"]));
    expect(choosePurposes(["blog", "mobil"])).toBe(true);
    expect(choosePurposes(["hepsi"])).toBe(true);
    expect(workspaceNow().menu).toBeNull();

    choosePurposes(["blog"]);
    const mine = withHidden(workspaceNow().menu, "/takvim", false);
    setMenuLayout(mine);
    expect(isEdited(mine, ["blog"])).toBe(true);
    expect(choosePurposes(["mobil"])).toBe(false);
    expect(workspaceNow().purposes).toEqual(["mobil"]);
    expect(workspaceNow().menu).toEqual(mine);
  });

  it("amaç yeni adım getiriyorsa bitmiş ilk adımlar yeniden açılır; mevcut kullanıcıda kayıt oluşmaz", () => {
    setFirstSteps("bitti");
    setSetupDone(true);
    choosePurposes(["blog"]); // adımlar aynı
    expect(workspaceNow()).toMatchObject({ firstSteps: "bitti", setupDone: true });
    choosePurposes(["blog", "mobil"]); // mağaza adımı eklendi
    expect(workspaceNow()).toMatchObject({ firstSteps: "acik", setupDone: false });
    setFirstSteps("");
    choosePurposes(["mobil"]);
    expect(workspaceNow().firstSteps).toBe("");
  });
});
