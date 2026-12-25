// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulama ayrıntısı HUD panelleri: kimlik + durum, izleme kapsamı (hangi veri kaynağı açık, sıradaki adım),
 * sayı şeridi. Ölçülmeyen her değer "Ölçülmedi"/"—" (kural 6); kapalı kaynak asla "tamam" görünmez. */
import { Apple, Check, Copy, ExternalLink, Pencil, RefreshCw, Smartphone } from "lucide-react";
import { type CSSProperties, type ReactNode, useState } from "react";
import { Link } from "react-router";
import { useAppStoreAccounts, useCheckAppStoreListing, useUpdateApp } from "@/api/hooks";
import type { AppDetail, AppStorePlatform } from "@/api/types";
import { Button, ErrorNote, Input, Select } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { once, sayi, tarih, tarihSaat } from "@/lib/format";
import { AppStatus, cardTone, PlatformBadge, ReleaseBadge } from "./shared";

const s = tr.apps.detail;
const d = tr.apps.hud.d;

type SrcTone = "ok" | "bad" | "none";

/** Mağaza sayfası adresi: kayıtlı adres yoksa kimlikten kurulur (Android paket adı, iOS sayısal kimlik). */
export function storeUrl(app: AppDetail): string | null {
  if (app.public?.store_url) return app.public.store_url;
  if (app.platform === "android") return `https://play.google.com/store/apps/details?id=${encodeURIComponent(app.store_id)}`;
  return /^\d+$/.test(app.store_id) ? `https://apps.apple.com/app/id${app.store_id}` : null;
}

function CopyId({ value }: { value: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="app-iconbtn"
      title={done ? d.copied : d.copy}
      aria-label={d.copy}
      onClick={() => {
        void navigator.clipboard?.writeText(value).then(() => {
          setDone(true);
          window.setTimeout(() => setDone(false), 1500);
        });
      }}
    >
      {done ? <Check aria-hidden /> : <Copy aria-hidden />}
    </button>
  );
}

/** Kısa adı yerinde değiştirme (düzenleyici). Boş bırakılırsa mağazadaki ad kullanılır. */
export function RenameTitle({ app }: { app: AppDetail }) {
  const can = useCan();
  const update = useUpdateApp();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(app.label ?? app.name);
  if (!editing) {
    return (
      <>
        {app.name}
        {can.edit && (
          <button type="button" className="app-iconbtn" title={d.rename} aria-label={d.rename} onClick={() => { setValue(app.label ?? app.name); setEditing(true); }}>
            <Pencil aria-hidden />
          </button>
        )}
      </>
    );
  }
  const save = () => update.mutate({ id: app.id, label: value.trim() }, { onSuccess: () => setEditing(false) });
  return (
    <span className="app-rename">
      <Input
        autoFocus
        aria-label={d.renameLabel}
        value={value}
        maxLength={120}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") save();
          if (e.key === "Escape") setEditing(false);
        }}
      />
      <Button size="sm" variant="primary" busy={update.isPending} onClick={save}>{d.save}</Button>
      <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>{d.cancel}</Button>
      {update.error && <ErrorNote error={update.error} />}
    </span>
  );
}

/** Kimlik + durum: simge, kimlik (kopyalanır), proje/mağaza/hesap, resmi ve herkese açık durum, puan. */
export function IdentityPanel({ app }: { app: AppDetail }) {
  const st = app.status;
  const p = app.public;
  const tone = cardTone(app);
  const Icon = app.platform === "ios" ? Apple : Smartphone;
  const rating = p?.rating ?? null;
  return (
    <section className="hud-panel" aria-label={d.identity}>
      <h2 className="hud-h2"><span>{d.identity}</span><small>{`${tr.apps.platformShort[app.platform]} · ${tr.apps.platforms[app.platform]}`}</small></h2>
      <div className="app-id-grid">
        <span className="app-beacon app-beacon-lg" data-tone={tone} title={tr.apps.hud.toneHint[tone]}>
          <span className="app-icon" data-tone={tone}><Icon aria-hidden /></span>
        </span>
        <dl className="app-facts">
          <div>
            <dt>{d.packageId[app.platform]}</dt>
            <dd className="app-mono-id">{app.store_id}<CopyId value={app.store_id} /></dd>
          </div>
          {p?.name && p.name !== app.name && (
            <div>
              <dt>{d.storeName}</dt>
              <dd>{p.name}</dd>
            </div>
          )}
          <div>
            <dt>{s.project}</dt>
            <dd><Link to={`/projeler/${app.project_id}`} className="app-link">{app.project_name}</Link></dd>
          </div>
        </dl>
        <div className="app-hero-block">
          <span>{s.currentStatus}</span>
          {st ? (
            <div className="flex flex-wrap items-center gap-2">
              <ReleaseBadge release={st} />
              {st.version && <span className="tabular font-medium text-white">{st.version}</span>}
              {st.track_tr && <span className="text-xs">{st.track_tr}</span>}
              {st.user_fraction != null && st.user_fraction < 1 && (
                <span className="text-xs">{s.rollout(String(Math.round(st.user_fraction * 1000) / 10))}</span>
              )}
            </div>
          ) : (
            <b className="app-off">{app.account_id ? s.noStatus : tr.apps.notMeasured}</b>
          )}
          {st?.state_at && <small>{s.since(tarihSaat(st.state_at))}</small>}
        </div>
        <div className="app-hero-block">
          <span>{s.publicState}</span>
          <div className="flex flex-wrap items-center gap-2">
            <AppStatus app={{ ...app, status: null, console: null }} />
            {p?.version && <span className="text-xs">{s.kpi.liveVersion(p.version)}</span>}
          </div>
          {p?.last_updated && <small>{d.lastUpdated(tarih(p.last_updated))}</small>}
        </div>
        <div className="app-hero-block app-rating">
          <span>{d.rating}</span>
          {rating !== null ? (
            <>
              <b>{rating.toFixed(1)}</b>
              <div className="app-stars"><i style={{ "--r": Math.min(1, rating / 5) } as CSSProperties} /></div>
              {p?.rating_count != null && <small>{d.votes(sayi(p.rating_count))}</small>}
            </>
          ) : (
            <b className="app-off">{tr.common.dash}</b>
          )}
        </div>
      </div>
    </section>
  );
}

function SrcRow({ n, tone, title, state, children, actions }: {
  n: number;
  tone: SrcTone;
  title: string;
  state: ReactNode;
  children?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <li className="app-src" data-tone={tone} style={{ "--i": n } as CSSProperties}>
      <span className="app-src-n">{String(n).padStart(2, "0")}</span>
      <i className="app-src-dot" aria-hidden />
      <div className="app-src-main">
        <div className="app-src-title">{title}</div>
        <div className="app-src-state">{state}</div>
        {children}
      </div>
      {actions && <div className="app-src-actions">{actions}</div>}
    </li>
  );
}

function AccountLink({ app }: { app: AppDetail }) {
  const can = useCan();
  const accounts = useAppStoreAccounts(can.admin);
  const update = useUpdateApp();
  if (!can.admin) return <p className="app-src-note">{d.adminOnly}</p>;
  const choices = (accounts.data ?? []).filter((a) => a.platform === app.platform);
  if (accounts.isSuccess && choices.length === 0) {
    return (
      <p className="app-src-note">
        {d.noAccounts}{" "}
        <Link to="/uygulamalar?sekme=accounts" className="app-link">{d.goAccounts}</Link>
      </p>
    );
  }
  return (
    <div className="app-src-inline">
      <Select
        aria-label={d.pickAccount}
        value=""
        disabled={update.isPending}
        onChange={(e) => { if (e.target.value) update.mutate({ id: app.id, account_id: Number(e.target.value) }); }}
      >
        <option value="">{d.pickAccount}</option>
        {choices.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
      </Select>
      {update.error && <ErrorNote error={update.error} />}
    </div>
  );
}

/** Veri kaynakları ve her birinin sıradaki adımı. */
export function CoveragePanel({ app }: { app: AppDetail }) {
  const can = useCan();
  const check = useCheckAppStoreListing(app.project_id);
  const p = app.public;
  const url = storeUrl(app);
  const failing = app.sync?.failing.length ?? 0;
  const c = app.console;

  const publicTone: SrcTone = p?.published === true ? "ok" : p?.published === false ? "bad" : "none";
  const accountTone: SrcTone = app.account_id ? "ok" : "none";
  const consoleTone: SrcTone = !c ? "none" : c.status_read_at ? "ok" : c.last_error ? "bad" : "none";
  const syncTone: SrcTone = !app.account_id ? "none" : failing > 0 ? "bad" : app.sync?.last_ok_at ? "ok" : "none";
  const tones = [publicTone, accountTone, ...(app.platform === "android" ? [consoleTone] : []), syncTone];
  const on = tones.filter((t) => t === "ok").length;

  return (
    <section className="hud-panel" aria-label={d.coverage}>
      <h2 className="hud-h2"><span>{d.coverage}</span><small>{d.coverageSub(on, tones.length)}</small></h2>
      <div className="app-cov" aria-hidden>
        {tones.map((t, i) => <i key={i} data-tone={t} style={{ "--i": i } as CSSProperties} />)}
      </div>
      <p className="app-src-note">{d.coverageIntro}</p>
      <ol className="app-srcs">
        <SrcRow
          n={1}
          tone={publicTone}
          title={d.src.public}
          state={
            publicTone === "ok" ? d.publicOk(p?.version ?? null)
              : publicTone === "bad" ? d.publicMissing
              : p?.error ? d.publicError : d.publicUnknown
          }
          actions={
            <>
              {url && (
                <a href={url} target="_blank" rel="noreferrer" className="hud-btn inline-flex items-center gap-1.5">
                  <ExternalLink className="size-3" />
                  {s.openStore}
                </a>
              )}
              {can.edit && (
                <Button size="sm" icon={<RefreshCw className="size-3.5" />} busy={check.isPending} onClick={() => check.mutate(app.id)}>
                  {d.checkNow}
                </Button>
              )}
            </>
          }
        >
          {publicTone === "bad" && !app.account_id && <p className="app-src-why">{d.publicMissingWhy}</p>}
          {p?.checked_at && <p className="app-src-note">{d.checkedAt(once(p.checked_at))}</p>}
          {check.isSuccess && <p className="app-src-note app-ok">{d.checkQueued}</p>}
          {check.error && <ErrorNote error={check.error} />}
        </SrcRow>

        <SrcRow n={2} tone={accountTone} title={d.src.account} state={app.account_label ? d.accountOk(app.account_label) : d.accountOff}>
          {!app.account_id && (
            <>
              <p className="app-src-why">{s.noAccountNote}</p>
              <AccountLink app={app} />
            </>
          )}
        </SrcRow>

        {app.platform === "android" && (
          <SrcRow
            n={3}
            tone={consoleTone}
            title={d.src.console}
            state={consoleTone === "ok" && c?.status_read_at ? d.consoleOk(once(c.status_read_at)) : consoleTone === "bad" ? d.consoleFail : d.consoleOff}
          />
        )}

        <SrcRow
          n={app.platform === "android" ? 4 : 3}
          tone={syncTone}
          title={d.src.sync}
          state={
            !app.account_id ? d.syncOff
              : failing > 0 ? d.syncFail(failing)
              : app.sync?.last_ok_at ? d.syncOk(once(app.sync.last_ok_at)) : d.syncNever
          }
        />
      </ol>
    </section>
  );
}

interface Kpi {
  label: string;
  value?: string;
  hint?: string;
  tone?: "warn" | "bad";
  /** Sayının hangi mağazadan olduğu (indirmeler). */
  platform?: AppStorePlatform;
}

/** Sayı şeridi: ölçülen değer parlak, ölçülmeyen soluk "Ölçülmedi"; hiçbiri ölçülmediyse tek açıklama. */
export function KpiStrip({ items }: { items: Kpi[] }) {
  const any = items.some((x) => x.value !== undefined);
  return (
    <section className="hud-panel" aria-label={d.kpis}>
      <h2 className="hud-h2"><span>{d.kpis}</span><small>{d.kpisSub}</small></h2>
      <div className="app-kpis" data-off={!any}>
        {items.map((x, i) => (
          <div key={x.label} className="app-kpi" data-tone={x.value !== undefined ? x.tone : undefined} style={{ "--i": i } as CSSProperties}>
            <span>{x.platform && <PlatformBadge platform={x.platform} />}{x.label}</span>
            <b data-off={x.value === undefined}>{x.value ?? tr.common.notMeasured}</b>
            {x.hint && <small>{x.hint}</small>}
          </div>
        ))}
      </div>
      {!any && <p className="app-src-note mt-2">{d.kpisOff}</p>}
    </section>
  );
}
