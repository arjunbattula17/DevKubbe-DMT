// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Dizin (Faz 33): sitemap'ler, Search Console/motor dizin kartları ve sitemap gönderme formu
 * eski SiteDetail.tsx/SiteIndex.tsx/SiteTools.tsx'ten taşındı. Sıra (Faz 40): nedenler (+ son tıklamalar) → Claude
 * düzeltmeleri → Son işlemler → sitemap'ler → dizin kartları → sitemap gönderme formu. */
import { useState } from "react";
import {
  useGscDecideSitemapSubmission,
  useGscRequestSitemapSubmission,
  useGscRetrySitemapSubmission,
  useGscSitemapSubmissions,
} from "@/api/hooks";
import type { TrafficSiteDetail, TrafficSitemapRow } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { once, sayi, tarihSaat } from "@/lib/format";
import { ENGINES, EngineLabel, ExternalText, isWebUrl, t } from "../shared";
import { EngineIndexCard, GoogleIndexCard } from "../SiteIndex";
import { IndexReasons } from "./IndexReasons";
import { RecentActivity } from "./RecentActivity";

type Detail = Extract<TrafficSiteDetail, { empty: false }>;
const st = tr.searchConsole;

function SitemapStatus({ r }: { r: TrafficSitemapRow }) {
  const s = t.sitemaps.status;
  if (r.class === "stale") return <Badge tone="warn">{s.stale}</Badge>;
  if (r.class === "duplicate") return <Badge tone="warn">{s.duplicate}</Badge>;
  if (r.errors) return <Badge tone="critical">{s.errors}</Badge>;
  if (r.pending) return <Badge tone="warn">{s.pending}</Badge>;
  if (r.warnings) return <Badge tone="warn">{s.warnings}</Badge>;
  return <Badge tone="ok">{s.ok}</Badge>;
}

function SitemapsCard({ rows, multi }: { rows: TrafficSitemapRow[]; multi: boolean }) {
  const s = t.sitemaps;
  const c = s.columns;
  const first = multi ? 5 : 4;
  return (
    <Card title={s.title}>
      {rows.length === 0 ? (
        <p className="text-sm text-muted">{s.empty}</p>
      ) : (
        <Table head={[...(multi ? [c.engine] : []), c.path, c.status, c.downloaded, c.submitted, c.urls, c.errors, c.warnings]} numeric={[first, first + 1, first + 2]}>
          {rows.map((r) => (
            <tr key={r.id}>
              {multi && <Td><EngineLabel engine={r.engine} /></Td>}
              <Td className="max-w-md break-all">{isWebUrl(r.path) ? <ExternalText href={r.path}>{r.path}</ExternalText> : r.path}</Td>
              <Td><SitemapStatus r={r} /></Td>
              <Td className="whitespace-nowrap">{r.last_downloaded ? s.downloaded(tarihSaat(r.last_downloaded), once(r.last_downloaded)) : tr.common.dash}</Td>
              <Td className="whitespace-nowrap">{tarihSaat(r.last_submitted)}</Td>
              <Td className="tabular text-right">{sayi(r.url_count)}</Td>
              <Td className="tabular text-right">{sayi(r.errors)}</Td>
              <Td className="tabular text-right">{sayi(r.warnings)}</Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

function SitemapSubmitCard({ projectId }: { projectId: number }) {
  const [url, setUrl] = useState("");
  const list = useGscSitemapSubmissions(projectId);
  const request = useGscRequestSitemapSubmission(projectId);
  const decide = useGscDecideSitemapSubmission(projectId);
  const retry = useGscRetrySitemapSubmission(projectId);
  const decidingId = decide.isPending ? decide.variables?.id : undefined;
  return (
    <Card title={st.sitemap.title}>
      <div className="mb-3 flex gap-2">
        <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder={st.sitemap.placeholder} aria-label={st.sitemap.columns.url} className="flex-1" />
        <Button disabled={!url} busy={request.isPending} onClick={() => request.mutate(url, { onSuccess: () => setUrl("") })}>
          {st.sitemap.request}
        </Button>
      </div>
      <ErrorNote error={request.error ?? decide.error ?? retry.error} />
      {list.isLoading ? (
        <Spinner />
      ) : !list.data || list.data.length === 0 ? (
        <EmptyState title={st.sitemap.empty} />
      ) : (
        <Table head={[st.sitemap.columns.url, st.sitemap.columns.status, "", ""]}>
          {list.data.map((s) => (
            <tr key={s.id}>
              <Td className="min-w-[16rem] break-all font-mono text-xs">{s.sitemap_url}</Td>
              <Td>
                <Badge tone={s.status === "submitted" ? "ok" : s.error_tr ? "warn" : "neutral"}>{s.status_tr}</Badge>
                {s.error_tr && <p className="mt-1 text-xs text-bad">{s.error_tr}</p>}
              </Td>
              <Td>
                {s.status === "pending_approval" && (
                  <div className="flex gap-1.5">
                    <Button size="sm" busy={decidingId === s.id && decide.variables?.approve === true} disabled={decidingId === s.id}
                      onClick={() => decide.mutate({ id: s.id, approve: true })}>{st.sitemap.approve}</Button>
                    <Button size="sm" variant="ghost" busy={decidingId === s.id && decide.variables?.approve === false} disabled={decidingId === s.id}
                      onClick={() => decide.mutate({ id: s.id, approve: false })}>{st.sitemap.reject}</Button>
                  </div>
                )}
              </Td>
              <Td>
                {s.status === "approved" && (
                  <Button size="sm" busy={retry.isPending && retry.variables === s.id} onClick={() => retry.mutate(s.id)}>{st.sitemap.retry}</Button>
                )}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      <p className="mt-2 text-xs text-muted">{st.sitemap.note}</p>
    </Card>
  );
}

export function IndexSection({ projectId, d }: { projectId: number; d: Detail }) {
  const engines = ENGINES.filter((e) => d.site_ids[e]);
  const multi = engines.length > 1;
  const account = d.account_no ?? d.google_account;
  return (
    <div className="space-y-5">
      {d.property && <IndexReasons projectId={projectId} />}
      {d.property && <RecentActivity projectId={projectId} />}
      <SitemapsCard rows={d.sitemaps} multi={multi} />
      {d.index && d.property && (
        <GoogleIndexCard
          index={d.index}
          sitePages={d.summary.site_pages}
          property={d.property}
          account={account}
          reportError={d.summary.engines.google?.last_error ?? null}
        />
      )}
      {engines
        .filter((e) => e !== "google")
        .flatMap((e) => {
          const id = d.site_ids[e];
          const r = d.engine_index[e];
          return id && r ? [<EngineIndexCard key={e} engine={e} report={r} site={id} />] : [];
        })}
      {d.property && <SitemapSubmitCard projectId={projectId} />}
    </div>
  );
}
