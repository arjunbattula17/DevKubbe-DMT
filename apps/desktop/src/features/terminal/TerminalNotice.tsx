// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Terminallerin ilk kullanım uyarısı (Faz 89, açık kaynak): terminal bu bilgisayarda gerçek bir kabuk ve yapay zeka
 * aracı çalıştırır; yazılan komut kullanıcının yetkisiyle çalışır. Bu bilgisayarda bir kez gösterilir.
 */
import { useState } from "react";
import { Button, Dialog } from "@/components/ui";
import { tr } from "@/i18n/tr";

const KEY = "pcc.terminal.uyari.goruldu";
const t = tr.terminal.notice;

function seen(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return true;
  }
}

export function TerminalNotice() {
  const [open, setOpen] = useState(() => !seen());
  const close = () => {
    try {
      window.localStorage.setItem(KEY, "1");
    } catch {
      // Depo kapalı: yalnız bu oturumda kapalı kalır.
    }
    setOpen(false);
  };
  return (
    <Dialog open={open} onClose={close} title={t.title}
      footer={<Button variant="primary" onClick={close}>{t.ok}</Button>}>
      <ul className="grid list-disc gap-2 pl-5 text-sm text-muted">
        {t.points.map((p) => <li key={p}>{p}</li>)}
      </ul>
    </Dialog>
  );
}
