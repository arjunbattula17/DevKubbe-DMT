// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Denetim kaydı: üstte zincir doğrulama şeridi, tek satırda süzgeçler (işlem türü, kim, sonuç, risk, tarih aralığı,
 * arama), günlere göre gruplu okunur liste; satır açılınca ayrıntılar (JSON). Eski kayıtlar sayfa sayfa yüklenir. */
import { ChevronDown, ChevronRight, Loader2, RefreshCw, ScrollText, ShieldAlert, ShieldCheck, ShieldQuestion } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { type AuditFilter, useAuditActors, useAuditPages, useAuditVerify } from "@/api/hooks";
import type { AuditEntry } from "@/api/types";
import { RefreshingHint, SkeletonRows } from "@/components/Skeleton";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, Page, PageHeader, Select } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { gun, kacGunOnce, saat, tarihSaat } from "@/lib/format";
import { actionKind, actorText, AUDIT_FILTERS } from "./auditLabels";
import { groupByDay, type Range, rangeSince } from "./auditUtil";

const a = tr.audit;

const RANGES: Range[] = ["all", "today", "7d", "30d"];
const RESULTS = ["ok", "error", "denied", "pending"] as const;
const RISKS = ["A", "B", "C"] as const;

function dayLabel(day: string, sample: string): string {
  if (!day) return tr.common.dash;
  const ago = kacGunOnce(sample);
  return ago === 0 ? a.today : ago === 1 ? a.yesterday : gun(day);
}

function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(id);
  }, [value, ms]);
  return v;
}

function ChainStrip() {
  const verify = useAuditVerify();
  const d = verify.data;
  const look = verify.isLoading
    ? { box: "border-line bg-panel", text: "text-muted", Icon: Loader2, title: a.chainChecking, body: null }
    : !d
      ? { box: "border-warn/30 bg-warn-soft", text: "text-warn", Icon: ShieldQuestion, title: a.chainUnknown, body: null }
      : d.ok
        ? { box: "border-ok/30 bg-ok-soft", text: "text-ok", Icon: ShieldCheck, title: a.chainOkTitle, body: a.chainOkBody(d.checked) }
        : { box: "border-bad/30 bg-bad-soft", text: "text-bad", Icon: ShieldAlert, title: a.chainBrokenTitle, body: a.chainBrokenBody(d.broken_at ?? 0) };
  return (
    <div role="status" className={cn("flex items-center gap-3 rounded-xl border px-4 py-3", look.box)}>
      <look.Icon className={cn("size-5 shrink-0", look.text, verify.isLoading && "animate-spin")} />
      <div className="min-w-0 flex-1">
        <div className={cn("font-semibold", look.text)}>{look.title}</div>
        {look.body && <div className="text-sm text-ink">{look.body}</div>}
        {verify.error && <ErrorNote error={verify.error} />}
      </div>
      {!verify.isLoading && (
        <Button size="sm" variant="ghost" icon={<RefreshCw className="size-3.5" />} busy={verify.isFetching} onClick={() => void verify.refetch()}>
          {a.recheck}
        </Button>
      )}
    </div>
  );
}

const riskTone = (r: AuditEntry["risk"]) => (r === "C" ? "bad" : r === "B" ? "warn" : "neutral");
const resultTone = (r: string) => (r === "ok" ? "ok" : r === "pending" ? "warn" : "bad");

function AuditRow({ row, open, onToggle }: { row: AuditEntry; open: boolean; onToggle: () => void }) {
  const hasDetails = Object.keys(row.details).length > 0;
  return (
    <li>
      <button
        type="button"
        aria-expanded={open}
        title={open ? a.collapse : a.expand}
        onClick={onToggle}
        className="flex w-full items-start gap-3 px-1 py-2.5 text-left hover:bg-panel-2"
      >
        {open ? <ChevronDown className="mt-0.5 size-4 shrink-0 text-muted" /> : <ChevronRight className="mt-0.5 size-4 shrink-0 text-muted" />}
        <span className="w-12 shrink-0 pt-0.5 text-xs tabular-nums text-muted" title={tarihSaat(row.ts)}>{saat(row.ts)}</span>
        <span className="min-w-0 flex-1">
          <span className="block break-words text-sm">{row.summary_tr}</span>
          <span className="mt-0.5 block text-xs text-muted">{actorText(row.actor_type, row.actor)}</span>
        </span>
        <span className="flex shrink-0 flex-wrap items-center justify-end gap-1.5">
          <Badge title={row.action}>{actionKind(row.action)}</Badge>
          {row.risk && <Badge tone={riskTone(row.risk)}>{tr.labels.risk[row.risk] ?? row.risk}</Badge>}
          {row.result !== "ok" && <Badge tone={resultTone(row.result)}>{a.result[row.result] ?? row.result}</Badge>}
        </span>
      </button>
      {open && (
        <div className="mb-2 ml-8 space-y-2 rounded-lg border border-line bg-panel-2 p-3 text-xs">
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-muted">
            <span>{a.recordNo(row.id)}</span>
            <span>{tarihSaat(row.ts)}</span>
            <span>{`${a.code}: `}<code className="font-mono text-ink">{row.action}</code></span>
            {row.entity_type && <span>{a.entity(row.entity_type, row.entity_id ?? tr.common.dash)}</span>}
            {row.project_id !== null && <span>{a.projectRef(row.project_id)}</span>}
            <span>{`${a.columns.result}: ${a.result[row.result] ?? row.result}`}</span>
          </div>
          {hasDetails ? (
            <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-all rounded bg-panel p-2 font-mono text-caption">{JSON.stringify(row.details, null, 2)}</pre>
          ) : (
            <div className="text-muted">{a.noDetails}</div>
          )}
        </div>
      )}
    </li>
  );
}

export function AuditPage() {
  const [kind, setKind] = useState("");
  const [who, setWho] = useState("");
  const [result, setResult] = useState("");
  const [risk, setRisk] = useState("");
  const [range, setRange] = useState<Range>("all");
  const [text, setText] = useState("");
  const [open, setOpen] = useState<Set<number>>(new Set());
  const q = useDebounced(text.trim());
  const actors = useAuditActors();

  const filter: AuditFilter = useMemo(() => {
    const [actorType, ...rest] = who ? who.split(":") : [];
    return {
      action: kind || undefined,
      actorType: actorType || undefined,
      actor: rest.length ? rest.join(":") : undefined,
      result: result || undefined,
      risk: risk || undefined,
      since: rangeSince(range),
      until: undefined,
      q: q || undefined,
    };
  }, [kind, who, result, risk, range, q]);
  const filtered = !!(kind || who || result || risk || range !== "all" || q);

  const pages = useAuditPages(filter);
  const rows = useMemo(() => pages.data?.pages.flat() ?? [], [pages.data]);
  const days = useMemo(() => groupByDay(rows), [rows]);

  const clear = () => {
    setKind(""); setWho(""); setResult(""); setRisk(""); setRange("all"); setText("");
  };
  const toggle = (id: number) => setOpen((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });

  return (
    <Page>
      <PageHeader title={a.title} subtitle={a.intro} />
      <div className="space-y-5">
        <ChainStrip />
        <Card>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <Select className="w-48" aria-label={a.filter} value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">{a.allKinds}</option>
              {AUDIT_FILTERS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </Select>
            <Select className="w-48" aria-label={a.actorFilter} value={who} onChange={(e) => setWho(e.target.value)}>
              <option value="">{a.allActors}</option>
              {(actors.data ?? []).map((x) => (
                <option key={`${x.actor_type}:${x.actor}`} value={`${x.actor_type}:${x.actor}`}>{actorText(x.actor_type, x.actor)}</option>
              ))}
            </Select>
            <Select className="w-36" aria-label={a.resultFilter} value={result} onChange={(e) => setResult(e.target.value)}>
              <option value="">{a.allResults}</option>
              {RESULTS.map((r) => <option key={r} value={r}>{a.result[r]}</option>)}
            </Select>
            <Select className="w-36" aria-label={a.riskFilter} value={risk} onChange={(e) => setRisk(e.target.value)}>
              <option value="">{a.allRisks}</option>
              {RISKS.map((r) => <option key={r} value={r}>{tr.labels.risk[r]}</option>)}
            </Select>
            <Select className="w-36" aria-label={a.rangeFilter} value={range} onChange={(e) => setRange(e.target.value as Range)}>
              {RANGES.map((r) => <option key={r} value={r}>{a.ranges[r]}</option>)}
            </Select>
            <Input className="min-w-48 flex-1" type="search" value={text} placeholder={a.searchPlaceholder} aria-label={a.searchLabel}
              onChange={(e) => setText(e.target.value)} />
            {filtered && <Button size="sm" variant="ghost" onClick={clear}>{a.clearFilters}</Button>}
          </div>
          <div className="mb-2 flex items-center gap-2 text-xs text-muted">
            {pages.data && <span>{a.shownCount(rows.length)}</span>}
            <RefreshingHint show={pages.isFetching && !pages.isFetchingNextPage && !!pages.data} label={a.refreshing} />
          </div>
          {pages.error ? (
            <ErrorNote error={pages.error} />
          ) : !pages.data ? (
            <SkeletonRows plain rows={8} label={a.loading} cols={["w-10", "w-96", "w-20", "w-16"]} />
          ) : rows.length === 0 ? (
            <EmptyState
              icon={<ScrollText className="size-6" />}
              title={filtered ? a.emptyFiltered : a.empty}
              action={filtered ? <Button size="sm" onClick={clear}>{a.clearFilters}</Button> : undefined}
            />
          ) : (
            <div className="space-y-4">
              {days.map((g) => (
                <section key={g.day} aria-label={dayLabel(g.day, g.rows[0]?.ts ?? "")}>
                  <h3 className="sticky top-0 z-[1] flex items-baseline gap-2 border-b border-line bg-panel py-1.5 text-sm font-semibold">
                    {dayLabel(g.day, g.rows[0]?.ts ?? "")}
                    <span className="text-xs font-normal text-muted">{a.dayCount(g.rows.length)}</span>
                  </h3>
                  <ul className="divide-y divide-line">
                    {g.rows.map((r) => <AuditRow key={r.id} row={r} open={open.has(r.id)} onToggle={() => toggle(r.id)} />)}
                  </ul>
                </section>
              ))}
              <div className="flex justify-center pt-1">
                {pages.hasNextPage ? (
                  <Button size="sm" busy={pages.isFetchingNextPage} onClick={() => void pages.fetchNextPage()}>{a.loadMore}</Button>
                ) : (
                  <span className="text-xs text-muted">{a.endOfList}</span>
                )}
              </div>
            </div>
          )}
        </Card>
      </div>
    </Page>
  );
}
