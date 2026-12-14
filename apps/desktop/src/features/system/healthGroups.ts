// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sistem Durumu: çekirdeğin denetimlerini (anahtara göre) gruplar, önem sırasına dizer ve "nerede düzeltilir"
 * bağlantısını verir. Tanınmayan anahtar "Diğer" grubuna düşer; hiçbir denetim kaybolmaz. */
import type { HealthCheck, HealthStatus } from "@/api/types";

export type GroupKey = "core" | "storage" | "crawl" | "connections" | "engines" | "updates" | "other";

export const GROUP_ORDER: GroupKey[] = ["core", "storage", "crawl", "connections", "updates", "engines", "other"];

const GROUP_OF: Record<string, GroupKey> = {
  database: "core", worker: "core", scheduler: "core", jobs_recent: "core", audit: "core", rules: "core", strategies: "core",
  storage: "storage", data_dir: "storage", backup: "storage",
  crawler: "crawl", site_alerts: "crawl", git_watch: "crawl",
  network: "connections", gsc: "connections", indexing: "connections", gsc_reader: "connections", legacy_gsc: "connections",
  coolify: "connections", github: "connections", agents: "connections", agent_link: "connections", claude_cli: "connections",
  pagespeed: "engines", claude: "engines",
  app_update: "updates",
};

/** Düzeltme yeri: Ayarlar alt sayfaları (`/ayarlar/<bolum>`) ya da ilgili ekran. `label` tr.health.goTo anahtarıdır. */
export interface FixLink {
  to: string;
  label: "ayarlar" | "isler" | "yayin" | "genelBakis" | "indeksleme";
}

const FIX: Record<string, FixLink> = {
  database: { to: "/yedekler", label: "ayarlar" },
  storage: { to: "/yedekler", label: "ayarlar" },
  backup: { to: "/yedekler", label: "ayarlar" },
  worker: { to: "/isler", label: "isler" },
  jobs_recent: { to: "/isler?sekme=gecmis", label: "isler" },
  scheduler: { to: "/isler?sekme=planlar", label: "isler" },
  audit: { to: "/denetim", label: "ayarlar" },
  rules: { to: "/kurallar", label: "ayarlar" },
  strategies: { to: "/stratejiler", label: "ayarlar" },
  crawler: { to: "/ayarlar/tarama", label: "ayarlar" },
  site_alerts: { to: "/", label: "genelBakis" },
  git_watch: { to: "/ayarlar/baglantilar", label: "ayarlar" },
  gsc: { to: "/ayarlar/indeksleme", label: "ayarlar" },
  indexing: { to: "/ayarlar/indeksleme", label: "ayarlar" },
  gsc_reader: { to: "/ayarlar/indeksleme", label: "ayarlar" },
  legacy_gsc: { to: "/ayarlar/baglantilar", label: "ayarlar" },
  coolify: { to: "/yayin", label: "yayin" },
  github: { to: "/ayarlar/baglantilar", label: "ayarlar" },
  agents: { to: "/ayarlar/sunucu", label: "ayarlar" },
  agent_link: { to: "/ayarlar/sunucu", label: "ayarlar" },
  claude_cli: { to: "/claude", label: "ayarlar" },
  app_update: { to: "/ayarlar/guncellemeler", label: "ayarlar" },
};

export const groupOf = (key: string): GroupKey => GROUP_OF[key] ?? "other";

/** Düzeltme bağlantısı yalnız sağlıklı olmayan denetimde gösterilir; kapalı motorların (engines) düzeltilecek yeri yok. */
export function fixLink(check: Pick<HealthCheck, "key" | "status">): FixLink | null {
  if (check.status === "ok" || groupOf(check.key) === "engines") return null;
  return FIX[check.key] ?? null;
}

const RANK: Record<HealthStatus, number> = { error: 0, warning: 1, not_configured: 2, pending_phase: 3, ok: 4 };

export interface HealthGroup {
  key: GroupKey;
  checks: HealthCheck[];
  errors: number;
  warnings: number;
}

/** Gruplar sabit sırada; sorunlu grup (önce hatalı, sonra uyarılı) en üste çıkar. Grup içinde önce sorunlu denetim. */
export function groupChecks(checks: HealthCheck[]): HealthGroup[] {
  const groups = new Map<GroupKey, HealthCheck[]>();
  for (const c of checks) groups.set(groupOf(c.key), [...(groups.get(groupOf(c.key)) ?? []), c]);
  const out: HealthGroup[] = [];
  for (const key of GROUP_ORDER) {
    const list = groups.get(key);
    if (!list?.length) continue;
    const sorted = list.map((c, i) => ({ c, i })).sort((a, b) => RANK[a.c.status] - RANK[b.c.status] || a.i - b.i).map((x) => x.c);
    out.push({
      key,
      checks: sorted,
      errors: list.filter((c) => c.status === "error").length,
      warnings: list.filter((c) => c.status === "warning").length,
    });
  }
  const weight = (g: HealthGroup) => (g.errors ? 0 : g.warnings ? 1 : 2);
  return out.map((g, i) => ({ g, i })).sort((a, b) => weight(a.g) - weight(b.g) || a.i - b.i).map((x) => x.g);
}

export interface HealthTally {
  errors: number;
  warnings: number;
  ok: number;
  off: number;
}

export function tally(checks: HealthCheck[]): HealthTally {
  return {
    errors: checks.filter((c) => c.status === "error").length,
    warnings: checks.filter((c) => c.status === "warning").length,
    ok: checks.filter((c) => c.status === "ok").length,
    off: checks.filter((c) => c.status === "not_configured" || c.status === "pending_phase").length,
  };
}
