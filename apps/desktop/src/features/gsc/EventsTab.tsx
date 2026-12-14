// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Trafik > Bildirimler (gsc-panel widget'ının Bildirimler sekmesi): yeni veri, dizine giren/çıkan sayfalar, site
 * uyarıları, dizine ekleme gönderimleri ve sitemap sağlığı; güne göre gruplu, en yeni önce. Okundu işareti yalnız
 * düğmeyle konur ve yalnız görünen okunmamışlara uygulanır (boş liste API'de "hepsi" demektir, asla gönderilmez).
 */
import type { UseQueryResult } from "@tanstack/react-query";
import { Bell, CheckCheck } from "lucide-react";
import { useMarkNotificationsRead } from "@/api/hooks";
import type { TrafficEvent } from "@/api/types";
import { SeverityBadge } from "@/components/status";
import { Badge, Button, Card, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { cn } from "@/lib/cn";
import { kacGunOnce, saat, tarih } from "@/lib/format";
import { EngineDot, t } from "./shared";
import { EventPulse } from "./TrafficTabsHud";

const ev = t.events;

function dayLabel(ts: string): string {
  const n = kacGunOnce(ts);
  return n === 0 ? ev.today : n === 1 ? ev.yesterday : tarih(ts);
}

function groupByDay(list: TrafficEvent[]): [string, TrafficEvent[]][] {
  const groups = new Map<string, TrafficEvent[]>();
  for (const e of list) {
    const key = dayLabel(e.ts);
    const items = groups.get(key);
    if (items) items.push(e);
    else groups.set(key, [e]);
  }
  return [...groups];
}

function EventRow({ e, onOpenSite }: { e: TrafficEvent; onOpenSite: (projectId: number) => void }) {
  const unread = !e.read_at;
  const projectId = e.project_id;
  return (
    <li className="trf-ev flex gap-3 py-2.5" data-sev={e.severity} data-unread={unread}>
      <span className="flex w-12 shrink-0 items-center gap-1.5 pt-0.5 text-xs text-muted">
        {e.engine ? <EngineDot engine={e.engine} /> : <span aria-hidden className="inline-block size-2 shrink-0" />}
        {saat(e.ts)}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          {unread && <span className="inline-block size-2 shrink-0 rounded-full bg-accent" role="img" aria-label={ev.unread} title={ev.unread} />}
          <span className={cn("text-sm", unread && "font-semibold")}>{e.title_tr}</span>
          {e.severity !== "info" && <SeverityBadge severity={e.severity} />}
          {e.imported && (
            <Badge tone="neutral" title={ev.importedHint}>
              {ev.imported}
            </Badge>
          )}
        </div>
        {e.body_tr && <p className="mt-0.5 whitespace-pre-line text-xs text-muted">{e.body_tr}</p>}
        <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-muted">
          {e.engine && <span>{t.engines[e.engine]}</span>}
          {projectId !== null && e.project_name && (
            <button type="button" className="text-accent hover:underline" title={ev.openSite} onClick={() => onOpenSite(projectId)}>
              {e.project_name}
            </button>
          )}
        </div>
      </div>
    </li>
  );
}

export function EventsTab({ events, onOpenSite }: { events: UseQueryResult<TrafficEvent[]>; onOpenSite: (projectId: number) => void }) {
  const mark = useMarkNotificationsRead();
  if (events.isLoading) return <Spinner />;
  if (events.error) return <ErrorNote error={events.error} />;
  const list = events.data ?? [];
  if (list.length === 0) {
    return (
      <Card>
        <EmptyState icon={<Bell className="size-6" />} title={ev.empty} hint={ev.emptyHint} />
      </Card>
    );
  }
  const unreadIds = list.filter((e) => !e.read_at).map((e) => e.id);
  return (
    <Card
      title={ev.title}
      actions={
        unreadIds.length > 0 && (
          <Button
            size="sm"
            icon={<CheckCheck className="size-3.5" />}
            busy={mark.isPending}
            onClick={() => {
              if (unreadIds.length > 0) mark.mutate(unreadIds);
            }}
          >
            {ev.markRead(unreadIds.length)}
          </Button>
        )
      }
    >
      <ErrorNote error={mark.error} />
      <EventPulse events={list} />
      <div className="trf-events space-y-4">
        {groupByDay(list).map(([label, items]) => (
          <section key={label}>
            <h4 className="border-b border-line pb-1 text-xs font-medium uppercase tracking-wide text-muted">{label}</h4>
            <ul className="divide-y divide-line">
              {items.map((e) => (
                <EventRow key={e.id} e={e} onOpenSite={onOpenSite} />
              ))}
            </ul>
          </section>
        ))}
      </div>
      <p className="mt-3 text-xs text-muted">{ev.note}</p>
    </Card>
  );
}
