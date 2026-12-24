// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** "Bu sayfa ne işe yarar?" metninin adrese göre bulunması. Tanıtımı olan sayfada metin `tr.guide.pages`ten, ötekilerde
 * `tr.guide.help.other`dan gelir. Yeni sayfa eklenince buraya da eklenir (`help.test.tsx` menüyü ve Ayarlar'ı denetler). */
import { tr } from "@/i18n/tr";
import { guideText } from "./guideText";
import { guideFor, guideId, type PageGuide } from "./requirements";

export interface HelpText {
  id: string;
  what: string;
  gains: readonly string[];
  first: string;
  /** Şartları olan sayfanın kılavuzu; yoksa önceden kurulacak bir şey yoktur. */
  guide: PageGuide | null;
}

const h = tr.guide.help;

/** Tanıtımı olmayan sabit adresler ("yol" ya da "yol?sekme=değer") → metin kimliği. */
export const HELP_PAGES: Readonly<Record<string, string>> = {
  "/": "anasayfa", "/takvim": "takvim", "/bildirimler": "bildirimler", "/terminaller": "terminaller", "/kurulum": "kurulum",
  "/kurulum?yontem=asistan": "kurulum-asistan",
  "/sistem": "sistem", "/isler": "isler", "/projeler": "projeler", "/projeler/kesif": "projeler-kesif", "/hesap": "hesap",
  "/kullanicilar": "kullanicilar", "/claude": "claude", "/kurallar": "kurallar", "/stratejiler": "stratejiler",
  "/yedekler": "yedekler", "/denetim": "denetim", "/ayarlar": "ayarlar-genel",
  "/ayarlar/genel": "ayarlar-genel", "/ayarlar/menu": "ayarlar-menu", "/ayarlar/bildirimler": "ayarlar-bildirimler",
  "/ayarlar/tarama": "ayarlar-tarama", "/ayarlar/indeksleme": "ayarlar-indeksleme", "/ayarlar/baglantilar": "ayarlar-baglantilar",
  "/ayarlar/sunucu": "ayarlar-sunucu", "/ayarlar/guncellemeler": "ayarlar-guncellemeler", "/ayarlar/hakkinda": "ayarlar-hakkinda",
  "/indeksleme?tab=connections": "indeksleme-connections", "/uygulamalar?sekme=accounts": "uygulamalar-accounts",
  "/gundem?sekme=kaynaklar": "gundem-kaynaklar", "/gundem?sekme=ayarlar": "gundem-ayarlar",
  "/gelen-mesajlar?sekme=sources": "gelen-mesajlar-sources",
};

/** Tek bir kaydın ayrıntısı (/projeler/7). */
const DETAILS: readonly (readonly [RegExp, string])[] = [
  [/^\/projeler\/[^/]+$/, "proje"], [/^\/sayfalar\/[^/]+$/, "sayfa"], [/^\/uygulamalar\/[^/]+$/, "uygulama"],
  [/^\/stratejiler\/[^/]+$/, "strateji"], [/^\/kurallar\/[^/]+$/, "kural"],
];

const detailId = (pathname: string) => (HELP_PAGES[pathname] ? undefined : DETAILS.find(([re]) => re.test(pathname))?.[1]);
/** Ayrıntı sayfasının alt başlığı kullanıcının kendi verisidir; içinde terim aranmaz. */
export const isDetail = (pathname: string): boolean => detailId(pathname) !== undefined;

export function helpOf(guide: PageGuide): HelpText | null {
  const text = guideText(guide);
  const id = guideId(guide);
  const first = h.first[id];
  return text && first ? { id, what: text.what, gains: text.gains, first, guide } : null;
}

function otherHelp(id: string): HelpText | null {
  const text = h.other[id];
  const section = id.replace("ayarlar-", "");
  const what = text?.what ?? (section === "hakkinda" ? tr.settings.aboutText : (tr.settings.pageIntro as Record<string, string>)[section]);
  return text && what ? { id, what, gains: [], first: text.first, guide: null } : null;
}

/** Adresin yardım metni; tanınmayan adreste yok (düğme çizilmez). */
export function helpFor(pathname: string, search = ""): HelpText | null {
  const guide = guideFor(pathname, search);
  if (guide) return helpOf(guide);
  const params = new URLSearchParams(search);
  if (pathname === "/trafik") return otherHelp("trafik-site"); // kılavuzu yalnız site ayrıntısında yok
  const tab = ["sekme", "tab", "yontem"].map((p) => HELP_PAGES[`${pathname}?${p}=${params.get(p) ?? ""}`]).find(Boolean);
  const id = tab ?? HELP_PAGES[pathname] ?? detailId(pathname);
  return id ? otherHelp(id) : null;
}
