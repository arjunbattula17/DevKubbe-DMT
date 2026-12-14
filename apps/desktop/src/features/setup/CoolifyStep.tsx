// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum > Kendi sunucum (Coolify): kullanıcı kendi Coolify'ını bağlar (salt-okuma + dağıtma belirteci). DevKubbe
 * Coolify'da ayar/ortam değişkeni değiştirmez ve silmez; tek yazma işlemi onaylı "Yeniden dağıt"tır. */
import { useState } from "react";
import { actions, useAction, useCoolifyAddServer, useCoolifyOverview, useCoolifySync } from "@/api/hooks";
import { Badge, Button, ErrorNote, Field, Input } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";

const s = tr.setup.coolify;

export function CoolifyStep() {
  const overview = useCoolifyOverview();
  const add = useCoolifyAddServer();
  const sync = useCoolifySync();
  const can = useCan();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [token, setToken] = useState("");
  const [test, setTest] = useState<{ ok: boolean; text: string } | null>(null);
  const probe = useAction(async () => {
    try {
      const r = await actions.post<{ ok: boolean; version: string | null }>("/api/coolify/test", { base_url: url.trim(), token: token.trim() });
      setTest({ ok: true, text: s.testOk(r.version) });
    } catch (e) {
      setTest({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
  });
  const servers = overview.data?.servers ?? [];
  const ready = name.trim() !== "" && url.trim().length >= 8 && token.trim().length >= 10;
  return (
    <>
      <p className="text-sm">{s.intro}</p>
      {servers.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm font-semibold">{s.connected}</h3>
          <ul className="divide-y divide-line rounded-lg border border-line">
            {servers.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                <div className="min-w-0">
                  <div className="truncate font-medium">{v.name}</div>
                  <div className="truncate font-mono text-xs text-muted">{v.base_url}</div>
                  {v.last_error && <div className="text-xs text-bad">{v.last_error}</div>}
                </div>
                <div className="flex items-center gap-2">
                  <Badge>{s.apps(v.app_count)}</Badge>
                  {!v.enabled && <Badge tone="warn">{s.disabled}</Badge>}
                  <Badge tone={v.last_error ? "bad" : v.last_ok_at ? "ok" : "neutral"}>{v.version ?? tr.common.dash}</Badge>
                </div>
              </li>
            ))}
          </ul>
          {can.admin && (
            <div className="mt-2">
              <Button size="sm" busy={sync.isPending} onClick={() => sync.mutate(undefined)}>{s.sync}</Button>
              {sync.isSuccess && <span className="ml-2 text-xs text-ok">{s.synced}</span>}
              <ErrorNote error={sync.error} />
            </div>
          )}
        </div>
      )}
      {can.admin ? (
        <div className="space-y-3">
          <p className="text-xs text-muted">{s.tokenHow}</p>
          <div className="grid gap-3 md:grid-cols-2">
            <Field label={s.name}>
              <Input placeholder={s.namePlaceholder} value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field label={s.url}>
              <Input className="font-mono text-xs" placeholder={s.urlPlaceholder} value={url} onChange={(e) => setUrl(e.target.value)} />
            </Field>
          </div>
          <Field label={s.token}>
            <Input type="password" autoComplete="off" className="font-mono text-xs" value={token} onChange={(e) => setToken(e.target.value)} />
          </Field>
          {test && <p className={test.ok ? "text-sm text-ok" : "text-sm text-bad"}>{test.text}</p>}
          <div className="flex flex-wrap gap-2">
            <Button disabled={url.trim().length < 8 || token.trim().length < 10} busy={probe.isPending} onClick={() => probe.mutate(undefined)}>
              {s.test}
            </Button>
            <Button variant="primary" disabled={!ready} busy={add.isPending}
              onClick={() => add.mutate({ name: name.trim(), base_url: url.trim(), token: token.trim() }, {
                onSuccess: () => {
                  setToken("");
                  setTest(null);
                  sync.mutate(undefined);
                },
              })}>
              {s.connect}
            </Button>
          </div>
          <ErrorNote error={add.error} />
        </div>
      ) : null}
    </>
  );
}
