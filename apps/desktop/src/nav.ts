// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sol menü tanımları (rotalar router.tsx içinde). */
import {
  Activity,
  Bell,
  CalendarClock,
  ClipboardCheck,
  Inbox,
  FileBarChart,
  HeartPulse,
  Rocket,
  GitCompare,
  Image,
  LayoutDashboard,
  ListChecks,
  type LucideIcon,
  Newspaper,
  PackageCheck,
  Radar,
  Settings,
  ShieldCheck,
  Smartphone,
  Sparkles,
  SquareTerminal,
  TrendingUp,
  UsersRound,
  Workflow,
} from "lucide-react";
import { type AuthInfo, isAdmin } from "@/features/auth/context";
import { TRAFFIC_TABS } from "@/features/gsc/tabs";
import { INDEXING_TABS } from "@/features/indexing/tabs";
import { WORK_TAB_LABELS, WORK_TABS } from "@/features/findings/tabs";
import { CHECK_TABS } from "@/features/overview/checks";
import { SETTINGS_PATHS } from "@/features/system/settingsMenu";
import { tr } from "@/i18n/tr";

export interface NavItem {
  path: string;
  label: string;
  icon: LucideIcon;
  /** "server": yalnız sunucuya bağlıyken; "admin": yalnız sunucuda ve yöneticiye; "adminAny": yerelde herkese (yerelde
   * kullanıcı yöneticidir), sunucuda yalnız yöneticiye (okuması ADMIN_ONLY olan sayfalar için). */
  scope?: "server" | "admin" | "adminAny";
  /** Sayfanın sekmeleri: öğe seçiliyken altında listelenir; her biri adresin `param` değerini değiştirir. */
  sub?: NavSub;
  /** Öğeyi seçili gösteren başka adresler (alt sayfaları dahil). */
  also?: readonly string[];
}

export interface NavSub {
  param: string;
  /** İlk değer, adreste parametre yokken (ya da tanınmıyorsa) açık olan sekmedir. */
  items: { value: string; label: string }[];
  /** Sekme değişince bırakılan parametreler (ör. Trafik: menüden başka sekmeye geçmek site ayrıntısını kapatır). */
  drop?: readonly string[];
}

export interface NavGroup {
  /** Kalıcı kimlik: kapalı gruplar bununla hatırlanır (etiket değişse de kayıt bozulmaz). */
  key: string;
  label: string;
  items: NavItem[];
}

// Gruplar kullanıcının işine göre: günlük takip, bir yazının yolu (yazı → push/deploy → dizine ekleme →
// görseller), sitelerin SEO ve sağlık ölçümleri, inceleme/bulgu/görev akışı ve sistem. Projeler, kullanıcılar, Claude,
// kurallar, stratejiler, yedekler ve denetim kaydı Ayarlar'ın içindedir (bkz. features/system/SettingsLayout.tsx).
export const NAV: NavGroup[] = [
  {
    key: "general",
    label: tr.nav.groups.general,
    items: [
      { path: "/", label: tr.nav.dashboard, icon: LayoutDashboard },
      { path: "/takvim", label: tr.nav.calendar, icon: CalendarClock },
      { path: "/bildirimler", label: tr.nav.notifications, icon: Bell },
      { path: "/gelen-mesajlar", label: tr.nav.inbox, icon: Inbox },
      { path: "/uygulamalar", label: tr.nav.apps, icon: Smartphone },
      // Terminaller: yapay zeka asistanları ve kabuklar, oturumlar çekirdeğe bağlı (yalnız masaüstü).
      { path: "/terminaller", label: tr.nav.terminals, icon: SquareTerminal },
    ],
  },
  {
    key: "blog",
    label: tr.nav.groups.blog,
    items: [
      { path: "/blog", label: tr.nav.blog, icon: Newspaper },
      { path: "/gundem", label: tr.nav.radar, icon: Radar },
      { path: "/yayin", label: tr.nav.localrepo, icon: Rocket },
      {
        path: "/indeksleme",
        label: tr.nav.indexing,
        icon: Workflow,
        sub: { param: "tab", items: INDEXING_TABS.map((value) => ({ value, label: tr.indexing.page.tabs[value] ?? value })) },
      },
      { path: "/gorseller", label: tr.nav.images, icon: Image },
    ],
  },
  {
    key: "seo",
    label: tr.nav.groups.seo,
    items: [
      {
        path: "/trafik",
        label: tr.nav.traffic,
        icon: TrendingUp,
        sub: { param: "sekme", items: TRAFFIC_TABS.map((value) => ({ value, label: tr.traffic.tabs[value] })), drop: ["site"] },
      },
      { path: "/seo-calismalari", label: tr.nav.seoWork, icon: ClipboardCheck },
      { path: "/degisiklikler", label: tr.nav.changes, icon: GitCompare },
      {
        path: "/kontroller",
        label: tr.nav.checks,
        icon: ShieldCheck,
        sub: { param: "sekme", items: CHECK_TABS.map((value) => ({ value, label: tr.checks.tabs[value] })) },
      },
      { path: "/raporlar", label: tr.nav.reports, icon: FileBarChart },
    ],
  },
  {
    key: "work",
    label: tr.nav.groups.work,
    items: [
      { path: "/kontrol-kuyrugu", label: tr.nav.queue, icon: ListChecks },
      {
        path: "/bulgular",
        label: tr.nav.findings,
        icon: Sparkles,
        also: ["/gorevler"],
        sub: { param: "sekme", items: WORK_TABS.map((value) => ({ value, label: WORK_TAB_LABELS[value] })), drop: ["kume"] },
      },
      { path: "/ekip", label: tr.nav.team, icon: UsersRound, scope: "server" },
    ],
  },
  {
    key: "system",
    label: tr.nav.groups.system,
    items: [
      // Faz 83: yeni kurulumda ilk bakılacak sayfa; sistem grubu kapalı gelse de ana sayfadaki kart buraya götürür.
      { path: "/kurulum", label: tr.nav.setup, icon: PackageCheck },
      { path: "/sistem", label: tr.nav.health, icon: HeartPulse },
      { path: "/isler", label: tr.nav.jobs, icon: Activity },
      { path: "/ayarlar", label: tr.nav.settings, icon: Settings, also: SETTINGS_PATHS },
    ],
  },
];

/** Menü öğesi bu oturumda görünür mü? Sol menü ve komut merkezi aynı kuralı kullanır (bkz. `NavItem.scope`). */
export function navVisible(scope: NavItem["scope"], auth: AuthInfo): boolean {
  if (!scope) return true;
  if (scope === "adminAny") return isAdmin(auth);
  return auth.server && (scope === "server" || isAdmin(auth));
}

function pathActive(path: string, pathname: string): boolean {
  if (path === "/") return pathname === "/";
  return pathname === path || pathname.startsWith(`${path}/`);
}

/** Menü öğesi bu adreste seçili mi? NavLink'le aynı kural: "/" yalnız kendisi, diğerleri alt sayfalarıyla; `also`
 * adresleri de öğeyi seçili gösterir (ör. Ayarlar içinde açılan /projeler). Proje ayrıntısı (/projeler/:id) Ayarlar
 * düzeninin dışında tam genişlikte açılır; menüde Ayarlar seçili görünmez. */
export function navItemActive(item: Pick<NavItem, "path" | "also">, pathname: string): boolean {
  if (pathActive(item.path, pathname)) return true;
  if (/^\/projeler\/\d+/.test(pathname)) return false;
  return (item.also ?? []).some((p) => pathActive(p, pathname));
}

/** Açık sayfanın menü grubu; menüde karşılığı olmayan sayfada (ör. sayfa ayrıntısı) yok. */
export function navGroupOf(pathname: string): string | undefined {
  return NAV.find((g) => g.items.some((i) => navItemActive(i, pathname)))?.key;
}

/** Alt menüde seçili sekme: adresteki değer tanınıyorsa o, değilse sayfanın varsayılanı (ilk sekme). */
export function activeSubValue(sub: NavSub, search: string): string | undefined {
  const value = new URLSearchParams(search).get(sub.param);
  return sub.items.some((i) => i.value === value) ? (value ?? undefined) : sub.items[0]?.value;
}

/** Alt menü bağlantısının sorgu dizesi: diğer parametreler (ör. seçili site) korunur; `drop` listesindekiler bırakılır. */
export function subSearch(sub: NavSub, search: string, value: string): string {
  const params = new URLSearchParams(search);
  params.set(sub.param, value);
  for (const key of sub.drop ?? []) params.delete(key);
  return `?${params.toString()}`;
}

const COLLAPSED_STORAGE = "pcc.menu.kapali-gruplar";
/** İlk açılışta kapalı gelen gruplar: günlük işte seyrek açılanlar. */
export const DEFAULT_COLLAPSED: readonly string[] = ["system"];

/** Kullanıcının kapattığı gruplar. Kayıt yoksa, bozuksa ya da okunamıyorsa varsayılan. */
export function readCollapsedGroups(): Set<string> {
  try {
    const raw = window.localStorage.getItem(COLLAPSED_STORAGE);
    const saved: unknown = raw === null ? null : JSON.parse(raw);
    if (Array.isArray(saved)) return new Set(saved.filter((k): k is string => typeof k === "string"));
  } catch {
    // Bozuk kayıt ya da kapalı depolama: varsayılana dönülür.
  }
  return new Set(DEFAULT_COLLAPSED);
}

export function saveCollapsedGroups(keys: ReadonlySet<string>): void {
  try {
    window.localStorage.setItem(COLLAPSED_STORAGE, JSON.stringify([...keys]));
  } catch {
    // Depolama kapalıysa tercih yalnız bu oturumda geçerli kalır.
  }
}
