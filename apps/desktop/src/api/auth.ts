// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sunucu kipi kancaları: giriş durumu, oturumlar (cihazlar), kullanıcılar, yerel ajanlar. */
import { useQuery } from "@tanstack/react-query";
import type { CoreEndpoint } from "@/bridge/shell";
import { ApiError, apiAt, get } from "./client";
import { useCore } from "./core";
import type { AgentClientStatus, AgentRow, AuthStatus, Me, SessionRow, UserRow } from "./types";

/** Bağlantı hatası sürerken yeniden deneme aralığı: çekirdek kısa süre meşgulse kullanıcı hata ekranında kalmaz. */
const RETRY_WHILE_ERROR = 5_000;

export const useAuthStatus = () =>
  useQuery({
    queryKey: ["authStatus"],
    queryFn: ({ signal }) => get<AuthStatus>("/api/auth/status", signal),
    enabled: useCore().core.state === "ready",
    retry: 1,
    staleTime: 60_000,
    refetchInterval: (q) => (q.state.status === "error" ? RETRY_WHILE_ERROR : false),
  });

export const useMe = (enabled: boolean) =>
  useQuery({
    queryKey: ["me"],
    queryFn: ({ signal }) => get<Me>("/api/auth/me", signal),
    enabled,
    retry: false,
    staleTime: 30_000,
    // 401 (oturum yok/bitti) yeniden denenmez, giriş ekranı gösterilir; bağlantı hatası denenir.
    refetchInterval: (q) =>
      q.state.status === "error" && !(q.state.error instanceof ApiError && q.state.error.status === 401) ? RETRY_WHILE_ERROR : false,
  });

function useAuthed() {
  const { core, authed } = useCore();
  return core.state === "ready" && authed;
}

export const useMySessions = (enabled = true) =>
  useQuery({ queryKey: ["mySessions"], queryFn: ({ signal }) => get<SessionRow[]>("/api/auth/sessions", signal), enabled: useAuthed() && enabled });

export const useUsers = (enabled = true) =>
  useQuery({ queryKey: ["users"], queryFn: ({ signal }) => get<UserRow[]>("/api/users", signal), enabled: useAuthed() && enabled });

export const useUserSessions = (userId: number | null) =>
  useQuery({
    queryKey: ["users", userId, "sessions"],
    queryFn: ({ signal }) => get<SessionRow[]>(`/api/users/${userId}/sessions`, signal),
    enabled: useAuthed() && userId !== null,
  });

export const useAgents = (enabled = true) =>
  useQuery({ queryKey: ["agents"], queryFn: ({ signal }) => get<AgentRow[]>("/api/agents/list", signal), enabled: useAuthed() && enabled, refetchInterval: 30_000 });

/** Bu bilgisayardaki yerel ajanın durumu (yerel çekirdekten; uzak sunucuya bağlıyken de). */
export const useAgentClient = (local: CoreEndpoint | null) =>
  useQuery({
    queryKey: ["agentClient", local?.baseUrl ?? null],
    queryFn: () => apiAt<AgentClientStatus>(local as CoreEndpoint, "/api/agent-client"),
    enabled: local !== null,
    refetchInterval: 5_000, // yerel çağrı: ajan sinyali ve iş sayısı canlı görünsün
  });
