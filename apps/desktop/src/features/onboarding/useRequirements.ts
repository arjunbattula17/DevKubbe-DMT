// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sayfa şartlarının verisi: yalnız kılavuzun baktığı kaynaklar istenir; ölçüt ve karar `requirements.ts`'tedir. */
import { ApiError } from "@/api/client";
import {
  useApps, useAppStoreAccounts, useGrowthOverview, useInboxOverview, useIndexingStatus, useLocalRepoNav, useProjects, useRadarOverview, useSetupStatus,
  useTrafficOverview,
} from "@/api/hooks";
import { useAuth, useCan } from "@/features/auth/context";
import { type Evidence, type Inputs, type PageGuide, pageState, type PageStatus, type ReqKey, reqState, SETUP_EVIDENCE, type Source, TRAFFIC_EVIDENCE } from "./requirements";

/** Eldeki veri, sonraki yenileme hata verse de geçerlidir. 4xx: çekirdek bu bilgiyi vermiyor (yetki, eski sürüm). */
export function toSource<T>(q: { data: T | undefined; error: unknown }): Source<T> {
  if (q.data !== undefined) return { state: "ok", data: q.data };
  if (!q.error) return { state: "loading" };
  const refused = q.error instanceof ApiError && q.error.status >= 400 && q.error.status < 500;
  return { state: refused ? "unavailable" : "error" };
}

/** Mağaza şartının iki kaynağı. Hesaplar yalnız uygulama listesi boşken istenir; yönetici olmayanda ölçülemez. */
export function useStoreSources(enabled: boolean): Pick<Inputs, "apps" | "storeAccounts"> {
  const { admin } = useCan();
  const apps = toSource(useApps(enabled));
  const none = apps.state === "ok" && apps.data.length === 0;
  const accounts = toSource(useAppStoreAccounts(enabled && none && admin));
  return { apps, storeAccounts: admin ? accounts : { state: "unavailable" } };
}

/** `guide` yoksa hiçbir ek istek atılmaz ve sayfa açıktır. */
export function useRequirements(guide: PageGuide | null): PageStatus {
  const { server } = useAuth();
  const needs = (key: ReqKey) => guide !== null && (guide.needs.includes(key) || guide.collects === key);
  const evidence = guide?.evidence;

  const projects = toSource(useProjects());
  const indexing = toSource(useIndexingStatus(needs("search")));
  const repos = toSource(useLocalRepoNav(needs("repo")));
  const store = useStoreSources(needs("store"));
  const inbox = toSource(useInboxOverview(needs("inbox")));
  const radar = toSource(useRadarOverview(needs("radar")));
  const growth = toSource(useGrowthOverview(null, evidence === "growth"));

  const base: Inputs = {
    projects, indexing, repos, ...store, inbox, radar, growth, server,
    setup: { state: "loading" },
    traffic: { state: "loading" },
    coolify: { state: "loading" }, // hiçbir sayfanın şartı değil; Kurulum adımı kendi verisini okur
  };
  const missing = guide?.needs.some((k) => reqState(k, base) === "missing") ?? false;
  // Eksik şart varken eski veri aranır; şartlar tamamsa bu istekler atılmaz.
  const seek = (kinds: ReadonlySet<Evidence>) => missing && evidence !== undefined && kinds.has(evidence);
  const setup = toSource(useSetupStatus(needs("crawl") || needs("rules") || needs("claude") || seek(SETUP_EVIDENCE)));
  const traffic = toSource(useTrafficOverview(7, "all", guide?.collects === "search" || seek(TRAFFIC_EVIDENCE)));
  if (!guide) return { state: "open", needs: [] };
  const status = pageState(guide, { ...base, setup, traffic });
  // Beklenen veri trafik özetiyse okunmadan "açık" denmez (yoksa sayfa açılıp yeniden kapanır).
  return guide.collects === "search" && status.state === "open" && traffic.state === "loading" ? { ...status, state: "loading" } : status;
}
