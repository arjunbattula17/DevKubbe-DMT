// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Proje logosundan parçacık maskesi: görsel küçük bir tuvale sığdırılır, "mürekkep" pikselleri (logoyu oluşturan,
 * arka plandan ayrışan) seçilir. Saydam logoda ölçüt saydamlıktır; saydam olmayan (JPG, beyaz zeminli PNG) logoda
 * köşelerden okunan zemin renginden uzaklık. Opak pikseller neredeyse her yeri kaplıyorsa (yuvarlak köşeli renkli
 * zemin üstünde simge) baskın renk zemin sayılır ve ayıklanır. Çok az mürekkep (boş/bozuk görsel) ya da belirgin zemini olmayan
 * (fotoğraf gibi) ise maske üretilmez: parçacıklar uydurma bir biçime toplanmaz.
 */
import type { LogoMask } from "./particleSculpture";

/** Maske ızgarasının en uzun kenarı (piksel). */
export const MASK_SIZE = 160;

export function maskFromImageData(img: { width: number; height: number; data: Uint8ClampedArray }): LogoMask | null {
  const { width: w, height: h, data } = img;
  if (!w || !h) return null;
  const px = (x: number, y: number) => (y * w + x) * 4;
  const corners = [px(0, 0), px(w - 1, 0), px(0, h - 1), px(w - 1, h - 1)];
  const opaqueBg = corners.every((i) => (data[i + 3] ?? 0) > 200);
  let bg = [0, 0, 0];
  if (opaqueBg) {
    bg = [0, 1, 2].map((c) => corners.reduce((a, i) => a + (data[i + c] ?? 0), 0) / corners.length);
  }
  const ink: number[] = [];
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = px(x, y);
      const a = data[i + 3] ?? 0;
      if (a < 110) continue;
      if (opaqueBg) {
        const d = Math.abs((data[i] ?? 0) - bg[0]!) + Math.abs((data[i + 1] ?? 0) - bg[1]!) + Math.abs((data[i + 2] ?? 0) - bg[2]!);
        if (d < 90) continue;
      }
      ink.push(y * w + x);
    }
  }
  const total = w * h;
  let picked = ink;
  if (picked.length > total * 0.6) {
    // Baskın renk (kaba nicemlenmiş) zemin kabul edilir; ondan ayrışan pikseller logo.
    const counts = new Map<number, number>();
    const q = (i: number) => (((data[i] ?? 0) >> 5) << 6) | (((data[i + 1] ?? 0) >> 5) << 3) | ((data[i + 2] ?? 0) >> 5);
    for (const k of picked) {
      const key = q(k * 4);
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    let dom = 0;
    let best = -1;
    for (const [key, n] of counts) if (n > best) [dom, best] = [key, n];
    const full = picked.length > total * 0.92;
    if (full && best < total * 0.3) return null; // zemin de baskın renk de yok: fotoğraf gibi, logo değil
    const ref = [((dom >> 6) & 7) * 32 + 16, ((dom >> 3) & 7) * 32 + 16, (dom & 7) * 32 + 16];
    const rest = picked.filter((k) => {
      const i = k * 4;
      return Math.abs((data[i] ?? 0) - ref[0]!) + Math.abs((data[i + 1] ?? 0) - ref[1]!) + Math.abs((data[i + 2] ?? 0) - ref[2]!) >= 90;
    });
    // Baskın renk logonun kendisiyse (tek renkli dolu işaret) ayıklama logoyu siler: o zaman saydamlık yeterli.
    if (full || rest.length >= Math.max(40, total * 0.05)) picked = rest;
  }
  if (picked.length < Math.max(40, total * 0.01) || picked.length > total * 0.92) return null;
  return { w, h, ink: Uint32Array.from(picked) };
}

/** Görsel adresinden (veri adresi) maske; tarayıcıda tuval yoksa ya da görsel açılmazsa null. */
export async function maskFromSrc(src: string): Promise<LogoMask | null> {
  if (typeof document === "undefined" || typeof Image === "undefined") return null;
  const img = new Image();
  img.decoding = "async";
  img.src = src;
  try {
    await img.decode();
  } catch {
    return null;
  }
  // SVG'nin doğal boyutu olmayabilir: en-boy oranı bilinmiyorsa kare kabul edilir.
  const iw = img.naturalWidth || MASK_SIZE;
  const ih = img.naturalHeight || MASK_SIZE;
  const k = MASK_SIZE / Math.max(iw, ih);
  const w = Math.max(1, Math.round(iw * k));
  const h = Math.max(1, Math.round(ih * k));
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return null;
  ctx.drawImage(img, 0, 0, w, h);
  try {
    return maskFromImageData(ctx.getImageData(0, 0, w, h));
  } catch {
    return null;
  }
}
