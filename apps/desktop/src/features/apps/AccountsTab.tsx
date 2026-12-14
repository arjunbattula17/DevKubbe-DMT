// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Mağaza hesapları (Faz 48): App Store Connect API anahtarı ve Google Play servis hesabı. Yalnız yönetici.
 * Gizli değerler bir kez gönderilir, bir daha gösterilmez (API döndürmez). */
import { CheckCircle2, ChevronDown, ChevronUp, Plus, RefreshCw, Trash2, XCircle } from "lucide-react";
import { type ReactNode, useState } from "react";
import {
  useAddAndroidAccount,
  useAddIosAccount,
  useAppStoreAccounts,
  useRemoteApps,
  useRemoveAppStoreAccount,
  useTestAppStoreAccount,
  useUpdateAppStoreAccount,
} from "@/api/hooks";
import type { AppStoreAccount, AppStorePlatform } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, FieldGroup, Input, OffNote, Spinner, Table, Td, Textarea } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { once } from "@/lib/format";
import type { AddPreset } from "./AppsPage";
import { PlatformBadge } from "./shared";

const s = tr.apps.accounts;

/** Dosya seçici + yapıştırma alanı: iki denetim olduğu için `Field` (label) değil `FieldGroup` içinde çizilir;
 * etikete tıklamak dosya penceresini açıyordu. */
function FileOrPaste({ value, onChange, accept, rows = 4 }: { value: string; onChange: (v: string) => void; accept: string; rows?: number }) {
  return (
    <div className="space-y-1.5">
      <input
        type="file"
        accept={accept}
        aria-label={s.chooseFile}
        className="block text-sm file:mr-3 file:rounded-lg file:border file:border-line file:bg-panel-2 file:px-3 file:py-1.5 file:text-sm"
        onChange={async (e) => {
          const f = e.target.files?.[0];
          if (f) onChange(await f.text());
        }}
      />
      <Textarea className="font-mono text-xs" rows={rows} placeholder={s.orPaste} value={value} spellCheck={false} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

function Steps({ steps }: { steps: readonly string[] }) {
  return (
    <ol className="list-decimal space-y-1 pl-5 text-sm text-muted">
      {steps.map((x) => <li key={x}>{x}</li>)}
    </ol>
  );
}

function IosForm({ onDone }: { onDone: () => void }) {
  const add = useAddIosAccount();
  const [label, setLabel] = useState("");
  const [issuer, setIssuer] = useState("");
  const [keyId, setKeyId] = useState("");
  const [vendor, setVendor] = useState("");
  const [key, setKey] = useState("");
  const ready = label.trim() && issuer.trim() && keyId.trim() && key.trim();
  return (
    <Card title={s.ios.title}>
      <div className="grid gap-5 lg:grid-cols-2">
        <Steps steps={s.ios.steps} />
        <div className="space-y-3">
          <Field label={s.label}><Input value={label} onChange={(e) => setLabel(e.target.value)} /></Field>
          <Field label={s.fields.issuer}><Input className="font-mono" value={issuer} onChange={(e) => setIssuer(e.target.value)} /></Field>
          <Field label={s.fields.keyId}><Input className="font-mono" value={keyId} onChange={(e) => setKeyId(e.target.value)} /></Field>
          <Field label={s.fields.vendor} hint={s.fields.vendorHint}><Input className="font-mono" value={vendor} onChange={(e) => setVendor(e.target.value)} /></Field>
          <FieldGroup label={s.fields.p8} hint={s.fields.p8Hint}><FileOrPaste value={key} onChange={setKey} accept=".p8" /></FieldGroup>
          <ErrorNote error={add.error} />
          <Button
            variant="primary"
            busy={add.isPending}
            disabled={!ready}
            onClick={() =>
              add.mutate(
                { label: label.trim(), issuer_id: issuer.trim(), key_id: keyId.trim(), private_key: key, vendor_number: vendor.trim() || null },
                { onSuccess: () => { setKey(""); onDone(); } },
              )}
          >
            {s.ios.submit}
          </Button>
        </div>
      </div>
    </Card>
  );
}

function AndroidForm({ onDone }: { onDone: () => void }) {
  const add = useAddAndroidAccount();
  const [label, setLabel] = useState("");
  const [json, setJson] = useState("");
  const [bucket, setBucket] = useState("");
  return (
    <Card title={s.android.title}>
      <div className="grid gap-5 lg:grid-cols-2">
        <Steps steps={s.android.steps} />
        <div className="space-y-3">
          <Field label={s.label}><Input value={label} onChange={(e) => setLabel(e.target.value)} /></Field>
          <FieldGroup label={s.fields.json} hint={s.fields.jsonHint}><FileOrPaste value={json} onChange={setJson} accept=".json,application/json" rows={5} /></FieldGroup>
          <Field label={s.fields.bucket} hint={s.fields.bucketHint}><Input className="font-mono" value={bucket} onChange={(e) => setBucket(e.target.value)} /></Field>
          <ErrorNote error={add.error} />
          <Button
            variant="primary"
            busy={add.isPending}
            disabled={!label.trim() || !json.trim()}
            onClick={() =>
              add.mutate(
                { label: label.trim(), service_account_json: json, bucket: bucket.trim() || null },
                { onSuccess: () => { setJson(""); onDone(); } },
              )}
          >
            {s.android.submit}
          </Button>
        </div>
      </div>
    </Card>
  );
}

function RemoteApps({ account, onAddApp }: { account: AppStoreAccount; onAddApp: (p: AddPreset) => void }) {
  const remote = useRemoteApps(account.id);
  if (remote.isLoading) return <Spinner label={tr.apps.addDialog.remoteLoading} />;
  if (remote.error) return <ErrorNote error={remote.error} />;
  return (
    <Table head={[tr.apps.columns.app, tr.apps.addDialog.storeId, ""]} empty={(remote.data?.length ?? 0) === 0 ? <EmptyState title={tr.apps.empty} /> : undefined}>
      {(remote.data ?? []).map((r) => (
        <tr key={r.store_id}>
          <Td>{r.name ?? tr.common.dash}</Td>
          <Td className="font-mono text-xs">{r.store_id}</Td>
          <Td className="text-right">
            {r.project_name ? (
              <Badge tone="ok">{s.linkedTo(r.project_name)}</Badge>
            ) : (
              <Button
                size="sm"
                icon={<Plus className="size-3.5" />}
                onClick={() => onAddApp({ platform: account.platform, accountId: account.id, storeId: r.store_id, label: r.name ?? "" })}
              >
                {s.addThis}
              </Button>
            )}
          </Td>
        </tr>
      ))}
    </Table>
  );
}

function EditFields({ account, onDone }: { account: AppStoreAccount; onDone: () => void }) {
  const update = useUpdateAppStoreAccount();
  const [label, setLabel] = useState(account.label);
  const [vendor, setVendor] = useState(account.meta.vendor_number ?? "");
  const [bucket, setBucket] = useState(account.meta.bucket ?? "");
  const ios = account.platform === "ios";
  return (
    <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
      <Field label={s.label}><Input value={label} onChange={(e) => setLabel(e.target.value)} /></Field>
      {ios ? (
        <Field label={s.fields.vendor}><Input className="font-mono" value={vendor} onChange={(e) => setVendor(e.target.value)} /></Field>
      ) : (
        <Field label={s.fields.bucket}><Input className="font-mono" value={bucket} onChange={(e) => setBucket(e.target.value)} /></Field>
      )}
      <Button
        variant="primary"
        busy={update.isPending}
        disabled={!label.trim()}
        onClick={() =>
          update.mutate(
            ios ? { id: account.id, label: label.trim(), vendor_number: vendor.trim() } : { id: account.id, label: label.trim(), bucket: bucket.trim() },
            { onSuccess: onDone },
          )}
      >
        {tr.common.save}
      </Button>
      <div className="sm:col-span-3"><ErrorNote error={update.error} /></div>
    </div>
  );
}

function AccountCard({ account, onAddApp }: { account: AppStoreAccount; onAddApp: (p: AddPreset) => void }) {
  const test = useTestAppStoreAccount();
  const remove = useRemoveAppStoreAccount();
  const [showApps, setShowApps] = useState(false);
  const [editing, setEditing] = useState(false);
  const m = account.meta;
  const missing = <span className="text-warn">{s.fields.missing}</span>;
  const rows: [string, ReactNode][] = account.platform === "ios"
    ? [[s.fields.issuer, m.issuer_id], [s.fields.keyId, m.key_id], [s.fields.vendor, m.vendor_number || missing]]
    : [[s.fields.email, m.client_email], [s.fields.bucket, m.bucket || missing]];
  return (
    <Card
      title={
        <span className="flex items-center gap-2">
          <PlatformBadge platform={account.platform} />
          {account.label}
        </span>
      }
      actions={
        <>
          <Button size="sm" icon={<RefreshCw className="size-3.5" />} busy={test.isPending} onClick={() => test.mutate(account.id)}>{s.test}</Button>
          <Button size="sm" variant="ghost" onClick={() => setEditing((v) => !v)}>{s.edit}</Button>
          <Button
            size="sm"
            variant="ghost"
            aria-label={s.remove}
            title={s.remove}
            busy={remove.isPending}
            onClick={() => { if (window.confirm(s.confirmRemove(account.label))) remove.mutate(account.id); }}
          >
            <Trash2 className="size-3.5" />
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[12rem_1fr]">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted">{k}</dt>
              <dd className="break-all font-mono text-xs leading-5">{v}</dd>
            </div>
          ))}
        </dl>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {account.last_test_ok === true && <Badge tone="ok"><CheckCircle2 className="size-3" />{s.syncOkShort}</Badge>}
          {account.last_test_ok === false && <Badge tone="bad"><XCircle className="size-3" />{s.failedShort}</Badge>}
          <span className="text-muted">{account.last_test_at ? s.lastTest(once(account.last_test_at)) : s.neverTested}</span>
          <span className="text-muted">·</span>
          <span className="text-muted">{s.appCount(account.app_count)}</span>
        </div>
        {account.last_test_ok === false && account.last_error && <p className="text-sm text-bad">{s.testFail(account.last_error)}</p>}
        {test.data && (test.data.ok ? <p className="text-sm text-ok">{s.testOk(test.data.app_count ?? 0)}</p> : null)}
        <ErrorNote error={test.error ?? remove.error} />
        {editing && <EditFields account={account} onDone={() => setEditing(false)} />}
        <Button size="sm" variant="ghost" icon={showApps ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />} onClick={() => setShowApps((v) => !v)}>
          {showApps ? s.hideApps : s.showApps}
        </Button>
        {showApps && <RemoteApps account={account} onAddApp={onAddApp} />}
      </div>
    </Card>
  );
}

export function AccountsTab({ onAddApp }: { onAddApp: (p: AddPreset) => void }) {
  const can = useCan();
  const accounts = useAppStoreAccounts(can.admin);
  const [adding, setAdding] = useState<AppStorePlatform | null>(null);
  if (!can.admin) return <OffNote>{s.adminOnly}</OffNote>;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">{s.intro}</p>
      <div className="flex flex-wrap gap-2">
        <Button icon={<Plus className="size-4" />} variant={adding === "ios" ? "primary" : "secondary"} onClick={() => setAdding(adding === "ios" ? null : "ios")}>
          {s.ios.title}
        </Button>
        <Button icon={<Plus className="size-4" />} variant={adding === "android" ? "primary" : "secondary"} onClick={() => setAdding(adding === "android" ? null : "android")}>
          {s.android.title}
        </Button>
      </div>
      {adding === "ios" && <IosForm onDone={() => setAdding(null)} />}
      {adding === "android" && <AndroidForm onDone={() => setAdding(null)} />}
      {accounts.isLoading ? <Spinner /> : accounts.error ? <ErrorNote error={accounts.error} /> : (accounts.data ?? []).length === 0 ? (
        <EmptyState title={s.empty} />
      ) : (
        (accounts.data ?? []).map((a) => <AccountCard key={a.id} account={a} onAddApp={onAddApp} />)
      )}
    </div>
  );
}
