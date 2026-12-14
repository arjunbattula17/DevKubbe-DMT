// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sürüm el sıkışması (Faz 46): bu uygulamanın sürümü ve karşılaştırma (çekirdekteki `pcc.compat` ile aynı kural). */
export const APP_VERSION: string = __APP_VERSION__;

export function versionParts(v: string | null | undefined): number[] {
  const nums = (v ?? "").split(/[-+]/, 1)[0]?.match(/\d+/g)?.slice(0, 4).map(Number) ?? [];
  return nums.length ? nums : [0];
}

/** `a`, `b`'den eski mi? Eksik parça 0 sayılmaz: "0.5" < "0.5.0" (çekirdekteki demet karşılaştırmasıyla aynı). */
export function isOlder(a: string | null | undefined, b: string | null | undefined): boolean {
  const x = versionParts(a);
  const y = versionParts(b);
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) < (y[i] ?? 0);
  }
  return x.length < y.length;
}
