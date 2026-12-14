// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * ShellBridge — arayüzün çalıştığı ortama (masaüstü kabuğu / tarayıcı) bağımlılığı tek noktada.
 * Bağlantı türleri:
 *  - local : masaüstündeki yerel çekirdek (127.0.0.1, açılış başına belirteç, giriş yok)
 *  - remote: masaüstünden merkezi PCC sunucusu (giriş + 2FA; oturum belirteci Windows Kimlik Bilgisi Yöneticisi'nde)
 *  - web   : sunucunun sunduğu web arayüzü (aynı köken; oturum HttpOnly çerezde, belirteç arayüze hiç gelmez)
 */

export type EndpointKind = "local" | "remote" | "web";

/** Kabuğun herkese açık kaynakta bulduğu yeni sürüm (src-tauri update.rs `PublicUpdate`). */
export interface PublicUpdate {
  version: string;
  notes: string | null;
  pub_date: string | null;
  signature: string;
}

export interface CoreEndpoint {
  /** "" = aynı köken (sunucunun sunduğu web arayüzü). */
  baseUrl: string;
  /** Bearer belirteci; null = çerezle oturum (web) ya da henüz giriş yapılmamış (remote). */
  token: string | null;
  kind: EndpointKind;
}

export type CoreState =
  | { state: "starting" }
  | { state: "ready"; endpoint: CoreEndpoint; version: string | null }
  | { state: "error"; message: string };

export interface Connection {
  mode: "local" | "remote";
  server_url: string | null;
}

/** Masaüstü widget'ının konumu (gsc-panel'deki gibi): masaüstünde (pencerelerin arkasında), normal, her zaman üstte. */
export type WidgetPlacement = "masaustu" | "normal" | "ustte";

export interface ShellBridge {
  kind: "tauri" | "web";
  /** Arayüzün bağlandığı çekirdek (yerel çekirdek ya da uzak sunucu); durum değişikliklerini bildirir. */
  core(onChange: (s: CoreState) => void): () => void;
  /** Masaüstünde her zaman çalışan yerel çekirdek (uzak sunucuya bağlıyken yerel ajanı ayarlamak için). */
  localCore: ((onChange: (s: CoreState) => void) => () => void) | null;
  connection: {
    supported: boolean;
    get(): Promise<Connection>;
    set(c: Connection): Promise<Connection>;
  };
  /** Uzak sunucu oturum belirteci (yalnızca masaüstü; Windows Kimlik Bilgisi Yöneticisi). */
  session: {
    save(serverUrl: string, token: string): Promise<void>;
    clear(serverUrl: string): Promise<void>;
  };
  /** Uygulama içi güncelleme (Faz 52): kabuk sunucudan imzalı paketi indirip doğrular ve kurar (src-tauri update.rs). */
  updates: {
    supported: boolean;
    /** Kurulumu başlatır; başarılı olursa uygulama kapanır, kurucu bitince yeniden açılır (dönüş olmaz). */
    install(): Promise<void>;
    /** Herkese açık kaynaktaki (GitHub Releases ya da güncelleme sunucusu) daha yeni sürüm; yoksa null. Kabuk okur
     * (GitHub yönlendirmesi CORS başlığı taşımaz). */
    checkPublic(): Promise<PublicUpdate | null>;
  };
  restartCore(): Promise<void>;
  notify(title: string, body?: string): Promise<void>;
  openPath(path: string): Promise<void>;
  openUrl(url: string): Promise<void>;
  autostart: {
    supported: boolean;
    isEnabled(): Promise<boolean>;
    set(enabled: boolean): Promise<void>;
  };
  /** Masaüstü widget'ı (Faz 31): ana pencereden ayrı, çerçevesiz küçük pencere (bkz. WidgetPage, src-tauri widget.rs). */
  widget: {
    supported: boolean;
    /** Ana pencereyi öne getirir; `path` verilirse o sayfayı açar. Widget yerinde kalır. */
    openMain(path?: string): Promise<void>;
    hide(): Promise<void>;
    placement(): Promise<WidgetPlacement>;
    setPlacement(placement: WidgetPlacement): Promise<void>;
    /** Konum başka yerden (tepsi menüsü) değişince haber verir; dinlemeyi bırakan işlevi döner. */
    onPlacement(cb: (placement: WidgetPlacement) => void): () => void;
  };
}

export function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

let bridge: ShellBridge | null = null;

export async function getBridge(): Promise<ShellBridge> {
  if (bridge) return bridge;
  bridge = isTauri() ? (await import("./tauri")).tauriBridge : (await import("./web")).webBridge;
  return bridge;
}
