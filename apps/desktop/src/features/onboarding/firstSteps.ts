// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * "İlk adımlarınız": yeni kullanıcının ana sayfadaki kısa listesi. Saf işlevler; bir adım yalnız ölçülünce işaretlenir,
 * ölçülemeyen "tamam" sayılmaz (kural 6). Ölçütler sayfa şartları (`requirements.ts`) ve Kurulum'la (`steps.ts`) aynıdır.
 */
import type { IndexingStatus } from "@/api/types";
import { gsc } from "@/features/setup/steps";
import type { Purpose } from "@/lib/workspace";
import { type Inputs, NOT_READ, type ReqKey, type ReqState, reqState, type Source, stuckProject } from "./requirements";

export type FirstStepKey = "project" | "crawl" | "search" | "rules" | "store";

export interface FirstStepInputs extends Pick<Inputs, "projects" | "setup" | "apps" | "storeAccounts"> {
  indexing: Source<IndexingStatus>;
}

export interface FirstStep {
  key: FirstStepKey;
  state: ReqState;
  /** Kullanıcının tamamlayacağı şart: adresi olmayan projede tarama adımı site adresine götürür. */
  target: ReqKey;
  project?: { id: number; name: string };
  /** Proje eklenmeden yapılamaz. */
  blocked: boolean;
  /** Yarım kalan bağlantının ölçülmüş açıklaması (ör. hesap bağlı, eşleşen site yok). */
  detail?: string;
}

const SITE: readonly FirstStepKey[] = ["project", "crawl", "search", "rules"];
const STEPS: Record<Purpose, readonly FirstStepKey[]> = {
  site: SITE,
  blog: SITE,
  hepsi: SITE, // mağaza hesabı istenmez: uygulaması olmayan listeyi hiç bitiremezdi
  mobil: ["store"],
  gelistirme: ["project", "crawl", "rules"],
};
const ORDER: readonly FirstStepKey[] = [...SITE, "store"];

/** Amaca göre adımlar; seçim yoksa site adımları. */
export function stepKeys(purposes: readonly Purpose[]): FirstStepKey[] {
  const chosen: readonly Purpose[] = purposes.length ? purposes : ["site"];
  const wanted = new Set(chosen.flatMap((p) => STEPS[p]));
  return ORDER.filter((k) => wanted.has(k));
}

/** Kurulum'un Search Console adımıyla aynı ölçüt: hesap bağlı ve en az bir site eşleşmiş. */
function search(src: FirstStepInputs["indexing"]): Pick<FirstStep, "state" | "detail"> {
  if (src.state !== "ok") return { state: src.state === "unavailable" ? "unknown" : src.state };
  const { state, detail } = gsc({ indexing: src.data });
  return state === "done" ? { state: "ok" } : { state: "missing", detail: state === "partial" ? detail : undefined };
}

export function firstSteps(purposes: readonly Purpose[], i: FirstStepInputs): FirstStep[] {
  const all: Inputs = { ...NOT_READ, projects: i.projects, setup: i.setup, apps: i.apps, storeAccounts: i.storeAccounts };
  const hasProject = reqState("project", all) === "ok";
  return stepKeys(purposes).map((key): FirstStep => {
    if (key === "search") return { key, target: key, blocked: false, ...search(i.indexing) };
    const state = reqState(key, all);
    const project = key === "crawl" && state !== "ok" ? stuckProject("crawl", i) : undefined;
    const target = key === "crawl" && state === "missing" && project ? "domain" : key;
    return { key, state, target, project, blocked: (key === "crawl" || key === "rules") && state === "missing" && !hasProject };
  });
}

/** Sıradaki adım: kullanıcının şimdi yapabileceği ilk eksik. Beklenen ya da ölçülemeyen adım sıradaki değildir. */
export const nextFirstStep = (steps: readonly FirstStep[]): FirstStep | undefined =>
  steps.find((s) => !s.blocked && (s.state === "missing" || s.state === "failed"));

export const allDone = (steps: readonly FirstStep[]): boolean => steps.every((s) => s.state === "ok");

/** Menüdeki "Kurulumu bitirin": listeyle aynı adımlar. Kullanıcının yapabileceği adım varsa "missing", hepsi tamam
 * ölçüldüyse "done", yoksa (ölçülemiyor ya da yalnız tarama bekleniyor) bilinmiyor. */
export function setupState(steps: readonly FirstStep[]): "done" | "missing" | "unknown" {
  if (nextFirstStep(steps)) return "missing";
  return allDone(steps) ? "done" : "unknown";
}
