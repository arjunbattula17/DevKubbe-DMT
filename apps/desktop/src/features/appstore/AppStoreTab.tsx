// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulama Mağazası İzleme (Faz 47): proje başına Android (Google Play) / iOS (App Store) kaydı —
 * yayın durumu, puan, (yalnız iOS'ta güvenilir) sürüm/son güncelleme. Kimlik gerekmez (halka açık kaynak). */
import { ChevronRight, ExternalLink, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { useAddAppStoreListing, useAppStoreListings, useCheckAppStoreListing, useRemoveAppStoreListing } from "@/api/hooks";
import type { AppStoreListing, AppStorePlatform } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Input, Select, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { tarihSaat } from "@/lib/format";

const s = tr.appstore;

function StatusBadge({ listing }: { listing: AppStoreListing }) {
  const published = listing.last?.published;
  if (published === true) return <Badge tone="ok">{s.status.published}</Badge>;
  if (published === false && listing.account_id) return <Badge tone="neutral">{s.status.notPublic}</Badge>;
  if (published === false) return <Badge tone="bad">{s.status.removed}</Badge>;
  return <Badge tone="neutral">{s.status.unknown}</Badge>;
}

function ListingRow({ projectId, listing }: { projectId: number; listing: AppStoreListing }) {
  const check = useCheckAppStoreListing(projectId);
  const remove = useRemoveAppStoreListing(projectId);
  const last = listing.last;
  return (
    <tr>
      <Td>
        <div className="font-medium">{last?.name ?? listing.label ?? listing.store_id}</div>
        <div className="font-mono text-xs text-muted">{s.platforms[listing.platform]} · {listing.store_id}</div>
      </Td>
      <Td><StatusBadge listing={listing} /></Td>
      <Td>{last?.rating != null ? s.ratingWithCount(last.rating.toFixed(1), String(last.rating_count ?? 0)) : s.notAvailable}</Td>
      <Td>{last?.version ?? s.notAvailable}</Td>
      <Td>{last?.last_updated ? tarihSaat(last.last_updated) : s.notAvailable}</Td>
      <Td>
        {last ? tarihSaat(last.checked_at) : s.neverChecked}
        {last?.error && <div className="text-xs text-bad">{s.error(last.error)}</div>}
      </Td>
      <Td>
        <div className="flex items-center gap-1">
          <Link to={`/uygulamalar/${listing.id}`} aria-label={s.openDetail} title={s.openDetail}
                className="inline-flex size-8 items-center justify-center rounded-lg text-muted hover:bg-panel-2 hover:text-ink">
            <ChevronRight className="size-3.5" />
          </Link>
          {last?.store_url && (
            <a href={last.store_url} target="_blank" rel="noreferrer" aria-label={s.openStore} title={s.openStore}
               className="inline-flex size-8 items-center justify-center rounded-lg text-muted hover:bg-panel-2 hover:text-ink">
              <ExternalLink className="size-3.5" />
            </a>
          )}
          <Button size="sm" variant="ghost" aria-label={s.checkNow} title={s.checkNow} busy={check.isPending}
                  onClick={() => check.mutate(listing.id)}>
            <RefreshCw className="size-3.5" />
          </Button>
          <Button size="sm" variant="ghost" aria-label={s.remove} title={s.remove} busy={remove.isPending}
                  onClick={() => remove.mutate(listing.id)}>
            <Trash2 className="size-3.5" />
          </Button>
        </div>
      </Td>
    </tr>
  );
}

function AddForm({ projectId }: { projectId: number }) {
  const [platform, setPlatform] = useState<AppStorePlatform>("android");
  const [storeId, setStoreId] = useState("");
  const [label, setLabel] = useState("");
  const add = useAddAppStoreListing(projectId);
  const submit = () => {
    add.mutate({ platform, store_id: storeId.trim(), label: label.trim() || undefined }, {
      onSuccess: () => { setStoreId(""); setLabel(""); },
    });
  };
  return (
    <Card title={s.addTitle}>
      <div className="grid gap-3 sm:grid-cols-[10rem_1fr_1fr_auto] sm:items-end">
        <Field label={s.platform}>
          <Select value={platform} onChange={(e) => setPlatform(e.target.value as AppStorePlatform)}>
            {Object.entries(s.platforms).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Field>
        <Field label={s.storeId} hint={s.storeIdHint[platform]}>
          <Input value={storeId} onChange={(e) => setStoreId(e.target.value)} />
        </Field>
        <Field label={s.label}>
          <Input value={label} onChange={(e) => setLabel(e.target.value)} />
        </Field>
        <Button icon={<Plus className="size-4" />} disabled={!storeId.trim()} busy={add.isPending} onClick={submit}>
          {s.add}
        </Button>
      </div>
      <div className="mt-2"><ErrorNote error={add.error} /></div>
    </Card>
  );
}

export function AppStoreTab({ projectId }: { projectId: number }) {
  const listings = useAppStoreListings(projectId);
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">{s.intro}</p>
      <AddForm projectId={projectId} />
      <Card title={s.title}>
        {listings.isLoading ? <Spinner /> : listings.error ? <ErrorNote error={listings.error} /> : (
          <Table
            head={[s.columns.name, s.columns.status, s.columns.rating, s.columns.version, s.columns.updated, s.columns.checked, ""]}
            empty={(listings.data?.length ?? 0) === 0 ? <EmptyState title={s.empty} /> : undefined}
          >
            {(listings.data ?? []).map((l) => <ListingRow key={l.id} projectId={projectId} listing={l} />)}
          </Table>
        )}
      </Card>
    </div>
  );
}
