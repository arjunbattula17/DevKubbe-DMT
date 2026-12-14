// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Trafik > site ayrıntısı > Dizin: "Dizine eklenmeme nedenleri" kartı (Faz 35). Backend (gsc_index_reasons,
 * gsc_fix_actions) hazır; burada yalnız listeleme, çözme/doğrulama akışı ve işlem geçmişi gösterilir. */
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import {
  useGscDecideFixAction,
  useGscFixActions,
  useGscProposeValidation,
  useGscReasons,
  useGscReasonUrls,
  useGscSolveReasons,
  useJob,
  useTrafficGoogleReportRun,
} from "@/api/hooks";
import type { GscIndexReason, GscValidateProposal, GscValidateSkipped } from "@/api/types";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Progress, Segmented, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi, tarihSaat } from "@/lib/format";
import { t } from "../shared";
import { ClaudeFixRuns } from "./ClaudeFixRuns";
import { LastClicks } from "./RecentActivity";

const st = tr.searchConsole.reasons;
const rb = t.index.reportBox;
const JOB_ACTIVE = new Set(["queued", "running", "retrying"]);

type Tab = "open" | "all";

function pccStateLabel(state: string): string {
  return st.pccState[state] ?? state;
}

export function fixKindLabel(kind: string): string {
  return st.history.kind[kind] ?? kind;
}

export function fixStatusLabel(status: string): string {
  return st.history.status[status] ?? status;
}

function ReasonUrls({ reasonId }: { reasonId: number }) {
  const urls = useGscReasonUrls(reasonId);
  const e = st.examples;
  return (
    <div className="space-y-2">
      <h4 className="text-sm font-medium">{e.title}</h4>
      {urls.isLoading ? (
        <Spinner />
      ) : urls.error ? (
        <ErrorNote error={urls.error} />
      ) : !urls.data || urls.data.length === 0 ? (
        <p className="text-sm text-muted">{e.empty}</p>
      ) : (
        <Table head={["URL", e.diagnosis, e.lastCrawled]}>
          {urls.data.map((u) => (
            <tr key={u.id}>
              <Td className="max-w-md break-all font-mono text-xs">{u.url}</Td>
              <Td className="text-xs">{u.diagnosis_tr ?? tr.common.dash}</Td>
              <Td className="whitespace-nowrap text-xs text-muted">{u.last_crawled ? tarihSaat(u.last_crawled) : e.never}</Td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}

export function IndexReasons({ projectId }: { projectId: number }) {
  const [tab, setTab] = useState<Tab>("open");
  const [expanded, setExpanded] = useState<number | null>(null);
  const [solveMsg, setSolveMsg] = useState<string | null>(null);
  const [proposals, setProposals] = useState<GscValidateProposal[]>([]);
  const [skipped, setSkipped] = useState<GscValidateSkipped[]>([]);
  const [decideMsg, setDecideMsg] = useState<string | null>(null);
  const [reportJobId, setReportJobId] = useState<number | null>(null);

  const qc = useQueryClient();
  const reasons = useGscReasons(projectId);
  const fixActions = useGscFixActions(projectId);
  const solve = useGscSolveReasons(projectId);
  const propose = useGscProposeValidation(projectId);
  const decide = useGscDecideFixAction(projectId);
  const runReport = useTrafficGoogleReportRun();
  const reportJob = useJob(reportJobId);
  const reportJobActive = reportJob.data ? JOB_ACTIVE.has(reportJob.data.status) : false;

  useEffect(() => {
    if (reportJobId !== null && reportJob.data && !JOB_ACTIVE.has(reportJob.data.status)) {
      void qc.invalidateQueries({ queryKey: ["gscReasons", projectId] });
      void qc.invalidateQueries({ queryKey: ["traffic"] });
      setReportJobId(null);
    }
  }, [reportJob.data, reportJobId, qc, projectId]);

  function runReportNow() {
    runReport.mutate(projectId, {
      onSuccess: (res) => {
        const job = res.jobs.find((j) => j.kind === "indexing.google_report");
        if (job) setReportJobId(job.job_id);
      },
    });
  }

  const rows = (reasons.data ?? []).filter((r) => tab === "all" || r.pcc_state !== "duzeldi");
  const anyOpen = (reasons.data ?? []).some((r) => r.pcc_state !== "duzeldi");

  function runSolve(reasonIds?: number[]) {
    setSolveMsg(null);
    solve.mutate(reasonIds, {
      onSuccess: (r) => {
        const base = st.solveDone(sayi(r.tasks_opened), sayi(r.expected));
        const claudeNote = r.claude.run_id
          ? st.claudeFix.started
          : r.claude.skipped_tr
            ? st.claudeFix.skipped(r.claude.skipped_tr)
            : null;
        setSolveMsg(claudeNote ? `${base} ${claudeNote}` : base);
      },
    });
  }

  function openValidate(reasonIds: number[]) {
    setDecideMsg(null);
    propose.mutate(reasonIds, {
      onSuccess: (res) => {
        setProposals(res.proposals);
        setSkipped(res.skipped);
      },
    });
  }

  function closeProposals() {
    setProposals([]);
    setSkipped([]);
  }

  async function decideAllProposals(approve: boolean) {
    const targets = proposals;
    let ok = 0;
    for (const p of targets) {
      try {
        await decide.mutateAsync({ action_id: p.action_id, approve });
        ok += 1;
      } catch {
        // Hata ErrorNote'ta gösterilir; kalan önerilerle devam edilir.
      }
    }
    closeProposals();
    setDecideMsg(approve ? st.decidedAll(sayi(ok), sayi(targets.length)) : st.decided.rejected);
  }

  const allBusy = solve.isPending && solve.variables === undefined;
  const rowSolveBusy = (id: number) => solve.isPending && Array.isArray(solve.variables) && solve.variables.length === 1 && solve.variables[0] === id;
  const rowProposeBusy = (id: number) => propose.isPending && propose.variables?.length === 1 && propose.variables[0] === id;
  const openIds = (reasons.data ?? []).filter((r) => r.in_report === 1 && r.pcc_state !== "duzeldi").map((r) => r.id);
  const allProposeBusy = propose.isPending && (propose.variables?.length ?? 0) !== 1;

  return (
    <>
      <Card
        title={st.title}
        actions={
          <>
            <Segmented value={tab} onChange={setTab} label={st.title} options={{ open: st.tabs.open, all: st.tabs.all }} />
            <Button size="sm" disabled={!anyOpen} busy={allBusy} onClick={() => runSolve(undefined)}>
              {st.solveAll}
            </Button>
            <Button size="sm" variant="secondary" disabled={openIds.length === 0} busy={allProposeBusy} onClick={() => openValidate(openIds)}>
              {st.applyFixAll}
            </Button>
            <Button size="sm" variant="ghost" busy={runReport.isPending || reportJobActive} onClick={runReportNow}>
              {rb.runNow}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <LastClicks projectId={projectId} />
          <ErrorNote error={reasons.error ?? solve.error ?? propose.error ?? decide.error ?? runReport.error} />
          {solveMsg && <p className="text-sm text-ok">{solveMsg}<Link to="/bulgular?sekme=gorevler" className="ml-1.5 font-medium text-accent hover:underline">{tr.findings.goTasks}</Link></p>}
          {decideMsg && <p className="text-sm text-ok">{decideMsg}</p>}
          {(runReport.isPending || reportJobActive) && (
            <div className="space-y-1">
              <Progress value={reportJob.data?.progress ?? 0} />
              <p className="text-xs text-muted">{reportJob.data?.progress_text ?? rb.running}</p>
            </div>
          )}
          {reasons.isLoading ? (
            <Spinner />
          ) : rows.length === 0 ? (
            <EmptyState title={tab === "open" ? st.empty : st.emptyAll} />
          ) : (
            <Table head={[st.columns.reason, st.columns.source, st.columns.pageCount, st.columns.validation, st.columns.pccState, st.columns.lastAction, ""]} numeric={[2]}>
              {rows.flatMap((r: GscIndexReason) => {
                const muted = r.pcc_state === "beklenen" || r.in_report === 0;
                const lastAction = [...(fixActions.data ?? [])]
                  .filter((a) => a.reason_id === r.id)
                  .sort((a, b) => (a.created_at < b.created_at ? 1 : -1))[0];
                const line = (
                  <tr key={r.id} className={cn(muted && "opacity-60")}>
                    <Td className="max-w-sm">{r.reason_tr}</Td>
                    <Td className="text-xs">{r.source}</Td>
                    <Td className="tabular text-right text-xs">{sayi(r.page_count)}</Td>
                    <Td className="text-xs">{r.validation_tr ?? tr.common.dash}</Td>
                    <Td><Badge tone={r.pcc_state === "duzeldi" ? "ok" : muted ? "neutral" : "warn"}>{pccStateLabel(r.pcc_state)}</Badge></Td>
                    <Td className="text-xs text-muted">{lastAction ? `${fixKindLabel(lastAction.kind)} · ${fixStatusLabel(lastAction.status)}` : tr.common.dash}</Td>
                    <Td>
                      <div className="flex flex-wrap gap-1.5">
                        <Button size="sm" variant="ghost" onClick={() => setExpanded(expanded === r.id ? null : r.id)}>
                          {expanded === r.id ? st.hideDetail : st.detail}
                        </Button>
                        <Button size="sm" busy={rowSolveBusy(r.id)} onClick={() => runSolve([r.id])}>
                          {st.solve}
                        </Button>
                        <Button size="sm" variant="secondary" busy={rowProposeBusy(r.id)} onClick={() => openValidate([r.id])}>
                          {st.applyFix}
                        </Button>
                      </div>
                    </Td>
                  </tr>
                );
                const detail = expanded === r.id && (
                  <tr key={`${r.id}-detail`}>
                    <td colSpan={7} className="border-b border-line bg-panel-2/40 px-3 py-3">
                      {r.examples_total > 0 && (
                        <p className="mb-2 text-xs text-muted">{st.examplesRead(sayi(r.examples_read), sayi(r.examples_total))}</p>
                      )}
                      <ReasonUrls reasonId={r.id} />
                    </td>
                  </tr>
                );
                return detail ? [line, detail] : [line];
              })}
            </Table>
          )}
        </div>
        <Dialog
          open={proposals.length > 0 || skipped.length > 0}
          onClose={() => (proposals.length > 0 ? void decideAllProposals(false) : closeProposals())}
          title={proposals.length > 1 ? st.confirmTitleMulti(sayi(proposals.length)) : st.confirmTitle}
          footer={
            proposals.length > 0 ? (
              <>
                <Button variant="ghost" busy={decide.isPending} onClick={() => decideAllProposals(false)}>{st.cancel}</Button>
                <Button variant="primary" busy={decide.isPending} onClick={() => decideAllProposals(true)}>
                  {proposals.length > 1 ? st.confirmAll : st.confirm}
                </Button>
              </>
            ) : (
              <Button variant="primary" onClick={closeProposals}>{st.cancel}</Button>
            )
          }
        >
          <div className="space-y-3 text-sm">
            {proposals.map((p) => (
              <div key={p.action_id} className="space-y-1 border-b border-line pb-2 last:border-0 last:pb-0">
                <p>{p.reason_tr}</p>
                {p.still_broken_count > 0 && p.warning_tr && <p className="text-warn">{p.warning_tr}</p>}
                {p.still_broken_count > 0 && <p className="text-xs text-muted">{st.stillBroken(sayi(p.still_broken_count))}</p>}
              </div>
            ))}
            {proposals.length === 0 && skipped.length > 0 && <p className="text-muted">{st.noneEligible}</p>}
            {skipped.length > 0 && (
              <div className="space-y-1">
                <p className="text-xs font-medium text-muted">{st.skippedTitle}</p>
                {skipped.map((s) => (
                  <p key={s.reason_id} className="text-xs text-muted">{s.reason_tr} — {s.skip_reason_tr}</p>
                ))}
              </div>
            )}
          </div>
        </Dialog>
      </Card>
      <ClaudeFixRuns projectId={projectId} />
    </>
  );
}
