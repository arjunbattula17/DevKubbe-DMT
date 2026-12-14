// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Hazır stratejileri tek onayla etkinleştirme penceresi: Genel Bakış bandı ve "etkin strateji yok" boş durumları
 * aynı pencereyi kullanır. */
import type { useStrategyQuickSetup } from "@/api/hooks";
import { Button, Dialog, ErrorNote } from "@/components/ui";
import { tr } from "@/i18n/tr";

const s = tr.dashboard.setup;

export function QuickSetupDialog({ open, onClose, setup }: {
  open: boolean;
  onClose: () => void;
  setup: ReturnType<typeof useStrategyQuickSetup>;
}) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={s.confirmTitle}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{tr.common.cancel}</Button>
          <Button variant="primary" busy={setup.isPending} onClick={() => setup.mutate(undefined, { onSuccess: onClose })}>
            {s.confirm}
          </Button>
        </>
      }
    >
      <p className="text-sm leading-relaxed">{s.confirmBody}</p>
      <div className="mt-3"><ErrorNote error={setup.error} /></div>
    </Dialog>
  );
}
