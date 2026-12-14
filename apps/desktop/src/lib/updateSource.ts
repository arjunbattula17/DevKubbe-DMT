// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Herkese açık DevKubbe güncelleme sunucusunun adresi (Faz 83). Kaynak: `src/update-source.json`; kabuk
 * (src-tauri update.rs) aynı dosyayı okur. Boş ya da geçersizse herkese açık kaynak kapalıdır. */
import source from "@/update-source.json";

/** Yalnız kök adres: https://alan.adi[:port] (yerel deneme için http://localhost|127.0.0.1). Aksi halde "". */
export function normalizeUpdateUrl(raw: unknown): string {
  if (typeof raw !== "string") return "";
  const url = raw.trim().replace(/\/+$/, "");
  const m = /^(https?):\/\/([a-z0-9.-]+)(:\d{1,5})?$/i.exec(url);
  if (!m) return "";
  const host = (m[2] ?? "").toLowerCase();
  const local = host === "localhost" || host === "127.0.0.1";
  if (m[1]?.toLowerCase() === "http" && !local) return "";
  return `${m[1]?.toLowerCase()}://${host}${m[3] ?? ""}`;
}

export const PUBLIC_UPDATE_URL: string = normalizeUpdateUrl((source as { url?: unknown }).url);

/** Faz 94: resmî sürümlerin GitHub deposu ("sahip/depo"); boş ya da geçersizse "". Kabuk update.rs ile aynı kural. */
export function normalizeGithubRepo(raw: unknown): string {
  if (typeof raw !== "string") return "";
  const m = /^([A-Za-z0-9-]{1,100})\/([A-Za-z0-9._-]{1,100})$/.exec(raw.trim());
  if (!m || m[2]?.startsWith(".")) return "";
  return `${m[1]}/${m[2]}`;
}

export const PUBLIC_UPDATE_GITHUB: string = normalizeGithubRepo((source as { github?: unknown }).github);

/** Herkese açık güncelleme kaynağı tanımlı mı (GitHub Releases ya da güncelleme sunucusu). */
export const PUBLIC_UPDATE_CONFIGURED: boolean = PUBLIC_UPDATE_GITHUB !== "" || PUBLIC_UPDATE_URL !== "";

/** Herkese açık paketin indirme adresi. GitHub'da sürüm etiketi `v<sürüm>`, dosya `DevKubbe-Setup-<sürüm>.exe`
 * (.github/workflows/release.yml). */
export function publicDownloadUrl(file: string, version: string): string {
  const name = encodeURIComponent(file);
  return PUBLIC_UPDATE_GITHUB
    ? `https://github.com/${PUBLIC_UPDATE_GITHUB}/releases/download/v${encodeURIComponent(version)}/${name}`
    : `${PUBLIC_UPDATE_URL}/files/${name}`;
}

/** Kullanıcıya gösterilecek kaynak adresi. */
export const PUBLIC_UPDATE_LABEL: string = PUBLIC_UPDATE_GITHUB
  ? `https://github.com/${PUBLIC_UPDATE_GITHUB}/releases`
  : PUBLIC_UPDATE_URL;
