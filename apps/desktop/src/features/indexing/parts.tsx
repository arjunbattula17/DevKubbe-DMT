// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndeksleme sayfasının ortak parçaları (Faz 64): özet satırı, iskelet, katlanır bölüm, site çubuğu, tıklanır satır.
 * Her sekme aynı deseni kullanır: üstte StatCard satırı, altında birincil liste; satıra tıklayınca site ayrıntısı. */
import { ArrowLeft, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { Button, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";

/** Sekmenin üstündeki özet kartları (StatCard). */
export function StatGrid({ children }: { children: ReactNode }) {
  return <div className="idx-stats grid grid-cols-2 gap-3 lg:grid-cols-4">{children}</div>;
}

/** Özet kartları yüklenirken. */
export function StatSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className="idx-skel grid grid-cols-2 gap-3 lg:grid-cols-4" aria-busy="true" data-testid="stat-skeleton">
      {Array.from({ length: count }, (_, i) => <div key={i} className="h-[5.5rem] animate-pulse rounded-xl bg-panel-2" />)}
    </div>
  );
}

/** Liste/tablo yüklenirken. */
export function ListSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="idx-skel space-y-2" aria-busy="true">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="h-10 animate-pulse rounded-lg bg-panel-2" />)}
    </div>
  );
}

/** Katlanır bölüm: ikincil liste ve uzun teknik açıklamalar burada durur (varsayılan kapalı). */
export function Fold({ title, hint, children, open, testId }: { title: ReactNode; hint?: ReactNode; children: ReactNode; open?: boolean; testId?: string }) {
  return (
    <details className="idx-fold group rounded-xl border border-line bg-panel shadow-sm" open={open} data-testid={testId}>
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-4 shrink-0 text-muted transition-transform group-open:rotate-90" />
        <span>{title}</span>
        {hint && <span className="ml-auto truncate text-xs font-normal text-muted">{hint}</span>}
      </summary>
      <div className="border-t border-line p-4">{children}</div>
    </details>
  );
}

/** Kart içinde küçük "ayrıntı" açılır metni (uzun teknik not). */
export function More({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <details className="group text-xs">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-1 text-muted hover:text-ink [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-3.5 transition-transform group-open:rotate-90" />
        {label}
      </summary>
      <div className="mt-1.5 space-y-1 pl-4.5 text-muted">{children}</div>
    </details>
  );
}

/** Site ayrıntısının başlığı: "Tüm siteler" dönüşü, site adı, sağda eylemler. */
export function SiteBar({ name, onBack, actions }: { name: ReactNode; onBack: () => void; actions?: ReactNode }) {
  return (
    <div className="idx-sitebar flex flex-wrap items-center justify-between gap-2" data-testid="site-bar">
      <div className="flex min-w-0 items-center gap-1.5">
        <Button size="sm" variant="ghost" icon={<ArrowLeft className="size-4" />} onClick={onBack}>{tr.indexing.page.allSites}</Button>
        <ChevronRight className="size-4 shrink-0 text-muted" />
        <h2 className="truncate text-title font-semibold">{name}</h2>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** Tıklanınca site ayrıntısını açan tablo satırı (klavyeyle de: Enter/boşluk). Son hücre ok simgesidir. */
export function ClickRow({ onOpen, children, testId, className }: { onOpen: () => void; children: ReactNode; testId?: string; className?: string }) {
  return (
    <tr
      data-testid={testId}
      tabIndex={0}
      className={cn("idx-row cursor-pointer hover:bg-panel-2 focus-visible:bg-panel-2 focus-visible:outline-none", className)}
      onClick={onOpen}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onOpen();
        }
      }}
    >
      {children}
      <Td className="w-8 align-middle text-muted"><ChevronRight className="size-4" /></Td>
    </tr>
  );
}

/** Kart başlığının altındaki tek satırlık durum/uyarı notu. */
const NOTE_TONE = { muted: "text-muted", warn: "text-warn", bad: "text-bad", info: "text-info", ok: "text-ok" } as const;

export function Note({ tone = "muted", children }: { tone?: keyof typeof NOTE_TONE; children: ReactNode }) {
  return <p className={cn("text-xs", NOTE_TONE[tone])}>{children}</p>;
}
