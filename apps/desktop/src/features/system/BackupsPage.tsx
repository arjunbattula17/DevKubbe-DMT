// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { DatabaseBackup, FolderOpen, RotateCcw, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useCore } from "@/api/core";
import { actions, useAction, useBackups, useSystemInfo } from "@/api/hooks";
import type { Backup } from "@/api/types";
import { SyncOverlay } from "@/components/SyncLoader";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Input, Page, PageHeader, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { bayt, tarihSaat } from "@/lib/format";
import { BackupSettingsCards } from "./SettingsPage";

function RestoreDialog({ backup, onClose }: { backup: Backup | null; onClose: () => void }) {
  const [word, setWord] = useState("");
  const restore = useAction(() => actions.post(`/api/backups/${backup?.id}/restore`, { confirmation: word, restart: true }));
  return (
    <Dialog
      open={backup !== null}
      onClose={() => {
        setWord("");
        onClose();
      }}
      title={tr.backups.restoreTitle}
      footer={
        <>
          <Button onClick={onClose}>{tr.common.cancel}</Button>
          <Button variant="danger" disabled={word !== tr.backups.restoreWord} busy={restore.isPending} onClick={() => restore.mutate(undefined)}>
            {tr.backups.restore}
          </Button>
        </>
      }
    >
      <div className="space-y-3 text-sm">
        <p className="rounded-lg bg-warn-soft px-3 py-2 text-warn">{tr.backups.restoreWarn}</p>
        {backup && <p className="font-mono text-xs">{`${tarihSaat(backup.ts)} · ${tr.backups.kind[backup.kind]} · ${bayt(backup.bytes)}`}</p>}
        <p>{tr.backups.restoreType(tr.backups.restoreWord)}</p>
        <Input value={word} onChange={(e) => setWord(e.target.value)} autoFocus />
        <ErrorNote error={restore.error} />
        {restore.isSuccess && <p className="text-ok">{tr.backups.restoreStarted}</p>}
      </div>
      <SyncOverlay open={restore.isPending} title={tr.sync.restoreTitle} hint={tr.sync.restoreHint} />
    </Dialog>
  );
}

export function BackupsPage() {
  const backups = useBackups();
  const info = useSystemInfo();
  const { bridge } = useCore();
  const [note, setNote] = useState("");
  const [target, setTarget] = useState<Backup | null>(null);
  const create = useAction(() => actions.post("/api/backups", { note: note || undefined }), [["backups"]], { success: tr.backups.created });
  const verify = useAction((id: number) => actions.post<{ status: "ok" | "failed"; detail_tr: string }>(`/api/backups/${id}/verify`),
    [["backups"], ["health"]]);
  const c = tr.backups.columns;
  return (
    <Page>
      <PageHeader
        title={tr.backups.title}
        subtitle={tr.backups.intro}
        actions={
          <>
            {bridge?.kind === "tauri" && info.data && (
              <Button icon={<FolderOpen className="size-4" />} onClick={() => void bridge.openPath(info.data.backups_dir)}>
                {tr.common.openFolder}
              </Button>
            )}
            <Input className="w-56" placeholder={tr.backups.note} aria-label={tr.backups.note} value={note} onChange={(e) => setNote(e.target.value)} />
            <Button variant="primary" icon={<DatabaseBackup className="size-4" />} busy={create.isPending} onClick={() => create.mutate(undefined, { onSuccess: () => setNote("") })}>
              {tr.backups.create}
            </Button>
          </>
        }
      />
      <ErrorNote error={create.error} />
      <ErrorNote error={verify.error} />
      {verify.data && (
        <p className={verify.data.status === "ok" ? "text-sm text-ok" : "text-sm text-bad"}>{tr.backups.verify.result(verify.data.status, verify.data.detail_tr)}</p>
      )}
      <SyncOverlay open={create.isPending} title={tr.sync.backupTitle} hint={tr.sync.backupHint} />
      <Card>
        {!backups.data ? (
          // Okunamayan liste (ör. yönetici olmayan sunucu kullanıcısı) boş tablo gibi gösterilmez.
          backups.error ? <ErrorNote error={backups.error} /> : <Spinner />
        ) : (
          <Table head={[c.ts, c.kind, c.size, c.schema, c.note, c.verify, ""]} empty={backups.data.length === 0 && <EmptyState title={tr.backups.empty} />}>
            {backups.data.map((b) => (
              <tr key={b.id}>
                <Td className="whitespace-nowrap">{tarihSaat(b.ts)}</Td>
                <Td><Badge tone={b.kind === "manual" ? "accent" : "neutral"}>{tr.backups.kind[b.kind]}</Badge></Td>
                <Td className="tabular">{bayt(b.bytes)}</Td>
                <Td className="tabular">{b.schema_version}</Td>
                <Td className="text-muted">{b.note ?? tr.common.dash}</Td>
                <Td>
                  {/* Hiç denenmemiş yedek "sağlam" gösterilmez (kural 6). */}
                  {!b.verified_at ? <span className="text-xs text-muted">{tr.backups.verify.never}</span> : (
                    <span title={b.verify_detail_tr ?? undefined}>
                      <Badge tone={b.verify_status === "ok" ? "ok" : "bad"}>{tr.backups.verify.status[b.verify_status ?? "failed"]}</Badge>
                      <span className="ml-1.5 text-xs text-muted">{tarihSaat(b.verified_at)}</span>
                    </span>
                  )}
                </Td>
                <Td>
                  {b.exists ? (
                    <div className="flex gap-1.5">
                      <Button size="sm" icon={<ShieldCheck className="size-3.5" />} busy={verify.isPending && verify.variables === b.id}
                        disabled={verify.isPending} title={tr.backups.verify.hint} onClick={() => verify.mutate(b.id)}>
                        {tr.backups.verify.run}
                      </Button>
                      <Button size="sm" icon={<RotateCcw className="size-3.5" />} onClick={() => setTarget(b)}>
                        {tr.backups.restore}
                      </Button>
                    </div>
                  ) : (
                    <Badge tone="bad">{tr.backups.missing}</Badge>
                  )}
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <BackupSettingsCards />
      <RestoreDialog backup={target} onClose={() => setTarget(null)} />
    </Page>
  );
}
