// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** base64 içeriği (API'den JSON ile gelen, bkz. görsel önizleme/rapor uç noktaları) tarayıcı
 * indirmesi olarak tetikler. Masaüstünde Authorization başlığı gerektiğinden çıplak <a href="/api/..">
 * ile indirme çalışmaz; bu yüzden içerik önce Blob'a çevrilir. */
export function downloadBase64(filename: string, contentType: string, dataBase64: string): void {
  const binary = atob(dataBase64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  downloadBlob(filename, new Blob([bytes], { type: contentType }));
}

/** Ekranda hazırlanan metni (ör. CSV) indirir. */
export function downloadText(filename: string, contentType: string, text: string): void {
  downloadBlob(filename, new Blob([text], { type: contentType }));
}

const BOM = "\uFEFF";

/** Excel'in Türkçe ayarıyla doğrudan açılan CSV: `;` ayırıcı, ondalık virgül, UTF-8 BOM (Türkçe harfler bozulmaz). */
export function toCsv(rows: (string | number | null | undefined)[][]): string {
  const cell = (v: string | number | null | undefined) => {
    if (v === null || v === undefined) return "";
    const s = typeof v === "number" ? String(v).replace(".", ",") : v;
    return /[";\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return `${BOM}${rows.map((r) => r.map(cell).join(";")).join("\r\n")}\r\n`;
}

function downloadBlob(filename: string, blob: Blob): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
