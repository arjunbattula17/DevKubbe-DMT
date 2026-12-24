// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Genel Bakış'ın üç paneli (sol: canlı operasyon, sağ: çekirdek sağlığı, alt: yapılacaklar + olaylar) açılır/kapanır
 * ve kenarından sürüklenerek boyutlandırılır. Seçim bu bilgisayara özeldir (`localStorage`), sunucuya gitmez.
 * Boyut `null` = CSS varsayılanı (pencereye göre `clamp`); sürükleme sırasında React çizimi yapılmaz, yalnız CSS
 * değişkeni yazılır, bırakınca bir kez kaydedilir.
 */
import { useCallback, useState } from "react";

export type DockKey = "left" | "right" | "bottom";
export interface DockState { open: boolean; size: number | null }
export type PanelLayout = Record<DockKey, DockState>;

// 2026-12-17: sağ panel kompakt karta döndü; eski kayıttaki (tam boy kenar çubuğu için seçilmiş) boyut taşınmasın diye yeni anahtar.
export const PANEL_LAYOUT_KEY = "pcc.anasayfa.paneller2";
export const DOCK_KEYS: readonly DockKey[] = ["left", "right", "bottom"];
/** Kapalı yan panelin genişliği (yalnız başlık şeridi). */
export const COLLAPSED_SIDE_PX = 40;
/** En küçük boyutlar; en büyük, sahnenin oranıyla sınırlıdır (çekirdeğe yer kalsın). */
export const MIN_SIZE: Record<DockKey, number> = { left: 200, right: 256, bottom: 90 };
export const MAX_RATIO: Record<DockKey, number> = { left: 0.4, right: 0.42, bottom: 0.7 };
/** Klavyeyle (ok tuşları) bir adım. */
export const KEY_STEP = 24;

export const DEFAULT_LAYOUT: PanelLayout = {
  left: { open: true, size: null },
  right: { open: true, size: null },
  bottom: { open: true, size: null },
};

/** Boyutu sahne ölçüsüne göre sınırlar; sahne çok darsa en küçük boyut kazanır. */
export function clampSize(key: DockKey, size: number, stage: number): number {
  const max = Math.max(MIN_SIZE[key], Math.floor(stage * MAX_RATIO[key]));
  return Math.round(Math.min(max, Math.max(MIN_SIZE[key], size)));
}

/** Kayıtlı değeri okur; bozuk/eksik alan varsayılana döner (eski ya da elle bozulmuş kayıt sayfayı bozmasın). */
export function parseLayout(raw: string | null): PanelLayout {
  if (!raw) return DEFAULT_LAYOUT;
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return DEFAULT_LAYOUT;
  }
  if (!data || typeof data !== "object") return DEFAULT_LAYOUT;
  const out = { ...DEFAULT_LAYOUT };
  for (const key of DOCK_KEYS) {
    const v = (data as Record<string, unknown>)[key];
    if (!v || typeof v !== "object") continue;
    const { open, size } = v as Record<string, unknown>;
    out[key] = {
      open: typeof open === "boolean" ? open : true,
      size: typeof size === "number" && Number.isFinite(size) && size >= MIN_SIZE[key] && size <= 4000 ? Math.round(size) : null,
    };
  }
  return out;
}

function read(): PanelLayout {
  try {
    return parseLayout(window.localStorage.getItem(PANEL_LAYOUT_KEY));
  } catch {
    return DEFAULT_LAYOUT;
  }
}

function write(layout: PanelLayout) {
  try {
    window.localStorage.setItem(PANEL_LAYOUT_KEY, JSON.stringify(layout));
  } catch {
    // Depo kapalıysa seçim yalnız bu açılışta geçerli kalır; zararsız.
  }
}

/** Sahnede kullanılan CSS değişkeni (ölçü kökü `.hud-stage`). */
export const CSS_VAR: Record<DockKey, string> = { left: "--hud-left-w", right: "--hud-right-w", bottom: "--hud-bottom-h" };

/** Durumdan sahnenin CSS değişkenlerini üretir. Kapalı yan panel dar şerittir; boyutsuz panel CSS varsayılanını kullanır. */
export function layoutVars(layout: PanelLayout): Record<string, string> {
  const vars: Record<string, string> = {};
  for (const key of ["left", "right"] as const) {
    const s = layout[key];
    if (!s.open) vars[CSS_VAR[key]] = `${COLLAPSED_SIDE_PX}px`;
    else if (s.size !== null) vars[CSS_VAR[key]] = `${s.size}px`;
  }
  if (layout.bottom.open && layout.bottom.size !== null) vars[CSS_VAR.bottom] = `${layout.bottom.size}px`;
  return vars;
}

export function usePanelLayout() {
  const [layout, setLayout] = useState<PanelLayout>(read);
  const update = useCallback((key: DockKey, patch: Partial<DockState>) => {
    setLayout((prev) => {
      const next = { ...prev, [key]: { ...prev[key], ...patch } };
      write(next);
      return next;
    });
  }, []);
  const toggle = useCallback((key: DockKey) => {
    setLayout((prev) => {
      const next = { ...prev, [key]: { ...prev[key], open: !prev[key].open } };
      write(next);
      return next;
    });
  }, []);
  return { layout, update, toggle };
}
