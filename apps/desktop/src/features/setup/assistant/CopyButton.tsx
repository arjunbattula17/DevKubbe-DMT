// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Metni panoya kopyalayan düğme. Pano kapalıysa metin seçilebilir kutuda açılır; kullanıcı yine de ilerleyebilir. */
import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { Button, Textarea } from "@/components/ui";
import { tr } from "@/i18n/tr";

const a = tr.setup.assistant;

export function CopyButton({ text, label, busy }: { text: string | undefined; label: string; busy?: boolean }) {
  const [state, setState] = useState<{ text: string; ok: boolean } | null>(null);
  const now = state && state.text === text ? state : null; // metin değiştiyse "kopyalandı" yazısı eskidir
  const copy = async () => {
    if (!text) return;
    let ok = true;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      ok = false;
    }
    setState({ text, ok });
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button icon={now?.ok ? <Check className="size-4" /> : <Copy className="size-4" />} busy={busy} disabled={!text} onClick={() => void copy()}>
          {label}
        </Button>
        <span role="status" className="text-xs text-muted">{now ? (now.ok ? a.copied : a.copyFailed) : ""}</span>
      </div>
      {now && !now.ok && (
        <Textarea readOnly rows={5} value={text} aria-label={label} className="w-full text-xs" onFocus={(e) => e.currentTarget.select()} />
      )}
    </div>
  );
}
