// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Dizin (Faz 40): "Raporu oku", "Sorunu çöz", "Düzeltmeyi uygula" ve sitemap gönderimi
 * tıklamalarının geçmişi. `LastClicks` nedenler kartının üstünde her düğmenin en son ne zaman tıklandığını,
 * `RecentActivity` ise sitemap kartının üstünde son 3 işlemi gösterir; tıklayınca liste ve satır ayrıntısı açılır.
 * Veri çekirdekte tıklama başına gruplanır (bkz. core/src/pcc/indexing/reasons_activity.py). */
import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { useIndexActivity } from "@/api/hooks";
import type { IndexActivityItem, IndexActivityKind, IndexActivityState } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorNote, Progress, Spinner, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, sayi, tarihSaat } from "@/lib/format";

const ac = tr.searchConsole.reasons.activity;
const FIRST = 3;
const LAST_KINDS: IndexActivityKind[] = ["rapor", "coz", "dogrula"];

const TONE: Record<IndexActivityState, Tone> = { active: "info", waiting: "warn", bad: "bad", ok: "ok", neutral: "neutral" };

function When({ iso }: { iso: string }) {
  return (
    <span className="whitespace-nowrap text-xs text-muted" title={tarihSaat(iso)}>
      {tarihSaat(iso)} · {once(iso)}
    </span>
  );
}

/** Nedenler kartının üstü: her düğmenin en son tıklanma zamanı ve sonucu. */
export function LastClicks({ projectId }: { projectId: number }) {
  const activity = useIndexActivity(projectId);
  if (!activity.data) return null;
  return (
    <div className="grid gap-2 sm:grid-cols-3" aria-label={ac.lastTitle}>
      {LAST_KINDS.map((kind) => {
        const item = activity.data.last[kind];
        return (
          <div key={kind} className="rounded-lg border border-line bg-panel-2/40 px-3 py-2">
            <p className="text-xs text-muted">{ac.lastTitle} · {ac.types[kind]}</p>
            {item ? (
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <span className="text-sm font-medium" title={tarihSaat(item.at)}>{tarihSaat(item.at)}</span>
                <span className="text-xs text-muted">{once(item.at)}</span>
                <Badge tone={TONE[item.state]}>{item.status_tr}</Badge>
              </div>
            ) : (
              <p className="mt-1 text-sm text-muted">{ac.never}</p>
            )}
          </div>
        );
      })}
    </div>
  );
}

function ActivityRow({ item }: { item: IndexActivityItem }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="border-b border-line last:border-0">
      <button
        type="button"
        className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-1 py-2.5 text-left hover:bg-panel-2/40"
        aria-expanded={open}
        title={open ? ac.collapse : ac.expand}
        onClick={() => setOpen(!open)}
      >
        <ChevronDown className={cn("size-4 shrink-0 text-muted transition-transform", !open && "-rotate-90")} />
        <Badge tone="accent">{ac.types[item.kind] ?? item.kind}</Badge>
        <span className="min-w-0 flex-1 truncate text-sm">{item.summary_tr}</span>
        <Badge tone={TONE[item.state]}>{item.status_tr}</Badge>
        <When iso={item.at} />
      </button>
      {item.state === "active" && item.progress !== null && (
        <div className="px-8 pb-2"><Progress value={item.progress} /></div>
      )}
      {open && (
        <div className="space-y-1.5 px-8 pb-3">
          {item.lines.map((line, i) => (
            <div key={i} className="flex flex-wrap items-start gap-2 text-xs">
              <span className={cn("min-w-0 flex-1 break-words", line.state === "bad" ? "text-bad" : "text-muted")}>{line.text_tr}</span>
              {line.status_tr && <Badge tone={line.state ? TONE[line.state] : "neutral"}>{line.status_tr}</Badge>}
            </div>
          ))}
          {item.finished_at && <p className="text-xs text-muted">{ac.finished(tarihSaat(item.finished_at))}</p>}
        </div>
      )}
    </li>
  );
}

export function RecentActivity({ projectId }: { projectId: number }) {
  const activity = useIndexActivity(projectId);
  const [all, setAll] = useState(false);
  const items = activity.data?.items ?? [];
  const shown = all ? items : items.slice(0, FIRST);
  const total = activity.data?.total ?? 0;
  return (
    <Card
      title={ac.title}
      actions={
        items.length > FIRST && (
          <Button size="sm" variant="ghost" aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? ac.showLess : ac.showAll(sayi(total))}
          </Button>
        )
      }
    >
      <ErrorNote error={activity.error} />
      {activity.isLoading ? (
        <Spinner />
      ) : items.length === 0 ? (
        <EmptyState title={ac.empty} />
      ) : (
        <>
          <ul>
            {shown.map((item) => <ActivityRow key={item.key} item={item} />)}
          </ul>
          {!all && items.length > FIRST && (
            <button type="button" className="mt-2 text-xs text-accent hover:underline" onClick={() => setAll(true)}>
              {ac.more(sayi(total - FIRST))}
            </button>
          )}
          {all && total > items.length && <p className="mt-2 text-xs text-muted">{ac.olderNote(sayi(items.length), sayi(total))}</p>}
        </>
      )}
    </Card>
  );
}
