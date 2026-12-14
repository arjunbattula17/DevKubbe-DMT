// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum sayfasının başlıkları ve durum hesabı (Faz 83). Saf işlevler: durum yalnız ÖLÇÜLMÜŞ veriden çıkar; veri
 * yoksa "ölçülemedi" olur, asla "tamam" ya da "kurulmadı" varsayılmaz (kural 6). */
import type { Connection } from "@/bridge/shell";
import type { CoolifyServer, IndexingStatus, SetupStatus } from "@/api/types";
import { hostOf } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";

const d = tr.setup.detail;

export const STEP_KEYS = ["projects", "rules", "gsc", "hosting", "server", "tools", "updates"] as const;
export type StepKey = (typeof STEP_KEYS)[number];
export type StepState = "done" | "todo" | "partial" | "unknown";

/** Temel adımlar önce önerilir; kalanlar isteğe bağlıdır (sunucu, Coolify, araçlar). */
export const OPTIONAL_STEPS: ReadonlySet<StepKey> = new Set<StepKey>(["hosting", "server", "tools", "updates"]);

export interface StepInfo {
  key: StepKey;
  state: StepState;
  detail: string;
  optional: boolean;
}

export interface SetupInputs {
  status?: SetupStatus;
  indexing?: IndexingStatus;
  coolify?: { servers: CoolifyServer[]; apps: number };
  /** Kayıtlı hosting paneli (cPanel/WHM/Plesk/DirectAdmin) sayısı; liste okunamadıysa (yönetici değil) undefined. */
  hostingPanels?: number;
  /** Masaüstü kabuğunun bağlantı profili; tarayıcıda ya da okunamazsa undefined. */
  connection?: Connection | null;
  /** Güncelleme sunucusu adresi (update-source.json) tanımlı mı. */
  updateSource: boolean;
  updateOffer?: { newer: string | null; known: boolean };
  appVersion: string;
}

function projects(i: SetupInputs): Pick<StepInfo, "state" | "detail"> {
  const list = i.status?.projects;
  if (!list) return { state: "unknown", detail: tr.common.dash };
  if (list.length === 0) return { state: "todo", detail: d.projectsNone };
  const done = list.filter((p) => p.analysis === "done").length;
  // Sunucu kipinde klasör yoktur; projenin varlığı yeter. Masaüstünde tüm projelerin analizi bitmiş olmalı.
  const complete = !i.status?.desktop || done === list.length;
  return { state: complete ? "done" : "partial", detail: d.projectsAnalyzed(done, list.length) };
}

function rules(i: SetupInputs): Pick<StepInfo, "state" | "detail"> {
  if (!i.status) return { state: "unknown", detail: tr.common.dash };
  const n = i.status.rules.active_assignments;
  if (n > 0) return { state: "done", detail: d.rulesDone(n) };
  return { state: "todo", detail: i.status.projects.length === 0 ? d.rulesNoProject : d.rulesNone };
}

function gsc(i: SetupInputs): Pick<StepInfo, "state" | "detail"> {
  const ix = i.indexing;
  if (!ix) return { state: "unknown", detail: tr.common.dash };
  const mapped = ix.sites.filter((s) => s.engine === "google" && s.project_id !== null).length;
  if (ix.google.connected) {
    return mapped > 0
      ? { state: "done", detail: `${d.gscConnected(ix.google.email)} · ${d.gscSites(mapped)}` }
      : { state: "partial", detail: `${d.gscConnected(ix.google.email)} · ${d.gscNoSites}` };
  }
  if (ix.chrome.login) return { state: "partial", detail: d.gscChrome };
  return { state: "todo", detail: d.gscNone };
}

/** Hosting: Coolify sunucuları (son eşitleme ölçülür) ve kayıtlı hosting panelleri (bağlanırken denenir). */
function hosting(i: SetupInputs): Pick<StepInfo, "state" | "detail"> {
  const c = i.coolify;
  const panels = i.hostingPanels ?? 0;
  if (!c && i.hostingPanels === undefined) return { state: "unknown", detail: tr.common.dash };
  const enabled = (c?.servers ?? []).filter((s) => s.enabled);
  const healthy = enabled.filter((s) => s.last_ok_at && !s.last_error);
  if (enabled.length === 0 && panels === 0) return { state: c ? "todo" : "unknown", detail: c ? d.hostingNone : tr.common.dash };
  if (enabled.length > 0 && healthy.length === 0 && panels === 0) return { state: "partial", detail: d.coolifyError };
  if (enabled.length === 0) return { state: "done", detail: d.hostingPanels(panels) };
  return { state: "done", detail: panels > 0 ? d.hostingBoth(healthy.length, c?.apps ?? 0, panels) : d.coolifyOk(healthy.length, c?.apps ?? 0) };
}

function server(i: SetupInputs): Pick<StepInfo, "state" | "detail"> {
  const c = i.connection;
  if (c === undefined || c === null) return { state: "unknown", detail: tr.common.dash };
  if (c.mode === "remote" && c.server_url) return { state: "done", detail: d.serverRemote(hostOf(c.server_url)) };
  return { state: "todo", detail: d.serverNone };
}

/** Araçlar: yalnız kurulu olup olmadığı ölçülür. Git ve Claude temel araçlardır; Chrome/Ollama ek. */
function tools(i: SetupInputs): Pick<StepInfo, "state" | "detail"> {
  const t = i.status?.tools;
  if (!t || !t.git || !t.claude) return { state: "unknown", detail: tr.common.dash };
  const all = Object.values(t);
  const found = all.filter((x) => x.found).length;
  const core = t.git.found && t.claude.found;
  return { state: core ? "done" : found > 0 ? "partial" : "todo", detail: d.toolsFound(found, all.length) };
}

function updates(i: SetupInputs): Pick<StepInfo, "state" | "detail"> {
  if (!i.updateSource) return { state: "todo", detail: d.updatesNone };
  const o = i.updateOffer;
  if (!o || !o.known) return { state: "unknown", detail: d.updatesUnknown(i.appVersion) };
  return o.newer ? { state: "partial", detail: d.updatesNewer(o.newer) } : { state: "done", detail: d.updatesLatest(i.appVersion) };
}

const COMPUTE: Record<StepKey, (i: SetupInputs) => Pick<StepInfo, "state" | "detail">> = {
  projects, rules, gsc, hosting, server, tools, updates,
};

export function computeSteps(i: SetupInputs): StepInfo[] {
  return STEP_KEYS.map((key) => ({ key, optional: OPTIONAL_STEPS.has(key), ...COMPUTE[key](i) }));
}

/** Sıradaki adım: önce tamamlanmamış temel adım, yoksa tamamlanmamış isteğe bağlı adım. Ölçülemeyen adım "sıradaki"
 * sayılmaz (ne yapılacağı bilinmiyor). */
export function nextStep(steps: StepInfo[]): StepKey | null {
  const open = (s: StepInfo) => s.state === "todo" || s.state === "partial";
  return steps.find((s) => !s.optional && open(s))?.key ?? steps.find((s) => open(s))?.key ?? null;
}

export function doneCount(steps: StepInfo[]): number {
  return steps.filter((s) => s.state === "done").length;
}
