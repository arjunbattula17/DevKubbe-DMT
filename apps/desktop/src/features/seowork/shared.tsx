// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** SEO Çalışmaları (Faz 56): durum rozetleri ve kanıt bağlantısı — sayfa ve proje kartı birlikte kullanır. */
import { Ban, Check, CircleDashed, Clock, Hammer } from "lucide-react";
import type { ReactNode } from "react";
import type { SeoWorkStatus } from "@/api/types";
import { Badge, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";

export const STATUS_ORDER: SeoWorkStatus[] = ["yapilmadi", "planlandi", "suruyor", "yapildi", "gerekmez"];

export const STATUS_TONE: Record<SeoWorkStatus, Tone> = {
  yapilmadi: "warn",
  planlandi: "accent",
  suruyor: "info",
  yapildi: "ok",
  gerekmez: "neutral",
};

const ICON: Record<SeoWorkStatus, (cls: string) => ReactNode> = {
  yapilmadi: (cls) => <CircleDashed className={cls} />,
  planlandi: (cls) => <Clock className={cls} />,
  suruyor: (cls) => <Hammer className={cls} />,
  yapildi: (cls) => <Check className={cls} />,
  gerekmez: (cls) => <Ban className={cls} />,
};

export function StatusIcon({ status, className }: { status: SeoWorkStatus; className?: string }) {
  return ICON[status](cn("size-3.5 shrink-0", className));
}

export function StatusBadge({ status, children }: { status: SeoWorkStatus; children?: ReactNode }) {
  return (
    <Badge tone={STATUS_TONE[status]}>
      <StatusIcon status={status} />
      {children ?? tr.seoWork.statuses[status]}
    </Badge>
  );
}

/** Kanıt bir adresse bağlantı, değilse (dosya yolu, not) seçilebilir yazı. */
export function Evidence({ value }: { value: string | null }) {
  if (!value) return <span className="text-muted">{tr.common.dash}</span>;
  if (/^https?:\/\//i.test(value))
    return (
      <a href={value} target="_blank" rel="noreferrer" className="break-all text-accent hover:underline">
        {value}
      </a>
    );
  return <span className="break-all font-mono text-xs">{value}</span>;
}
