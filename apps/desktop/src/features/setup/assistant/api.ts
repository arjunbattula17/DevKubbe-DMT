// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yapay zekâ ile kurulumun sorguları (`/api/setup/assistant`). Sayfadan çıkıp dönünce kaybolmaması gerekenler
 * (yapıştırılan metin, denetlenen plan, sonuç) sorgu önbelleğinde durur; diske ve loga yazılmaz. */
import { skipToken, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { get, post } from "@/api/client";
import { useAction, useReady } from "@/api/hooks";
import type { SetupApplyResult, SetupAssistantSession, SetupAssistantStatus, SetupPlanView } from "@/api/types";
import { LANG } from "@/i18n/lang";
import { choosePurposes } from "@/navLayout";

const API = "/api/setup/assistant";
const STATUS = ["setup", "assistant"];
const DRAFT = ["setup", "assistant-draft"];

/** Plan dosyası bu aralıkla yoklanır; yalnız oturum çalışırken ve sekme görünürken. */
export const PLAN_POLL_MS = 3000;
/** Çekirdeğin plan metni sınırı (setup_assistant.MAX_PLAN_CHARS). */
export const MAX_PLAN_CHARS = 64_000;

/** `menuKept`: menü elle düzenlendiği için yeni amaca göre değişmedi. */
export type Applied = SetupApplyResult & { menuKept: boolean };

export interface AssistantDraft {
  text: string;
  /** `text`in denetlenmiş hâli; metin değişince silinir. */
  checked: SetupPlanView | null;
  result: Applied | null;
}

const EMPTY: AssistantDraft = { text: "", checked: null, result: null };

export function useAssistantDraft() {
  const qc = useQueryClient();
  const { data = EMPTY } = useQuery<AssistantDraft>({ queryKey: DRAFT, queryFn: skipToken, staleTime: Infinity, gcTime: Infinity });
  const set = useCallback(
    (change: Partial<AssistantDraft>) => qc.setQueryData<AssistantDraft>(DRAFT, (old) => ({ ...(old ?? EMPTY), ...change })),
    [qc],
  );
  return [data, set] as const;
}

export const useSetupAssistant = () =>
  useQuery({ queryKey: STATUS, queryFn: ({ signal }) => get<SetupAssistantStatus>(API, signal), enabled: useReady() });

export const useAssistantPrompt = (enabled: boolean) =>
  useQuery({
    queryKey: ["setup", "assistant-prompt", LANG],
    queryFn: ({ signal }) => get<{ lang: string; text: string }>(`${API}/prompt?lang=${LANG}`, signal),
    enabled: useReady() && enabled,
  });

/** Yardımcının yazdığı plan dosyası. Anahtar oturumu içerir: yeni sohbette önceki plan görünmez. */
export const useAssistantPlan = (session: string | null, enabled: boolean, running: boolean) =>
  useQuery({
    queryKey: ["setup", "assistant-plan", session],
    queryFn: ({ signal }) => get<SetupPlanView>(`${API}/plan`, signal),
    enabled: useReady() && enabled && session !== null,
    refetchInterval: running ? PLAN_POLL_MS : false,
    refetchIntervalInBackground: false,
  });

interface Started { session: SetupAssistantSession; reused: boolean; first_message: string; first_message_sent: boolean }

export function useStartAssistant() {
  const qc = useQueryClient();
  return useAction(async (tool: string) => {
    const r = await post<Started>(`${API}/sessions`, { tool, lang: LANG });
    qc.setQueryData<SetupAssistantStatus>(STATUS, (old) => (old ? { ...old, session: r.session } : old));
    return r;
  }, [["setup", "assistant"], ["terminal"]], { silent: true });
}

export const useCheckPlan = () =>
  useAction((text: string) => post<SetupPlanView>(`${API}/plan/check`, { text }), [], { silent: true });

export type ApplyBody = { source: "file"; digest: string } | { source: "text"; digest: string; text: string };

/** Amaç ve sonuç işlemin içinde yazılır: kullanıcı beklerken sayfadan çıksa da ikisi de kaybolmaz. */
export function useApplyPlan() {
  const qc = useQueryClient();
  return useAction(async (body: ApplyBody) => {
    const r = await post<SetupApplyResult>(`${API}/apply`, body);
    const applied: Applied = { ...r, menuKept: r.purposes.length > 0 && !choosePurposes(r.purposes) };
    qc.setQueryData<AssistantDraft>(DRAFT, (old) => ({ ...(old ?? EMPTY), result: applied }));
    return applied;
  }, [["setup"], ["projects"], ["jobs"], ["dashboard"]], { silent: true });
}
