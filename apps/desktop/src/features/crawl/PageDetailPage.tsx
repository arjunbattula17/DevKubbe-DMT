// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sayfa ayrıntısı: son anlamlı sürümün alanları, değişiklik geçmişi, saklanan sürümler, bağlantılar ve görseller. */
import { ArrowLeft, ExternalLink, RefreshCw } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link, useParams } from "react-router";
import { actions, useAction, usePageDetail, usePageIntelligence, usePageTypes, useSnapshotBlob } from "@/api/hooks";
import type { PageDetail, SnapshotFields } from "@/api/types";
import { useCore } from "@/api/core";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Page, PageHeader, Spinner, Table, Td } from "@/components/ui";
import { FindingSeverityBadge } from "@/features/findings/shared";
import { AddToQueueButton } from "@/features/queue/AddToQueueButton";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { bayt, sayi, tarihSaat } from "@/lib/format";
import { ChangeKindBadge, changeSummary, PageStateBadge } from "./shared";

const p = tr.crawl.page;

/** Çekirdek bağlantı listelerini 300'de keser (routes_crawl.page_detail). */
const LINK_LIMIT = 300;

/** Başlıktaki sayı ve kesilme durumu: gerçek toplam geldiyse o; eski çekirdekte (toplam yok) dolu liste "300+" olur. */
function linkCount(shown: number, total: number | undefined): { label: string; truncated: boolean } {
  if (total !== undefined) return { label: sayi(total), truncated: shown < total };
  const full = shown >= LINK_LIMIT;
  return { label: full ? p.atLeast(sayi(shown)) : sayi(shown), truncated: full };
}

function Row({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="grid gap-1 py-1.5 md:grid-cols-[180px_1fr]">
      <div className="text-xs text-muted">{label}</div>
      <div className="min-w-0 break-words text-sm">{children}</div>
    </div>
  );
}

/** Yapılandırılmış veri türleri tekrar sayısıyla (ör. Question ×5), ilk görülme sırasıyla. */
function schemaCounts(schema: NonNullable<SnapshotFields["schema"]>): [string, number][] {
  const counts = new Map<string, number>();
  for (const t of schema.flatMap((s) => s.types)) counts.set(t, (counts.get(t) ?? 0) + 1);
  return [...counts.entries()];
}

const orDash = (v: ReactNode) => (v === null || v === undefined || v === "" ? <span className="text-muted">{p.none}</span> : v);

function Fields({ f }: { f: SnapshotFields }) {
  const fn = tr.crawl.fieldNames;
  return (
    <div className="divide-y divide-line">
      <Row label={fn.title}>{orDash(f.title)}</Row>
      <Row label={fn.description}>{orDash(f.description)}</Row>
      <Row label={fn.canonical}>{orDash(f.canonical?.length ? <span className="break-all font-mono text-xs">{f.canonical.join(" · ")}</span> : null)}</Row>
      <Row label={fn.robots}>{orDash(f.robots)}</Row>
      {f.x_robots && <Row label={fn.x_robots}>{f.x_robots}</Row>}
      <Row label={fn.lang}>{orDash(f.lang)}</Row>
      <Row label={fn.h1}>{orDash(f.h1?.length ? f.h1.join(" · ") : null)}</Row>
      <Row label={p.headings}>
        {f.headings?.length ? (
          <ul className="max-h-48 space-y-0.5 overflow-auto text-xs">
            {f.headings.map(([level, text], i) => (
              <li key={i} style={{ paddingLeft: `${(level - 1) * 12}px` }}>
                <span className="mr-1 font-mono text-muted">{`H${level}`}</span>
                {text}
              </li>
            ))}
          </ul>
        ) : orDash(null)}
      </Row>
      <Row label={p.schemaTypes}>
        {orDash(f.schema?.length ? (
          <span className="flex flex-wrap gap-1">
            {schemaCounts(f.schema).map(([t, n]) => <Badge key={t}>{tr.crawl.pages.schemaCount(t, n)}</Badge>)}
          </span>
        ) : null)}
      </Row>
      {Boolean(f.jsonld_errors?.length) && <Row label={p.jsonldErrors}><span className="text-bad">{f.jsonld_errors?.join(" · ")}</span></Row>}
      {Boolean(f.hreflang?.length) && (
        <Row label={fn.hreflang}><span className="break-all font-mono text-xs">{f.hreflang?.map(([l, h]) => `${l} → ${h}`).join(" · ")}</span></Row>
      )}
      <Row label={fn.og}>{orDash(f.og && Object.keys(f.og).length ? <span className="break-all text-xs">{Object.entries(f.og).map(([k, v]) => `${k}: ${v}`).join(" · ")}</span> : null)}</Row>
      <Row label={p.words}>{`${p.wordCount(sayi(f.word_count))} · ${p.links(f.links_count?.internal ?? 0, f.links_count?.external ?? 0)} · ${p.images(f.images_count?.total ?? 0, f.images_count?.missing_alt ?? 0)}`}</Row>
      <Row label={p.scope}><span className="text-xs text-muted">{orDash(f.content_scope)}</span></Row>
      {f.truncated && <Row label="">{<span className="text-warn">{p.truncated}</span>}</Row>}
    </div>
  );
}

function PageIntelligenceCard({ pageId }: { pageId: number }) {
  const pi = usePageIntelligence(pageId);
  const t = tr.pageIntelligence;
  if (pi.isLoading) return <Card title={t.title}><Spinner /></Card>;
  if (pi.error || !pi.data) return <Card title={t.title}><ErrorNote error={pi.error} /></Card>;
  const d = pi.data;
  return (
    <Card title={t.title}>
      {(d.not_checked || d.outdated) && (
        <p className="mb-2 text-sm text-warn">{d.not_checked ? t.notChecked : t.outdated}</p>
      )}
      {Object.keys(d.categories).length > 0 && (
        <div className="mb-3 flex flex-wrap gap-2">
          {Object.entries(d.categories).map(([cat, c]) => (
            <Badge key={cat} tone={c.fail > 0 ? "bad" : c.warn > 0 ? "warn" : "ok"}>
              {`${tr.labels.category[cat] ?? cat}: ${t.passFailWarn(c.pass, c.fail, c.warn)}`}
            </Badge>
          ))}
        </div>
      )}
      {/* Hiç kontrol edilmemiş sayfada "ihlal yok" denmez (kural 6). */}
      {!d.not_checked && <h4 className="mb-1 text-xs font-semibold text-muted">{t.reasons}</h4>}
      {d.not_checked ? null : d.reasons.length === 0 ? (
        <p className="text-sm text-muted">{t.noReasons}</p>
      ) : (
        <ul className="space-y-1.5">
          {d.reasons.map((r) => (
            <li key={r.rule_key} className="flex flex-wrap items-center gap-1.5 text-sm">
              <Badge tone={r.status_tr === "UYARI" ? "warn" : "bad"}>{r.status_tr}</Badge>
              <FindingSeverityBadge severity={r.severity} />
              <span className="font-mono text-xs text-muted">{r.rule_key}</span>
              <span>{r.name_tr}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted">{t.disclaimer}</p>
    </Card>
  );
}

function BlobDialog({ pageId, snapshotId, kind, onClose }: { pageId: number; snapshotId: number; kind: "html" | "text"; onClose: () => void }) {
  const blob = useSnapshotBlob(pageId, snapshotId, kind);
  return (
    <Dialog open onClose={onClose} wide title={kind === "html" ? p.htmlTitle : p.textTitle} footer={<Button onClick={onClose}>{tr.common.close}</Button>}>
      <ErrorNote error={blob.error} />
      {blob.isLoading ? <Spinner /> : blob.data !== undefined && (
        <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-panel-2 p-3 font-mono text-xs">{blob.data}</pre>
      )}
    </Dialog>
  );
}

function History({ d }: { d: PageDetail }) {
  return d.changes.length === 0 ? <p className="text-sm text-muted">{p.noChanges}</p> : (
    <ul className="space-y-2">
      {d.changes.map((ch) => (
        <li key={ch.id} className="flex flex-wrap items-start gap-2 text-sm">
          <span className="w-32 shrink-0 text-xs text-muted">{tarihSaat(ch.detected_at)}</span>
          <ChangeKindBadge kind={ch.kind} />
          <span className="min-w-0 flex-1 break-words">
            {changeSummary(ch)}
            {!ch.important && <Badge tone="neutral" className="ml-1">{p.minor}</Badge>}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function PageDetailPage() {
  const id = Number(useParams().id);
  const page = usePageDetail(id);
  const types = usePageTypes(page.data?.page.project_id ?? 0);
  const { bridge } = useCore();
  const [blob, setBlob] = useState<{ sid: number; kind: "html" | "text" } | null>(null);
  const recheck = useAction(
    (url: string) => actions.post(`/api/projects/${page.data?.page.project_id}/crawl`, { mode: "pages", urls: [url] }),
    [["jobs"]],
  );
  // Üst düzey rota: yükleme/hata ekranı da HUD kökünde (Page) çizilir; veri yoksa sayfa boş kalmaz.
  if (page.isLoading) return <Page><Spinner /></Page>;
  if (page.error || !page.data)
    return (
      <Page>
        {page.error ? <ErrorNote error={page.error} /> : <EmptyState title={p.notFound} />}
        <Link to="/degisiklikler" className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink">
          <ArrowLeft className="size-4" />
          {p.backToChanges}
        </Link>
      </Page>
    );
  const d = page.data;
  const pg = d.page;
  const current = d.snapshots.find((s) => s.id === pg.current_snapshot_id) ?? d.snapshots[0];
  const open = (url: string) => (bridge ? void bridge.openUrl(url) : window.open(url, "_blank", "noopener"));
  const outCount = linkCount(d.outlinks.length, d.outlinks_total);
  const inCount = linkCount(d.inlinks.length, d.inlinks_total);

  return (
    <Page>
      <Link to={`/projeler/${pg.project_id}`} className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink">
        <ArrowLeft className="size-4" />
        {`${pg.project_name} · ${p.back}`}
      </Link>
      <PageHeader
        title={<span className="break-all font-mono text-lg">{pg.path}</span>}
        subtitle={current?.fields.title ?? undefined}
        actions={
          <>
            <Button size="sm" icon={<ExternalLink className="size-3.5" />} onClick={() => open(pg.url)}>{p.openLive}</Button>
            <Button size="sm" icon={<RefreshCw className="size-3.5" />} busy={recheck.isPending} onClick={() => recheck.mutate(pg.url)}>{p.recheck}</Button>
            <AddToQueueButton projectId={pg.project_id} pageId={pg.id} url={pg.url} />
          </>
        }
      />
      {recheck.isSuccess && <p className="text-sm text-ok">{p.recheckQueued}</p>}
      <ErrorNote error={recheck.error} />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card title={p.summary}>
          <div className="divide-y divide-line">
            <Row label={p.state}><PageStateBadge state={pg.state} status={pg.last_status} /></Row>
            {pg.last_error && <Row label={p.httpStatus}><span className="text-warn">{pg.last_error}</span></Row>}
            <Row label={p.type}>{orDash(types.data?.find((t) => t.key === pg.page_type)?.name_tr ?? pg.page_type)}</Row>
            <Row label={p.sources}>
              <span className="flex flex-wrap gap-1">
                {pg.sources.map((s) => <Badge key={s}>{tr.crawl.sources[s] ?? s}</Badge>)}
                {pg.in_sitemap ? <Badge tone="ok">{tr.crawl.pages.inSitemap}</Badge> : null}
                {pg.in_gsc ? <Badge tone="info">{tr.crawl.pages.inGsc}</Badge> : null}
              </span>
            </Row>
            <Row label={p.inlinks}><span className={cn(pg.inlinks === 0 && pg.state === "ok" && "font-semibold text-warn")}>{sayi(pg.inlinks)}</span></Row>
            <Row label={p.firstSeen}>{tarihSaat(pg.first_seen_at)}</Row>
            <Row label={p.lastChecked}>{tarihSaat(pg.last_checked_at)}</Row>
            <Row label={p.lastChanged}>{tarihSaat(pg.last_changed_at)}</Row>
          </div>
        </Card>
        <Card title={p.fields} className="lg:col-span-2">
          {current && current.status < 300 ? <Fields f={current.fields} /> : <p className="text-sm text-muted">{p.noSnapshot}</p>}
        </Card>
      </div>

      <PageIntelligenceCard pageId={pg.id} />

      <Card title={p.history}><History d={d} /></Card>

      <Card title={p.versions}>
        <p className="mb-2 text-xs text-muted">{p.versionsHint}</p>
        <Table head={[tr.crawl.changes.columns.when, p.httpStatus, tr.crawl.fieldNames.title, "", ""]}>
          {d.snapshots.map((s) => (
            <tr key={s.id}>
              <Td className="whitespace-nowrap text-xs text-muted">{tarihSaat(s.fetched_at)}</Td>
              <Td className="tabular whitespace-nowrap text-xs">{`${s.status}${s.bytes ? ` · ${bayt(s.bytes)}` : ""}${s.elapsed_ms ? ` · ${s.elapsed_ms} ms` : ""}`}</Td>
              <Td className="text-xs">{s.fields.title ?? (s.final_url && s.final_url !== pg.url ? p.redirectTo(s.final_url) : tr.common.dash)}</Td>
              <Td>{s.has_text ? <Button size="sm" variant="ghost" onClick={() => setBlob({ sid: s.id, kind: "text" })}>{p.viewText}</Button> : null}</Td>
              <Td>{s.has_html ? <Button size="sm" variant="ghost" onClick={() => setBlob({ sid: s.id, kind: "html" })}>{p.viewHtml}</Button> : null}</Td>
            </tr>
          ))}
        </Table>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={`${p.outlinks} (${outCount.label})`}>
          <ul className="max-h-96 space-y-1 overflow-auto text-xs">
            {d.outlinks.map((l, i) => {
              const broken = l.internal && (l.target_state === "removed" || (l.target_status ?? 0) >= 400);
              return (
                <li key={`${l.target_url}-${i}`} className="flex flex-wrap items-center gap-1">
                  <span className={cn("break-all font-mono", broken && "text-bad")}>{l.target_url}</span>
                  {!l.internal && <Badge>{p.external}</Badge>}
                  {l.in_content ? <Badge tone="accent">{p.inContent}</Badge> : null}
                  {l.nofollow ? <Badge tone="warn">{p.nofollow}</Badge> : null}
                  {broken && <Badge tone="bad">{p.broken}</Badge>}
                </li>
              );
            })}
          </ul>
          {outCount.truncated && <p className="mt-2 text-xs text-muted">{p.listTruncated(sayi(d.outlinks.length), outCount.label)}</p>}
        </Card>
        <Card title={`${p.inlinksTitle} (${p.linkCount(inCount.label)})`}>
          <ul className="max-h-96 space-y-1 overflow-auto text-xs">
            {d.inlinks.map((l) => (
              <li key={`${l.id}-${l.anchor}`} className="flex flex-wrap items-center gap-1">
                <Link to={`/sayfalar/${l.id}`} className="break-all font-mono text-accent hover:underline">{l.url}</Link>
                {l.anchor && <span className="text-muted">{`“${l.anchor}”`}</span>}
                {l.in_content ? <Badge tone="accent">{p.inContent}</Badge> : null}
              </li>
            ))}
          </ul>
          {inCount.truncated && <p className="mt-2 text-xs text-muted">{p.listTruncated(sayi(d.inlinks.length), inCount.label)}</p>}
        </Card>
      </div>

      <Card title={`${p.imagesTitle} (${d.images.length})`}>
        <ul className="space-y-1 text-xs">
          {d.images.map((img) => (
            <li key={`${img.url}-${img.role}`} className="flex flex-wrap items-center gap-1">
              <span className="break-all font-mono">{img.url}</span>
              {img.role === "og" && <Badge tone="info">{p.og}</Badge>}
              {img.alt ? <span className="text-muted">{p.alt(img.alt)}</span> : img.role === "content" ? <Badge tone="warn">{p.noAlt}</Badge> : null}
            </li>
          ))}
        </ul>
      </Card>

      {blob && <BlobDialog pageId={pg.id} snapshotId={blob.sid} kind={blob.kind} onClose={() => setBlob(null)} />}
    </Page>
  );
}
