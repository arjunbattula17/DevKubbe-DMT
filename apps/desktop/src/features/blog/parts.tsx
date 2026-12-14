// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Blog Merkezi'nin küçük yapı taşları: süzgeç çipi, bilgi şeridi ve yükleniyor iskeletleri. */
import { CheckCircle2, Info, Rocket, X } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi } from "@/lib/format";

const b = tr.blog;

export type ChipTone = "ink" | "ok" | "warn" | "bad" | "info";

const COUNT_TONE: Record<ChipTone, string> = {
  ink: "text-ink",
  ok: "text-ok",
  warn: "text-warn",
  bad: "text-bad",
  info: "text-info",
};

/** Sayılı süzgeç düğmesi. Sıfır sayı her zaman soluk görünür (sorun rengi yalnız sıfırdan büyükte). */
export function FilterChip({ label, n, tone = "ink", active, title, onClick }: {
  label: ReactNode; n: number; tone?: ChipTone; active: boolean; title?: string; onClick: () => void;
}) {
  return (
    <button type="button" title={title} aria-pressed={active} onClick={onClick} data-tone={tone} data-zero={n === 0}
      className="hud-bchip">
      <span>{label}</span>
      <span className={cn("hud-bchip-n hud-mono", !active && n ? COUNT_TONE[tone] : undefined)}>{sayi(n)}</span>
    </button>
  );
}

/** Kapatılabilir kısa bilgi şeridi (işlem sonucu). */
export function Notice({ tone = "ok", children, onClose }: { tone?: "ok" | "info"; children: ReactNode; onClose?: () => void }) {
  const Icon = tone === "ok" ? CheckCircle2 : Info;
  return (
    <div role="status" data-tone={tone} className={cn("hud-bnotice flex items-start gap-2 rounded-lg px-3 py-2 text-sm", tone === "ok" ? "bg-ok-soft text-ok" : "bg-info-soft text-info")}>
      <Icon className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0 flex-1 space-y-1 text-ink">{children}</div>
      {onClose && (
        <button type="button" aria-label={tr.common.close} title={tr.common.close} onClick={onClose}
          className="rounded p-0.5 text-muted hover:bg-panel hover:text-ink">
          <X className="size-4" />
        </button>
      )}
    </div>
  );
}

export function ReleaseLink() {
  return (
    <Link to="/yayin" className="inline-flex items-center gap-1.5 text-sm font-medium text-accent hover:underline">
      <Rocket className="size-4" />
      {b.goRelease}
    </Link>
  );
}

const Bar = ({ className }: { className?: string }) => <div className={cn("hud-bskel animate-pulse rounded bg-panel-2", className)} />;

/** Özet şeridi yüklenirken. */
export function SummarySkeleton() {
  return (
    <div aria-busy="true" aria-label={b.loadingSources} className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
      {[0, 1, 2, 3, 4].map((i) => (
        <div key={i} className="rounded-xl border border-line bg-panel p-4 shadow-sm">
          <Bar className="h-3.5 w-20" />
          <Bar className="mt-3 h-7 w-14" />
          <Bar className="mt-2 h-3 w-24" />
        </div>
      ))}
    </div>
  );
}

/** Site listesi yüklenirken. */
export function SiteListSkeleton() {
  return (
    <div aria-busy="true" className="space-y-1 p-2">
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <div key={i} className="space-y-2 rounded-lg px-2 py-2.5">
          <Bar className="h-4 w-32" />
          <Bar className="h-3 w-24" />
        </div>
      ))}
    </div>
  );
}

/** Sitenin yazı listesi yüklenirken: başlık, süzgeç satırı ve tablo satırları. */
export function SiteSkeleton() {
  return (
    <div aria-busy="true" aria-label={b.loadingSources} className="space-y-4">
      <div className="rounded-xl border border-line bg-panel p-4 shadow-sm">
        <Bar className="h-5 w-48" />
        <Bar className="mt-2 h-3.5 w-72" />
      </div>
      <div className="flex gap-2">
        {[0, 1, 2, 3, 4].map((i) => <Bar key={i} className="h-8 w-24 rounded-lg" />)}
      </div>
      <div className="overflow-hidden rounded-lg border border-line bg-panel">
        <Bar className="h-8 rounded-none" />
        {[0, 1, 2, 3, 4, 5].map((i) => (
          <div key={i} className="flex items-center gap-4 border-t border-line px-3 py-3">
            <Bar className="h-4 flex-1" />
            <Bar className="h-4 w-20" />
            <Bar className="h-4 w-16" />
            <Bar className="h-4 w-12" />
          </div>
        ))}
      </div>
    </div>
  );
}

/** Yazı ayrıntısı penceresi yüklenirken. */
export function DialogSkeleton() {
  return (
    <div aria-busy="true" aria-label={b.detail.loading} className="space-y-4">
      <div className="flex gap-2">
        <Bar className="h-5 w-20" />
        <Bar className="h-5 w-64" />
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {[0, 1].map((i) => (
          <div key={i} className="space-y-2.5 rounded-lg border border-line p-3">
            <Bar className="h-4 w-28" />
            {[0, 1, 2, 3, 4, 5].map((j) => <Bar key={j} className="h-3.5" />)}
          </div>
        ))}
      </div>
    </div>
  );
}
