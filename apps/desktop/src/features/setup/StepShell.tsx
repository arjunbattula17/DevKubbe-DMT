// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum başlığı kabuğu: numara, ad, ölçülmüş durum rozeti ve aç/kapa. İçerik yalnız açıkken çizilir. */
import { type ReactNode } from "react";
import { Badge, Button, Card, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import type { StepInfo, StepState } from "./steps";

const s = tr.setup;

const TONE: Record<StepState, Tone> = { done: "ok", todo: "warn", partial: "info", unknown: "neutral" };

export function StepShell({ index, title, info, isNext, open, onToggle, children }: {
  index: number;
  title: string;
  info: StepInfo;
  isNext: boolean;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <Card id={`kurulum-${info.key}`}
      title={<span>{`${index}. ${title}`}</span>}
      actions={
        <>
          {isNext && <Badge tone="accent">{s.nextBadge}</Badge>}
          {info.optional && <Badge>{s.optional}</Badge>}
          <Badge tone={TONE[info.state]}>{s.state[info.state]}</Badge>
          <Button size="sm" variant="ghost" aria-expanded={open} onClick={onToggle}>
            {open ? s.close : s.open}
          </Button>
        </>
      }>
      <p className="text-sm text-muted">{info.detail}</p>
      {open && <div className="mt-4 space-y-4 border-t border-line pt-4">{children}</div>}
    </Card>
  );
}
