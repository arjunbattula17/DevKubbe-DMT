// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Ana sayfa "Canlı operasyon": sunucu ve sitelerin gerçek durumu. Kaynaklar: 5 dakikalık ana sayfa erişilebilirlik
 * kontrolü ve günlük SSL (`/api/uptime`), Coolify izleme (`/api/coolify/overview`), toplu push'un deploy sırası,
 * yerel depoların git durumu (fetch'siz) ve git izlemenin gördüğü son commitler (`/api/git/recent`).
 * Ölçülmeyen ya da okunamayan değer "—"dir; yeşil yalnız ölçülmüş "sorun yok"tan gelir (kural 6).
 */
import { useMemo } from "react";
import { Link } from "react-router";
import { useCoolifyOverview, useDeployQueue, useGitRecent, useLocalRepoQuick, useUptime } from "@/api/hooks";
import { tr } from "@/i18n/tr";
import { gunKaldi, once, sayi } from "@/lib/format";

const o = tr.hud.ops;
type Tone = "ok" | "warn" | "bad" | undefined;

export interface OpsRow {
  key: string;
  label: string;
  value: string;
  sub?: string;
  tone?: Tone;
  to: string;
}

export interface OpsPill {
  key: string;
  text: string;
  tone?: Tone;
  title?: string;
  to: string;
}

const listNames = (names: string[], max = 3) =>
  names.length > max ? `${names.slice(0, max).join(", ")} +${names.length - max}` : names.join(", ");

/** Canlı operasyon verisini tek yerde toplar (rozetler ve panel satırları aynı hesaptan). */
export function useLiveOps() {
  const uptime = useUptime(undefined, 24);
  const coolify = useCoolifyOverview();
  const queue = useDeployQueue();
  const repos = useLocalRepoQuick(true);
  const commits = useGitRecent(5);

  return useMemo(() => {
    const rows: OpsRow[] = [];
    const pills: OpsPill[] = [];

    // Siteler: her projenin son ana sayfa kontrolü.
    const checked = (uptime.data?.summary ?? []).filter((s) => s.last);
    const down = checked.filter((s) => !s.last?.ok);
    const avg = checked.length ? checked.reduce((t, s) => t + (s.uptime ?? 0), 0) / checked.length : null;
    if (uptime.data && checked.length) {
      const tone: Tone = down.length ? "bad" : "ok";
      rows.push({
        key: "sites", label: o.sites, value: `${sayi(checked.length - down.length)} / ${sayi(checked.length)}`, tone, to: "/kontroller",
        sub: down.length ? o.sitesDown(listNames(down.map((s) => s.name))) : o.sitesAllUp(avg === null ? tr.common.dash : (avg * 100).toFixed(1)),
      });
      pills.push({ key: "sites", text: o.pillSites(checked.length - down.length, checked.length), tone, to: "/kontroller",
        title: down.length ? o.sitesDown(down.map((s) => s.name).join(", ")) : undefined });
    } else {
      rows.push({ key: "sites", label: o.sites, value: tr.common.dash, sub: uptime.isError ? undefined : o.sitesNotMeasured, to: "/kontroller" });
      pills.push({ key: "sites", text: o.pillSitesNone, to: "/kontroller" });
    }

    // SSL: sertifika bitiş tarihi (günlük kontrol).
    const tls = uptime.data?.tls ?? [];
    const read = tls.filter((t) => t.not_after);
    const soon = read.filter((t) => (gunKaldi(t.not_after) ?? 99) < 14);
    const tlsErr = tls.filter((t) => t.error && !t.not_after).length;
    rows.push(read.length
      ? {
          key: "ssl", label: o.ssl, value: `${sayi(read.length - soon.length)} / ${sayi(read.length)}`, to: "/kontroller",
          tone: soon.length ? "warn" : tlsErr ? "warn" : "ok",
          sub: soon.length ? o.sslSoon(listNames(soon.map((t) => t.host))) : tlsErr ? o.sslErr(tlsErr) : o.sslOk,
        }
      : { key: "ssl", label: o.ssl, value: tr.common.dash, sub: tlsErr ? o.sslErr(tlsErr) : o.sslNotMeasured, tone: tlsErr ? "warn" : undefined, to: "/kontroller" });

    // Coolify sunucuları: son bağlantı hatası yoksa bağlı.
    const servers = (coolify.data?.servers ?? []).filter((s) => s.enabled);
    const bad = servers.filter((s) => s.last_error || !s.last_ok_at);
    if (servers.length) {
      const tone: Tone = bad.length ? "bad" : "ok";
      const apps = servers.reduce((t, s) => t + s.app_count, 0);
      rows.push({ key: "coolify", label: o.coolify, value: `${sayi(servers.length - bad.length)} / ${sayi(servers.length)}`, tone, to: "/yayin",
        sub: bad.length ? o.coolifyErr(listNames(bad.map((s) => s.name))) : o.coolifyOk(apps) });
      pills.push({ key: "coolify", text: o.pillCoolify(servers.length - bad.length, servers.length), tone, to: "/yayin",
        title: bad.map((s) => `${s.name}: ${s.last_error ?? ""}`).join("\n") || undefined });
    } else {
      rows.push({ key: "coolify", label: o.coolify, value: tr.common.dash, sub: coolify.isSuccess ? o.coolifyNone : undefined, to: "/yayin" });
      if (coolify.isSuccess) pills.push({ key: "coolify", text: o.pillCoolifyNone, to: "/yayin" });
    }

    // Deploy: süren (Coolify'da aktif), son deploy'u başarısız olan uygulamalar ve toplu push sırası.
    const apps = coolify.data?.apps ?? [];
    const running = apps.filter((a) => a.active).length;
    const failed = apps.filter((a) => a.latest?.status === "failed").length;
    const queued = (queue.data?.trains ?? []).reduce((t, tr2) => t + tr2.items.length + (tr2.current ? 1 : 0), 0);
    const last = apps
      .filter((a) => a.latest?.created_at)
      .sort((a, b) => String(b.latest?.created_at).localeCompare(String(a.latest?.created_at)))[0];
    if (coolify.isSuccess && apps.length) {
      const tone: Tone = failed ? "bad" : running || queued ? "warn" : "ok";
      const parts = [
        running ? o.deployRunning(running) : null,
        queued ? o.deployQueued(queued) : null,
        failed ? o.deployFailed(failed) : null,
        last ? o.deployLast(last.project_name ?? last.name, once(last.latest?.created_at)) : o.deployNone,
      ].filter(Boolean);
      rows.push({ key: "deploy", label: o.deploys, value: sayi(running + queued), tone, sub: parts.join(" · "), to: "/yayin" });
      pills.push({
        key: "deploy", to: "/yayin", tone: failed ? "bad" : running ? "warn" : "ok",
        text: failed ? o.pillDeployFailed(failed) : running ? o.pillDeployRunning(running) : o.pillDeployIdle,
      });
    } else {
      rows.push({ key: "deploy", label: o.deploys, value: tr.common.dash, sub: coolify.isSuccess ? o.coolifyNone : undefined, to: "/yayin" });
    }

    // Bekleyen push: uzak dalın önünde olan ya da değişikliği commitlenmemiş yerel depolar (fetch'siz okuma).
    const list = repos.data?.repos ?? [];
    const waiting = list.filter((r) => !r.error && (r.ahead > 0 || r.dirty_count > 0));
    if (repos.data && list.length) {
      rows.push({ key: "push", label: o.push, value: sayi(waiting.length), tone: waiting.length ? "warn" : "ok", to: "/yayin",
        sub: waiting.length ? o.pushNames(listNames(waiting.map((r) => r.name), 4)) : o.pushNone });
      if (waiting.length) pills.push({ key: "push", text: o.pillPush(waiting.length), tone: "warn", to: "/yayin" });
    } else {
      rows.push({ key: "push", label: o.push, value: tr.common.dash, sub: repos.isError ? o.pushUnknown : repos.data ? o.pushNoRepo : undefined, to: "/yayin" });
    }

    return { rows, pills, commits: commits.data, commitsLoaded: commits.isSuccess };
  }, [uptime.data, uptime.isError, coolify.data, coolify.isSuccess, queue.data, repos.data, repos.isError, commits.data, commits.isSuccess]);
}

export function OpsPills({ pills }: { pills: OpsPill[] }) {
  return (
    <>
      {pills.map((p) => (
        <Link key={p.key} to={p.to} className="hud-pill hud-mono" data-tone={p.tone} title={p.title}>
          <i aria-hidden className="hud-dot" />
          {p.text}
        </Link>
      ))}
    </>
  );
}

export function OpsRows({ rows }: { rows: OpsRow[] }) {
  return (
    <ul className="hud-telemetry">
      {rows.map((r) => (
        <li key={r.key} className="hud-tm" data-tone={r.tone}>
          <Link to={r.to} className="hud-tm-head hud-ops-link">
            <span className="hud-tm-label">
              <i aria-hidden className="hud-ops-dot" />
              {r.label}
            </span>
            <span className="hud-tm-value hud-mono">{r.value}</span>
          </Link>
          {r.sub && <div className="hud-tm-sub">{r.sub}</div>}
        </li>
      ))}
    </ul>
  );
}

export function RecentCommits({ data, loaded }: { data: ReturnType<typeof useLiveOps>["commits"]; loaded: boolean }) {
  if (!loaded || !data) return <p className="hud-empty">{tr.common.dash}</p>;
  if (!data.commits.length) return <p className="hud-empty">{data.watching ? o.commitsEmpty : o.commitsNotWatched}</p>;
  return (
    <ol className="hud-commits">
      {data.commits.map((c) => {
        const who = c.user_display ?? c.username ?? c.pusher_login ?? c.author ?? tr.common.dash;
        return (
          <li key={`${c.project_id}:${c.sha}`}>
            <Link to={`/projeler/${c.project_id}`} title={o.commitTitle(c.project_name, who, c.sha.slice(0, 7))}>
              <span className="hud-commit-meta hud-mono">
                <b>{c.project_name}</b>
                <time dateTime={c.committed_at ?? c.detected_at}>{once(c.committed_at ?? c.detected_at)}</time>
              </span>
              <span className="hud-commit-subject">{c.subject ?? tr.common.dash}</span>
            </Link>
          </li>
        );
      })}
    </ol>
  );
}
