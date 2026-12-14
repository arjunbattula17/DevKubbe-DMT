// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum > Kendi sunucum / hosting: Coolify ya da hosting paneli (cPanel, WHM/reseller, Plesk, DirectAdmin) bağlanır.
 * Hepsi SALT-OKUNUR: DevKubbe panelde yalnız alan adı/uygulama listesini okur. Paneldeki alan adı tek tıkla projeye
 * çevrilir ve ilk analiz başlar. Yalnız yönetici (reseller listesi başkalarının alan adlarını içerir). */
import { useState } from "react";
import {
  type HostingForm, useHostingAdd, useHostingAddProject, useHostingConnections, useHostingDomains, useHostingRemove,
  useHostingTest,
} from "@/api/hooks";
import type { HostingKind } from "@/api/types";
import { Badge, Button, ErrorNote, Field, Input, Select } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { CoolifyStep } from "./CoolifyStep";

const s = tr.setup.hosting;
type Kind = "coolify" | HostingKind;
const KINDS: Kind[] = ["coolify", "cpanel", "whm", "plesk", "directadmin"];

function PanelForm({ kind }: { kind: HostingKind }) {
  const test = useHostingTest();
  const add = useHostingAdd();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [user, setUser] = useState("");
  const [token, setToken] = useState("");
  const needsUser = kind !== "plesk";
  const form: HostingForm = { kind, base_url: url.trim(), user: needsUser ? user.trim() : null, token: token.trim() };
  const ready = url.trim().length >= 3 && token.trim().length > 0 && (!needsUser || user.trim() !== "");
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">{s.panelIntro}</p>
      <p className="text-xs text-muted">{s.howTo[kind]}</p>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label={s.name}>
          <Input placeholder={s.namePlaceholder} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label={s.url} hint={s.urlHint}>
          <Input className="font-mono text-xs" placeholder="panel.ornek.com" value={url} onChange={(e) => setUrl(e.target.value)} />
        </Field>
        {needsUser && (
          <Field label={s.user}>
            <Input autoComplete="off" value={user} onChange={(e) => setUser(e.target.value)} />
          </Field>
        )}
        <Field label={s.token[kind]}>
          <Input type="password" autoComplete="off" className="font-mono text-xs" value={token} onChange={(e) => setToken(e.target.value)} />
        </Field>
      </div>
      {test.isSuccess && <p className="text-sm text-ok">{s.testOk(test.data.domain_count, test.data.version)}</p>}
      <div className="flex flex-wrap gap-2">
        <Button disabled={!ready} busy={test.isPending} onClick={() => test.mutate(form)}>{s.test}</Button>
        <Button variant="primary" disabled={!ready || !name.trim()} busy={add.isPending}
          onClick={() => add.mutate({ ...form, name: name.trim() }, { onSuccess: () => { setToken(""); setName(""); test.reset(); } })}>
          {s.connect}
        </Button>
      </div>
      <ErrorNote error={test.error ?? add.error} />
    </div>
  );
}

function Domains({ name }: { name: string }) {
  const domains = useHostingDomains(name);
  const addProject = useHostingAddProject();
  const rows = domains.data?.domains ?? [];
  return (
    <div className="mt-2 space-y-2">
      <ErrorNote error={domains.error ?? addProject.error} />
      {domains.isPending && <p className="text-sm text-muted">{tr.common.loading}</p>}
      {domains.isSuccess && rows.length === 0 && <p className="text-sm text-muted">{s.noDomains}</p>}
      {addProject.isSuccess && <p className="text-sm text-ok">{s.added(addProject.data.name)}</p>}
      {rows.length > 0 && (
        <ul className="max-h-72 divide-y divide-line overflow-auto rounded-lg border border-line">
          {rows.map((d) => (
            <li key={d.domain} className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 text-sm">
              <span className="font-mono text-xs">{d.domain}</span>
              {d.project ? (
                <Badge tone="ok">{s.inProject(d.project.name)}</Badge>
              ) : (
                <Button size="sm" busy={addProject.isPending && addProject.variables?.domain === d.domain}
                  onClick={() => addProject.mutate({ name, domain: d.domain })}>
                  {s.addProject}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Connections() {
  const list = useHostingConnections();
  const remove = useHostingRemove();
  const [open, setOpen] = useState<string | null>(null);
  const rows = list.data ?? [];
  if (rows.length === 0) return <ErrorNote error={list.error} />;
  return (
    <div>
      <h3 className="mb-1 text-sm font-semibold">{s.connections}</h3>
      <ul className="divide-y divide-line rounded-lg border border-line">
        {rows.map((c) => (
          <li key={c.name} className="px-3 py-2 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate font-medium">{c.name}</div>
                <div className="truncate font-mono text-xs text-muted">{`${c.kind_label} · ${c.base_url}`}</div>
              </div>
              <div className="flex items-center gap-2">
                {!c.usable && <Badge tone="warn">{s.unusable}</Badge>}
                <Button size="sm" disabled={!c.usable} aria-expanded={open === c.name} onClick={() => setOpen(open === c.name ? null : c.name)}>
                  {open === c.name ? s.hide : s.domains}
                </Button>
                <Button size="sm" variant="ghost" busy={remove.isPending && remove.variables === c.name}
                  onClick={() => { if (window.confirm(s.removeConfirm(c.name))) remove.mutate(c.name); }}>
                  {s.remove}
                </Button>
              </div>
            </div>
            {open === c.name && <Domains name={c.name} />}
          </li>
        ))}
      </ul>
      <ErrorNote error={remove.error} />
    </div>
  );
}

export function HostingStep() {
  const can = useCan();
  const [kind, setKind] = useState<Kind>("coolify");
  return (
    <>
      <p className="text-sm">{s.intro}</p>
      {can.admin && (
        <Field label={s.typeLabel}>
          <Select value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
            {KINDS.map((k) => <option key={k} value={k}>{s.kinds[k]}</option>)}
          </Select>
        </Field>
      )}
      <p className="text-xs text-muted">{s.shared}</p>
      {kind === "coolify" || !can.admin ? <CoolifyStep /> : <PanelForm key={kind} kind={kind} />}
      {can.admin && <Connections />}
    </>
  );
}
