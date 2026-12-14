// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 70: blog kapak görselini tarayıcıda hedef biçime çevirir (çekirdekte görsel kütüphanesi yok). Görsel en çok
 * MAX_SIDE piksele küçültülür; MAX_BYTES'ı aşarsa önce kalite, sonra boyut düşürülür. Sonuç base64 olarak gönderilir. */

export const MAX_SIDE = 1600;
export const MAX_BYTES = 2_500_000;
const QUALITIES = [0.85, 0.75, 0.65];

export type ImageConvertError = "unreadable" | "too_big" | "format";

export class ImageConvertFailure extends Error {
  constructor(public readonly code: ImageConvertError) {
    super(code);
  }
}

const MIME: Record<string, string> = { ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png" };

/** Kapak dosyasının uzantısından hedef MIME türü; desteklenmeyen biçimde null. */
export function targetMime(ext: string | null | undefined): string | null {
  return MIME[(ext ?? ".webp").toLowerCase()] ?? null;
}

/** Uzun kenarı `max` pikseli aşmayacak biçimde ölçeklenmiş boyut (büyütmez). */
export function fitSize(width: number, height: number, max: number): { width: number; height: number } {
  const long = Math.max(width, height);
  if (long <= max || long <= 0) return { width, height };
  const k = max / long;
  return { width: Math.max(1, Math.round(width * k)), height: Math.max(1, Math.round(height * k)) };
}

function toBlob(canvas: HTMLCanvasElement, mime: string, quality: number): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob(resolve, mime, quality));
}

function base64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",", 2)[1] ?? "");
    r.onerror = () => reject(new ImageConvertFailure("unreadable"));
    r.readAsDataURL(blob);
  });
}

export async function convertImage(file: Blob, ext: string | null | undefined): Promise<{ data: string; bytes: number }> {
  const mime = targetMime(ext);
  if (!mime) throw new ImageConvertFailure("format");
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    throw new ImageConvertFailure("unreadable");
  }
  try {
    let side = MAX_SIDE;
    for (let round = 0; round < 4; round += 1) {
      const { width, height } = fitSize(bitmap.width, bitmap.height, side);
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new ImageConvertFailure("unreadable");
      if (mime === "image/jpeg") {
        ctx.fillStyle = "#ffffff";   // JPEG'de saydam alan siyaha dönmesin
        ctx.fillRect(0, 0, width, height);
      }
      ctx.drawImage(bitmap, 0, 0, width, height);
      for (const q of mime === "image/png" ? [1] : QUALITIES) {
        const blob = await toBlob(canvas, mime, q);
        if (!blob) throw new ImageConvertFailure("unreadable");
        // Tarayıcı istenen biçimi desteklemezse PNG döndürür: uzantısı tutmayan dosya yazılmaz.
        if (blob.type !== mime) throw new ImageConvertFailure("format");
        if (blob.size <= MAX_BYTES) return { data: await base64(blob), bytes: blob.size };
      }
      side = Math.round(side * 0.75);
    }
    throw new ImageConvertFailure("too_big");
  } finally {
    bitmap.close();
  }
}
