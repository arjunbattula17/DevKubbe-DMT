// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ayarlar bölüm menüsü (bkz. SettingsLayout.tsx). Ayrı dosyada: sol ana menü (nav.ts) "Ayarlar"ı hangi adreslerde
 * seçili göstereceğini buradan alır, bileşen dosyasını içe aktarmaz. */
import {
  Bell,
  Bot,
  ClipboardList,
  DatabaseBackup,
  Download,
  FolderKanban,
  Info,
  KeyRound,
  type LucideIcon,
  PanelLeft,
  Radar,
  ScrollText,
  Server,
  SlidersHorizontal,
  Target,
  UserRound,
  Users,
  Workflow,
} from "lucide-react";
import { type AuthInfo, isAdmin } from "@/features/auth/context";
import { tr } from "@/i18n/tr";

export interface SettingsMenuItem {
  key: keyof typeof tr.settings.menu.items;
  path: string;
  icon: LucideIcon;
  /** Görünürlük: yoksa herkese. */
  show?: (a: AuthInfo) => boolean;
}

export interface SettingsMenuGroup {
  key: keyof typeof tr.settings.menu.groups;
  items: SettingsMenuItem[];
}

const serverOnly = (a: AuthInfo) => a.server;
const serverAdmin = (a: AuthInfo) => a.server && isAdmin(a);

// Sıra kullanıcının ihtiyacına göre: en sık açılanlar (genel, projeler, bildirimler) üstte; ekip, otomasyon,
// veri toplama ve bağlantılar ortada; bakım (güncelleme, yedek, denetim kaydı) en altta.
export const SETTINGS_MENU: SettingsMenuGroup[] = [
  {
    key: "basic",
    items: [
      { key: "genel", path: "/ayarlar/genel", icon: SlidersHorizontal },
      { key: "menu", path: "/ayarlar/menu", icon: PanelLeft },
      { key: "projeler", path: "/projeler", icon: FolderKanban },
      { key: "bildirimler", path: "/ayarlar/bildirimler", icon: Bell },
    ],
  },
  {
    key: "team",
    items: [
      { key: "hesap", path: "/hesap", icon: UserRound, show: serverOnly },
      { key: "kullanicilar", path: "/kullanicilar", icon: Users, show: serverAdmin },
    ],
  },
  {
    key: "automation",
    items: [
      { key: "claude", path: "/claude", icon: Bot },
      { key: "kurallar", path: "/kurallar", icon: ClipboardList },
      { key: "stratejiler", path: "/stratejiler", icon: Target },
    ],
  },
  {
    key: "data",
    items: [
      { key: "tarama", path: "/ayarlar/tarama", icon: Radar },
      { key: "indeksleme", path: "/ayarlar/indeksleme", icon: Workflow },
    ],
  },
  {
    key: "links",
    items: [
      { key: "baglantilar", path: "/ayarlar/baglantilar", icon: KeyRound },
      { key: "sunucu", path: "/ayarlar/sunucu", icon: Server },
    ],
  },
  {
    key: "care",
    items: [
      { key: "guncellemeler", path: "/ayarlar/guncellemeler", icon: Download },
      { key: "yedekler", path: "/yedekler", icon: DatabaseBackup },
      { key: "denetim", path: "/denetim", icon: ScrollText },
      { key: "hakkinda", path: "/ayarlar/hakkinda", icon: Info },
    ],
  },
];

/** Ayarlar düzeninde açılan bütün adresler: sol ana menüde "Ayarlar" bunlarda seçili görünür. */
export const SETTINGS_PATHS: readonly string[] = [
  "/ayarlar",
  ...SETTINGS_MENU.flatMap((g) => g.items.map((i) => i.path)).filter((p) => !p.startsWith("/ayarlar/")),
];

