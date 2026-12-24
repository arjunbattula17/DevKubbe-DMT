// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { CheckCheck } from "lucide-react";
import { type CSSProperties, useMemo, useState } from "react";
import { actions, useAction, useNotifications } from "@/api/hooks";
import type { NotificationItem } from "@/api/types";
import { NOTE_LEVELS, NoteList, type NoteLevel, noteLevel, noteSource } from "@/components/NoteFeed";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { HudBackdrop } from "@/components/HudBackdrop";
import { PageHelp } from "@/features/onboarding/PageHelp";
import { tr } from "@/i18n/tr";
import { gun } from "@/lib/format";
import { LOCALE, TIME_ZONE } from "@/i18n/lang";

const n = tr.notifications;
const h = tr.notifications.hud;

/** Türkiye takvim günü (YYYY-MM-DD): "Bugün/Dün" ayrımı kullanıcının saatine değil Türkiye saatine göre. */
const TR_DAY = new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE, year: "numeric", month: "2-digit", day: "2-digit" });
const dayKey = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : TR_DAY.format(d);
};

/** Bugün ve dün (Türkiye); veri her yenilendiğinde yeniden hesaplanır (gece yarısını geçen açık sayfa). */
function recentDays(): [string, string] {
  const now = Date.now();
  return [TR_DAY.format(now), TR_DAY.format(now - 86_400_000)];
}

function dayLabel(key: string, today: string, yesterday: string): string {
  if (key === today) return h.today;
  if (key === yesterday) return h.yesterday;
  return key ? gun(key).toLocaleUpperCase(LOCALE) : tr.common.dash;
}

/** Liste zaten en yeni üstte gelir; ardışık aynı günler tek grupta toplanır. */
function groupByDay(items: NotificationItem[]): [string, NotificationItem[]][] {
  const out: [string, NotificationItem[]][] = [];
  for (const it of items) {
    const k = dayKey(it.ts);
    const last = out[out.length - 1];
    if (last && last[0] === k) last[1].push(it);
    else out.push([k, [it]]);
  }
  return out;
}

export function NotificationsPage() {
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [level, setLevel] = useState<NoteLevel | null>(null);
  const [source, setSource] = useState<string | null>(null);
  const notes = useNotifications(unreadOnly);
  const markAll = useAction(() => actions.post("/api/notifications/read", {}), [["notifications"]]);

  const data = notes.data;
  const stats = useMemo(() => {
    const items = data?.items ?? [];
    const levels: Record<NoteLevel, number> = { bad: 0, warn: 0, info: 0, ok: 0 };
    const sources = new Map<string, number>();
    for (const it of items) {
      levels[noteLevel(it)] += 1;
      const s = noteSource(it.kind);
      sources.set(s, (sources.get(s) ?? 0) + 1);
    }
    return { total: items.length, levels, sources: [...sources.entries()].sort((a, b) => b[1] - a[1]) };
  }, [data]);
  const { days, today, yesterday } = useMemo(() => {
    const shown = (data?.items ?? []).filter((it) => (!level || noteLevel(it) === level) && (!source || noteSource(it.kind) === source));
    const [t, y] = recentDays();
    return { days: groupByDay(shown), today: t, yesterday: y };
  }, [data, level, source]);
  // Süzgeç değişince listeler yeniden kurulur (animasyon "yeni geldi" saymasın).
  const filterKey = `${unreadOnly}:${level ?? ""}:${source ?? ""}`;

  return (
    <div className="hud-page dark">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      <h1 className="sr-only">{n.title}</h1>
      <header className="hud-panel hud-page-top">
        <div className="hud-brand" title={n.subtitle}>
          <span className="hud-glyph" aria-hidden>{tr.hud.glyph}</span>
          <span>{h.brand}</span>
          <em>{h.brandSub}</em>
        </div>
        <PageHelp extra={n.subtitle} />
        {data && (
          <div className="hud-status">
            <span className="hud-pill hud-mono">{h.pillTotal(stats.total)}</span>
            <span className="hud-pill hud-mono" data-tone={data.unread ? "warn" : "ok"}><i aria-hidden className="hud-dot" />{h.pillUnread(data.unread)}</span>
            <span className="hud-pill hud-mono" data-tone={stats.levels.bad ? "bad" : "ok"}><i aria-hidden className="hud-dot" />{h.pillIssues(stats.levels.bad)}</span>
          </div>
        )}
        <div className="hud-page-actions">
          <button type="button" className="hud-btn" aria-pressed={unreadOnly} onClick={() => setUnreadOnly((v) => !v)}>{h.unreadOnly}</button>
          <Button size="sm" icon={<CheckCheck className="size-3.5" />} disabled={!data?.unread} busy={markAll.isPending} onClick={() => markAll.mutate(undefined)}>
            {n.markAll}
          </Button>
        </div>
      </header>

      <div className="hud-page-grid">
        <aside className="hud-page-side">
          <section className="hud-panel" aria-label={h.summary}>
            <h2 className="hud-h2"><span>{h.summary}</span><small>{h.summarySub}</small></h2>
            <div className="hud-count-grid">
              {NOTE_LEVELS.map((l, k) => (
                <button
                  key={l}
                  type="button"
                  className="hud-count hud-count-elektro"
                  style={{ "--k": k } as CSSProperties}
                  data-tone={l === "info" ? undefined : l === "ok" ? "ok" : l}
                  data-zero={stats.levels[l] === 0}
                  aria-pressed={level === l}
                  onClick={() => setLevel(level === l ? null : l)}
                >
                  <b>{stats.levels[l]}</b>
                  <span>{h.levels[l]}</span>
                </button>
              ))}
            </div>
          </section>
          <section className="hud-panel" aria-label={h.sources}>
            <h2 className="hud-h2"><span>{h.sources}</span><small>{h.sourcesSub(stats.total)}</small></h2>
            {stats.sources.length === 0 ? <p className="hud-empty">{n.empty}</p> : (
              <ul className="hud-proj">
                <li>
                  <button type="button" aria-pressed={source === null} onClick={() => setSource(null)}>
                    <span className="hud-mono text-[10.5px] tracking-widest">{h.filterAll}</span>
                    <small>{stats.total}</small>
                  </button>
                </li>
                {stats.sources.map(([s, c]) => (
                  <li key={s}>
                    <button type="button" aria-pressed={source === s} onClick={() => setSource(source === s ? null : s)}>
                      <span className="truncate">{h.source[s] ?? s}</span>
                      <small>{c}</small>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </aside>

        <div className="hud-page-body">
          {notes.isLoading ? <Spinner /> : notes.error ? <ErrorNote error={notes.error} /> : stats.total === 0 ? (
            <section className="hud-panel"><p className="hud-empty">{n.empty}</p></section>
          ) : days.length === 0 ? (
            <section className="hud-panel"><p className="hud-empty">{h.noMatch}</p></section>
          ) : (
            days.map(([k, list]) => (
              <section key={`${filterKey}:${k}`} className="hud-panel" aria-label={dayLabel(k, today, yesterday)}>
                <h2 className="hud-h2" data-tone={k === today ? undefined : "dim"}>
                  <span>{dayLabel(k, today, yesterday)}</span>
                  <small>{h.dayCount(list.length)}</small>
                </h2>
                <NoteList items={list} expandable />
              </section>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
