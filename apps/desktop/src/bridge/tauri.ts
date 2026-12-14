// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Tauri kabuğu köprüsü. Yerel çekirdeğin belirteci yalnızca IPC ile gelir; URL'de ya da depolamada tutulmaz.
 * Uzak sunucu oturum belirteci kabukta Windows Kimlik Bilgisi Yöneticisi'nde saklanır (bellek dışında düz kopya yok).
 */
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWebviewWindow } from "@tauri-apps/api/webviewWindow";
import { disable, enable, isEnabled } from "@tauri-apps/plugin-autostart";
import { isPermissionGranted, requestPermission, sendNotification } from "@tauri-apps/plugin-notification";
import { openPath, openUrl } from "@tauri-apps/plugin-opener";
import type { Connection, CoreState, PublicUpdate, ShellBridge, WidgetPlacement } from "./shell";

interface CoreStatusPayload {
  state: "starting" | "ready" | "error" | "stopped";
  port?: number | null;
  token?: string | null;
  version?: string | null;
  message?: string | null;
}

function toState(p: CoreStatusPayload): CoreState {
  if (p.state === "ready" && p.port && p.token) {
    return {
      state: "ready",
      endpoint: { baseUrl: `http://127.0.0.1:${p.port}`, token: p.token, kind: "local" },
      version: p.version ?? null,
    };
  }
  if (p.state === "error" || p.state === "stopped") return { state: "error", message: p.message ?? "Çekirdek durdu" };
  return { state: "starting" };
}

/** Yerel çekirdeğin (sidecar) durumunu izler. */
function watchLocal(onChange: (s: CoreState) => void): () => void {
  let disposed = false;
  const unlisten = listen<CoreStatusPayload>("core-status", (e) => {
    if (!disposed) onChange(toState(e.payload));
  });
  void invoke<CoreStatusPayload>("core_status").then((p) => {
    if (!disposed) onChange(toState(p));
  });
  return () => {
    disposed = true;
    void unlisten.then((f) => f());
  };
}

export const tauriBridge: ShellBridge = {
  kind: "tauri",
  core(onChange) {
    let disposed = false;
    let off: () => void = () => undefined;
    void invoke<Connection>("connection_get").then(async (conn) => {
      if (disposed) return;
      if (conn.mode === "remote" && conn.server_url) {
        const serverUrl = conn.server_url;
        const token = await invoke<string | null>("session_get", { serverUrl }).catch(() => null);
        if (!disposed) onChange({ state: "ready", endpoint: { baseUrl: serverUrl, token, kind: "remote" }, version: null });
      } else {
        off = watchLocal(onChange);
      }
    });
    return () => {
      disposed = true;
      off();
    };
  },
  localCore: watchLocal,
  connection: {
    supported: true,
    get: () => invoke<Connection>("connection_get"),
    set: (c) => invoke<Connection>("connection_set", { mode: c.mode, serverUrl: c.server_url }),
  },
  session: {
    async save(serverUrl, token) {
      await invoke("session_set", { serverUrl, token });
    },
    async clear(serverUrl) {
      await invoke("session_clear", { serverUrl });
    },
  },
  updates: {
    supported: true,
    async install() {
      await invoke("update_install");
    },
    async checkPublic() {
      return await invoke<PublicUpdate | null>("update_public_check");
    },
  },
  async restartCore() {
    await invoke("restart_core");
  },
  async notify(title, body) {
    // Olay akışını widget penceresi de dinler; Windows bildirimi yalnız ana pencereden gider (iki kez gelmesin).
    if (getCurrentWebviewWindow().label !== "main") return;
    let granted = await isPermissionGranted();
    if (!granted) granted = (await requestPermission()) === "granted";
    if (granted) sendNotification({ title, body });
  },
  async openPath(path) {
    await openPath(path);
  },
  async openUrl(url) {
    await openUrl(url);
  },
  autostart: {
    supported: true,
    isEnabled,
    async set(on) {
      if (on) await enable();
      else await disable();
    },
  },
  widget: {
    supported: true,
    async openMain(path) {
      await invoke("open_main_window", { path: path ?? null });
    },
    async hide() {
      await invoke("widget_hide");
    },
    placement: () => invoke<WidgetPlacement>("widget_placement"),
    async setPlacement(placement) {
      await invoke("widget_set_placement", { placement });
    },
    onPlacement(cb) {
      const unlisten = getCurrentWebviewWindow().listen<WidgetPlacement>("widget-placement", (e) => cb(e.payload));
      return () => void unlisten.then((f) => f());
    },
  },
};
