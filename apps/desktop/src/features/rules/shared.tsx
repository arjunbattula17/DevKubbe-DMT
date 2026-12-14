// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kural ekranlarının ortak parçaları: sonuç ve güvenilirlik rozetleri, sonuç ağacı (composite), test tablosu. */
import { CheckCircle2, CircleSlash, XCircle } from "lucide-react";
import type { Outcome, Reliability, RuleStatus, RuleTestResultItem } from "@/api/types";
import { Badge, Table, Td, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";

const STATUS_TONE: Record<RuleStatus, Tone> = {
  PASS: "ok",
  FAIL: "bad",
  WARN: "warn",
  NOT_APPLICABLE: "neutral",
  ERROR: "bad",
  SKIPPED: "info",
};
const RELIABILITY_TONE: Record<Reliability, Tone> = { reliable: "ok", unreliable: "bad", untested: "neutral" };

export function RuleStatusBadge({ status }: { status: RuleStatus }) {
  return <Badge tone={STATUS_TONE[status]}>{tr.rules.status[status] ?? status}</Badge>;
}

export function ReliabilityBadge({ value, title }: { value: Reliability | null | undefined; title?: string }) {
  if (!value) return <span className="text-muted">{tr.common.dash}</span>;
  return (
    <Badge tone={RELIABILITY_TONE[value]} title={title ?? tr.rules.reliabilityHint[value]}>
      {tr.rules.reliability[value] ?? value}
    </Badge>
  );
}

export function formatValue(v: unknown): string {
  if (v === null || v === undefined) return tr.common.dash;
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  if (Array.isArray(v)) return v.map(formatValue).join(", ");
  return JSON.stringify(v);
}

function KeyValues({ data }: { data: Record<string, unknown> }) {
  const entries = Object.entries(data).filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!entries.length) return null;
  return (
    <div className="flex flex-wrap gap-1.5">
      {entries.map(([k, v]) => (
        <span key={k} className="rounded bg-panel-2 px-1.5 py-0.5 font-mono text-caption ring-1 ring-line">
          {`${k}: ${formatValue(v)}`}
        </span>
      ))}
    </div>
  );
}

/** Dedektör sonucu; composite ise alt koşullar iç içe gösterilir. */
export function OutcomeView({ o, nested = false }: { o: Outcome; nested?: boolean }) {
  const l = tr.rules.lab;
  return (
    <div className={cn("space-y-2 text-sm", nested && "border-l-2 border-line pl-3")}>
      {nested && (
        <div className="flex items-start gap-2">
          <RuleStatusBadge status={o.status} />
          <span>{o.message}</span>
        </div>
      )}
      {Object.keys(o.measured ?? {}).length > 0 && (
        <div>
          <div className="mb-1 text-xs text-muted">{l.measured}</div>
          <KeyValues data={o.measured} />
        </div>
      )}
      {(o.evidence ?? []).length > 0 && (
        <div>
          <div className="mb-1 text-xs text-muted">{l.evidence}</div>
          <ul className="space-y-1">
            {o.evidence.map((e, i) => (
              <li key={i}><KeyValues data={e} /></li>
            ))}
          </ul>
        </div>
      )}
      {(o.children ?? []).map((c, i) => <OutcomeView key={i} o={c} nested />)}
    </div>
  );
}

export function TestResultsTable({ results }: { results: RuleTestResultItem[] }) {
  const c = tr.rules.testColumns;
  return (
    <Table head={[c.kind, c.expect, c.got, c.result, c.message]}>
      {results.map((r) => (
        <tr key={r.index}>
          <Td className="whitespace-nowrap font-mono text-xs">{`${r.kind} #${r.index + 1}`}</Td>
          <Td><RuleStatusBadge status={r.expect} /></Td>
          <Td>{r.got ? <RuleStatusBadge status={r.got} /> : <span className="text-muted">{tr.common.dash}</span>}</Td>
          <Td>
            {r.ok === true && <span className="flex items-center gap-1 text-ok"><CheckCircle2 className="size-4" />{tr.rules.testOk}</span>}
            {r.ok === false && <span className="flex items-center gap-1 text-bad"><XCircle className="size-4" />{tr.rules.testFail}</span>}
            {r.ok === null && <span className="flex items-center gap-1 text-muted"><CircleSlash className="size-4" />{tr.rules.testSkip}</span>}
          </Td>
          <Td className="text-xs">
            <div>{r.message}</div>
            {r.mismatch.map((m) => <div key={m} className="text-bad">{m}</div>)}
            {r.note && <div className="text-muted">{r.note}</div>}
          </Td>
        </tr>
      ))}
    </Table>
  );
}
