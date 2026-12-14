// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 80: deney durumu ve sonucunun rozet tonu (metin değil; metinler tr.growth'ta). */
import type { GrowthState, GrowthVerdict } from "@/api/types";
import type { Tone } from "@/components/ui";

export function stateTone(state: GrowthState): Tone {
  switch (state) {
    case "inceleme":
    case "push_bekliyor":
    case "geri_alma_hazir":
      return "warn";
    case "hazirlaniyor":
    case "olculuyor":
    case "toparlanma":
      return "info";
    case "izleniyor":
      return "ok";
    default:
      return "neutral";
  }
}

export function verdictTone(verdict: GrowthVerdict): Tone {
  return verdict === "kazandi" ? "ok" : verdict === "zararli" ? "bad" : verdict === "karisik" ? "warn" : "neutral";
}
