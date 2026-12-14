// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Bulgular ve Görevler sayfasının sekmeleri (`?sekme=`); sol menü alt listesi de bunu kullanır. */
import { tr } from "@/i18n/tr";

export const WORK_TABS = ["kumeler", "bulgular", "gorevler"] as const;
export type WorkTab = (typeof WORK_TABS)[number];

export const WORK_TAB_LABELS: Record<WorkTab, string> = tr.findings.workTabs;

/** Bulgu kapsamı (`?kapsam=`): site geneli blog yazılarını içermez (blog sorunları Blog Merkezi'nde de var). */
export const FINDING_SCOPES = ["site", "blog", "all"] as const;
export type FindingScopeKey = (typeof FINDING_SCOPES)[number];

export const BLOG_PAGE_TYPE = "blog_article";

export function scopeParams(scope: FindingScopeKey): { pageType?: string; excludePageType?: string } {
  if (scope === "site") return { excludePageType: BLOG_PAGE_TYPE };
  if (scope === "blog") return { pageType: BLOG_PAGE_TYPE };
  return {};
}
