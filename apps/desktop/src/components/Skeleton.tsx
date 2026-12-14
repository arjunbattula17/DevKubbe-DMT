// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yükleniyor iskeleti: veri gelene kadar boş ekran yerine gerçek düzenin şeklinde soluk, nabız atan bloklar.
 * Ekran okuyucuya yalnız bir kez "Yükleniyor" denir (bloklar `aria-hidden`). */
import { Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";

/** Tek gri çizgi/blok. Genişlik ve yükseklik Tailwind sınıfıyla verilir (varsayılan: tam genişlik, metin satırı). */
export function SkeletonLine({ className }: { className?: string }) {
  // cn() sınıf çakışmasını çözmez: varsayılan ölçü yalnız çağıran vermediyse eklenir (bkz. ui.tsx fieldWidth).
  const has = (prefix: string) => new RegExp(`(^|\\s)${prefix}`).test(className ?? "");
  return (
    <span
      aria-hidden
      className={cn("block animate-pulse bg-panel-2 ring-1 ring-line", !has("(w|size)-") && "w-full", !has("(h|size)-") && "h-3",
        !has("rounded") && "rounded", className)}
    />
  );
}

/** Rozet biçiminde blok (durum rozetinin yerini tutar). */
export function SkeletonBadge({ className }: { className?: string }) {
  return <SkeletonLine className={cn("h-5 rounded-md", !/(^|\s)w-/.test(className ?? "") && "w-16", className)} />;
}

/** İskeleti saran bölge: `role="status"` ve görünmez "Yükleniyor" metni (testler ve ekran okuyucu için). */
export function SkeletonBlock({ label, className, children }: { label?: string; className?: string; children: ReactNode }) {
  return (
    <div role="status" aria-busy="true" className={className}>
      <span className="sr-only">{label ?? tr.common.loading}</span>
      {children}
    </div>
  );
}

/** Satır iskeleti: `cols` sütun genişliklerine göre (ör. ["w-40", "w-24", "w-24", "w-32"]) `rows` satır. Satırlar
 * kart görünümünde (kenarlı) ya da düz liste olarak (`plain`) çizilir. */
export function SkeletonRows({ rows = 4, cols = ["w-40", "w-24", "w-28", "w-20"], label, plain, className }: {
  rows?: number;
  cols?: string[];
  label?: string;
  plain?: boolean;
  className?: string;
}) {
  return (
    <SkeletonBlock label={label} className={cn(plain ? "divide-y divide-line" : "space-y-2.5", className)}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className={cn("flex items-center gap-4", plain ? "py-2.5" : "rounded-xl border border-line bg-panel px-4 py-3 shadow-sm")}>
          {cols.map((w, j) => (
            // Satırlar arasında az fark: hepsi aynı uzunlukta olunca liste değil desen gibi görünüyordu.
            <SkeletonLine key={j} className={cn(w, j === 0 && "h-3.5", (i + j) % 3 === 1 && "opacity-70")} />
          ))}
        </div>
      ))}
    </SkeletonBlock>
  );
}

/** Veri yenilenirken mevcut içerik kalır; köşede küçük "Yenileniyor" göstergesi. */
export function RefreshingHint({ show, label, className }: { show: boolean; label: string; className?: string }) {
  if (!show) return null;
  return (
    <span role="status" className={cn("inline-flex items-center gap-1.5 text-xs text-muted", className)}>
      <Loader2 className="size-3.5 animate-spin" />
      {label}
    </span>
  );
}
