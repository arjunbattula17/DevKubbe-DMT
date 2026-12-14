// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Tüm siteleri gece penceresini beklemeden tara (yönetici; sunuculara gündüz yük bindirir, bu yüzden onay ister). */
import { Play } from "lucide-react";
import { useState } from "react";
import { actions, useAction } from "@/api/hooks";
import { Button, Dialog, ErrorNote } from "@/components/ui";
import { isAdmin, useAuth } from "@/features/auth/context";
import { tr } from "@/i18n/tr";

export function NightlyNowButton() {
  const auth = useAuth();
  const [open, setOpen] = useState(false);
  const run = useAction(() => actions.post("/api/crawl/nightly/run", { confirm: true }), [["jobs"], ["crawl"]]);
  const s = tr.settings;
  if (!isAdmin(auth)) return null;
  return (
    <>
      {run.isSuccess && <span className="text-xs text-ok">{s.crawlNightlyQueued}</span>}
      <Button size="sm" icon={<Play className="size-3.5" />} onClick={() => setOpen(true)}>{s.crawlNightlyNow}</Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={s.crawlNightlyConfirmTitle}
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>{tr.common.cancel}</Button>
            <Button variant="danger" busy={run.isPending} onClick={() => run.mutate(undefined, { onSuccess: () => setOpen(false) })}>
              {s.crawlNightlyStart}
            </Button>
          </>
        }
      >
        <p className="text-sm leading-relaxed">{s.crawlNightlyConfirmBody}</p>
        <div className="mt-3"><ErrorNote error={run.error} /></div>
      </Dialog>
    </>
  );
}
