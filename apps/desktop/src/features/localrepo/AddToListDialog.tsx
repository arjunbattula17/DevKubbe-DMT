// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yayın Merkezi listesine ekleme: bilgisayardaki git klasörü, eşleşmeyen Coolify uygulaması ya da listeden
 * çıkarılmış bir proje. Hiçbir işlem projeyi ya da Coolify'ı silmez/değiştirmez; yalnız PCC kaydı güncellenir. */
import { useState } from "react";
import { useCoolifyLinkApp, useLocalRepoAddFolder, useLocalRepoVisibility, useProjects } from "@/api/hooks";
import type { CoolifyApp } from "@/api/types";
import { Badge, Button, Dialog, ErrorNote, Field, Input, Select, Tabs } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { AppLinkActions } from "./CoolifyParts";

const r = tr.release;
type Tab = keyof typeof r.addTabs;

function FolderTab() {
  const projects = useProjects();
  const add = useLocalRepoAddFolder();
  const [path, setPath] = useState("");
  const [target, setTarget] = useState("");
  const [name, setName] = useState("");
  const [done, setDone] = useState(false);
  const submit = () =>
    add.mutate(
      { path: path.trim(), project_id: target ? Number(target) : null, name: target ? null : name.trim() || null },
      { onSuccess: () => { setDone(true); setPath(""); setName(""); setTarget(""); } },
    );
  return (
    <div className="space-y-3">
      <Field label={r.folderPath}>
        <Input value={path} placeholder={tr.localrepo.pathPlaceholder} onChange={(e) => { setPath(e.target.value); setDone(false); }} />
      </Field>
      <Field label={r.folderTarget}>
        <Select value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="">{r.folderNew}</option>
          {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
      </Field>
      {!target && (
        <Field label={r.folderName}>
          <Input value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        </Field>
      )}
      <div className="flex items-center gap-3">
        <Button variant="primary" disabled={!path.trim()} busy={add.isPending} onClick={submit}>{r.addFolder}</Button>
        {done && <span className="text-sm text-ok">{r.addedFolder}</span>}
      </div>
      <ErrorNote error={add.error} />
    </div>
  );
}

function CoolifyTab({ apps }: { apps: CoolifyApp[] }) {
  const link = useCoolifyLinkApp();
  // Coolify bağlama/geri alma /api/coolify/* yalnız yöneticide (AppLinkActions da yöneticiye çizilir).
  const admin = useCan().admin;
  const unlinked = apps.filter((a) => a.project_id === null && a.link_mode !== "ignored");
  const ignored = apps.filter((a) => a.link_mode === "ignored");
  return (
    <div className="space-y-4">
      {!unlinked.length && <p className="text-sm text-muted">{r.noneUnlinked}</p>}
      {unlinked.map((a) => (
        <div key={a.id} className="space-y-1.5 rounded-lg border border-line p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{a.short_name}</span>
            <Badge>{a.server_name}</Badge>
          </div>
          <div className="text-xs text-muted">{a.fqdn ?? a.repo ?? tr.common.dash}</div>
          <AppLinkActions app={a} />
        </div>
      ))}
      {ignored.length > 0 && (
        <div>
          <div className="mb-1.5 text-sm font-medium">{r.ignoredTitle}</div>
          <ul className="space-y-1">
            {ignored.map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-2 text-sm">
                <span className="truncate text-muted">{a.short_name}</span>
                {admin && (
                  <Button size="sm" busy={link.isPending && link.variables?.id === a.id}
                    onClick={() => link.mutate({ id: a.id, mode: "auto" })}>
                    {r.restore}
                  </Button>
                )}
              </li>
            ))}
          </ul>
          <ErrorNote error={link.error} />
        </div>
      )}
    </div>
  );
}

function HiddenTab({ hidden }: { hidden: { project_id: number; name: string }[] }) {
  const vis = useLocalRepoVisibility();
  if (!hidden.length) return <p className="text-sm text-muted">{r.noneHidden}</p>;
  return (
    <ul className="space-y-1.5">
      {hidden.map((h) => (
        <li key={h.project_id} className="flex items-center justify-between gap-2 text-sm">
          <span className="font-medium">{h.name}</span>
          <Button size="sm" busy={vis.isPending && vis.variables?.id === h.project_id}
            onClick={() => vis.mutate({ id: h.project_id, hidden: false, name: h.name })}>
            {r.restore}
          </Button>
        </li>
      ))}
      <ErrorNote error={vis.error} />
    </ul>
  );
}

export function AddToListDialog({ open, onClose, apps, hidden }: {
  open: boolean; onClose: () => void; apps: CoolifyApp[]; hidden: { project_id: number; name: string }[];
}) {
  const [tab, setTab] = useState<Tab>("folder");
  const counts: Record<Tab, number> = {
    folder: 0,
    coolify: apps.filter((a) => a.project_id === null && a.link_mode !== "ignored").length,
    hidden: hidden.length,
  };
  return (
    <Dialog open={open} onClose={onClose} title={r.addTitle} wide
      footer={<Button variant="ghost" onClick={onClose}>{tr.common.close}</Button>}>
      <Tabs
        className="mb-4"
        items={(Object.keys(r.addTabs) as Tab[]).map((k) => ({
          key: k,
          label: r.addTabs[k],
          badge: counts[k] > 0 ? <Badge>{counts[k]}</Badge> : undefined,
        }))}
        value={tab}
        onChange={setTab}
      />
      {tab === "folder" && <FolderTab />}
      {tab === "coolify" && <CoolifyTab apps={apps} />}
      {tab === "hidden" && <HiddenTab hidden={hidden} />}
    </Dialog>
  );
}
