// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Giriş bilgisi: masaüstü (yerel) kipte kullanıcı yoktur; sunucu kipinde oturumdaki kullanıcı ve rolü. */
import { createContext, useContext } from "react";
import type { AuthStatus, Me } from "@/api/types";

export interface AuthInfo {
  /** Sunucuya bağlı mı (giriş + 2FA gereken kip). */
  server: boolean;
  me: Me | null;
  status: AuthStatus | null;
}

export const AuthContext = createContext<AuthInfo>({ server: false, me: null, status: null });

export const useAuth = () => useContext(AuthContext);

/** Değiştirme yetkisi: yerelde her zaman; sunucuda izleyici dışındaki roller (sunucu yine de denetler). */
export const canEdit = (a: AuthInfo) => !a.server || (a.me !== null && a.me.role !== "viewer");

export const isAdmin = (a: AuthInfo) => !a.server || a.me?.role === "admin";

/** Arayüzde düğme gösterme kararı tek yerden: izleyici değiştirme düğmesi görmez, düzenleyici yönetici işlerini
 *  görmez. Sunucu her isteği yine denetler (bu yalnız görünüm). */
export function useCan() {
  const a = useAuth();
  return { edit: canEdit(a), admin: isAdmin(a), server: a.server, meId: a.me?.id ?? null };
}
