// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulamalar bölümü (Faz 48) ortak parçaları: durum rozeti, platform rozeti, ölçülmemiş = "—" (kural 6). */
import { Apple, Smartphone } from "lucide-react";
import type { AppConsoleSeverity, AppConsoleSummary, AppRelease, AppStorePlatform, AppSum, AppSummary, AppTone } from "@/api/types";
import { Badge, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";

const s = tr.apps;

export const TONE: Record<AppTone, Tone> = { ok: "ok", wait: "info", bad: "bad", neutral: "neutral" };

/** Android/iOS etiketi: her yerde aynı renk ve yazı (renkler `apps-hud.css` `--app-android`/`--app-ios`; durum renklerinden
 *  ayrı, birbirinden renk körlüğünde de ayrılır). */
export function PlatformBadge({ platform }: { platform: AppStorePlatform }) {
  const Icon = platform === "ios" ? Apple : Smartphone;
  return (
    <span className="app-plat" data-platform={platform}>
      <Icon aria-hidden />
      {s.platformShort[platform]}
    </span>
  );
}

export function ReleaseBadge({ release }: { release: Pick<AppRelease, "tone" | "state_tr" | "state"> }) {
  return (
    <Badge tone={TONE[release.tone]} title={release.state ?? undefined}>
      {release.state_tr}
    </Badge>
  );
}

export const SEVERITY_TONE: Record<AppConsoleSeverity, Tone> = {
  error: "bad",
  warning: "warn",
  info: "info",
  unknown: "neutral",
  resolved: "ok",
};

/** Faz 48b: Play Console'dan okunan durum ve etkin politika sorunu sayısı. Hiç okunmadıysa hiçbir şey göstermez
 *  (ayrıntıda "Okunmadı" yazar); okunmuş 0 sorun rozet üretmez. */
export function ConsoleBadges({ info }: { info: AppConsoleSummary | null }) {
  if (!info) return null;
  return (
    <>
      {info.status_code && (
        <Badge tone={TONE[info.tone]} title={info.status_text ?? undefined}>{s.console.badge(info.status_tr)}</Badge>
      )}
      {info.active_issues !== null && info.active_issues > 0 && (
        <Badge tone={info.worst ? SEVERITY_TONE[info.worst] : "warn"}>{s.console.activeIssues(info.active_issues)}</Badge>
      )}
    </>
  );
}

function OfficialStatus({ app }: { app: AppSummary }) {
  if (app.status) {
    return (
      <>
        <ReleaseBadge release={app.status} />
        {app.status.version && <span className="tabular text-xs text-muted">{app.status.version}</span>}
        {app.status.kind === "track" && app.status.track !== "production" && app.status.track_tr && (
          <Badge tone="neutral">{app.status.track_tr}</Badge>
        )}
      </>
    );
  }
  const published = app.public?.published;
  if (published === true) return <Badge tone="ok">{s.published}</Badge>;
  if (published === false && app.account_id) return <Badge tone="neutral">{s.notPublic}</Badge>;
  if (published === false) return <Badge tone="bad">{s.notFound}</Badge>;
  // Play Console durumu okunduysa "Ölçülmedi" yerine yalnız o gösterilir.
  if (app.console?.status_code) return null;
  return <Badge tone="neutral">{s.notMeasured}</Badge>;
}

/** Listede gösterilen durum: resmi hesap varsa son sürümün mağaza durumu, yoksa herkese açık sayfanın sonucu;
 *  Android'de yanında Play Console'un inceleme/politika durumu. */
export function AppStatus({ app }: { app: AppSummary }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <OfficialStatus app={app} />
      <ConsoleBadges info={app.console} />
    </div>
  );
}

/** Son 7 günün indirmesi; haftanın kaç günü ölçüldüyse onu yazar. */
export function WeekSum({ v, className }: { v: AppSum | null | undefined; className?: string }) {
  if (!v) return null;
  return <small className={className} title={s.hud.weekHint(v.days_measured)}>{s.hud.weekShort(v.total, v.days_measured)}</small>;
}

export const sumText = (v: AppSum | null | undefined) => (v ? sayi(v.total) : tr.common.dash);

export const appTone = (app: AppSummary): AppTone | null => {
  const c = app.console;
  if (c && (c.tone === "bad" || c.worst === "error")) return "bad";
  if (app.status) return app.status.tone;
  if (app.public?.published === false && !app.account_id) return "bad";
  if (c?.status_code) return c.tone;
  return null;
};

/** HUD kart tonu: dört kova. Durumu okunmamış uygulama "none"dur, asla "ok" sayılmaz (kural 6). */
export const CARD_TONES = ["bad", "wait", "ok", "none"] as const;
export type CardTone = (typeof CARD_TONES)[number];
export const cardTone = (app: AppSummary): CardTone => {
  const t = appTone(app);
  if (t === "bad" || t === "wait" || t === "ok") return t;
  // Resmi durum yok ama herkese açık mağaza sayfası okunmuş ve yayında: ölçülmüş "yayında".
  return t === null && app.public?.published === true ? "ok" : "none";
};

export const COLORS = {
  primary: "#2a78d6",
  secondary: "#eb6834",
  tertiary: "#008300",
  quaternary: "#9a6bd6",
};
