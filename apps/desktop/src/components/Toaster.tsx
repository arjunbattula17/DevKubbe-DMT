// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ortak işlem bildirimlerinin yığını (bkz. `lib/toast.ts`). Ekran okuyucu için canlı bölge; Esc yalnız odaktaki kartı kapatır. */
import { CircleCheck, Info, OctagonAlert, X } from "lucide-react";
import { tr } from "@/i18n/tr";
import { dismissToast, useToasts } from "@/lib/toast";

const ICON = { ok: CircleCheck, bad: OctagonAlert, info: Info } as const;

export function Toaster() {
  const list = useToasts();
  return (
    <div className="hud-toasts dark" role="region" aria-label={tr.toast.region} aria-live="polite">
      {list.map((t) => {
        const Icon = ICON[t.tone];
        return (
          <div key={t.id} className="hud-toast" data-tone={t.tone} role={t.tone === "bad" ? "alert" : "status"}
            onKeyDown={(e) => e.key === "Escape" && dismissToast(t.id)}>
            <Icon className="size-4 shrink-0" aria-hidden />
            <div className="hud-toast-body">
              <p className="hud-toast-title">{t.title}</p>
              {t.detail && <p className="hud-toast-detail">{t.detail}</p>}
              {t.action && (
                <button type="button" className="hud-toast-action" onClick={() => {
                  dismissToast(t.id);
                  t.action?.run();
                }}>
                  {t.action.label}
                </button>
              )}
            </div>
            <button type="button" className="hud-toast-close" aria-label={tr.toast.close} onClick={() => dismissToast(t.id)}>
              <X className="size-3.5" aria-hidden />
            </button>
          </div>
        );
      })}
    </div>
  );
}
