// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum > DevKubbe sunucusu (ekip için, isteğe bağlı): kendi DevKubbe sunucusuna bağlanma. Sunucu olmadan
 * DevKubbe tek başına çalışır; bu başlık atlanabilir. */
import { useCore } from "@/api/core";
import { ConnectionCard } from "@/features/system/ServerCards";
import { tr } from "@/i18n/tr";

const s = tr.setup.server;

export function ServerStep() {
  const { bridge } = useCore();
  return (
    <>
      <p className="text-sm">{s.intro}</p>
      <p className="text-xs text-muted">{s.guide}</p>
      {bridge?.connection.supported ? <ConnectionCard /> : <p className="text-sm text-muted">{s.webOnly}</p>}
    </>
  );
}
