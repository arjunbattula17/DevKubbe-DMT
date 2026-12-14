// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Security (yalnızca pasif): başlık/çerez/CORS/TLS/açıkta kalan dosya problama + repo taraması.
 * Aktif saldırı, kaba kuvvet veya yük testi yoktur. Repo bağımlılık/gizli anahtar taraması gerçek
 * proje klonu açılana kadar (REAL_CLONING_ENABLED=False) her zaman "kontrol edilmedi" gösterir. */
import { useRunSecurityScan, useSecurityHistory, useSecurityLatest } from "@/api/hooks";
import type { SecurityLatest } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { tarihSaat } from "@/lib/format";

const s = tr.security;

function Bool({ v, yes, no }: { v: boolean; yes: string; no: string }) {
  return <Badge tone={v ? "ok" : "neutral"}>{v ? yes : no}</Badge>;
}

function ScanBody({ scan }: { scan: SecurityLatest }) {
  const byHost = <T,>(rows: T[] | undefined, host: (r: T) => string) => {
    const map = new Map<string, T[]>();
    for (const r of rows ?? []) {
      const h = host(r);
      map.set(h, [...(map.get(h) ?? []), r]);
    }
    return map;
  };
  const headersByHost = byHost(scan.headers, (r) => r.host);
  const cookiesByHost = byHost(scan.cookies, (r) => r.host);
  return (
    <div className="space-y-4">
      {[...headersByHost.entries()].map(([host, rows]) => (
        <Card key={host} title={`${s.headersTitle} — ${host}`}>
          <Table head={[s.headerColumns.header, s.headerColumns.state]}>
            {rows.map((r) => (
              <tr key={r.header}>
                <Td className="text-xs">{s.headers[r.header] ?? r.header}</Td>
                <Td className="text-xs"><Bool v={r.present} yes={s.present} no={s.missing} /></Td>
              </tr>
            ))}
          </Table>
        </Card>
      ))}
      {[...cookiesByHost.entries()].map(([host, rows]) => (
        <Card key={host} title={`${s.cookiesTitle} — ${host}`}>
          {rows.length === 0 ? <EmptyState title={tr.common.none} /> : (
            <Table head={[s.cookieColumns.name, s.cookieColumns.secure, s.cookieColumns.httpOnly, s.cookieColumns.sameSite]}>
              {rows.map((r) => (
                <tr key={r.cookie_name}>
                  <Td className="font-mono text-xs">{r.cookie_name}</Td>
                  <Td><Bool v={r.secure} yes={s.present} no={s.missing} /></Td>
                  <Td><Bool v={r.http_only} yes={s.present} no={s.missing} /></Td>
                  <Td className="text-xs">{r.same_site ?? tr.common.dash}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      ))}
      <Card title={s.corsTitle}>
        <Table head={[s.hostColumns.host, s.hostColumns.state]}>
          {(scan.cors ?? []).map((r) => (
            <tr key={r.host}>
              <Td className="text-xs font-mono">{r.host}</Td>
              <Td><Bool v={r.reflected} yes={s.corsReflected} no={s.corsNotReflected} /></Td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title={s.tlsTitle}>
        <Table head={[s.tlsColumns.host, s.tlsColumns.expires, s.tlsColumns.remaining]}>
          {(scan.tls ?? []).map((r) => (
            <tr key={r.host}>
              <Td className="text-xs font-mono">{r.host}</Td>
              <Td className="text-xs">{r.reachable ? (r.not_after ? tarihSaat(r.not_after) : tr.common.dash) : <Badge tone="warn">{s.tlsUnreachable}</Badge>}</Td>
              <Td className="text-xs">{r.reachable && r.days_remaining !== null ? s.tlsDaysRemaining(r.days_remaining) : tr.common.dash}</Td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title={s.exposedTitle}>
        <Table head={[s.exposedColumns.path, s.exposedColumns.status, s.exposedColumns.state]}>
          {(scan.exposed ?? []).map((r) => (
            <tr key={`${r.host}${r.path}`}>
              <Td className="text-xs font-mono">{r.host}{r.path}</Td>
              <Td className="text-xs">{r.status}</Td>
              <Td><Bool v={r.exposed} yes={s.exposedFound} no={s.exposedNotFound} /></Td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title={s.repoTitle}>
        <p className="mb-2 text-xs text-muted">{s.repoNote}</p>
        {(scan.dependencies ?? []).map((d) => (
          <p key={d.ecosystem} className="text-sm">
            {d.ecosystem}{": "}{d.checked ? s.dependenciesChecked : s.dependenciesNotChecked}
            {!d.checked && d.reason_tr ? ` — ${d.reason_tr}` : ""}
          </p>
        ))}
        {(scan.secrets ?? []).length > 0 && <p className="mt-2 text-sm text-warn">{s.secretsFound(scan.secrets!.length)}</p>}
      </Card>
    </div>
  );
}

export function SecurityTab({ projectId }: { projectId: number }) {
  const latest = useSecurityLatest(projectId);
  const history = useSecurityHistory(projectId);
  const scan = useRunSecurityScan(projectId);
  return (
    <div className="space-y-4">
      <Card title={s.title} actions={<Button size="sm" busy={scan.isPending} onClick={() => scan.mutate(undefined)}>{s.scanNow}</Button>}>
        <p className="mb-2 text-sm text-muted">{s.intro}</p>
        {scan.isSuccess && <p className="mb-3 text-xs text-ok">{s.scanQueued}</p>}
        <ErrorNote error={latest.error ?? scan.error} />
        {latest.isLoading ? <Spinner /> : latest.error ? null : !latest.data?.available ? (
          <EmptyState title={s.noScan} />
        ) : null}
      </Card>
      {latest.data?.available && <ScanBody scan={latest.data} />}
      <Card title={s.historyTitle}>
        {history.isLoading ? <Spinner /> : history.error ? <ErrorNote error={history.error} /> : !history.data?.length ? <EmptyState title={s.noHistory} /> : (
          <Table head={[s.historyColumns.started, s.historyColumns.status]}>
            {history.data.map((h) => (
              <tr key={h.id}>
                <Td className="whitespace-nowrap text-xs">{tarihSaat(h.started_at)}</Td>
                <Td className="text-xs">{s.scanStatus[h.status] ?? h.status}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}
