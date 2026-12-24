// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** İndeksleme → Bağlantılar: gsc-panel'den aktarma, Google (OAuth), Chrome profili, Bing anahtarları, Yandex belirteci. */
import { Download, Globe, KeyRound, RefreshCw, Search } from "lucide-react";
import { type ReactNode, useState } from "react";
import {
  useAddBingKey,
  useChromeCheck,
  useChromeOpen,
  useEngineSync,
  useGoogleClientSecret,
  useGoogleLogin,
  useGoogleLogout,
  useIndexingImport,
  useRemoveBingKey,
  useRemoveYandexToken,
  useSetYandexToken,
} from "@/api/hooks";
import type { IndexingStatus } from "@/api/types";
import { Badge, Button, Card, ErrorNote, Input, StatCard, Textarea } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { sayi, tarihSaat } from "@/lib/format";
import { useActivity } from "./activity";
import { More, Note, StatGrid } from "./parts";

const t = tr.indexing;
const c = t.connections;

/** Bağlantı daha önce çalışmış mı: çalışmışsa bu motordan okunmuş site kaydı vardır (hesap gidince silinmez). */
const wasConnected = (st: IndexingStatus, engine: "google" | "bing") => st.sites.some((x) => x.engine === engine);

/** Bozulan bağlantılar, kısa adlarıyla. Hiç kurulmamış bağlantı sorun değildir (`notConnected`). Yandex gerçek API ile
 * denenmediği için sorun sayılmaz (yalnız kartında). */
export function connectionProblems(st: IndexingStatus | undefined): string[] {
  if (!st) return [];
  const p = c.problems;
  const out: string[] = [];
  const google = st.google.client_configured && st.google.connected;
  if (google && !st.google.can_submit_sitemaps) out.push(p.googleReadOnly);
  else if (!google && wasConnected(st, "google")) out.push(st.google.client_configured ? p.google : p.googleNoClient);
  if (st.chrome.login === false) out.push(p.chrome);
  if (!st.bing.keys.length && wasConnected(st, "bing")) out.push(p.bing);
  return out;
}

/** Hiç kurulmamış bağlantıların adları. */
function notConnected(st: IndexingStatus): string[] {
  const out: string[] = [];
  if (!(st.google.client_configured && st.google.connected) && !wasConnected(st, "google")) out.push(c.google);
  if (!st.bing.keys.length && !wasConnected(st, "bing")) out.push(c.bing);
  return out;
}

/** Bağlantılar sekmesinin özeti: kaç bağlantı çalışıyor, Chrome girişi, motor eşitlemesi ve hataları. */
function Summary({ st }: { st: IndexingStatus }) {
  const s = c.summary;
  const ok = [
    st.google.connected && st.google.can_submit_sitemaps,
    st.chrome.login === true,
    st.bing.keys.length > 0,
    st.yandex.connected,
  ].filter(Boolean).length;
  const problems = connectionProblems(st);
  const missing = notConnected(st);
  const synced = st.sites.filter((x) => x.last_sync_at);
  const errors = st.sites.filter((x) => x.last_error).length;
  const last = synced.map((x) => x.last_sync_at ?? "").sort().at(-1) ?? null;
  const by = (e: IndexingStatus["sites"][number]["engine"]) => st.sites.filter((x) => x.engine === e).length;
  return (
    <StatGrid>
      <StatCard label={s.working} value={s.of(ok, 4)} tone={problems.length ? "warn" : undefined}
        hint={problems.length ? problems.join(" · ") : missing.length ? s.notConnected(missing.join(", ")) : s.allWorking} />
      <StatCard label={s.sites} value={sayi(st.sites.length)}
        hint={s.sitesSplit(by("google"), by("bing"), by("yandex"))} />
      <StatCard label={s.synced} value={st.sites.length ? s.of(synced.length, st.sites.length) : undefined}
        hint={last ? s.lastSync(tarihSaat(last)) : undefined} />
      <StatCard label={s.syncErrors} value={st.sites.length ? sayi(errors) : undefined} tone={errors ? "bad" : undefined} />
    </StatGrid>
  );
}

function Conn({ icon, title, status, children }: { icon: ReactNode; title: string; status: ReactNode; children?: ReactNode }) {
  return (
    <Card title={<span className="flex items-center gap-2">{icon}{title}</span>} actions={status}>
      <div className="space-y-3">{children}</div>
    </Card>
  );
}

export function GoogleCard({ st }: { st: IndexingStatus }) {
  const g = st.google;
  const [paste, setPaste] = useState(false);
  const [text, setText] = useState("");
  const login = useGoogleLogin();
  const logout = useGoogleLogout();
  const secret = useGoogleClientSecret();
  // Bağlantı işleri (/api/indexing/*) yalnız yöneticide; durum rozetleri herkese görünür.
  const admin = useCan().admin;
  const badge = !g.client_configured ? <Badge tone="warn">{c.googleNoClient}</Badge>
    : g.connected ? <Badge tone="ok">{g.email ? c.googleConnected(g.email) : c.googleConnectedNoEmail}</Badge>
      : <Badge tone="warn">{c.googleNotConnected}</Badge>;
  return (
    <Conn icon={<Search className="size-4 text-muted" />} title={c.google} status={badge}>
      {st.chrome.server_mode && !g.connected && <Note>{c.googleServerHint}</Note>}
      {g.connected && <Note tone={g.can_submit_sitemaps ? "muted" : "warn"}>{g.can_submit_sitemaps ? c.googleScope : c.googleReadOnly}</Note>}
      {admin && <div className="flex flex-wrap gap-2">
        <Button variant={g.connected ? "secondary" : "primary"} size="sm" disabled={!g.client_configured || g.login.state === "waiting"}
          title={!g.client_configured ? c.googleNoClient : undefined}
          busy={login.isPending} onClick={() => login.mutate(undefined)}>
          {g.connected ? c.googleRelogin : c.googleLogin}
        </Button>
        {g.connected && <Button size="sm" variant="ghost" busy={logout.isPending} onClick={() => logout.mutate(undefined)}>{c.googleLogout}</Button>}
        <Button size="sm" variant="ghost" onClick={() => setPaste((v) => !v)}>{c.clientSecretToggle}</Button>
      </div>}
      {g.login.state === "waiting" && (
        <div className="rounded-md bg-panel-2 p-2 text-sm">
          <p className="text-info">{g.login.where === "agent" ? c.googleWaitingAgent(g.login.agent ?? null) : c.googleWaiting}</p>
          {g.login.auth_url && <a className="break-all text-xs text-accent underline" href={g.login.auth_url} target="_blank" rel="noreferrer">{c.googleOpenLink}</a>}
        </div>
      )}
      {g.login.state === "error" && g.login.error_tr && <p className="text-sm text-bad">{g.login.error_tr}</p>}
      <ErrorNote error={login.error ?? logout.error} />
      {admin && paste && (
        <div className="space-y-2">
          <Textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder={c.clientSecretPlaceholder} aria-label={c.clientSecretPlaceholder} />
          <Button size="sm" disabled={!text} busy={secret.isPending}
            onClick={() => secret.mutate(text, { onSuccess: () => { setText(""); setPaste(false); } })}>
            {t.save}
          </Button>
          <ErrorNote error={secret.error} />
        </div>
      )}
    </Conn>
  );
}

/** Eski gsc-panel aracı bu bilgisayarda var mı: klasörü ayarlı ya da aktarılacak dosyası bulundu. */
const usesPanel = ({ gsc_panel: p }: IndexingStatus) => Boolean(p.configured) || p.client_secret || p.bing || p.yandex;

export function ChromeCard({ st }: { st: IndexingStatus }) {
  const ch = st.chrome;
  const open = useChromeOpen();
  const check = useChromeCheck();
  const admin = useCan().admin;
  const loginBadge = ch.login === null ? <Badge tone="neutral">{c.chromeLoginUnknown}</Badge>
    : ch.login ? <Badge tone="ok">{c.chromeLoggedIn}</Badge> : <Badge tone="bad">{c.chromeLoggedOut}</Badge>;
  if (ch.server_mode) return <ChromeAgentsCard ch={ch} loginBadge={loginBadge} />;
  return (
    <Conn icon={<Globe className="size-4 text-muted" />} title={c.chrome} status={
      <div className="flex flex-wrap gap-1">
        {!ch.chrome_found ? <Badge tone="bad">{c.chromeNotFound}</Badge>
          : <Badge tone={ch.running ? "ok" : "neutral"}>{ch.running ? c.chromeRunning : c.chromeClosed}</Badge>}
        {loginBadge}
      </div>
    }>
      {admin && <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={!ch.chrome_found} title={!ch.chrome_found ? c.chromeNotFound : undefined}
          busy={open.isPending} onClick={() => open.mutate(undefined)}>{c.chromeOpen}</Button>
        <Button size="sm" variant="ghost" disabled={!ch.chrome_found} busy={check.isPending} onClick={() => check.mutate(undefined)}>{c.chromeCheck}</Button>
      </div>}
      {ch.login_checked_at && <Note>{c.chromeChecked(tarihSaat(ch.login_checked_at))}</Note>}
      <More label={c.details}><p className="break-all">{(usesPanel(st) ? c.chromeHintPanel : c.chromeHint)(ch.port ?? 0, ch.profile_dir ?? "")}</p></More>
      <ErrorNote error={open.error ?? check.error} />
    </Conn>
  );
}

/** Sunucu kipi: Chrome, "Chrome (Search Console)" yetkisi verilmiş bilgisayardadır (yerel ajan). */
function ChromeAgentsCard({ ch, loginBadge }: { ch: IndexingStatus["chrome"]; loginBadge: ReactNode }) {
  const open = useChromeOpen();
  const check = useChromeCheck();
  const admin = useCan().admin;
  const agents = ch.agents ?? [];
  return (
    <Conn icon={<Globe className="size-4 text-muted" />} title={c.chrome} status={
      <div className="flex flex-wrap gap-1">
        <Badge tone={ch.running ? "ok" : "warn"}>{ch.running ? c.chromeAgentOnline : c.chromeAgentOffline}</Badge>
        {loginBadge}
      </div>
    }>
      {agents.length === 0 ? <p className="text-sm text-warn">{c.chromeNoAgent}</p> : (
        <div className="space-y-1">
          <div className="text-xs text-muted">{c.chromeAgents}</div>
          <ul className="divide-y divide-line rounded-lg border border-line">
            {agents.map((a) => (
              <li key={a.agent_id} className="flex items-center justify-between gap-2 px-3 py-1.5 text-sm">
                <span>{c.chromeAgentRow(a.name, a.username)}</span>
                <Badge tone={a.online ? "ok" : "neutral"}>{a.online ? c.chromeAgentOnline : c.chromeAgentOffline}</Badge>
              </li>
            ))}
          </ul>
          {!ch.running && <p className="text-xs text-muted">{c.chromeAgentWaiting}</p>}
        </div>
      )}
      {admin && <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={!ch.running} busy={open.isPending} onClick={() => open.mutate(undefined)}>{c.chromeOpen}</Button>
        <Button size="sm" variant="ghost" disabled={!ch.running} busy={check.isPending} onClick={() => check.mutate(undefined)}>{c.chromeCheck}</Button>
      </div>}
      {ch.login_checked_at && <Note>{c.chromeChecked(tarihSaat(ch.login_checked_at))}</Note>}
      <ErrorNote error={open.error ?? check.error} />
    </Conn>
  );
}

function BingCard({ st }: { st: IndexingStatus }) {
  const [key, setKey] = useState("");
  const add = useAddBingKey();
  const remove = useRemoveBingKey();
  const admin = useCan().admin;
  const keys = st.bing.keys;
  return (
    <Conn icon={<KeyRound className="size-4 text-muted" />} title={c.bing}
      status={keys.length === 0 ? <Badge tone="warn">{c.bingNone}</Badge> : <Badge tone="ok">{c.bingKeys(keys.length)}</Badge>}>
      {keys.length > 0 && (
        <ul className="divide-y divide-line rounded-lg border border-line">
          {keys.map((k) => (
            <li key={k.label} className="flex items-center justify-between gap-2 px-3 py-1.5 text-sm">
              <span>{c.bingKey(k.label, k.sites, k.source)}</span>
              {admin && <Button size="sm" variant="ghost" busy={remove.isPending} onClick={() => remove.mutate(k.label)}>{t.remove}</Button>}
            </li>
          ))}
        </ul>
      )}
      {admin && <div className="flex gap-2">
        <Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={c.bingPlaceholder} aria-label={c.bingPlaceholder} className="flex-1" />
        <Button size="sm" disabled={!key} busy={add.isPending} onClick={() => add.mutate(key, { onSuccess: () => setKey("") })}>{c.bingAdd}</Button>
      </div>}
      <ErrorNote error={add.error ?? remove.error} />
    </Conn>
  );
}

function YandexCard({ st }: { st: IndexingStatus }) {
  const [token, setToken] = useState("");
  const save = useSetYandexToken();
  const remove = useRemoveYandexToken();
  const admin = useCan().admin;
  const y = st.yandex;
  return (
    <Conn icon={<KeyRound className="size-4 text-muted" />} title={c.yandex}
      status={y.connected ? <Badge tone="ok">{c.yandexConnected(String(y.user_id ?? "?"))}</Badge> : <Badge tone="warn">{c.yandexNone}</Badge>}>
      {admin && <div className="flex gap-2">
        <Input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} placeholder={c.yandexPlaceholder} aria-label={c.yandexPlaceholder} className="flex-1" />
        <Button size="sm" disabled={!token} busy={save.isPending} onClick={() => save.mutate(token, { onSuccess: () => setToken("") })}>{t.save}</Button>
        {y.connected && <Button size="sm" variant="ghost" busy={remove.isPending} onClick={() => remove.mutate(undefined)}>{t.remove}</Button>}
      </div>}
      <Note tone="warn">{c.yandexUntested}</Note>
      <ErrorNote error={save.error ?? remove.error} />
    </Conn>
  );
}

function ImportCard({ st }: { st: IndexingStatus }) {
  const imp = useIndexingImport();
  const admin = useCan().admin;
  const found = [st.gsc_panel.client_secret && "client_secret.json", st.gsc_panel.bing && "bing.json", st.gsc_panel.yandex && "yandex.json"].filter(Boolean).join(", ");
  const r = imp.data;
  return (
    <Conn icon={<Download className="size-4 text-muted" />} title={c.importTitle} status={null}>
      <p className="text-xs">{found ? c.importFound(found) : c.importNone}</p>
      <More label={c.details}><p className="break-all">{c.importHint(st.gsc_panel.dir)}</p></More>
      {admin && <div>
        <Button size="sm" disabled={!found} title={!found ? c.importNone : undefined} busy={imp.isPending} onClick={() => imp.mutate(undefined)}>{c.importButton}</Button>
      </div>}
      {r && (
        <p className="text-sm text-ok">
          {c.importResult(c.importStates[r.client_secret] ?? r.client_secret, r.bing_added, r.bing_existing, c.importStates[r.yandex] ?? r.yandex)}
        </p>
      )}
      {r?.client_secret_error && <p className="text-sm text-bad">{r.client_secret_error}</p>}
      <ErrorNote error={imp.error} />
    </Conn>
  );
}

export function SyncCard({ st, projectId }: { st: IndexingStatus; projectId: number | null }) {
  const sync = useEngineSync();
  const { track } = useActivity();
  const admin = useCan().admin;
  const synced = st.sites.filter((s) => s.last_sync_at).length;
  const errors = st.sites.filter((s) => s.last_error);
  return (
    <Conn icon={<RefreshCw className="size-4 text-muted" />} title={c.sync}
      status={<Badge tone={errors.length ? "warn" : synced ? "ok" : "neutral"}>{`${sayi(synced)} / ${sayi(st.sites.length)}`}</Badge>}>
      <Note>{c.syncHint}</Note>
      {admin && <div>
        <Button variant="primary" size="sm" busy={sync.isPending}
          onClick={() => sync.mutate({ project_id: projectId }, { onSuccess: (r) => track(r.job_id) })}>{c.sync}</Button>
      </div>}
      {errors.length > 0 && (
        <ul className="space-y-0.5 text-xs text-bad">
          {errors.slice(0, 6).map((e) => <li key={`${e.engine}:${e.site}`} className="break-all">{`${t.engines[e.engine]} · ${e.site}: ${e.last_error}`}</li>)}
        </ul>
      )}
      <ErrorNote error={sync.error} />
    </Conn>
  );
}

export function ConnectionsTab({ st, projectId }: { st: IndexingStatus; projectId: number | null }) {
  return (
    <div className="space-y-5">
      <Summary st={st} />
      <div className="grid gap-4 lg:grid-cols-2">
        <GoogleCard st={st} />
        <ChromeCard st={st} />
        <BingCard st={st} />
        <YandexCard st={st} />
        <SyncCard st={st} projectId={projectId} />
        {usesPanel(st) && <ImportCard st={st} />}
      </div>
    </div>
  );
}
