// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AlertOctagon } from "lucide-react";
import { useEffect, useState } from "react";
import { RouterProvider } from "react-router";
import { retryQuery } from "@/api/client";
import { CoreProvider, useCore } from "@/api/core";
import { isTauri } from "@/bridge/shell";
import { SyncLoader, SyncOverlay } from "@/components/SyncLoader";
import { Toaster } from "@/components/Toaster";
import { Button } from "@/components/ui";
import { AuthGate } from "@/features/auth/AuthGate";
import { tr } from "@/i18n/tr";
import { router } from "@/router";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: retryQuery, refetchOnWindowFocus: false, staleTime: 15000 },
  },
});

/** Çekirdek hazır olana kadar açılış ekranı; hata olursa yeniden başlatma seçeneği. */
function CoreGate() {
  const { core, bridge } = useCore();
  const [restarting, setRestarting] = useState(false);
  // Tepsi menüsünden ve widget'tan gelen yönlendirmeler (ör. "Sistem durumu"). Yalnız bu pencereye gönderilenler
  // dinlenir: ana pencereye giden yönlendirme widget penceresini kendi sayfasından çıkarmasın.
  useEffect(() => {
    if (!isTauri()) return;
    let off: (() => void) | undefined;
    void import("@tauri-apps/api/webviewWindow").then(({ getCurrentWebviewWindow }) =>
      getCurrentWebviewWindow()
        .listen<string>("navigate", (e) => void router.navigate(e.payload))
        .then((f) => {
          off = f;
        }),
    );
    return () => off?.();
  }, []);
  if (core.state === "ready") {
    return (
      <AuthGate>
        <RouterProvider router={router} />
      </AuthGate>
    );
  }
  return (
    <div className="hud-boot">
      <img src="/icon.png" alt="" className="size-14 rounded-2xl" />
      <div className="text-lg font-semibold">{tr.app.name}</div>
      {core.state === "starting" || restarting ? (
        // Faz 66: boş ekran + dönen simge yerine aktarım animasyonu.
        <SyncLoader size="screen" title={restarting ? tr.shell.restarting : tr.shell.connecting} hint={tr.shell.connectingHint} />
      ) : (
        <>
          <div className="flex items-center gap-2 text-sm text-red-300">
            <AlertOctagon className="size-4" />
            {tr.shell.failed}
          </div>
          <p className="max-w-md break-all font-mono text-xs text-side-muted">{core.message}</p>
          <p className="max-w-sm text-xs text-side-muted">{tr.shell.failedHint}</p>
          <Button
            variant="primary"
            onClick={async () => {
              setRestarting(true);
              await bridge?.restartCore();
              setRestarting(false);
            }}
          >
            {tr.shell.restart}
          </Button>
        </>
      )}
    </div>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <CoreProvider>
        <CoreGate />
        <Toaster />
        {/* Yalnız geliştirmede: ?yukleme ile bekleme katmanı denenir (üretim paketinde bu satır yoktur). */}
        {import.meta.env.DEV && new URLSearchParams(window.location.search).has("yukleme") && (
          <SyncOverlay open title={tr.sync.installTitle} hint={tr.shell.connectingHint} />
        )}
      </CoreProvider>
    </QueryClientProvider>
  );
}
