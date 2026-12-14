// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Değişiklik ayrıntısı: değişen alanların ESKİ → YENİ değerleri, ana metin benzerliği, sayfaya/canlıya geçiş. */
import { ExternalLink, FileSearch } from "lucide-react";
import { useNavigate } from "react-router";
import { useChangeDetail } from "@/api/hooks";
import { useCore } from "@/api/core";
import type { ChangeDetail, ChangeFieldDiff } from "@/api/types";
import { Badge, Button, Dialog, ErrorNote } from "@/components/ui";
import { AddToQueueButton } from "@/features/queue/AddToQueueButton";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { tarihSaat, yuzde } from "@/lib/format";
import { ChangeKindBadge, changeSummary } from "./shared";

const d = tr.crawl.changes.detail;

export function ChangeDetailDialog({ changeId, onClose }: { changeId: number | null; onClose: () => void }) {
  const detail = useChangeDetail(changeId);
  const navigate = useNavigate();
  const { bridge } = useCore();
  const ch = detail.data && detail.data.id === changeId ? detail.data : undefined;
  const openLive = (url: string) => (bridge ? void bridge.openUrl(url) : window.open(url, "_blank", "noopener"));
  return (
    <Dialog
      open={changeId !== null}
      onClose={onClose}
      wide
      title={ch ? (
        <span className="flex min-w-0 items-center gap-2">
          <ChangeKindBadge kind={ch.kind} />
          <span className="truncate font-mono text-sm" title={ch.url}>{ch.path}</span>
        </span>
      ) : d.title}
      footer={
        <>
          {ch && (
            <>
              {/* Görsel kontrol gerekiyorsa (tasarım değişikliği) sayfa Kontrol Kuyruğu'na eklenir. */}
              <AddToQueueButton projectId={ch.project_id} pageId={ch.page_id} />
              <Button icon={<ExternalLink className="size-3.5" />} onClick={() => openLive(ch.url)}>{d.openLive}</Button>
              <Button icon={<FileSearch className="size-3.5" />} onClick={() => navigate(`/sayfalar/${ch.page_id}`)}>{d.openPage}</Button>
            </>
          )}
          <Button variant="primary" onClick={onClose}>{tr.common.close}</Button>
        </>
      }
    >
      <ErrorNote error={detail.error} />
      {!ch ? (detail.error ? null : <DetailSkeleton />) : <DetailBody ch={ch} />}
    </Dialog>
  );
}

function DetailSkeleton() {
  return (
    <div className="space-y-3" aria-busy="true">
      <div className="h-4 w-1/2 animate-pulse rounded bg-panel-2" />
      <div className="h-4 w-3/4 animate-pulse rounded bg-panel-2" />
      <div className="grid gap-2 sm:grid-cols-2">
        <div className="h-16 animate-pulse rounded-lg bg-panel-2" />
        <div className="h-16 animate-pulse rounded-lg bg-panel-2" />
      </div>
    </div>
  );
}

function DetailBody({ ch }: { ch: ChangeDetail }) {
  const single = ch.before === null;   // yeni sayfa: karşılaştırılacak eski görüntü yok
  return (
    <div className="chg-detail space-y-4 text-sm">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-muted">
          <span className="font-medium text-ink">{ch.project_name}</span>
          <span aria-hidden>{"·"}</span>
          <span>{tarihSaat(ch.detected_at)}</span>
          {ch.important ? <Badge tone="accent">{d.important}</Badge> : <Badge title={tr.crawl.changes.minorHint}>{tr.crawl.changes.minor}</Badge>}
        </div>
        <p className="break-words">{changeSummary(ch)}</p>
        <p className="text-xs text-muted">
          {[ch.before ? d.beforeAt(tarihSaat(ch.before.fetched_at)) : d.noBefore,
            ch.after ? d.afterAt(tarihSaat(ch.after.fetched_at)) : null].filter(Boolean).join(" · ")}
        </p>
      </div>

      {ch.text && <TextBlock text={ch.text} />}

      {ch.diffs.length === 0 && !ch.text ? (
        <p className="text-muted">{d.noDiffs}</p>
      ) : ch.diffs.length > 0 && (
        <div className="space-y-3">
          {!single && (
            <div className="hidden grid-cols-[9rem_1fr_1fr] gap-3 text-xs font-medium text-muted sm:grid">
              <span />
              <span>{d.before}</span>
              <span>{d.after}</span>
            </div>
          )}
          {single && <p className="text-xs font-medium text-muted">{d.firstSeen}</p>}
          {ch.diffs.map((x) => <DiffRow key={x.field} diff={x} single={single} />)}
        </div>
      )}
    </div>
  );
}

function TextBlock({ text }: { text: NonNullable<ChangeDetail["text"]> }) {
  const words = (n: number | null) => (n === null ? d.notMeasured : d.words(n));
  return (
    <div className="chg-text flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-line bg-panel-2 px-3 py-2">
      <span className="font-medium">{d.textTitle}</span>
      <span className="tabular">{`${words(text.old_words)} → ${words(text.new_words)}`}</span>
      <span className="tabular text-muted" title={d.similarityHint}>
        {text.similarity === null ? d.similarityUnknown : d.similarity(yuzde(text.similarity))}
      </span>
    </div>
  );
}

/** Bir alanın satırları: eski tarafta olup yenide olmayan satır kırmızı, yenide eklenen yeşil zeminle. */
function DiffRow({ diff, single }: { diff: ChangeFieldDiff; single: boolean }) {
  const label = tr.crawl.fieldNames[diff.field] ?? diff.field;
  const oldSet = new Set(diff.old ?? []);
  const newSet = new Set(diff.new ?? []);
  return (
    <div className={cn("grid gap-x-3 gap-y-1.5", single ? "sm:grid-cols-[9rem_1fr]" : "sm:grid-cols-[9rem_1fr_1fr]")}>
      <div className="chg-field pt-1.5 text-xs font-semibold text-muted">{label}</div>
      {!single && <Lines lines={diff.old} other={newSet} tone="bad" caption={d.before} />}
      <Lines lines={diff.new} other={single ? null : oldSet} tone="ok" caption={single ? null : d.after} />
      {diff.truncated && <p className="text-xs text-muted sm:col-start-2">{d.truncated}</p>}
    </div>
  );
}

function Lines({ lines, other, tone, caption }: { lines: string[] | null; other: Set<string> | null; tone: "ok" | "bad"; caption: string | null }) {
  return (
    <div className="chg-lines min-w-0 rounded-lg border border-line bg-panel-2 p-2" data-tone={tone}>
      {caption && <div className="mb-1 text-[11px] font-medium text-muted sm:hidden">{caption}</div>}
      {lines === null ? (
        <span className="text-muted">{d.notMeasured}</span>
      ) : lines.length === 0 ? (
        <span className="text-muted italic">{d.none}</span>
      ) : (
        <ul className="space-y-0.5">
          {lines.map((line, i) => {
            const changed = other !== null && !other.has(line);
            return (
              <li key={`${i}-${line}`} className={cn("break-words rounded px-1", changed && (tone === "ok" ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad"))}>
                {line}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
