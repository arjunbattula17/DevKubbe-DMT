// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik sol menüsünde, site ayrıntısı açıkken Performans/Dizin'in altında görünen ikinci seviye liste
 * (bölümler: Genel bakış, Karşılaştırma, Sorgular, Sayfalar, Segmentler, Sorunlu sayfalar, Olaylar, Fırsatlar,
 * Dizin). Üstteki sekme listesiyle aynı görünümü kullanır (bkz. Layout.tsx NavSubList). */
import { Link, useLocation } from "react-router";
import { useProject } from "@/api/hooks";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { SITE_SECTIONS, type SiteSection } from "./tabs";

function currentSection(search: string): SiteSection {
  const params = new URLSearchParams(search);
  const raw = params.get("bolum");
  if ((SITE_SECTIONS as readonly string[]).includes(raw ?? "")) return raw as SiteSection;
  return params.get("sekme") === "dizin" ? "dizin" : "genel";
}

export function SiteSubNav({ siteId }: { siteId: number }) {
  const { search } = useLocation();
  const project = useProject(siteId);
  const current = currentSection(search);
  const label = project.data?.name ?? tr.common.loading;
  return (
    <ul aria-label={label} className="mb-1 ml-[1.15rem] mt-0.5 space-y-px border-l border-side-hover pl-2">
      {SITE_SECTIONS.map((s) => {
        const active = s === current;
        const params = new URLSearchParams(search);
        if (s === "genel") params.delete("bolum");
        else params.set("bolum", s);
        return (
          <li key={s}>
            <Link
              to={{ pathname: "/trafik", search: `?${params.toString()}` }}
              aria-current={active ? "true" : undefined}
              className={cn(
                "block truncate rounded-md px-2 py-[2px] text-xs transition-colors",
                active ? "bg-side-hover font-medium text-white" : "text-side-ink/75 hover:bg-side-hover hover:text-side-ink",
              )}
            >
              {tr.traffic.site.sections[s]}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
