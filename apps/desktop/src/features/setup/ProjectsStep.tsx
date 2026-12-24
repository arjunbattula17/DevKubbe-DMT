// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum > Projeler: iki eşit yol — yalnız site adresi ya da bu bilgisayardaki klasör (seç → incele → ekle). İkisinde de
 * ilk tarama kuyruğa girer. Klasöre yazılmaz; sunucuya bağlıyken yalnız adresle eklenir (yönetici). */
import { FolderOpen } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { useSetupAddProject, useSetupInspectFolder, useSetupPickFolder } from "@/api/hooks";
import type { SetupFolderInfo, SetupStatus } from "@/api/types";
import { Badge, Button, ErrorNote, Field, Input, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { tarihSaat } from "@/lib/format";
import { type AddedProject, AddressForm } from "./AddressForm";

const s = tr.setup.projects;

const ANALYSIS_TONE: Record<string, Tone> = { done: "ok", running: "info", not_crawled: "warn", failed: "bad", no_domain: "neutral" };

/** Ekleme sonucu: ne oldu, ne kadar beklenir, eksik varsa nereden tamamlanır. */
function Added({ result }: { result: AddedProject }) {
  const failed = !!result.crawl_error;
  return (
    <div role="status" className="space-y-1 rounded-lg border border-line bg-ok-soft p-3 text-sm">
      <p className="font-medium text-ok">{s.added(result.name)}</p>
      <p className={failed ? "text-warn" : undefined}>{result.crawl_started ? s.crawlStarted : failed ? s.crawlFailedToStart : s.crawlNotStarted}</p>
      {result.crawl_error && <p className="text-muted">{s.crawlReason(result.crawl_error)}</p>}
      {result.crawl_started && <p className="text-muted">{s.crawlWait}</p>}
      {result.notes_tr.map((n) => <p key={n} className="text-muted">{n}</p>)}
      {!result.crawl_started && (
        <Link className="inline-block text-accent underline" to={`/projeler/${result.project_id}?sekme=${failed ? "pages" : "settings"}`}>
          {failed ? s.startCrawl : s.fixDomain}
        </Link>
      )}
    </div>
  );
}

export function ProjectsStep({ status }: { status: SetupStatus | undefined }) {
  const can = useCan();
  const pick = useSetupPickFolder();
  const inspect = useSetupInspectFolder();
  const add = useSetupAddProject();
  const [info, setInfo] = useState<SetupFolderInfo | null>(null);
  const [name, setName] = useState("");
  const [domain, setDomain] = useState("");
  const [manual, setManual] = useState("");
  const [result, setResult] = useState<AddedProject | null>(null);
  const projects = status?.projects ?? [];
  const nameOf = (id: number | null) => projects.find((p) => p.id === id)?.name ?? "";

  const load = async (path: string) => {
    setResult(null);
    const found = await inspect.mutateAsync(path);
    setInfo(found);
    setName(found.name);
    setDomain(found.suggested_domain ?? "");
  };
  const onPick = async () => {
    const picked = await pick.mutateAsync(undefined);
    if (picked.path) await load(picked.path);
  };
  const onAdd = async () => {
    if (!info) return;
    const out = await add.mutateAsync({ path: info.path, name: name.trim() || null, domain: domain.trim() || null });
    setResult(out);
    setInfo(null);
    setManual("");
  };
  const busy = pick.isPending || inspect.isPending;

  return (
    <>
      <p className="text-sm">{s.intro}</p>
      {status && !status.desktop ? (
        <div className="space-y-3">
          <p className="text-sm text-muted">{s.serverHint}</p>
          {can.admin && (
            <section className="max-w-xl rounded-lg border border-line p-4">
              <AddressForm projects={projects} onAdded={setResult} />
            </section>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {!info && (
            <div className="grid gap-3 md:grid-cols-2">
              <section className="space-y-3 rounded-lg border border-line p-4" aria-labelledby="proje-adres">
                <h3 id="proje-adres" className="text-sm font-semibold">{s.address.title}</h3>
                <p className="text-sm text-muted">{s.address.why}</p>
                <AddressForm projects={projects} onAdded={setResult} />
              </section>
              <section className="space-y-3 rounded-lg border border-line p-4" aria-labelledby="proje-klasor">
                <h3 id="proje-klasor" className="text-sm font-semibold">{s.folderTitle}</h3>
                <p className="text-sm text-muted">{s.folderWhy}</p>
                <Button variant="primary" icon={<FolderOpen className="size-4" />} busy={busy} onClick={() => void onPick().catch(() => undefined)}>
                  {pick.isPending ? s.picking : s.pick}
                </Button>
                <div className="grid items-end gap-2 md:grid-cols-[1fr_auto]">
                  <Field label={s.pickManual}>
                    <Input className="font-mono text-xs" placeholder={s.pathPlaceholder} value={manual} onChange={(e) => setManual(e.target.value)} />
                  </Field>
                  <Button disabled={manual.trim().length < 3} busy={inspect.isPending} onClick={() => void load(manual.trim()).catch(() => undefined)}>
                    {s.inspect}
                  </Button>
                </div>
                {inspect.isPending && <p className="text-sm text-muted">{s.inspecting}</p>}
              </section>
            </div>
          )}
          {info && (
            <div className="space-y-3 rounded-lg border border-line bg-panel-2 p-3">
              <p className="break-all font-mono text-xs text-muted">{info.path}</p>
              <p className="text-sm">{info.is_git ? s.gitYes(info.remote_url) : s.gitNo}</p>
              {info.dirty > 0 && <p className="text-xs text-muted">{s.dirty(info.dirty)}</p>}
              <div className="grid gap-3 md:grid-cols-2">
                <Field label={s.nameLabel}>
                  <Input value={name} onChange={(e) => setName(e.target.value)} />
                </Field>
                <Field label={s.domainLabel} hint={s.domainHint}>
                  <Input className="font-mono text-xs" placeholder="ornek.com" value={domain} onChange={(e) => setDomain(e.target.value)} />
                </Field>
              </div>
              {info.domains.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-xs text-muted">{s.domainFound}</span>
                  {info.domains.map((c) => (
                    <Button key={c.host} size="sm" variant={domain === c.host ? "primary" : "ghost"} disabled={c.exists_in !== null}
                      title={c.exists_in !== null ? s.domainTaken(nameOf(c.exists_in)) : undefined} onClick={() => setDomain(c.host)}>
                      {c.host}
                    </Button>
                  ))}
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                <Button variant="primary" busy={add.isPending} disabled={!name.trim()} onClick={() => void onAdd().catch(() => undefined)}>
                  {s.add}
                </Button>
                <Button variant="ghost" onClick={() => setInfo(null)}>{s.cancel}</Button>
              </div>
            </div>
          )}
          <ErrorNote error={pick.error ?? inspect.error ?? add.error} />
        </div>
      )}
      {result && <Added result={result} />}
      <div>
        <h3 className="mb-2 text-sm font-semibold">{s.listTitle}</h3>
        {projects.length === 0 ? (
          <p className="text-sm text-muted">{s.listNone}</p>
        ) : (
          <ul className="divide-y divide-line rounded-lg border border-line">
            {projects.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                <div className="min-w-0">
                  <div className="truncate font-medium">{p.name}</div>
                  <div className="truncate text-xs text-muted">{p.domain ?? tr.common.dash}</div>
                  {p.analysis !== "no_domain" && p.analysis !== "not_crawled" && (
                    <div className="text-xs text-muted">
                      {s.counts(p.pages, p.open_findings)}
                      {p.last_crawl_at ? ` · ${s.lastCrawl(tarihSaat(p.last_crawl_at))}` : ""}
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={ANALYSIS_TONE[p.analysis] ?? "neutral"}>{s.analysis[p.analysis]}</Badge>
                  {p.analysis === "no_domain" && can.admin && (
                    <Link className="text-xs text-accent underline" to={`/projeler/${p.id}?sekme=settings`}>{s.fixDomain}</Link>
                  )}
                  <Link className="text-xs text-accent underline" to={`/projeler/${p.id}`}>{s.openProject}</Link>
                  {p.analysis === "done" && <Link className="text-xs text-accent underline" to="/bulgular">{s.openFindings}</Link>}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
