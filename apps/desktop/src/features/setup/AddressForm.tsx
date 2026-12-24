// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum > Projeler: yalnız site adresiyle proje ekleme. Klasör gerekmez; ilk tarama hemen kuyruğa girer. */
import { Globe } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { useAddSiteByAddress } from "@/api/hooks";
import type { SetupStatus } from "@/api/types";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { siteHost } from "./address";

const s = tr.setup.projects.address;

export interface AddedProject {
  project_id: number;
  name: string;
  crawl_started: boolean;
  /** Proje eklendi ama tarama isteği reddedildi: nedeni. */
  crawl_error?: string | null;
  notes_tr: string[];
}

const bare = (h: string) => h.toLowerCase().replace(/^www\./, "");

export function AddressForm({ projects, onAdded }: { projects: SetupStatus["projects"]; onAdded: (p: AddedProject) => void }) {
  const add = useAddSiteByAddress();
  const [address, setAddress] = useState("");
  const [name, setName] = useState("");
  const [tried, setTried] = useState(false);
  const host = siteHost(address);
  // "www" farkı aynı sitedir; istek atılmadan söylenir. Listede görünmeyen (arşivli) projeyi çekirdek ayrıca reddeder.
  const taken = host ? projects.find((p) => p.domain && bare(p.domain) === bare(host)) : undefined;
  const submit = async () => {
    setTried(true);
    if (!host || taken || add.isPending) return;
    const out = await add.mutateAsync({ host, name: name.trim() || bare(host) });
    setAddress("");
    setName("");
    setTried(false);
    onAdded(out);
  };
  return (
    <form className="space-y-3" noValidate onSubmit={(e) => { e.preventDefault(); void submit().catch(() => undefined); }}>
      <Field label={s.label} hint={s.hint} error={tried && !host ? s.invalid : null}>
        <Input inputMode="url" autoComplete="url" placeholder="ornek.com" value={address} onChange={(e) => setAddress(e.target.value)} />
      </Field>
      {tried && taken && (
        <p role="alert" className="text-sm text-warn">
          {s.taken(taken.name)}{" "}
          <Link className="text-accent underline" to={`/projeler/${taken.id}`}>{tr.setup.projects.openProject}</Link>
        </p>
      )}
      <Field label={s.name} hint={s.nameHint}>
        <Input value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
      </Field>
      <Button type="submit" variant="primary" icon={<Globe className="size-4" />} busy={add.isPending}>{s.add}</Button>
      <ErrorNote error={add.error} />
    </form>
  );
}
