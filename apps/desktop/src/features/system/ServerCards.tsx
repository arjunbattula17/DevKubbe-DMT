// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ayarlar: bağlantı (yerel / uzak sunucu), yerel ajan ve taşıma paketi kartları. */
import { useMutation } from "@tanstack/react-query";
import { Download, FolderOpen, PackageOpen, Plug, Server, Unplug } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { useAgentClient } from "@/api/auth";
import { apiAt, post, requestInit } from "@/api/client";
import { useCore, useLocalCore } from "@/api/core";
import { actions, useAction, useProjects } from "@/api/hooks";
import type { AgentClientStatus, TransferExport } from "@/api/types";
import type { Connection } from "@/bridge/shell";
import { hostOf } from "@/features/auth/AuthGate";
import { canEdit, isAdmin, useAuth } from "@/features/auth/context";
import { SyncOverlay } from "@/components/SyncLoader";
import { Badge, Button, Card, ErrorNote, Field, Input } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { bayt, once } from "@/lib/format";
import { PUBLIC_UPDATE_CONFIGURED, publicDownloadUrl } from "@/lib/updateSource";
import { APP_VERSION, isOlder } from "@/lib/version";
import { InstallButton, PublishPublic, PublishUpdate, useServerUpdateInfo, useUpdateInfo } from "./updates";

function Row({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="grid items-center gap-2 py-1.5 md:grid-cols-[200px_1fr]">
      <div className="text-sm text-muted">{label}</div>
      <div className="min-w-0 break-words text-sm">{children}</div>
    </div>
  );
}

/** Masaüstü uygulaması: yerel çekirdek ya da merkezi PCC sunucusu. */
export function ConnectionCard() {
  const { bridge } = useCore();
  const [conn, setConn] = useState<Connection | null>(null);
  const [url, setUrl] = useState("");
  const [test, setTest] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const s = tr.settings;

  useEffect(() => {
    if (!bridge?.connection.supported) return;
    void bridge.connection.get().then((c) => {
      setConn(c);
      setUrl(c.server_url ?? "");
    });
  }, [bridge]);

  if (!bridge?.connection.supported || !conn) return null;

  const runTest = async () => {
    setTest(null);
    setBusy(true);
    try {
      const res = await fetch(`${url.trim().replace(/\/+$/, "")}/api/auth/status`);
      const data = (await res.json()) as { mode?: string; version?: string };
      setTest(data.mode === "server" ? { ok: true, text: s.connTestOk(data.version ?? "?") } : { ok: false, text: s.connTestNotServer });
    } catch {
      setTest({ ok: false, text: s.connTestFail });
    } finally {
      setBusy(false);
    }
  };
  const apply = async (mode: Connection["mode"]) => {
    setError(null);
    try {
      await bridge.connection.set({ mode, server_url: url.trim() || null });
      window.location.reload();
    } catch (e) {
      setError(new Error(String(e)));
    }
  };

  return (
    <Card title={s.sections.connection}>
      <p className="mb-3 text-sm text-muted">{s.connIntro}</p>
      <Row label={s.connCurrent}>
        {conn.mode === "remote" && conn.server_url ? (
          <Badge tone="accent">{s.connRemote(hostOf(conn.server_url))}</Badge>
        ) : (
          <Badge>{s.connLocal}</Badge>
        )}
      </Row>
      <div className="mt-3 grid gap-3 md:grid-cols-[1fr_auto] md:items-end">
        <Field label={s.connUrl} hint={s.connUrlHint}>
          <Input className="font-mono text-xs" placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} />
        </Field>
        <Button busy={busy} disabled={!url.trim()} onClick={() => void runTest()}>
          {s.connTest}
        </Button>
      </div>
      {test && <p className={test.ok ? "mt-2 text-sm text-ok" : "mt-2 text-sm text-bad"}>{test.text}</p>}
      <div className="mt-2">
        <ErrorNote error={error} />
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button variant="primary" icon={<Server className="size-4" />} disabled={!url.trim()} onClick={() => void apply("remote")}>
          {s.connUseServer}
        </Button>
        {conn.mode === "remote" && (
          <Button icon={<Unplug className="size-4" />} onClick={() => void apply("local")}>
            {s.connUseLocal}
          </Button>
        )}
        <span className="text-xs text-muted">{s.connRestartHint}</span>
      </div>
    </Card>
  );
}

/** Bu bilgisayarın yerel ajanı (yerel çekirdekte çalışır; sunucuya yalnızca giden bağlantı). */
export function LocalAgentCard() {
  const { bridge, core } = useCore();
  const auth = useAuth();
  const local = useLocalCore();
  const localEp = local?.state === "ready" ? local.endpoint : null;
  const status = useAgentClient(bridge?.kind === "tauri" ? localEp : null);
  const [manual, setManual] = useState({ server_url: "", token: "" });
  const s = tr.settings;
  const remote = core.state === "ready" && core.endpoint.kind === "remote" ? core.endpoint : null;

  const configure = useMutation({
    mutationFn: (body: { server_url: string; token: string }) => apiAt(localEp!, "/api/agent-client", { method: "PUT", body }),
    onSuccess: () => {
      setManual({ server_url: "", token: "" });
      void status.refetch();
    },
  });
  const disable = useMutation({
    mutationFn: () => apiAt(localEp!, "/api/agent-client", { method: "DELETE" }),
    onSuccess: () => void status.refetch(),
  });
  const connectThis = useMutation({
    mutationFn: async () => {
      // Depo yeteneği proje başına bildirilir; kayıtta "tüm depolar" istenir (sunucu yine de yalnız görülebilen
      // projelerin işini verir). Kişinin kendisinin veremediği yetenekleri (Google) sunucu düşürür.
      const wanted = new Set(["repo:*", ...(status.data?.capabilities ?? []).filter((c) => !c.startsWith("repo:"))]);
      const reg = await post<{ token: string }>("/api/auth/agents", { name: s.agentDefaultName, capabilities: [...wanted] });
      return apiAt(localEp!, "/api/agent-client", { method: "PUT", body: { server_url: remote!.baseUrl, token: reg.token } });
    },
    onSuccess: () => void status.refetch(),
  });

  if (bridge?.kind !== "tauri") {
    if (!auth.server) return null;
    return (
      <Card title={s.sections.agent}>
        <p className="text-sm text-muted">{s.agentWebHint}</p>
      </Card>
    );
  }
  const st = status.data;
  return (
    <Card title={s.sections.agent}>
      <p className="mb-3 text-sm text-muted">{s.agentIntro}</p>
      {!localEp ? (
        <p className="text-sm text-warn">{s.agentLocalUnavailable}</p>
      ) : (
        <>
          <Row label={s.agentState}>
            {st?.configured ? (
              st.running && !st.last_error ? (
                <Badge tone="ok">{s.agentRunning}</Badge>
              ) : (
                <Badge tone="warn">{s.agentStopped}</Badge>
              )
            ) : (
              <Badge>{s.agentOff}</Badge>
            )}
          </Row>
          {st?.server_url && <Row label={s.agentServer}>{st.server_url}</Row>}
          <Row label={s.agentCaps}>
            <div className="flex flex-wrap gap-1">
              {st && st.capabilities.length > 0 ? st.capabilities.map((c) => <Badge key={c}>{capLabel(c)}</Badge>) : s.agentCapsNone}
            </div>
          </Row>
          {st?.configured && (
            <>
              <Row label={s.agentLastHeartbeat}>{once(st.last_heartbeat)}</Row>
              {st.last_error && <Row label={s.agentLastError}><span className="text-bad">{st.last_error}</span></Row>}
              <Row label={s.agentCallsDone}>
                {st.calls_done + st.jobs_done}
                {st.calls_failed > 0 && <span className="ml-2 text-bad">{`${s.agentCallsFailed}: ${st.calls_failed}`}</span>}
              </Row>
              {st.active_calls.length > 0 && <Row label={s.agentActive}>{st.active_calls.join(", ")}</Row>}
              {st.scheduler_paused && <p className="mt-2 rounded-lg bg-info-soft px-3 py-2 text-xs text-info">{s.agentSchedulerPaused}</p>}
            </>
          )}
          <ErrorNote error={configure.error ?? disable.error ?? connectThis.error} />
          <div className="mt-3 flex flex-wrap gap-2">
            {remote && canEdit(auth) && st?.server_url !== remote.baseUrl && (
              <Button variant="primary" icon={<Plug className="size-4" />} busy={connectThis.isPending} onClick={() => connectThis.mutate()}>
                {s.agentConnectThis}
              </Button>
            )}
            {st?.configured && (
              <Button icon={<Unplug className="size-4" />} busy={disable.isPending} onClick={() => disable.mutate()}>
                {s.agentDisable}
              </Button>
            )}
          </div>
          {remote && st?.server_url !== remote.baseUrl && <p className="mt-1 text-xs text-muted">{s.agentConnectThisHint}</p>}
          {remote && st?.configured && st.server_url === remote.baseUrl && localEp && (
            <AgentRepos status={st} onSaved={() => void status.refetch()} save={(slug, path) => apiAt(localEp, "/api/agent-client/repos", { method: "PUT", body: { slug, path } })} />
          )}
          {!remote && (
            <details className="mt-4">
              <summary className="cursor-pointer text-sm font-medium">{s.agentManual}</summary>
              <p className="mt-2 text-xs text-muted">{s.agentManualHint}</p>
              <div className="mt-2 grid gap-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
                <Field label={s.connUrl}>
                  <Input className="font-mono text-xs" placeholder="https://" value={manual.server_url} onChange={(e) => setManual({ ...manual, server_url: e.target.value })} />
                </Field>
                <Field label={s.agentToken}>
                  <Input type="password" autoComplete="off" className="font-mono text-xs" value={manual.token} onChange={(e) => setManual({ ...manual, token: e.target.value })} />
                </Field>
                <Button
                  variant="primary"
                  disabled={!manual.server_url.trim() || !manual.token.trim()}
                  busy={configure.isPending}
                  onClick={() => configure.mutate({ server_url: manual.server_url.trim(), token: manual.token.trim() })}
                >
                  {s.agentConnect}
                </Button>
              </div>
            </details>
          )}
        </>
      )}
    </Card>
  );
}

/** Yetenek etiketi: `repo:<kısa-ad>` → "<kısa-ad> deposu". */
export function capLabel(cap: string): string {
  if (cap.startsWith("repo:") && cap !== "repo:*") return tr.users.capRepo(cap.slice(5));
  return tr.users.capabilities[cap] ?? cap;
}

/** Sunucudaki projelerin bu bilgisayardaki klasörü (yol yalnız bu bilgisayarın ayarında durur). */
function AgentRepos({ status, save, onSaved }: { status: AgentClientStatus; save: (slug: string, path: string | null) => Promise<unknown>; onSaved: () => void }) {
  const projects = useProjects();
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [error, setError] = useState<Error | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const s = tr.settings;
  const run = async (slug: string, path: string | null) => {
    setError(null);
    setBusy(slug);
    try {
      await save(slug, path);
      setDraft(({ [slug]: _gone, ...rest }) => rest);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setBusy(null);
    }
  };
  const list = (projects.data ?? []).filter((p) => p.status !== "archived");
  return (
    <div className="mt-5 border-t border-line pt-4">
      <div className="text-sm font-semibold">{s.agentRepos}</div>
      <p className="mb-2 mt-1 text-xs text-muted">{s.agentReposIntro}</p>
      <ErrorNote error={error} />
      {list.length === 0 && <p className="text-sm text-muted">{s.agentReposNone}</p>}
      <div className="divide-y divide-line">
        {list.map((p) => {
          const saved = status.repo_paths[p.slug] ?? "";
          const value = draft[p.slug] ?? saved;
          const ready = Boolean(status.repos[p.slug]);
          return (
            <div key={p.id} className="grid items-center gap-2 py-2 md:grid-cols-[180px_1fr_auto]">
              <div className="min-w-0">
                <div className="truncate text-sm font-medium">{p.name}</div>
                {ready ? <Badge tone="ok">{s.agentRepoOk}</Badge> : saved && <Badge tone="warn">{s.agentRepoMissing}</Badge>}
              </div>
              <Input className="font-mono text-xs" aria-label={`${p.name} ${s.agentRepoPath}`} placeholder={s.agentRepoPath} value={value} onChange={(e) => setDraft({ ...draft, [p.slug]: e.target.value })} />
              <div className="flex gap-1">
                <Button size="sm" disabled={value.trim() === saved || !value.trim()} busy={busy === p.slug} onClick={() => void run(p.slug, value.trim())}>
                  {s.agentRepoSave}
                </Button>
                {saved && (
                  <Button size="sm" variant="ghost" onClick={() => void run(p.slug, null)}>
                    {s.agentRepoClear}
                  </Button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** Masaüstü güncellemesi (Faz 46/52/82): herkese açık güncelleme sunucusundan (her kipte) ve bağlıysa merkezi
 * sunucudan en yeni imzalı paket görünür ve uygulama içinden kurulur; yönetici bu bilgisayarda derlenen paketi
 * merkezi sunucuya buradan gönderir. */
export function UpdatesCard() {
  const auth = useAuth();
  const { bridge, core } = useCore();
  const info = useUpdateInfo();
  const server = useServerUpdateInfo();
  const [error, setError] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);
  const s = tr.settings;
  const ep = core.state === "ready" ? core.endpoint : null;
  const d = info.data;
  const fromPublic = d?.source === "public";
  const configured = PUBLIC_UPDATE_CONFIGURED || auth.server;
  if (!configured) return null;
  const newer = d?.available && d.version ? isOlder(APP_VERSION, d.version) : false;
  const download = async () => {
    if (!d?.file) return;
    setError(null);
    setBusy(true);
    try {
      if (fromPublic || !ep) {
        // Herkese açık paket tarayıcıdan indirilir (giriş gerekmez).
        await bridge?.openUrl(publicDownloadUrl(d.file, d.version ?? ""));
        return;
      }
      const res = await fetch(`${ep.baseUrl}/api/updates/files/${encodeURIComponent(d.file)}`, requestInit(ep));
      if (!res.ok) throw new Error(tr.errors.generic);
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = d.file;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      setError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={s.updatesTitle}>
      <p className="mb-3 text-sm text-muted">{s.updatesIntro}</p>
      <Row label={s.updatesMine}>{APP_VERSION}</Row>
      <Row label={s.updatesServer}>
        {!d ? tr.common.dash : !d.available ? <span className="text-muted">{d.reason_tr}</span> : (
          <div className="space-y-1">
            {newer ? <Badge tone="accent">{s.updatesNewer(d.version ?? "?")}</Badge> : <Badge tone="ok">{s.updatesUpToDate}</Badge>}
            {d.notes && <p className="whitespace-pre-line text-xs text-muted">{d.notes}</p>}
            {d.sha256 && <p className="break-all font-mono text-caption text-muted">{`${s.updatesSha}: ${d.sha256}`}</p>}
          </div>
        )}
      </Row>
      {d && isOlder(APP_VERSION, d.min_client_version) && <p className="mt-2 text-sm text-bad">{s.updatesMustUpdate(d.min_client_version)}</p>}
      <ErrorNote error={error ?? info.error} />
      <SyncOverlay open={busy} title={tr.sync.downloadTitle} hint={tr.sync.downloadHint} />
      {d?.available && newer && (
        <div className="mt-3 flex flex-wrap items-start gap-2">
          {d.signature && bridge?.updates.supported && <InstallButton />}
          <Button variant={d.signature ? "ghost" : "primary"} icon={<Download className="size-4" />} busy={busy}
            onClick={() => void download()}>
            {s.updatesDownload}
          </Button>
          {!d.signature && <p className="w-full text-xs text-muted">{s.updatesUnsigned}</p>}
        </div>
      )}
      <PublishUpdate server={server.data} />
      <PublishPublic />
    </Card>
  );
}

/** Taşıma paketi: bu PCC'nin verisini başka bir bilgisayara ya da sunucuya aktarmak için. */
export function TransferCard() {
  const auth = useAuth();
  const { bridge, core } = useCore();
  const exp = useAction(() => actions.post<TransferExport>("/api/transfer/export"), []);
  const s = tr.settings;
  if (!isAdmin(auth)) return null;
  const kind = core.state === "ready" ? core.endpoint.kind : "local";
  const data = exp.data;
  return (
    <Card title={s.sections.transfer}>
      <p className="mb-3 text-sm text-muted">{s.transferIntro}</p>
      <Button icon={<PackageOpen className="size-4" />} busy={exp.isPending} onClick={() => exp.mutate(undefined)}>
        {s.transferExport}
      </Button>
      <div className="mt-2">
        <ErrorNote error={exp.error} />
      </div>
      <SyncOverlay open={exp.isPending} title={tr.sync.exportTitle} hint={tr.sync.exportHint} />
      {data && (
        <div className="mt-3 rounded-lg border border-line bg-panel-2 p-3">
          <div className="mb-1 text-sm font-semibold text-ok">{s.transferReady}</div>
          <Row label={s.transferFile}>
            <span className="break-all font-mono text-xs">{data.path}</span>
          </Row>
          <Row label={s.transferSize}>{bayt(data.bytes)}</Row>
          <Row label={s.transferSha}>
            <span className="break-all font-mono text-xs">{data.sha256}</span>
          </Row>
          <div className="mt-2 flex flex-wrap gap-2">
            {kind === "local" && bridge?.kind === "tauri" && (
              <Button size="sm" icon={<FolderOpen className="size-3.5" />} onClick={() => void bridge.openPath(data.path.replace(/[\\/][^\\/]+$/, ""))}>
                {tr.common.openFolder}
              </Button>
            )}
            {kind === "web" && (
              <a
                href={`/api/transfer/exports/${encodeURIComponent(data.filename)}`}
                download={data.filename}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-panel px-2.5 text-ui font-medium text-ink hover:bg-panel-2"
              >
                <Download className="size-3.5" />
                {s.transferDownload}
              </a>
            )}
          </div>
        </div>
      )}
      <details className="mt-4">
        <summary className="cursor-pointer text-sm font-medium">{s.transferImportTitle}</summary>
        <p className="mt-2 whitespace-pre-line text-sm text-muted">{s.transferImportSteps}</p>
      </details>
    </Card>
  );
}
