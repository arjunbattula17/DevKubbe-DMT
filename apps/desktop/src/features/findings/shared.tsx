// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Bulgu ekranlarının ortak parçaları: durum/önem/risk rozetleri, durum geçiş diyaloğu. */
import { Clock, Info } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import type { FindingDetail, FindingStatus } from "@/api/types";
import { useFindingTransition, useStrategyQuickSetup, useStrategySetup } from "@/api/hooks";
import { severityTone } from "@/components/status";
import { Badge, Button, Dialog, EmptyState, ErrorNote, Textarea, type Tone } from "@/components/ui";
import { QuickSetupDialog } from "@/features/strategies/QuickSetupDialog";
import { tr } from "@/i18n/tr";

/** Etkin strateji yoksa ya da kurallar henüz çalışmadıysa "sorun yok" yerine bu gösterilir (kural 6).
 * Hazır stratejiler kurulabiliyorsa onaylı hızlı kurulum buradan da yapılır. */
export function RulesNotReady({ noStrategy }: { noStrategy: boolean }) {
  const navigate = useNavigate();
  const status = useStrategySetup();
  const setup = useStrategyQuickSetup();
  const [open, setOpen] = useState(false);
  const f = tr.findings;
  if (!noStrategy) return <EmptyState icon={<Clock className="size-8" />} title={f.rulesWaiting.title} hint={f.rulesWaiting.hint} />;
  const quick = status.data?.quick_setup_available === true;
  const res = setup.data;
  return (
    <>
      <EmptyState
        icon={<Info className="size-8" />}
        title={f.noStrategy.title}
        hint={`${f.noStrategy.hint} ${quick ? f.noStrategy.hintQuick : f.noStrategy.hintManual}`}
        action={
          res ? (
            <p className="text-sm text-ok">{tr.dashboard.setup.done(res.activated.length, res.assigned.length, res.findings_scans)}</p>
          ) : (
            <div className="flex flex-wrap justify-center gap-2">
              {quick && <Button variant="primary" size="sm" onClick={() => setOpen(true)}>{tr.dashboard.setup.button}</Button>}
              <Button size="sm" onClick={() => navigate("/stratejiler")}>{f.noStrategy.goStrategies}</Button>
            </div>
          )
        }
      />
      <QuickSetupDialog open={open} onClose={() => setOpen(false)} setup={setup} />
    </>
  );
}

const STATUS_TONE: Record<string, Tone> = {
  open: "bad",
  reviewed: "info",
  in_task: "accent",
  resolved: "ok",
  reopened: "warn",
  snoozed: "neutral",
  ignored: "neutral",
  false_positive: "neutral",
  rule_changed: "warn",
};

export function FindingStatusBadge({ status }: { status: string }) {
  return <Badge tone={STATUS_TONE[status] ?? "neutral"}>{tr.findings.status[status] ?? status}</Badge>;
}


export function FindingSeverityBadge({ severity }: { severity: string }) {
  return <Badge tone={severityTone(severity)}>{tr.findings.severity[severity] ?? severity}</Badge>;
}

export function FindingRiskBadge({ risk }: { risk: string }) {
  return <Badge tone="neutral">{tr.findings.risk[risk] ?? risk}</Badge>;
}

/** Elle yapılabilecek durum geçişleri (motorun otomatik geçişleri hariç) — sunucu yine de doğrular. */
const MANUAL_TRANSITIONS: Record<string, FindingStatus[]> = {
  open: ["reviewed", "in_task", "snoozed", "ignored", "false_positive"],
  reviewed: ["in_task", "snoozed", "ignored", "false_positive", "open"],
  in_task: ["resolved", "ignored", "open"],
  resolved: ["open"],
  reopened: ["reviewed", "in_task", "snoozed", "ignored", "false_positive"],
  snoozed: ["open", "reviewed"],
  ignored: ["open"],
  false_positive: ["open"],
  rule_changed: ["open"],
};

const NOTE_REQUIRED = new Set<FindingStatus>(["ignored", "snoozed"]);

export function FindingTransitionButtons({ finding }: { finding: FindingDetail }) {
  const [target, setTarget] = useState<FindingStatus | null>(null);
  const [note, setNote] = useState("");
  const mutate = useFindingTransition();
  const targets = MANUAL_TRANSITIONS[finding.status] ?? [];
  if (targets.length === 0) return null;
  return (
    <>
      <div className="flex flex-wrap gap-1.5">
        {targets.map((s) => (
          <Button key={s} size="sm" onClick={() => { setTarget(s); setNote(""); mutate.reset(); }}>
            {tr.findings.transitionTo(tr.findings.status[s] ?? s)}
          </Button>
        ))}
      </div>
      <Dialog
        open={target !== null}
        onClose={() => setTarget(null)}
        title={tr.findings.detail.transition}
        footer={
          <>
            <Button variant="ghost" onClick={() => setTarget(null)}>{tr.common.cancel}</Button>
            <Button
              variant="primary"
              busy={mutate.isPending}
              onClick={() => target && mutate.mutate({ id: finding.id, status: target, note_tr: note || undefined },
                { onSuccess: () => setTarget(null) })}
            >
              {tr.common.confirm}
            </Button>
          </>
        }
      >
        <p className="mb-2 text-sm">{target ? tr.findings.transitionTo(tr.findings.status[target] ?? target) : ""}</p>
        <Textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder={tr.findings.detail.notePlaceholder}
          rows={3}
        />
        {target && NOTE_REQUIRED.has(target) && !note && <p className="mt-1 text-xs text-warn">{tr.findings.detail.noteRequired}</p>}
        <div className="mt-2"><ErrorNote error={mutate.error} /></div>
      </Dialog>
    </>
  );
}
