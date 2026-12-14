// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sistem Durumu (Faz 66: siber tanılama konsolu görünümü, stiller `cyber.css`): üstte genel durum şeridi (kaç sorun, kaç uyarı), altında anlamlı gruplara ayrılmış denetimler
 * (sorunlu grup ve denetim önce) ve her sorunun düzeltileceği yere bağlantı; yanda kısa sistem bilgisi.
 * Ölçülmeyen ya da kurulmamış denetim asla "sağlıklı" görünmez (kural 6). */
import { ArrowRight, RefreshCw } from "lucide-react";
import { type CSSProperties, type ReactNode, useMemo } from "react";
import { Link } from "react-router";
import { useHealth, useSystemInfo } from "@/api/hooks";
import type { HealthCheck, HealthStatus } from "@/api/types";
import { SkeletonBadge, SkeletonBlock, SkeletonLine } from "@/components/Skeleton";
import { HudPulse } from "@/components/HudSignals";
import { HealthBadge } from "@/components/status";
import { Button, ErrorNote, Page, PageHeader } from "@/components/ui";
import { useAuth } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, tarihSaat } from "@/lib/format";
import { PUBLIC_UPDATE_CONFIGURED } from "@/lib/updateSource";
import { APP_VERSION, isOlder } from "@/lib/version";
import { fixLink, groupChecks, type HealthGroup, tally } from "./healthGroups";
import { useUpdateInfo } from "./updates";
import "./cyber.css";

const h = tr.health;

/** Güncelleme denetimi arayüzde hesaplanır: sürüm karşılaştırması uygulamanın kendi sürümüyle yapılır. */
function useUpdateCheck(): HealthCheck | null {
  const auth = useAuth();
  const info = useUpdateInfo();
  const { server } = auth;
  const { isLoading, data: d } = info;
  return useMemo(() => {
    const make = (status: HealthStatus, detail: string): HealthCheck => ({ key: "app_update", label_tr: h.updateCheck, status, detail_tr: detail });
    if (!server && !PUBLIC_UPDATE_CONFIGURED) return make("not_configured", h.updateLocal(APP_VERSION));
    if (isLoading) return null;
    if (!d) return make("not_configured", h.updateUnknown(APP_VERSION));
    if (!d.available || !d.version) return make("not_configured", h.updateNone(APP_VERSION));
    if (isOlder(APP_VERSION, d.version)) return make("warning", h.updateAvailable(APP_VERSION, d.version));
    return make("ok", h.updateLatest(APP_VERSION));
  }, [server, isLoading, d]);
}

const DOT: Record<HealthStatus, string> = {
  ok: "ok",
  warning: "warn",
  error: "bad",
  not_configured: "off",
  pending_phase: "off",
};

/** Tehdit paneli (Faz 66, siber konsol): solda durum çekirdeği (halka dilimleri gerçek denetim sayıları), ortada
 * özet ve nabız, sağda sayaçlar. Durum kelimesi ve renk yalnız ölçülmüş denetimlerden; kapalı denetim sağlıklı sayılmaz. */
function Banner({ checks, updatedAt }: { checks: HealthCheck[]; updatedAt: number }) {
  const n = tally(checks);
  const level = n.errors ? "bad" : n.warnings ? "warn" : "ok";
  const title = n.errors ? h.bannerError(n.errors + n.warnings) : n.warnings ? h.bannerWarn(n.warnings) : h.bannerOk;
  const body = n.errors || n.warnings ? h.bannerProblemsBody(n.errors, n.warnings) : h.bannerOkBody(n.ok, n.off);
  const at = updatedAt > 0 ? new Date(updatedAt).toISOString() : null;
  const total = n.ok + n.warnings + n.errors + n.off;
  const R = 46;
  const C = 2 * Math.PI * R;
  let acc = 0;
  const segs = ([["bad", n.errors], ["warn", n.warnings], ["ok", n.ok], ["off", n.off]] as const)
    .map(([k, v]) => {
      const len = total ? (v / total) * C : 0;
      const seg = { k, len, off: acc };
      acc += len;
      return seg;
    })
    .filter((x) => x.len > 0);
  return (
    <section role="status" className="cy-threat" data-level={level}>
      <i className="cy-scan" aria-hidden />
      <div className="cy-core" role="img" aria-label={h.cyber.ringLabel(n.ok, n.warnings, n.errors, n.off)}>
        <svg viewBox="0 0 120 120" aria-hidden>
          <circle className="cy-core-outer" cx={60} cy={60} r={57} />
          <circle className="cy-core-dash" cx={60} cy={60} r={53} />
          <circle className="cy-core-track" cx={60} cy={60} r={R} />
          {segs.map((s) => (
            <circle key={s.k} className="cy-core-seg" data-k={s.k} cx={60} cy={60} r={R}
              strokeDasharray={`${Math.max(s.len - 1.5, 0.6).toFixed(2)} ${C.toFixed(2)}`} strokeDashoffset={(-s.off).toFixed(2)}
              transform="rotate(-90 60 60)" />
          ))}
          <circle className="cy-core-inner" cx={60} cy={60} r={36} />
        </svg>
        <span className="cy-core-word" data-text={h.cyber.state[level]}>{h.cyber.state[level]}</span>
      </div>
      <div className="cy-threat-main">
        <span className="cy-label">{h.cyber.level}</span>
        <div className="cy-threat-title">{title}</div>
        <div className="cy-threat-body">{body}</div>
        <div className="cy-threat-foot">
          <HudPulse tone={level} />
          {at && <span className="cy-dim" title={tarihSaat(at)}>{h.checkedAt(once(at))}</span>}
        </div>
      </div>
      <dl className="cy-counters">
        {([["ok", n.ok], ["warn", n.warnings], ["bad", n.errors], ["off", n.off]] as const).map(([k, v]) => (
          <div key={k} data-k={k} data-zero={v === 0}>
            <dt>{h.cyber.counters[k]}</dt>
            <dd className="hud-mono">{String(v).padStart(2, "0")}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function CheckRow({ check, i }: { check: HealthCheck; i: number }) {
  const fix = fixLink(check);
  return (
    <li className="cy-row" data-k={DOT[check.status]} style={{ "--i": Math.min(i, 14) } as CSSProperties}>
      <span className="cy-tag hud-mono" aria-hidden>{`[${h.cyber.tag[check.status] ?? "--"}]`}</span>
      <div className="min-w-0 flex-1">
        <div className="cy-row-label">{check.label_tr}</div>
        <div className="cy-row-detail">{check.detail_tr}</div>
        {fix && (
          <Link to={fix.to} className="cy-fix">
            {`${h.fix} · ${h.goTo[fix.label]}`}
            <ArrowRight className="size-3" />
          </Link>
        )}
      </div>
      <HealthBadge status={check.status} />
    </li>
  );
}

/** Terminal grubu: komut satırı başlığı (`root@devkubbe:~$ diag --grup …`), satırlar sırayla yazılır gibi belirir. */
function GroupCard({ group, offset }: { group: HealthGroup; offset: number }) {
  const tone = group.errors ? "bad" : group.warnings ? "warn" : "ok";
  return (
    <section className="cy-term" data-tone={tone}>
      <header className="cy-term-head">
        <span className="cy-term-dots" aria-hidden><i /><i /><i /></span>
        <span className="cy-prompt hud-mono" aria-hidden>{`${h.cyber.prompt} ${h.cyber.cmd}`}</span>
        <h2 className="cy-term-title" title={h.groupHint[group.key]}>{h.groups[group.key]}</h2>
        <span className="cy-term-state hud-mono" data-tone={tone}>{h.groupState(group.errors, group.warnings, group.checks.length)}</span>
      </header>
      <ul className="cy-term-body">
        {group.checks.map((c, k) => <CheckRow key={c.key} check={c} i={offset + k} />)}
      </ul>
    </section>
  );
}

function InfoRow({ label, children, mono }: { label: string; children: ReactNode; mono?: boolean }) {
  return (
    <div className="cy-spec-row">
      <dt>{label}</dt>
      <dd className={cn(mono && "cy-spec-path")}>{children}</dd>
    </div>
  );
}

function SystemInfoCard() {
  const info = useSystemInfo();
  const auth = useAuth();
  const d = info.data;
  const i = h.info;
  return (
    <section className="cy-term cy-spec" data-tone="ok">
      <header className="cy-term-head">
        <span className="cy-term-dots" aria-hidden><i /><i /><i /></span>
        <span className="cy-prompt hud-mono" aria-hidden>{`${h.cyber.prompt} ${h.cyber.infoCmd}`}</span>
        <h2 className="cy-term-title">{h.infoTitle}</h2>
        <Link to="/ayarlar/hakkinda" className="cy-fix">{h.moreInfo}</Link>
      </header>
      <div className="cy-term-body">
        {info.error ? <ErrorNote error={info.error} /> : !d ? (
          <SkeletonBlock className="space-y-3">
            {Array.from({ length: 6 }, (_, k) => (
              <div key={k} className="space-y-1">
                <SkeletonLine className="h-2.5 w-20" />
                <SkeletonLine className={k % 2 ? "w-32" : "w-48"} />
              </div>
            ))}
          </SkeletonBlock>
        ) : (
          <dl>
            <InfoRow label={i.version}>{d.version}</InfoRow>
            <InfoRow label={i.mode}>{`${auth.server ? i.modeServer : i.modeDesktop}${d.dev ? ` · ${i.modeDev}` : ""}`}</InfoRow>
            <InfoRow label={i.started}><span title={tarihSaat(d.started_at)}>{once(d.started_at)}</span></InfoRow>
            <InfoRow label={i.schema}>{d.schema_version}</InfoRow>
            <InfoRow label={i.python}>{d.python}</InfoRow>
            <InfoRow label={i.sqlite}>{d.sqlite}</InfoRow>
            <InfoRow label={i.dataRoot} mono>{d.data_root}</InfoRow>
            <InfoRow label={i.db} mono>{d.db_path}</InfoRow>
            <InfoRow label={i.backups} mono>{d.backups_dir}</InfoRow>
            <InfoRow label={i.logs} mono>{d.logs_dir}</InfoRow>
          </dl>
        )}
        <div className="cy-eof hud-mono" aria-hidden>{h.cyber.eof}<i className="cy-cursor" /></div>
      </div>
    </section>
  );
}

function HealthSkeleton() {
  return (
    <SkeletonBlock label={h.loading} className="space-y-5">
      <SkeletonLine className="h-16 rounded-xl" />
      {Array.from({ length: 3 }, (_, g) => (
        <div key={g} className="rounded-xl border border-line bg-panel p-4 shadow-sm">
          <SkeletonLine className="mb-4 h-4 w-48" />
          {Array.from({ length: 3 }, (_, k) => (
            <div key={k} className="flex items-center gap-3 py-2.5">
              <SkeletonLine className="size-2 rounded-full" />
              <div className="flex-1 space-y-1.5">
                <SkeletonLine className="h-3.5 w-48" />
                <SkeletonLine className="w-72" />
              </div>
              <SkeletonBadge />
            </div>
          ))}
        </div>
      ))}
    </SkeletonBlock>
  );
}

export function HealthPage() {
  const health = useHealth();
  const update = useUpdateCheck();
  const checks = useMemo(() => [...(health.data?.checks ?? []), ...(update ? [update] : [])], [health.data, update]);
  const groups = useMemo(() => groupChecks(checks), [checks]);
  // Satırların "yazılma" kademesi gruplar boyunca sürer (her grup kaldığı yerden başlar).
  const offsets = groups.map((_, k) => groups.slice(0, k).reduce((n, g) => n + g.checks.length, 0));
  return (
    <Page width="wide">
      <PageHeader
        title={h.title}
        subtitle={h.intro}
        actions={
          <>
            <span className="cy-console-tag hud-mono">{h.cyber.console}</span>
            <Button icon={<RefreshCw className="size-4" />} busy={health.isFetching} onClick={() => void health.refetch()}>
              {h.recheck}
            </Button>
          </>
        }
      />
      <ErrorNote error={health.error} />
      <div className="hud-cyber grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        {health.data ? (
          <div className="space-y-4">
            <Banner checks={checks} updatedAt={health.dataUpdatedAt} />
            {groups.map((g, k) => <GroupCard key={g.key} group={g} offset={offsets[k] ?? 0} />)}
          </div>
        ) : health.error ? <div /> : <HealthSkeleton />}
        <SystemInfoCard />
      </div>
    </Page>
  );
}
