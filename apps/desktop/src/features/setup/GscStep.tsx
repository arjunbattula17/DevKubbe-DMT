// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum > Google Search Console: kullanıcı kendi Google hesabını (OAuth istemcisiyle) ve/veya Chrome'unu bağlar.
 * Bağlantı kartları İndeksleme > Bağlantılar'daki aynı kartlardır; burada yalnız adım adım yönlendirme eklenir. */
import { useCore } from "@/api/core";
import { useIndexingStatus } from "@/api/hooks";
import type { SetupStatus } from "@/api/types";
import { Button, ErrorNote } from "@/components/ui";
import { ChromeCard, GoogleCard, SyncCard } from "@/features/indexing/ConnectionsTab";
import { tr } from "@/i18n/tr";

const s = tr.setup.gsc;
const CLOUD_URL = "https://console.cloud.google.com/apis/credentials";

export function GscStep({ status }: { status: SetupStatus | undefined }) {
  const { bridge } = useCore();
  const indexing = useIndexingStatus();
  const st = indexing.data;
  const first = status?.projects[0]?.id ?? null;
  return (
    <>
      <p className="text-sm">{s.intro}</p>
      {status && status.projects.length === 0 && <p className="text-sm text-muted">{s.needProject}</p>}
      <div>
        <h3 className="mb-1 text-sm font-semibold">{s.apiTitle}</h3>
        <ol className="list-decimal space-y-1 pl-5 text-sm text-muted">
          {s.apiSteps.map((step) => <li key={step}>{step}</li>)}
        </ol>
        <div className="mt-2">
          <Button size="sm" onClick={() => void bridge?.openUrl(CLOUD_URL)}>{s.openCloud}</Button>
        </div>
      </div>
      <ErrorNote error={indexing.error} />
      {st && (
        <div className="grid gap-4 lg:grid-cols-2">
          <GoogleCard st={st} />
          <SyncCard st={st} projectId={first} />
        </div>
      )}
      <div>
        <h3 className="mb-1 text-sm font-semibold">{s.chromeTitle}</h3>
        <p className="mb-2 text-sm text-muted">{s.chromeBody}</p>
        {st && <ChromeCard st={st} />}
      </div>
    </>
  );
}
