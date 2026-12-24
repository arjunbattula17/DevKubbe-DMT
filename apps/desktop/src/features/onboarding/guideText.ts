// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sayfa kılavuzunun metni ve adı: tanıtım (`PageIntro`) ile yardım penceresi (`PageHelp`) aynı kaynağı okur. */
import { tr } from "@/i18n/tr";
import { NAV } from "@/nav";
import { guideId, type PageGuide } from "./requirements";

const g = tr.guide;

export interface GuideText {
  what: string;
  gains: readonly string[];
  /** Örnek görünümün satırları: [ad, değer]. */
  rows: readonly (readonly [string, string])[];
}

export const guideText = (guide: PageGuide): GuideText | undefined => (g.pages as Record<string, GuideText>)[guideId(guide)];

/** Menüdeki ad; sekmesi menüde listelenen sayfada "Sayfa › Sekme", ana sayfada görünümün adı. */
export function guideTitle(guide: PageGuide): string {
  if (guide.path === "/") return g.homeViews[guide.tab as keyof typeof g.homeViews] ?? tr.nav.dashboard;
  const item = NAV.flatMap((x) => x.items).find((i) => i.path === guide.path);
  const tab = item?.sub?.items.find((t) => t.value === guide.tab);
  return [item?.label ?? "", tab?.label].filter(Boolean).join(" › ");
}
