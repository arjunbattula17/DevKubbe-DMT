// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { useCore } from "@/api/core";
import { hostOf } from "./AuthGate";
import { useAuth } from "./context";

/** Bu bilgisayarda tutulan kişisel kayıtların kapsamı: yerelde boş, sunucuda "sunucu:kullanıcı" (bkz. lib/workspace.ts). */
export function useScopeKey(): string {
  const auth = useAuth();
  const { core } = useCore();
  const endpoint = core.state === "ready" ? core.endpoint : null;
  if (!auth.server || !endpoint) return "";
  return `${endpoint.kind === "web" ? window.location.host : hostOf(endpoint.baseUrl)}:${auth.me?.id ?? 0}`;
}
