// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum > Güncellemeler: güncelleme kaynağı, sürüm ve (varsa) yeni sürümü kurma. Aynı kart Ayarlar > Güncellemeler'de. */
import { UpdatesCard } from "@/features/system/ServerCards";
import { tr } from "@/i18n/tr";
import { PUBLIC_UPDATE_LABEL } from "@/lib/updateSource";

const s = tr.setup.updates;

export function UpdatesStep() {
  return (
    <>
      <p className="text-sm">{s.intro}</p>
      <p className="text-xs text-muted">{PUBLIC_UPDATE_LABEL ? s.source(PUBLIC_UPDATE_LABEL) : s.noSource}</p>
      <UpdatesCard />
    </>
  );
}
