// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ana sayfa görünüm seçici: Günlük Brifing (varsayılan, 2026-12-10) ↔ Genel Bakış (3B beyin) ↔ Ziyaretçi Haritası (ülkeler) ↔
 * Proje Haritası (tek kaynaktan projelere). Adres parametresi öncelikli, yoksa son seçim (`localStorage`) açılır; üç boyutlu sahne yalnız seçili görünüm beyinse yüklenir (Harita'da three paketi inmez). */
import { useCallback } from "react";
import { useSearchParams } from "react-router";
import { Segmented } from "@/components/ui";
import { tr } from "@/i18n/tr";

export type HomeView = "brifing" | "beyin" | "harita" | "projeler";
const VIEWS: readonly HomeView[] = ["brifing", "beyin", "harita", "projeler"];
/** Adreste ve depoda seçim yokken açılan görünüm: günlük işe dönük brifing. */
export const DEFAULT_HOME_VIEW: HomeView = "brifing";
const asView = (v: string | null): HomeView | null => (VIEWS.includes(v as HomeView) ? (v as HomeView) : null);
const STORAGE_KEY = "pcc.anasayfa.gorunum";
const h = tr.hud.map;

function readStored(): HomeView {
  try {
    return asView(window.localStorage.getItem(STORAGE_KEY)) ?? DEFAULT_HOME_VIEW;
  } catch {
    return DEFAULT_HOME_VIEW;
  }
}

/** Adres sorgusundan (`?gorunum=`), yoksa son seçimden ana sayfa görünümü. Kabuk (Layout) da ana alanın biçimine
 * bununla karar verir: görünüm listesi ve depo anahtarı tek yerde kalır. */
export function homeViewFrom(search: string | URLSearchParams): HomeView {
  const params = typeof search === "string" ? new URLSearchParams(search) : search;
  return asView(params.get("gorunum")) ?? readStored();
}

export function useHomeView(): [HomeView, (v: HomeView) => void] {
  const [params, setParams] = useSearchParams();
  const view: HomeView = homeViewFrom(params);

  const setView = useCallback(
    (next: HomeView) => {
      try {
        window.localStorage.setItem(STORAGE_KEY, next);
      } catch {
        // Depo kapalıysa yalnız adres parametresi kalır.
      }
      setParams((prev) => {
        const p = new URLSearchParams(prev);
        if (next === DEFAULT_HOME_VIEW) p.delete("gorunum");
        else p.set("gorunum", next);
        return p;
      }, { replace: true });
    },
    [setParams],
  );

  return [view, setView];
}

export function ViewSwitch({ view, onChange }: { view: HomeView; onChange: (v: HomeView) => void }) {
  return <Segmented size="sm" label={h.viewSwitch} value={view} options={{ brifing: h.viewBriefing, beyin: h.viewBrain, harita: h.viewMap, projeler: h.viewProjects }} onChange={onChange} />;
}
