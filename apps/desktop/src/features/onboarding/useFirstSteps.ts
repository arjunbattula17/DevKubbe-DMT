// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** "İlk adımlarınız" listesinin, ilk tarama bilgisinin ve menüdeki Kurulum öğesinin verisi. Kurulumu bitmiş kullanıcıda
 * bir kez ölçülür, sonra ek istek atılmaz. */
import { useEffect } from "react";
import { useIndexingStatus, useProjects, useSetupStatus } from "@/api/hooks";
import { useCan } from "@/features/auth/context";
import { useScopeKey } from "@/features/auth/scope";
import { markPageOpen, setFirstSteps, setSetupDone, useWorkspaceValue, wasPageOpen } from "@/lib/workspace";
import { allDone, type FirstStep, type FirstStepInputs, firstSteps, setupState, stepKeys } from "./firstSteps";
import { NOT_READ, reqState, type ReqState } from "./requirements";
import { toSource, useStoreSources } from "./useRequirements";

function useStepInputs(enabled: boolean, store: boolean): FirstStepInputs {
  return {
    projects: toSource(useProjects()),
    setup: toSource(useSetupStatus(enabled)),
    indexing: toSource(useIndexingStatus(enabled)),
    ...useStoreSources(enabled && store),
  };
}

export interface FirstStepsView {
  steps: FirstStep[];
  /** Ana sayfada çizilir mi. */
  visible: boolean;
}

/** Liste yalnız başlatılmışsa ya da proje listesi gerçekten boşsa çizilir; projesi olan mevcut kullanıcıda kendiliğinden
 * çıkmaz. `always`: Kurulum sayfası, liste kapalıyken de adımları ölçer. */
export function useFirstSteps(always = false): FirstStepsView {
  const can = useCan();
  const record = useWorkspaceValue("firstSteps");
  const purposes = useWorkspaceValue("purposes");
  const empty = useProjects().data?.length === 0;
  const active = record === "acik" || (record === "" && empty);
  const steps = firstSteps(purposes, useStepInputs(active || always, stepKeys(purposes).includes("store")));
  const finished = allDone(steps);
  useEffect(() => {
    if (!active) return;
    if (finished) setFirstSteps("bitti");
    // Proje eklenince de liste sürsün. Üyenin projesini yönetici ekler: onda liste yalnız projesi yokken görünür.
    else if (record === "" && can.admin) setFirstSteps("acik");
  }, [active, finished, record, can.admin]);
  return { steps, visible: active && !finished };
}

const SCANNED = "ilk-tarama";

/** İlk tarama bitti mi. Bir kez bitmiş ölçüldüyse yeniden sorulmaz; ölçülemezse "unknown". Proje yoksa "missing". */
export function useFirstScan(): ReqState {
  const scope = useScopeKey();
  const projects = toSource(useProjects());
  const none = projects.state === "ok" && projects.data.length === 0;
  const known = !none && wasPageOpen(scope, SCANNED);
  const setup = toSource(useSetupStatus(projects.state === "ok" && !none && !known));
  const measured = reqState("crawl", { ...NOT_READ, setup });
  const state = none ? "missing" : known ? "ok" : projects.state === "ok" ? measured : projects.state === "unavailable" ? "unknown" : projects.state;
  useEffect(() => {
    if (state === "ok" || none) markPageOpen(scope, SCANNED, !none);
  }, [scope, state, none]);
  return state;
}

/** Seçilen amacın adımlarından yapılacak kaldıysa true: Kurulum menünün başında da durur. Bitmiş ya da ölçülememişse
 * menü değişmez. Yalnız ilk kullanım akışından geçen kişide: projesi zaten olan mevcut kullanıcıda hiç ölçülmez. */
export function useSetupPending(): boolean {
  const { admin } = useCan();
  const recorded = useWorkspaceValue("setupDone");
  const record = useWorkspaceValue("firstSteps");
  const purposes = useWorkspaceValue("purposes");
  const empty = useProjects().data?.length === 0;
  const keys = stepKeys(purposes);
  const done = recorded && !(empty && keys.includes("project"));
  const measure = admin && !done && (record !== "" || empty);
  const state = setupState(firstSteps(purposes, useStepInputs(measure, keys.includes("store"))));
  useEffect(() => {
    // Akış burada da başlar: ana sayfaya uğramadan proje ekleyen yeni kullanıcı mevcut kullanıcı sayılmasın.
    if (admin && record === "" && empty) setFirstSteps("acik");
  }, [admin, record, empty]);
  useEffect(() => {
    if (measure && state !== "unknown") setSetupDone(state === "done");
  }, [measure, state]);
  return measure && state === "missing";
}
