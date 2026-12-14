// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import {
  AlertTriangle,
  Archive,
  Bell,
  Bug,
  CalendarClock,
  CheckCircle2,
  Download,
  GitCommitHorizontal,
  Globe,
  Info,
  ListChecks,
  Mail,
  Monitor,
  OctagonAlert,
  Radar,
  Rocket,
  Search,
  ShieldAlert,
  Smartphone,
  TerminalSquare,
  type LucideIcon,
} from "lucide-react";
import { memo, useState, type CSSProperties } from "react";
import type { NotificationItem } from "@/api/types";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, tarihSaat } from "@/lib/format";

/**
 * Bildirim akışı (Faz 66): zil paneli ve Bildirimler sayfası aynı kartı kullanır.
 * Animasyon yalnız CSS'tir (kütüphane yok): ilk açılışta kartlar sırayla belirir, sonradan gelen bildirim
 * üstte yer açarak (satır yüksekliği 0 → tam) iner. React anahtarları sabit olduğundan mevcut kartlar
 * yeniden canlanmaz; yenileme ve okundu işareti animasyon tetiklemez.
 */

export type NoteLevel = "bad" | "warn" | "info" | "ok";
export const NOTE_LEVELS: NoteLevel[] = ["bad", "warn", "info", "ok"];
export const noteLevel = (n: NotificationItem): NoteLevel =>
  n.severity === "error" || n.severity === "critical" ? "bad" : n.severity === "warning" ? "warn" : n.severity === "success" ? "ok" : "info";

/** Bildirim türünün ön eki → kaynak grubu (çekirdek `notifications.py` kataloğu). */
const SOURCE_OF: Record<string, string> = {
  site: "site", crawl: "site", sitemaps: "site",
  findings: "findings",
  coolify: "coolify",
  repo: "git",
  gsc: "gsc", indexing: "gsc", growth: "gsc",
  appstore: "apps",
  calendar: "calendar",
  task: "tasks", review: "tasks",
  claude: "claude",
  inbox: "inbox",
  radar: "radar",
  updates: "updates",
  backup: "backup", transfer: "backup",
  auth: "security",
  uitest: "uitest",
  job: "system", notifications: "system", legacy: "system",
};
export const noteSource = (kind: string): string => SOURCE_OF[kind.split(".")[0] ?? ""] ?? "other";

const SOURCE_ICON: Record<string, LucideIcon> = {
  site: Globe, findings: Bug, coolify: Rocket, git: GitCommitHorizontal, gsc: Search, apps: Smartphone,
  calendar: CalendarClock, tasks: ListChecks, claude: TerminalSquare, inbox: Mail, radar: Radar, updates: Download,
  backup: Archive, security: ShieldAlert, uitest: Monitor,
};
const LEVEL_ICON: Record<NoteLevel, LucideIcon> = { bad: OctagonAlert, warn: AlertTriangle, info: Info, ok: CheckCircle2 };

/** Uzun gövde (ör. 100 sayfalık liste, deploy günlüğü) kesilir; sayfada "devamını göster" açar. */
const LONG_BODY = 240;

const NoteItem = memo(function NoteItem({ n, i, enter, expandable }: { n: NotificationItem; i: number; enter: "pop" | "push"; expandable: boolean }) {
  const [open, setOpen] = useState(false);
  const level = noteLevel(n);
  const Icon = SOURCE_ICON[noteSource(n.kind)] ?? (level === "info" ? Bell : LEVEL_ICON[level]);
  const body = n.body_tr ?? "";
  const long = expandable && (body.length > LONG_BODY || body.split("\n").length > 3);
  return (
    <li className="hud-note" data-tone={level} data-unread={!n.read_at} data-enter={enter} style={{ "--i": Math.min(i, 10) } as CSSProperties}>
      <div className="hud-note-clip">
        <div className="hud-note-card">
          <span className="hud-note-icon" role="img" aria-label={tr.status.severity[n.severity] ?? n.severity} title={tr.status.severity[n.severity] ?? n.severity}>
            <Icon className="size-4" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <div className="hud-note-head">
              <span className="hud-note-title">{n.title_tr}</span>
              <time className="hud-note-time" dateTime={n.ts} title={tarihSaat(n.ts)}>{once(n.ts)}</time>
            </div>
            {body && <p className={cn("hud-note-body", expandable ? long && !open && "line-clamp-3" : "line-clamp-2")}>{body}</p>}
            {long && (
              <button type="button" className="hud-note-more" onClick={() => setOpen((v) => !v)}>
                {open ? tr.notifications.less : tr.notifications.more}
              </button>
            )}
          </div>
          {!n.read_at && <span role="img" aria-label={tr.notifications.unread} title={tr.notifications.unread} className="hud-note-unread" />}
        </div>
      </div>
    </li>
  );
});

/**
 * Kart listesi. İlk çizimdeki kimlikler "pop" (sırayla belirme), sonradan gelenler "push" (yer açarak inme).
 * Süzgeç değişince liste `key` ile yeniden kurulmalı (yoksa tüm yeni liste "push" sayılır).
 */
export function NoteList({ items, expandable = false, label }: { items: NotificationItem[]; expandable?: boolean; label?: string }) {
  const [initial] = useState(() => new Set(items.map((n) => n.id)));
  return (
    <ul className="hud-notes" aria-label={label}>
      {items.map((n, i) => (
        <NoteItem key={n.id} n={n} i={i} enter={initial.has(n.id) ? "pop" : "push"} expandable={expandable} />
      ))}
    </ul>
  );
}
