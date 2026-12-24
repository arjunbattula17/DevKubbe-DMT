// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Görsel Merkezi: envanter, filtreler (eksik, kopya, yanlış format, büyük, alt yok, OG yok, kapak yok, referanssız)
 * ve yerel/çevrimdışı önizleme (indirme gerçek ama yalnızca izlenen projenin kendi herkese açık görsellerine). */
import { useState } from "react";
import { IMAGES_LIST_LIMIT, useFetchProjectImages, useImagePreview, useImagesList, useImagesSummary, usePageTypeName } from "@/api/hooks";
import type { ImageFilterKind, ImageRow, ImagesNoCoverList } from "@/api/types";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Spinner, Table, Td } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { bayt, sayi, tarihSaat } from "@/lib/format";

const s = tr.images;

function PreviewDialog({ projectId, image, onClose }: { projectId: number; image: ImageRow; onClose: () => void }) {
  const preview = useImagePreview(projectId, image.id);
  return (
    <Dialog open onClose={onClose} title={s.previewTitle}>
      <div className="space-y-3">
        <div className="flex min-h-40 items-center justify-center rounded-lg border border-line bg-panel-2 p-3">
          {preview.isLoading ? <Spinner /> : preview.data ? (
            <img src={`data:${preview.data.content_type};base64,${preview.data.data_base64}`} alt={image.url}
                className="max-h-80 max-w-full object-contain" />
          ) : (
            <p className="text-sm text-muted">{s.noPreview}</p>
          )}
        </div>
        <ErrorNote error={preview.error} />
        <dl className="grid grid-cols-2 gap-1 text-xs">
          <dt className="text-muted">{s.columns.url}</dt><dd className="break-all font-mono">{image.url}</dd>
          <dt className="text-muted">{s.columns.format}</dt><dd>{image.format ?? tr.common.dash}</dd>
          <dt className="text-muted">{s.columns.dims}</dt>
          <dd>{image.width && image.height ? `${image.width}×${image.height}` : tr.common.dash}</dd>
          <dt className="text-muted">{s.columns.bytes}</dt><dd>{bayt(image.bytes)}</dd>
          <dt className="text-muted">{s.columns.usage}</dt><dd>{sayi(image.usage_count)}</dd>
          {image.pages && image.pages.length > 0 && (
            <>
              <dt className="text-muted">{s.columns.pages}</dt>
              <dd className="break-all font-mono">{image.pages.map((p) => <div key={p}>{p}</div>)}</dd>
            </>
          )}
        </dl>
      </div>
    </Dialog>
  );
}

function ImageRowsTable({ projectId, items }: { projectId: number; items: ImageRow[] }) {
  const [open, setOpen] = useState<ImageRow | null>(null);
  const col = s.columns;
  return (
    <>
      <Table head={[col.url, col.format, col.dims, col.bytes, col.usage, col.status]}>
        {items.map((img) => (
          <tr key={img.id} tabIndex={0} className="cursor-pointer hover:bg-panel-2 focus-visible:bg-panel-2 focus-visible:outline-none"
            onClick={() => setOpen(img)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                setOpen(img);
              }
            }}>
            <Td className="max-w-[28rem] break-all font-mono text-xs">
              {img.url}
              {img.pages?.map((p) => <div key={p} className="mt-0.5 text-muted">{s.usedOn(p)}</div>)}
            </Td>
            <Td className="whitespace-nowrap text-xs">{img.format ?? tr.common.dash}</Td>
            <Td className="tabular whitespace-nowrap text-xs">{img.width && img.height ? `${img.width}×${img.height}` : tr.common.dash}</Td>
            <Td className="tabular whitespace-nowrap text-xs">{bayt(img.bytes)}</Td>
            <Td className="tabular">{sayi(img.usage_count)}</Td>
            <Td>
              {img.last_status === null ? <Badge tone="neutral">{s.notFetched}</Badge>
                : img.ok ? <Badge tone="ok">{img.last_status}</Badge>
                : <Badge tone="bad">{img.last_error ?? img.last_status}</Badge>}
            </Td>
          </tr>
        ))}
      </Table>
      {open && <PreviewDialog projectId={projectId} image={open} onClose={() => setOpen(null)} />}
    </>
  );
}

/** Faz 54: "Kapak yok". Ölçülmemiş sayfalar listelenmez ve "kapak yok" sayılmaz (kural 6); kaç tane olduğu yazılır. */
function NoCoverDetail({ data, pageTypeName }: { data: ImagesNoCoverList; pageTypeName: (key: string) => string }) {
  const c = data.cover;
  if (c.types.length === 0) return <EmptyState title={s.cover.noTypes} />;
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted">{s.cover.types(c.types.map((t) => s.cover.type(t.name_tr, t.selector)).join(", "))}</p>
      {c.unmeasured > 0 && <p className="text-xs text-warn">{s.cover.unmeasured(c.unmeasured, c.eligible)}</p>}
      {c.measured === 0 ? <EmptyState title={s.cover.notMeasured} />
        : data.pages.length === 0 ? <EmptyState title={s.cover.allHaveCover(c.measured)} /> : (
          <Table head={[s.columns.url, s.columns.pageType, s.columns.coverSelector, s.columns.checkedAt]}>
            {data.pages.map((p) => (
              <tr key={p.id}>
                <Td className="break-all font-mono text-xs">{p.url}</Td>
                <Td className="text-xs">{p.page_type ? pageTypeName(p.page_type) : tr.common.dash}</Td>
                <Td className="font-mono text-xs">{p.cover_selector}</Td>
                <Td className="whitespace-nowrap text-xs">{tarihSaat(p.cover_checked_at)}</Td>
              </tr>
            ))}
          </Table>
        )}
    </div>
  );
}

/** Liste çekirdekte en çok IMAGES_LIST_LIMIT kayıtla kesilir; özet çipindeki toplamdan azsa bu söylenir. `shown` çipin
 * birimiyle sayılır (kopya filtresinde görsel, OG/kapakta sayfa). Toplam ölçülmediyse yalnız sınıra ulaşıldığı yazılır. */
function LimitNote({ shown, total, reachedLimit }: { shown: number; total: number | null | undefined; reachedLimit: boolean }) {
  if (typeof total === "number" && shown < total) return <p className="mt-2 text-xs text-muted">{s.listLimited(shown, total)}</p>;
  if ((total === null || total === undefined) && reachedLimit) return <p className="mt-2 text-xs text-muted">{s.listLimitedUnknown(shown)}</p>;
  return null;
}

function FilterDetail({ projectId, kind, total }: { projectId: number; kind: ImageFilterKind; total: number | null | undefined }) {
  const q = useImagesList(projectId, kind);
  const pageTypeName = usePageTypeName();
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  if (!q.data) return null;
  if (q.data.filter === "duplicate") {
    const groups = q.data.groups;
    return groups.length === 0 ? <EmptyState title={s.empty} /> : (
      <div className="space-y-3">
        {q.data.groups.map((g) => (
          <div key={g.sha256} className="rounded-lg border border-line p-3">
            <div className="mb-2 flex items-center gap-2 text-xs">
              <Badge tone="warn">{s.duplicateCount(g.count)}</Badge>
              <span className="font-mono text-muted">{g.sha256.slice(0, 16)}</span>
            </div>
            <ImageRowsTable projectId={projectId} items={g.images} />
          </div>
        ))}
        <LimitNote shown={groups.reduce((n, g) => n + g.count, 0)} total={total} reachedLimit={groups.length >= IMAGES_LIST_LIMIT} />
      </div>
    );
  }
  if (q.data.filter === "missing_og") {
    const pages = q.data.pages;
    return pages.length === 0 ? <EmptyState title={s.empty} /> : (
      <>
        <Table head={[s.columns.url, s.columns.pageType]}>
          {pages.map((p) => (
            <tr key={p.id}>
              <Td className="break-all font-mono text-xs">{p.url}</Td>
              <Td className="text-xs">{p.page_type ? pageTypeName(p.page_type) : tr.common.dash}</Td>
            </tr>
          ))}
        </Table>
        <LimitNote shown={pages.length} total={total} reachedLimit={pages.length >= IMAGES_LIST_LIMIT} />
      </>
    );
  }
  if (q.data.filter === "no_cover") {
    const pages = q.data.pages;
    return (
      <>
        <NoCoverDetail data={q.data} pageTypeName={pageTypeName} />
        {pages.length > 0 && <LimitNote shown={pages.length} total={total} reachedLimit={pages.length >= IMAGES_LIST_LIMIT} />}
      </>
    );
  }
  const items = q.data.items;
  return items.length === 0 ? <EmptyState title={s.empty} /> : (
    <>
      <ImageRowsTable projectId={projectId} items={items} />
      <LimitNote shown={items.length} total={total} reachedLimit={items.length >= IMAGES_LIST_LIMIT} />
    </>
  );
}

export function ImagesTab({ projectId }: { projectId: number }) {
  const summary = useImagesSummary(projectId);
  const fetch = useFetchProjectImages(projectId);
  const can = useCan();
  const [active, setActive] = useState<ImageFilterKind | null>(null);
  const d = summary.data;
  const activeFilter = active ? d?.filters.find((f) => f.kind === active) : undefined;
  return (
    <div className="space-y-4">
      <Card
        title={s.title}
        actions={can.edit && (
          <Button size="sm" busy={fetch.isPending} disabled={!d || d.total === 0} onClick={() => fetch.mutate(undefined)}>
            {s.fetchNow}
          </Button>
        )}
      >
        <p className="text-sm text-muted">{s.intro(sayi(d?.total ?? 0))}</p>
        {d && d.total > 0 && (
          <p className="mb-3 mt-1 text-xs text-muted">
            {d.fetched === 0 ? s.neverFetched : [s.fetchedInfo(sayi(d.fetched), sayi(d.total)), d.last_fetched_at ? s.lastFetched(tarihSaat(d.last_fetched_at)) : ""].filter(Boolean).join(" ")}
          </p>
        )}
        {fetch.isSuccess && <p className="mb-3 text-xs text-ok">{s.fetchQueued}</p>}
        <ErrorNote error={summary.error ?? fetch.error} />
        {summary.isLoading ? <Spinner /> : (
          <div className="flex flex-wrap gap-2">
            {(summary.data?.filters ?? []).map((f) => (
              <button
                key={f.kind}
                type="button"
                onClick={() => setActive(active === f.kind ? null : f.kind)}
                title={f.count !== null ? f.detail_tr : f.kind !== "no_cover" ? (f.needs_fetch ? s.notMeasured : s.notCrawled)
                  : f.cover && f.cover.types.length > 0 ? s.cover.notMeasured : s.cover.noTypes}
                className={cn(
                  "flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-sm",
                  active === f.kind ? "border-accent bg-panel-2" : "border-line hover:bg-panel-2",
                  f.count === 0 && "opacity-60",
                )}
              >
                <Badge tone={f.count !== null && f.count > 0 ? "warn" : "neutral"}>{f.count === null ? tr.common.dash : sayi(f.count)}</Badge>
                {f.title_tr}
              </button>
            ))}
          </div>
        )}
      </Card>
      {active && (
        <Card title={activeFilter?.title_tr ?? active}>
          <p className="mb-3 text-sm text-muted">{activeFilter?.detail_tr}</p>
          <FilterDetail projectId={projectId} kind={active} total={activeFilter?.count} />
        </Card>
      )}
      {!active && <Card><EmptyState title={s.pickFilter} /></Card>}
      <p className="text-xs text-muted">{s.fetchNote}</p>
    </div>
  );
}
