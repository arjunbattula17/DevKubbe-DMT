// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Faz 55 — "dizinde / dizinde değil" sayılarının kapsamı ve kaynağı. Aynı site için birden çok doğru sayı vardır;
 * her biri başka bir adres kümesini sayar:
 * - sitemap: sitemap'teki sayfalar · URL Denetimi (`site_pages`) — tek sayı gereken yerde "resmî" sayı;
 * - known: bilinen adresler (sitemap + trafik + gsc-panel listesi) · URL Denetimi (`inspection_counts`);
 * - report: Search Console "Sayfa dizine ekleme" raporu (Google'ın bildiği tüm adresler);
 * - all: tüm denetim kayıtları (eski/etkin olmayan adresler dahil; İndeksleme sayfası);
 * - legacy: gsc-panel kopyasındaki eski URL Denetimi sonuçları.
 * Her sayı bu etiketle, tarihiyle ve "neden farklı?" açıklamasıyla gösterilir. Ölçülmemiş küme "henüz ölçülmedi"
 * yazar, sıfır sayılmaz (kural 6).
 */
import type { ReactNode } from "react";
import type { TrafficSitePages } from "@/api/types";
import { Badge } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi, tarihSaat } from "@/lib/format";
import { COLOR } from "./shared";

const sc = tr.traffic.indexScope;

export type IndexScope = "sitemap" | "known" | "report" | "all" | "legacy";

/** Bir kümenin sayıları; bilinmeyen alan null/undefined (gösterilmez). */
export interface ScopeCounts {
  indexed: number | null;
  notIndexed: number | null;
  unknown?: number | null;
  pending?: number | null;
  total?: number | null;
}

/** Üzerine gelince görünen açıklama: kümenin adı, tanımı, (resmîyse) neden resmî olduğu ve neden farklı olduğu. */
export function scopeHint(scope: IndexScope): string {
  const s = sc[scope];
  return [s.label, s.hint, scope === "sitemap" ? sc.officialHint : null, sc.why].filter(Boolean).join("\n\n");
}

export function sitemapCounts(p: TrafficSitePages): ScopeCounts {
  const unknown = p.unknown ?? null;
  return { indexed: p.indexed, notIndexed: p.inspected - p.indexed - (unknown ?? 0), unknown, pending: p.total - p.inspected, total: p.total };
}

export function knownCounts(s: { total: number; inspected: number; indexed: number; unknown: number }): ScopeCounts {
  return { indexed: s.indexed, notIndexed: s.inspected - s.indexed - s.unknown, unknown: s.unknown, pending: s.total - s.inspected, total: s.total };
}

export function reportCounts(r: { in_index: number | null; excluded: number | null }): ScopeCounts {
  return { indexed: r.in_index, notIndexed: r.excluded };
}

export const inspectedAtText = (at: string | null | undefined): string => (at ? sc.inspectedAt(tarihSaat(at)) : sc.neverInspected);

export const readAtText = (at: string | null | undefined): string => sc.readAt(tarihSaat(at));

/** Sayıların tek satırlık dökümü: "3.000 dizinde · 1.500 dizinde değil · 300 Google bilmiyor · 200 denetlenmedi (toplam 5.000)". */
export function countsText(c: ScopeCounts): string {
  if (c.unknown !== null && c.unknown !== undefined && c.pending !== null && c.pending !== undefined && c.total !== null && c.total !== undefined) {
    return sc.detail(sayi(c.indexed), sayi(c.notIndexed), sayi(c.unknown), sayi(c.pending), sayi(c.total));
  }
  return sc.pair(sayi(c.indexed), sayi(c.notIndexed));
}

/** Hücre/satır başlığı (title) için: küme adı, sayılar, tarih ve neden farklı olduğu. */
export function scopeTitle(scope: IndexScope, c: ScopeCounts, date: string): string {
  const s = sc[scope];
  return [[s.label, countsText(c), date].join("\n"), s.hint, scope === "sitemap" ? sc.officialHint : null, sc.why].filter(Boolean).join("\n\n");
}

/** Görünür kapsam etiketi (+ resmî rozeti); üzerine gelince açıklama. */
export function ScopeTag({ scope, short = false, className }: { scope: IndexScope; short?: boolean; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1", className)} title={scopeHint(scope)}>
      <span>{short ? sc[scope].short : sc[scope].label}</span>
      {scope === "sitemap" && (
        <Badge tone="ok" title={sc.officialHint}>
          {sc.official}
        </Badge>
      )}
    </span>
  );
}

function Num({ label, value, color }: { label: string; value: number | null | undefined; color: string }) {
  return (
    <div className="min-w-0">
      <div className="flex items-center gap-1.5 text-xs text-muted">
        <span aria-hidden className="inline-block size-2 shrink-0 rounded-sm" style={{ background: color }} />
        {label}
      </div>
      <div className="tabular mt-0.5 text-xl font-semibold">{sayi(value)}</div>
    </div>
  );
}

/** Bir kümenin kutusu: etiket, "Dizinde" / "Dizinde değil", (varsa) Google bilmiyor / denetlenmedi / toplam ve tarih. */
export function ScopeBox({
  scope, counts, date, badges, children,
}: {
  scope: IndexScope;
  counts: ScopeCounts | null;
  date?: ReactNode;
  badges?: ReactNode;
  children?: ReactNode;
}) {
  const extra = counts
    ? [
        counts.unknown !== null && counts.unknown !== undefined ? sc.count(sc.unknown, sayi(counts.unknown)) : null,
        counts.pending !== null && counts.pending !== undefined ? sc.count(sc.pending, sayi(counts.pending)) : null,
        counts.total !== null && counts.total !== undefined ? sc.ofTotal(sayi(counts.total)) : null,
      ].filter(Boolean)
    : [];
  return (
    <section className={cn("min-w-0 space-y-2 rounded-lg border p-3", scope === "sitemap" ? "border-ok" : "border-line")} data-scope={scope}>
      <div className="flex flex-wrap items-center gap-1.5 text-sm font-medium">
        <ScopeTag scope={scope} />
        {badges}
      </div>
      {counts ? (
        <>
          <div className="grid grid-cols-2 gap-3">
            <Num label={sc.indexed} value={counts.indexed} color={COLOR.indexed} />
            <Num label={sc.notIndexed} value={counts.notIndexed} color={COLOR.excluded} />
          </div>
          {extra.length > 0 && <div className="text-xs text-muted">{extra.join(" · ")}</div>}
        </>
      ) : (
        <p className="text-xs text-muted">{sc.notMeasured}</p>
      )}
      {children}
      {date && <div className="text-xs text-muted">{date}</div>}
    </section>
  );
}

/** Aynı ekranda birden çok küme: yan yana kutular ve altta "neden farklı?" notu. */
export function ScopeCompare({ children, title = true }: { children: ReactNode; title?: boolean }) {
  return (
    <div className="space-y-2">
      {title && <h4 className="text-sm font-medium">{sc.compareTitle}</h4>}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{children}</div>
      <p className="text-xs text-muted">{sc.why}</p>
    </div>
  );
}
