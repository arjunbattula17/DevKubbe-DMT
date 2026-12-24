// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Sayfa kapısı: şartı eksik sayfa HİÇ kurulmaz (açılınca istek gönderen sayfalar var), yerine tanıtımı çizilir. Şart
 * sağlanınca sayfa yenilemeden açılır. Sayfa bir kez açılınca kapı o ziyarette yoklamayı bırakır: açık sayfa, sonradan
 * değişen bir ölçümle kullanıcının elinden alınmaz.
 */
import { type ReactNode, useEffect, useState } from "react";
import { useLocation } from "react-router";
import { Page, Spinner } from "@/components/ui";
import { useScopeKey } from "@/features/auth/scope";
import { markPageOpen, wasPageOpen } from "@/lib/workspace";
import { PageIntro } from "./PageIntro";
import { guideFor, guideId, type PageGuide } from "./requirements";
import { useRequirements } from "./useRequirements";

export function PageGate({ children }: { children: ReactNode }) {
  const { pathname, search } = useLocation();
  return <GuideGate guide={guideFor(pathname, search)}>{children}</GuideGate>;
}

export function GuideGate({ guide, toolbar, children }: { guide: PageGuide | null; toolbar?: ReactNode; children: ReactNode }) {
  const scope = useScopeKey();
  const id = guide && guideId(guide);
  const [opened, setOpened] = useState<string | null>(null);
  const settled = id === opened;
  const status = useRequirements(settled ? null : guide);
  const { state } = status;
  // Daha önce açılmış sayfa (ipucu) ya da açık sayfanın başka sekmesi, ölçüm bitene kadar açık sayılır. Ölçüm "eksik" derse
  // tanıtım yine gelir; okuma hatası ve yeniden tarama kullanılan sayfayı kapatmaz.
  const known = id !== null && (wasPageOpen(scope, id) || (state === "loading" && opened !== null));
  const show = state === "open" || (known && state !== "intro");
  // Çizim sırasında durum eşitleme (React'in önerdiği biçim): açılan sayfa hemen "yerleşmiş" sayılır.
  if (show && state !== "loading" && !settled) setOpened(id);

  useEffect(() => {
    if (id === null) return;
    if (settled) markPageOpen(scope, id, true);
    else if (state === "intro") markPageOpen(scope, id, false);
  }, [id, scope, settled, state]);

  if (show || !guide) return <>{children}</>;
  if (state === "loading") return <Page><Spinner /></Page>;
  return <PageIntro guide={guide} status={status} toolbar={toolbar} />;
}
