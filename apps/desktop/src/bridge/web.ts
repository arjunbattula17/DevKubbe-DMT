// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Tarayıcı köprüsü:
 * - Geliştirme (scripts/dev-web.ps1): çekirdek adresi ve belirteç Vite ortam değişkenlerinden gelir.
 * - Sunucunun sunduğu web arayüzü: aynı köken; oturum HttpOnly çerezde (belirteç JavaScript'e hiç gelmez).
 */
import type { CoreState, ShellBridge } from "./shell";

export const webBridge: ShellBridge = {
  kind: "web",
  core(onChange: (s: CoreState) => void) {
    const baseUrl = import.meta.env.VITE_PCC_API as string | undefined;
    const token = import.meta.env.VITE_PCC_TOKEN as string | undefined;
    if (baseUrl && token) {
      onChange({ state: "ready", endpoint: { baseUrl, token, kind: "local" }, version: null });
    } else {
      onChange({ state: "ready", endpoint: { baseUrl: "", token: null, kind: "web" }, version: null });
    }
    return () => undefined;
  },
  localCore: null,
  connection: {
    supported: false,
    async get() {
      return { mode: "remote", server_url: window.location.origin };
    },
    async set(c) {
      return c;
    },
  },
  session: {
    async save() {
      /* tarayıcıda oturum HttpOnly çerezdedir */
    },
    async clear() {
      /* çıkışta sunucu çerezi siler */
    },
  },
  updates: {
    supported: false,
    async install() {
      /* yalnızca masaüstünde */
    },
    async checkPublic() {
      return null;
    },
  },
  async restartCore() {
    window.location.reload();
  },
  async notify(title: string, body?: string) {
    if ("Notification" in window && Notification.permission === "granted") new Notification(title, { body });
  },
  async openPath() {
    /* tarayıcıda klasör açılamaz */
  },
  async openUrl(url: string) {
    window.open(url, "_blank", "noopener");
  },
  autostart: {
    supported: false,
    async isEnabled() {
      return false;
    },
    async set() {
      /* yalnızca masaüstünde */
    },
  },
  // Masaüstü widget'ı yalnızca masaüstünde; tarayıcıda widget sayfası bağlantıları aynı sekmede açar.
  widget: {
    supported: false,
    async openMain() {
      /* yalnızca masaüstünde */
    },
    async hide() {
      /* yalnızca masaüstünde */
    },
    async placement() {
      return "normal";
    },
    async setPlacement() {
      /* yalnızca masaüstünde */
    },
    onPlacement() {
      return () => undefined;
    },
  },
};
