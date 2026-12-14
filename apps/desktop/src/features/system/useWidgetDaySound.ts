// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Widget "yeni gün" sesi (Faz 64). Widget'ın Performans/Dizin sekmeleri Trafik verisini gösterir; başlıktaki
 * "son gün" (`window.end`) seçili motorun ortak son veri günüdür ve yalnız arama motorundan yeni günün verisi
 * gelince ilerler (takvim gününe bağlı değildir). Widget açıldıktan sonra aynı motor için bu gün ilerlerse
 * başarı sesi (`success`) bir kez çalar. Motor değişimi ya da dönem değişimi ses çalmaz: her motorun ilk görülen
 * günü taban olur, önceki sorgunun yer tutucu verisi (`isPlaceholderData`) sayılmaz.
 */
import { useEffect, useRef } from "react";
import { useSoundQuietHours } from "@/lib/soundHooks";
import { playEventSound } from "@/lib/sounds";

export function useWidgetDaySound(engine: string, end: string | undefined, placeholder: boolean): void {
  useSoundQuietHours();
  const seen = useRef(new Map<string, string>());
  useEffect(() => {
    if (!end || placeholder) return;
    const prev = seen.current.get(engine);
    seen.current.set(engine, prev && prev > end ? prev : end);
    if (prev && end > prev) playEventSound("widgetDay", "success");
  }, [engine, end, placeholder]);
}
