// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Coolify parçaları: deploy rozeti/ayrıntısı, canlı aşaması, son deploy'lar, sunucu/token kartı, eşleşmeyen uygulamalar. */
import { AlertTriangle, ExternalLink, RefreshCw, RotateCw, Wrench } from "lucide-react";
import { useState } from "react";
import {
  useClaudeFixRun,
  useCoolifyAddServer,
  useCoolifyCreateProject,
  useCoolifyLinkApp,
  useCoolifyRedeploy,
  useCoolifySync,
  useCoolifyUpdateServer,
  useProjects,
  useStartDeployFix,
} from "@/api/hooks";
import type { CoolifyApp, CoolifyDeployment, CoolifyOverview, CoolifyServer } from "@/api/types";
import { SkeletonBadge, SkeletonLine, SkeletonRows } from "@/components/Skeleton";
import { Badge, Button, Card, Dialog, ErrorNote, Field, Input, Select, Spinner, Table, Td, type Tone } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { ClaudeFixRunDetail } from "@/features/gsc/site/ClaudeFixRuns";
import { tr } from "@/i18n/tr";
import { once, tarihSaat } from "@/lib/format";
import { CommitButton } from "./CommitDialog";
import { isDeadApp, type ReleaseRow, redeployable, stuckMinutes } from "./release";

const s = tr.coolify;

function deployTone(status: string): Tone {
  if (status === "finished") return "ok";
  if (status === "failed") return "bad";
  if (status === "queued" || status === "in_progress") return "info";
  return "neutral";
}

export function DeployBadge({ d }: { d: CoolifyDeployment }) {
  const stuck = stuckMinutes(d);
  if (stuck !== null) return <Badge tone="bad" title={s.stuckHint}>{s.stuck(stuck)}</Badge>;
  return <Badge tone={deployTone(d.status)}>{s.deploy[d.status] ?? d.status}</Badge>;
}

function CoolifyLink({ url }: { url: string }) {
  return (
    <a className="inline-flex items-center gap-1 text-xs text-accent hover:underline" href={url} target="_blank" rel="noreferrer">
      <ExternalLink className="size-3" />
      {s.openInCoolify}
    </a>
  );
}

export function DeployInfo({ d, projectId, appId }: { d: CoolifyDeployment; projectId: number | null; appId?: number }) {
  return (
    <div className="mt-1 space-y-1 text-xs text-muted">
      <div className="flex min-w-0">
        {d.commit_sha && <CommitButton projectId={projectId} sha={d.commit_sha} message={d.commit_message} />}
        {(d.finished_at ?? d.created_at) && <span className="shrink-0">{s.when(once(d.finished_at ?? d.created_at))}</span>}
      </div>
      {d.status === "failed" && d.log_tail && (
        <details>
          <summary className="cursor-pointer text-bad">{s.showLog}</summary>
          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap rounded bg-panel-2 p-2 text-caption text-ink">{d.log_tail}</pre>
        </details>
      )}
      {d.status === "failed" && appId !== undefined && projectId !== null && (
        <DeployFixButton appId={appId} projectId={projectId} />
      )}
      {d.url && <CoolifyLink url={d.url} />}
    </div>
  );
}

/** Faz 50: deploy başarısız olunca "Sorunu çöz" — Claude'a deploy hatasını (log + commit) gönderip görünür
 * bir terminalde düzeltmeye çalışır; sonucu burada inceleyip onaylayınca push etmek hâlâ ayrı, elle yapılan
 * bir adım (kural 8, bkz. CLAUDE.md). */
function DeployFixButton({ appId, projectId }: { appId: number; projectId: number }) {
  const start = useStartDeployFix();
  const [runId, setRunId] = useState<number | null>(null);
  const run = useClaudeFixRun(runId);
  const can = useCan();
  const t = s.deployFix;
  // "Sorunu çöz" düzenleyiciye açıktır (/api/claude/apps/<id>/deploy-fix-runs); izleyici başlatamaz.
  if (!can.edit) return null;
  return (
    <div className="space-y-2">
      <Button size="sm" variant="ghost" icon={<Wrench className="size-3.5" />} title={t.hint}
        busy={start.isPending} onClick={() => start.mutate({ appId }, { onSuccess: (r) => setRunId(r.run_id) })}>
        {t.button}
      </Button>
      <ErrorNote error={start.error ?? run.error} />
      {start.data?.skipped_tr && <p className="text-warn">{t.skipped(start.data.skipped_tr)}</p>}
      {runId !== null && (run.isLoading ? <Spinner /> : run.data ? (
        <ClaudeFixRunDetail run={run.data} projectId={projectId} />
      ) : null)}
    </div>
  );
}

/** Faz 60: Coolify'da yeniden dağıtım onayı. Projenin birden çok uygulaması varsa hangisi seçilir;
 * önbelleksiz derleme isteğe bağlıdır. Sonuç mevcut deploy izlemesiyle (liste + bildirim) takip edilir. */
export function RedeployDialog({ row, onClose, onDone }: { row: ReleaseRow | null; onClose: () => void; onDone: (msg: string) => void }) {
  const redeploy = useCoolifyRedeploy();
  const [appId, setAppId] = useState<number | null>(null);
  const [force, setForce] = useState(false);
  const t = s.redeploy;
  const apps = row ? redeployable(row.apps) : [];
  const app = apps.find((a) => a.id === appId) ?? apps[0];
  const close = () => !redeploy.isPending && onClose();
  return (
    <Dialog
      open={row !== null}
      onClose={close}
      title={row ? t.title(row.name) : ""}
      footer={
        <>
          <Button variant="ghost" disabled={redeploy.isPending} onClick={close}>{tr.common.cancel}</Button>
          <Button variant="danger" icon={<RotateCw className="size-4" />} busy={redeploy.isPending}
            disabled={!app || app.active} title={app?.active ? t.deploying : undefined}
            onClick={() => row && app && redeploy.mutate({ id: app.id, force }, { onSuccess: () => onDone(t.started(row.name)) })}>
            {t.confirm}
          </Button>
        </>
      }
    >
      <p className="text-sm leading-relaxed">{t.body}</p>
      {row?.push && (
        <div className="mt-3 flex items-start gap-1.5 rounded-lg bg-warn-soft px-3 py-2 text-xs text-warn">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
          {t.unpushed}
        </div>
      )}
      <div className="mt-3">
        <Field label={t.app}>
          {apps.length > 1 ? (
            <Select value={app?.id ?? ""} disabled={redeploy.isPending} onChange={(e) => setAppId(Number(e.target.value))}>
              {apps.map((a) => <option key={a.id} value={a.id}>{t.appLine(a.short_name, a.server_name)}</option>)}
            </Select>
          ) : (
            <div className="text-sm text-muted">{app ? t.appLine(app.short_name, app.server_name) : tr.common.dash}</div>
          )}
        </Field>
      </div>
      <label className="mt-3 flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={force} disabled={redeploy.isPending} onChange={(e) => setForce(e.target.checked)} />
        <span>
          {t.force}
          <span className="block text-xs text-muted">{t.forceHint}</span>
        </span>
      </label>
      <div className="mt-3"><ErrorNote error={redeploy.error} /></div>
    </Dialog>
  );
}

/** Bir projenin Coolify uygulamaları (canlı aşaması). */
export function LiveStage({ apps, configured }: { apps: CoolifyApp[]; configured: boolean }) {
  if (!configured) return <span className="text-xs text-muted">{s.notConfigured}</span>;
  if (!apps.length) return <span className="text-xs text-muted">{s.noApp}</span>;
  return (
    <div className="space-y-2">
      {apps.map((a) => (
        <div key={a.id}>
          {apps.length > 1 && <div className="truncate text-xs font-medium">{a.short_name}</div>}
          <div className="flex flex-wrap gap-1">
            {isDeadApp(a) ? (
              <Badge>{tr.release.oldApp(a.status ?? "")}</Badge>
            ) : (
              <>
                {a.latest ? <DeployBadge d={a.latest} /> : <Badge>{s.noDeploy}</Badge>}
                {a.bad && <Badge tone="bad">{s.appBad(a.status ?? "")}</Badge>}
              </>
            )}
          </div>
          {a.latest && <DeployInfo d={a.latest} projectId={a.project_id} appId={a.id} />}
          <AppDetach app={a} />
        </div>
      ))}
    </div>
  );
}

/** Projeye bağlı uygulamayı ayırma (yok say) ya da elle bağlantıyı otomatiğe döndürme. Coolify'a yazılmaz. */
function AppDetach({ app }: { app: CoolifyApp }) {
  const link = useCoolifyLinkApp();
  const can = useCan();
  // Bağlantı değiştirme /api/coolify/* yalnız yöneticide: diğer roller yalnız "elle bağlı" bilgisini görür.
  if (!can.admin) return app.link_mode === "manual" ? <div className="mt-1 text-xs text-muted">{tr.release.manualLinked}</div> : null;
  return (
    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
      {app.link_mode === "manual" && <span className="text-muted">{tr.release.manualLinked}</span>}
      <button type="button" className="text-muted hover:text-bad hover:underline" title={tr.release.appIgnoreHint}
        disabled={link.isPending} onClick={() => link.mutate({ id: app.id, mode: "ignored" })}>
        {tr.release.appDetach}
      </button>
      {app.link_mode === "manual" && (
        <button type="button" className="text-muted hover:text-accent hover:underline" disabled={link.isPending}
          onClick={() => link.mutate({ id: app.id, mode: "auto" })}>
          {tr.release.appAuto}
        </button>
      )}
      <ErrorNote error={link.error} />
    </div>
  );
}

/** Eşleşmeyen uygulama için: yeni proje olarak ekle, var olan projeye bağla ya da yok say. */
export function AppLinkActions({ app }: { app: CoolifyApp }) {
  const projects = useProjects();
  const link = useCoolifyLinkApp();
  const create = useCoolifyCreateProject();
  const can = useCan();
  if (!can.admin) return null; // yeni proje / bağlama / yok sayma /api/coolify/*: yalnız yönetici
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-1.5">
        <Button size="sm" variant="primary" busy={create.isPending} onClick={() => create.mutate(app.id)}>
          {tr.release.appNew}
        </Button>
        <Select className="h-8 w-48 text-xs" value="" disabled={link.isPending} aria-label={tr.release.appLinkTo}
          onChange={(e) => e.target.value && link.mutate({ id: app.id, mode: "manual", project_id: Number(e.target.value) })}>
          <option value="">{tr.release.appLinkTo}</option>
          {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
        <Button size="sm" variant="ghost" title={tr.release.appIgnoreHint} busy={link.isPending}
          onClick={() => link.mutate({ id: app.id, mode: "ignored" })}>
          {tr.release.appIgnore}
        </Button>
      </div>
      <ErrorNote error={create.error ?? link.error} />
    </div>
  );
}

/** Kapalı satır: her uygulama için yalnız tek kısa rozet (çok uygulamada adı ipucunda). */
export function LiveSummary({ apps, configured }: { apps: CoolifyApp[]; configured: boolean }) {
  if (!configured) return <span className="text-xs text-muted">{s.notConfigured}</span>;
  if (!apps.length) return <span className="text-xs text-muted">{tr.release.noAppShort}</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {apps.map((a) => {
        const title = apps.length > 1 ? a.short_name : undefined;
        if (isDeadApp(a)) return <Badge key={a.id} title={title}>{tr.release.unusedApp}</Badge>;
        if (a.bad) return <Badge key={a.id} tone="bad" title={title}>{s.appBad(a.status ?? "")}</Badge>;
        if (!a.latest) return <Badge key={a.id} title={title}>{s.noDeploy}</Badge>;
        return <Badge key={a.id} tone={deployTone(a.latest.status)} title={title}>{s.deploy[a.latest.status] ?? a.latest.status}</Badge>;
      })}
    </div>
  );
}

/** Deploy süresi (saniye): yalnız başlangıç ve bitiş ikisi de biliniyorsa; süren/eksik kayıtta yok (uydurma süre yazılmaz). */
function deploySeconds(d: CoolifyDeployment): number | null {
  if (!d.created_at || !d.finished_at || (d.status !== "finished" && d.status !== "failed")) return null;
  const ms = Date.parse(d.finished_at) - Date.parse(d.created_at);
  return Number.isFinite(ms) && ms >= 0 ? Math.round(ms / 1000) : null;
}

/** Son deploy'lar: ekranın en üstünde kısa liste (önce 5, istenirse 15). Coolify verisi yerelden hemen gelir,
 * bu sırada aşağıdaki depo taraması sürer. */
export function DeployHistoryCard({ apps, loading }: { apps: CoolifyApp[]; loading?: boolean }) {
  const h = tr.release;
  const [more, setMore] = useState(false);
  const all = apps
    .flatMap((a) => a.deployments.map((d) => ({ a, d, at: d.created_at ?? d.finished_at ?? "" })))
    .sort((x, y) => y.at.localeCompare(x.at))
    .slice(0, 15);
  const items = more ? all : all.slice(0, 5);
  return (
    <Card
      title={h.historyTitle}
      className="rel-history"
      actions={all.length > 5 && (
        <Button size="sm" variant="ghost" onClick={() => setMore(!more)}>{more ? h.historyLess : h.historyMore}</Button>
      )}
    >
      {loading ? (
        <SkeletonRows plain rows={3} label={h.historyLoading} cols={["w-24", "w-56", "w-28", "w-40"]} />
      ) : !items.length ? (
        <p className="text-sm text-muted">{h.historyEmpty}</p>
      ) : (
        <ul className="rel-timeline divide-y divide-line">
          {items.map(({ a, d, at }, i) => {
            // Yalnız bu satır uygulamanın EN SON deploy'uysa düğme gösterilir: yeni bir deploy gelince
            // `a.latest` değişir, bu satır artık "en son" olmaktan çıkar ve düğme kendiliğinden kaybolur —
            // geçmişteki eski başarısız kayıtlarda düğme sonsuza dek asılı kalmaz.
            const showFix = d.status === "failed" && a.project_id !== null && d.deployment_uuid === a.latest?.deployment_uuid;
            const secs = deploySeconds(d);
            return (
              <li key={d.deployment_uuid} className="rel-tl-item space-y-1.5 py-1.5 text-sm" data-status={d.status}
                style={{ animationDelay: `${Math.min(i, 8) * 40}ms` }}>
                <div className="flex items-center gap-3">
                  <span className="w-24 shrink-0 text-xs text-muted" title={tarihSaat(at)}>{once(at)}</span>
                  <span className="w-56 shrink-0 truncate font-medium" title={a.short_name}>{a.project_name ?? a.short_name}</span>
                  <span className="w-36 shrink-0"><DeployBadge d={d} /></span>
                  {secs !== null && (
                    <span className="rel-tl-dur hidden w-20 shrink-0 text-xs tabular-nums sm:inline" title={tr.localrepo.hud.durationTitle}>
                      {tr.localrepo.hud.duration(secs)}
                    </span>
                  )}
                  <span className="flex min-w-0 flex-1 text-xs text-muted">
                    {d.commit_sha && <CommitButton projectId={a.project_id} sha={d.commit_sha} message={d.commit_message} />}
                  </span>
                  {d.url && <CoolifyLink url={d.url} />}
                </div>
                {showFix && <DeployFixButton appId={a.id} projectId={a.project_id!} />}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

function ServerRow({ server, admin }: { server: CoolifyServer; admin: boolean }) {
  const update = useCoolifyUpdateServer();
  const [token, setToken] = useState("");
  const [editing, setEditing] = useState(false);
  const state = !server.enabled ? (
    <Badge>{s.disabled}</Badge>
  ) : server.last_error ? (
    <Badge tone="bad" title={server.last_error}>{server.last_error}</Badge>
  ) : server.last_ok_at ? (
    <Badge tone="ok">{s.ok(server.version)}</Badge>
  ) : (
    <Badge tone="info">{s.waiting}</Badge>
  );
  return (
    <tr>
      <Td className="font-medium">{server.name}</Td>
      <Td>
        <div className="text-sm">{server.base_url}</div>
        {server.insecure && <div className="text-xs text-warn">{s.insecure}</div>}
      </Td>
      <Td>
        {state}
        {server.last_ok_at && <div className="mt-1 text-xs text-muted">{s.lastOk(once(server.last_ok_at))}</div>}
      </Td>
      <Td>{server.app_count}</Td>
      {admin && <Td>
        <div className="flex flex-wrap gap-1.5">
          {editing ? (
            <>
              <Input type="password" autoComplete="off" value={token} placeholder={s.newToken} aria-label={s.newToken} className="w-44"
                onChange={(e) => setToken(e.target.value)} />
              <Button size="sm" disabled={!token.trim()} busy={update.isPending}
                onClick={() => update.mutate({ id: server.id, token: token.trim() }, {
                  onSuccess: () => { setToken(""); setEditing(false); },
                })}>
                {tr.common.save}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>{tr.common.cancel}</Button>
            </>
          ) : (
            <Button size="sm" onClick={() => { update.reset(); setEditing(true); }}>{s.updateToken}</Button>
          )}
          <Button size="sm" variant="ghost" busy={update.isPending && !editing}
            onClick={() => update.mutate({ id: server.id, enabled: !server.enabled })}>
            {server.enabled ? s.disable : s.enable}
          </Button>
        </div>
        <div className="mt-1"><ErrorNote error={update.error} /></div>
      </Td>}
    </tr>
  );
}

function AddServer({ open }: { open: boolean }) {
  const add = useCoolifyAddServer();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [token, setToken] = useState("");
  const ready = name.trim() && url.trim() && token.trim();
  return (
    <details className="rounded-lg border border-line p-3 text-sm" open={open}>
      <summary className="cursor-pointer font-medium">{s.add}</summary>
      <div className="mt-3 space-y-3">
        <div>
          <div className="font-medium">{s.guideTitle}</div>
          <ol className="mt-1 list-inside list-decimal space-y-1 text-muted">
            {s.guideSteps.map((step) => <li key={step}>{step}</li>)}
          </ol>
        </div>
        <div className="grid gap-3 md:grid-cols-[1fr_1.5fr_2fr_auto] md:items-end">
          <Field label={s.name}>
            <Input value={name} placeholder={s.namePlaceholder} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label={s.url}>
            <Input value={url} placeholder={s.urlPlaceholder} onChange={(e) => setUrl(e.target.value)} />
          </Field>
          <Field label={s.token}>
            <Input type="password" autoComplete="off" value={token} placeholder={s.tokenPlaceholder}
              onChange={(e) => setToken(e.target.value)} />
          </Field>
          <Button variant="primary" disabled={!ready} busy={add.isPending}
            onClick={() => add.mutate({ name: name.trim(), base_url: url.trim(), token: token.trim() }, {
              onSuccess: () => { setName(""); setUrl(""); setToken(""); },
            })}>
            {s.add}
          </Button>
        </div>
        <ErrorNote error={add.error} />
      </div>
    </details>
  );
}

export function CoolifyServersCard({ data, loading }: { data: CoolifyOverview | undefined; loading?: boolean }) {
  const sync = useCoolifySync();
  // Sunucu ekleme, token, eşitleme /api/coolify/* : yalnız yönetici (sunucu da denetler).
  const admin = useCan().admin;
  const servers = data?.servers ?? [];
  // Yüklenirken "sunucu ekle" formu açık görünmesin (sunucu yok sanılıyordu): iskelet.
  if (loading) {
    return (
      <Card title={s.serversTitle}>
        <div role="status" aria-busy="true" className="space-y-2">
          <span className="sr-only">{tr.release.serversLoading}</span>
          <SkeletonLine className="w-2/3" />
          <div className="flex items-center gap-4 pt-2">
            <SkeletonLine className="h-3.5 w-32" />
            <SkeletonLine className="w-48" />
            <SkeletonBadge className="w-24" />
          </div>
        </div>
      </Card>
    );
  }
  return (
    <Card
      title={s.serversTitle}
      actions={admin && servers.length > 0 && (
        <Button size="sm" icon={<RefreshCw className="size-3.5" />} busy={sync.isPending} onClick={() => sync.mutate()}>
          {s.syncNow}
        </Button>
      )}
    >
      <p className="mb-3 text-sm text-muted">{s.serversHint}</p>
      {servers.length > 0 && (
        <div className="mb-4">
          <Table head={[s.columns.name, s.columns.url, s.columns.state, s.columns.apps, ...(admin ? [s.columns.action] : [])]}>
            {servers.map((sv) => <ServerRow key={sv.id} server={sv} admin={admin} />)}
          </Table>
        </div>
      )}
      <ErrorNote error={sync.error} />
      {admin && <AddServer open={!servers.length} />}
    </Card>
  );
}

export function UnlinkedAppsCard({ apps }: { apps: CoolifyApp[] }) {
  const admin = useCan().admin;
  const unlinked = apps.filter((a) => a.project_id === null && a.link_mode !== "ignored");
  if (!unlinked.length) return null;
  return (
    <Card title={s.unlinkedTitle}>
      <p className="mb-3 text-sm text-muted">{s.unlinkedHint}</p>
      <Table head={[s.appColumns.app, s.appColumns.server, s.appColumns.state, ...(admin ? [""] : [])]}>
        {unlinked.map((a) => (
          <tr key={a.id}>
            <Td>
              <div className="font-medium">{a.short_name}</div>
              <div className="text-xs text-muted">{a.fqdn ?? a.repo ?? tr.common.dash}</div>
            </Td>
            <Td>{a.server_name}</Td>
            <Td>
              <div className="flex flex-wrap gap-1">
                {a.latest ? <DeployBadge d={a.latest} /> : <Badge>{s.noDeploy}</Badge>}
                {a.bad && <Badge tone="bad">{s.appBad(a.status ?? "")}</Badge>}
              </div>
            </Td>
            {admin && <Td><AppLinkActions app={a} /></Td>}
          </tr>
        ))}
      </Table>
    </Card>
  );
}
