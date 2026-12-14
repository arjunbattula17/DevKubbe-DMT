// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** UI Testleri: cihaz × tema yapılandırması, çalıştırma (kurulu Edge, görünmez pencere) ve son çalıştırmanın
 * sonuçları. Sonuçlar sayfa başına gruplanır; her satırın ayrıntısında taşan öğeler, kontrast sorunları, konsol
 * hataları ve ilk ekranın görüntüsü. Tarayıcı yoksa düğme kapalıdır; açılamayan sayfa "geçti" sayılmaz.
 *
 * Kapsam (Faz 28): her sayfanın "kontrol edildi/onaylı" durumu `UiCoverage` bileşeninde — otomatik kontrol
 * temiz olsa da sayfa yalnız kullanıcı "Onayla" deyince onaylı sayılır. */
import { ChevronDown } from "lucide-react";
import { useState } from "react";
import {
  useApproveUiCoverage, useEngineOff, useRetestUiCoverage, useRunUiCoverage, useRunUiTest, useSetUiTestConfig,
  UI_COVERAGE_PAGE_LIMIT, useUiCoverageEvents, useUiCoveragePages, useUiCoverageSummary, useUiTestConfig, useUiTestLatest,
  useUiTestScreenshot,
} from "@/api/hooks";
import type { DarkModeMethod, UiCoveragePage, UiCoverageStatus, UiTestDevice, UiTestResult } from "@/api/types";
import { JobWatch } from "@/components/JobWatch";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Field, Input, OffNote, Select, Spinner, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { sayi, tarihSaat } from "@/lib/format";

const s = tr.uitest;
const cs = tr.uitest.coverage;
const ALL_DEVICES: UiTestDevice[] = ["mobile", "mobile-landscape", "tablet", "desktop"];
const REFRESH = [["uitest"], ["overview", "uitest"]] as const;

function ConfigCard({ projectId }: { projectId: number }) {
  const cfg = useUiTestConfig(projectId);
  const save = useSetUiTestConfig(projectId);
  const [method, setMethod] = useState<DarkModeMethod | null>(null);
  const [selector, setSelector] = useState<string | null>(null);
  const [devices, setDevices] = useState<UiTestDevice[] | null>(null);
  if (cfg.isLoading) return <Spinner />;
  if (cfg.error) return <ErrorNote error={cfg.error} />;
  const activeMethod = method ?? cfg.data?.dark_mode_method ?? "prefers-color-scheme";
  const activeSelector = selector ?? cfg.data?.dark_mode_selector ?? "";
  const activeDevices = devices ?? cfg.data?.devices ?? ALL_DEVICES;
  const toggleDevice = (d: UiTestDevice) =>
    setDevices(activeDevices.includes(d) ? activeDevices.filter((x) => x !== d) : [...activeDevices, d]);
  return (
    <Card title={s.configTitle}>
      <div className="space-y-4">
        <div className="grid gap-4 md:grid-cols-2">
          <Field label={s.darkModeMethod}>
            <Select value={activeMethod} onChange={(e) => setMethod(e.target.value as DarkModeMethod)}>
              {Object.entries(s.darkModeMethods).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </Select>
          </Field>
          {activeMethod === "class-localstorage" && (
            <Field label={s.darkModeSelector}>
              <Input className="font-mono" value={activeSelector} onChange={(e) => setSelector(e.target.value)} placeholder="html.dark" />
            </Field>
          )}
        </div>
        <fieldset>
          <legend className="text-ui font-medium">{s.devicesLabel}</legend>
          <div className="mt-2 flex flex-wrap gap-x-6 gap-y-2">
            {ALL_DEVICES.map((d) => (
              <label key={d} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={activeDevices.includes(d)} onChange={() => toggleDevice(d)} />
                {s.devices[d]}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="flex items-center gap-2">
          <Button variant="primary" busy={save.isPending} disabled={activeDevices.length === 0}
            onClick={() => save.mutate({ dark_mode_method: activeMethod, dark_mode_selector: activeSelector || null, devices: activeDevices })}>
            {s.save}
          </Button>
          {save.isSuccess && <span className="text-sm text-ok">{s.saved}</span>}
        </div>
        <ErrorNote error={save.error} />
      </div>
    </Card>
  );
}

function Screenshot({ projectId, resultId }: { projectId: number; resultId: number }) {
  const shot = useUiTestScreenshot(projectId, resultId);
  if (shot.isLoading) return <Spinner />;
  if (!shot.data) return <p className="text-xs text-muted">{s.noScreenshot}</p>;
  return (
    <img src={`data:${shot.data.content_type};base64,${shot.data.data_base64}`} alt={s.screenshot}
      className="max-h-96 max-w-full rounded-md border border-line object-contain object-left-top" />
  );
}

function List({ title, items, mono }: { title: string; items: string[]; mono?: boolean }) {
  if (!items.length) return null;
  return (
    <div>
      <p className="text-xs font-medium">{title}</p>
      <ul className={cn("mt-1 list-disc space-y-0.5 pl-5 text-xs text-muted", mono && "font-mono")}>
        {items.map((x) => <li key={x} className="break-all">{x}</li>)}
      </ul>
    </div>
  );
}

function ResultDetails({ projectId, r }: { projectId: number; r: UiTestResult }) {
  const d = r.details;
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
      <div className="min-w-0 space-y-3">
        {r.error_tr && <ErrorNote error={new Error(r.error_tr)} />}
        {d.page_width != null && d.viewport_width != null && (
          <p className="text-xs text-muted">
            {s.pageWidth(d.page_width, d.viewport_width)}
            {d.text_checked != null && ` · ${s.textChecked(d.text_checked)}`}
          </p>
        )}
        <List title={s.overflowItems} items={d.overflow_items ?? []} mono />
        <List title={s.contrastIssues} items={r.contrast_issues} />
        {r.contrast_issues.length > 0 && <p className="text-xs text-muted">{s.contrastNote}</p>}
        <List title={s.consoleErrors} items={r.console_errors} mono />
      </div>
      {r.has_screenshot && (
        <div>
          <p className="mb-1 text-xs font-medium">{s.screenshot}</p>
          <Screenshot projectId={projectId} resultId={r.id} />
        </div>
      )}
    </div>
  );
}

function Count({ n }: { n: number }) {
  return n ? <Badge tone="warn">{sayi(n)}</Badge> : <span className="text-xs text-muted">{s.none}</span>;
}

function ResultRow({ projectId, r }: { projectId: number; r: UiTestResult }) {
  const [open, setOpen] = useState(false);
  const measured = r.status !== "error";
  return (
    <>
      <tr className="hover:bg-panel-2/60">
        <Td className="text-xs">{s.devices[r.device] ?? r.device}</Td>
        <Td className="text-xs">{s.theme[r.theme] ?? r.theme}</Td>
        <Td><Badge tone={r.status === "ok" ? "ok" : r.status === "fail" ? "warn" : "bad"}>{s.status[r.status]}</Badge></Td>
        <Td className="text-xs">{!measured ? tr.common.dash : r.has_overflow ? <Badge tone="warn">{tr.common.yes}</Badge> : s.none}</Td>
        <Td>{measured ? <Count n={r.contrast_issues.length} /> : tr.common.dash}</Td>
        <Td>{measured ? <Count n={r.console_errors.length} /> : tr.common.dash}</Td>
        <Td>
          <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen((o) => !o)}
            icon={<ChevronDown className={cn("size-3.5 transition-transform", !open && "-rotate-90")} />}>
            {open ? s.hideDetails : s.details}
          </Button>
        </Td>
      </tr>
      {open && (
        <tr>
          <td colSpan={7} className="border-b border-line bg-panel-2/40 px-3 py-3">
            <ResultDetails projectId={projectId} r={r} />
          </td>
        </tr>
      )}
    </>
  );
}

function Results({ projectId, results }: { projectId: number; results: UiTestResult[] }) {
  const [onlyProblems, setOnlyProblems] = useState(false);
  const shown = onlyProblems ? results.filter((r) => r.status !== "ok") : results;
  const byUrl = new Map<string, UiTestResult[]>();
  for (const r of shown) byUrl.set(r.url, [...(byUrl.get(r.url) ?? []), r]);
  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} />
        {s.onlyProblems}
      </label>
      {[...byUrl.entries()].map(([url, rows]) => (
        <div key={url} className="overflow-hidden rounded-lg border border-line">
          <p className="break-all border-b border-line bg-panel-2 px-3 py-1.5 font-mono text-xs">{url}</p>
          <Table head={[s.columns.device, s.columns.theme, s.columns.status, s.overflow, s.contrastIssues, s.consoleErrors, ""]}>
            {rows.map((r) => <ResultRow key={r.id} projectId={projectId} r={r} />)}
          </Table>
        </div>
      ))}
    </div>
  );
}

const COVERAGE_REFRESH = [["uitest", "coverage"], ["overview", "uitest"]] as const;

function CoverageRow({ p, selected, onToggle }: { p: UiCoveragePage; selected: boolean; onToggle: () => void }) {
  const [open, setOpen] = useState(false);
  const events = useUiCoverageEvents(p.project_id, open ? p.url : null);
  return (
    <>
      <tr className="hover:bg-panel-2/60">
        <Td><input type="checkbox" checked={selected} onChange={onToggle} aria-label={cs.selectRow(p.url)} /></Td>
        <Td className="max-w-md truncate font-mono text-xs" title={p.url}>{p.url}</Td>
        <Td><Badge tone={cs.statusTone[p.status]}>{cs.status[p.status]}</Badge></Td>
        <Td className="text-xs">{cs.groupMode[p.group_mode]}</Td>
        <Td className="text-xs">{p.tested_at ? tarihSaat(p.tested_at) : tr.common.dash}</Td>
        <Td className="max-w-xs truncate text-xs text-muted" title={p.stale_reason_tr ?? p.approve_note_tr ?? undefined}>
          {p.stale_reason_tr ?? p.approve_note_tr ?? tr.common.dash}
        </Td>
        <Td>
          <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen((o2) => !o2)}
            icon={<ChevronDown className={cn("size-3.5 transition-transform", !open && "-rotate-90")} />}>
            {open ? s.hideDetails : s.details}
          </Button>
        </Td>
      </tr>
      {open && (
        <tr>
          <td colSpan={7} className="border-b border-line bg-panel-2/40 px-3 py-3">
            <p className="mb-1 text-xs font-medium">{cs.events}</p>
            {events.isLoading ? <Spinner /> : events.error ? <ErrorNote error={events.error} /> : !events.data?.events.length ? (
              <p className="text-xs text-muted">{cs.noEvents}</p>
            ) : (
              <ul className="space-y-1 text-xs text-muted">
                {events.data.events.map((e) => (
                  <li key={e.id}>
                    <span className="tabular">{tarihSaat(e.at)}</span>{" · "}{e.detail_tr}
                  </li>
                ))}
              </ul>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

function CoverageList({ projectId }: { projectId: number }) {
  const [state, setState] = useState<UiCoverageStatus | "">("");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [note, setNote] = useState("");
  const [acceptIssues, setAcceptIssues] = useState(false);
  const [offset, setOffset] = useState(0);
  const list = useUiCoveragePages(projectId, state || null, q, offset, UI_COVERAGE_PAGE_LIMIT);
  const approve = useApproveUiCoverage(projectId);
  const retest = useRetestUiCoverage(projectId);
  const pages = list.data?.pages ?? [];
  const total = list.data?.total ?? 0;
  const toggle = (url: string) =>
    setSelected((cur) => {
      const n = new Set(cur);
      if (n.has(url)) n.delete(url); else n.add(url);
      return n;
    });
  const selUrls = [...selected];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {/* Süzgeç ya da arama değişince ilk sayfaya dönülür. */}
        <Select value={state} aria-label={cs.filterLabel} onChange={(e) => { setState(e.target.value as UiCoverageStatus | ""); setOffset(0); }}>
          <option value="">{cs.filterAll}</option>
          {Object.entries(cs.status).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </Select>
        <Input value={q} aria-label={cs.searchPlaceholder} onChange={(e) => { setQ(e.target.value); setOffset(0); }} placeholder={cs.searchPlaceholder} className="max-w-xs" />
      </div>
      {selUrls.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-panel-2 p-2">
          <span className="text-xs text-muted">{cs.selected(selUrls.length)}</span>
          <Button size="sm" busy={retest.isPending} onClick={() => retest.mutate({ urls: selUrls })}>{cs.retest}</Button>
          <Input value={note} aria-label={cs.noteLabel} onChange={(e) => setNote(e.target.value)} placeholder={cs.notePlaceholder} className="max-w-xs" />
          <label className="flex items-center gap-1 text-xs">
            <input type="checkbox" checked={acceptIssues} onChange={(e) => setAcceptIssues(e.target.checked)} />
            {cs.acceptIssues}
          </label>
          <Button size="sm" variant="primary" busy={approve.isPending}
            onClick={() => approve.mutate({ urls: selUrls, note: note || null, accept_issues: acceptIssues },
              { onSuccess: () => setSelected(new Set()) })}>
            {note ? cs.approveWithNote : cs.approve}
          </Button>
          <ErrorNote error={approve.error ?? retest.error} />
        </div>
      )}
      {list.isLoading ? <Spinner /> : list.error ? <ErrorNote error={list.error} /> : pages.length === 0 ? <EmptyState title={cs.empty} /> : (
        <Table head={["", cs.columns.url, cs.columns.status, cs.columns.group, cs.columns.testedAt, cs.columns.note, ""]}>
          {pages.map((p) => <CoverageRow key={p.url} p={p} selected={selected.has(p.url)} onToggle={() => toggle(p.url)} />)}
        </Table>
      )}
      {/* Çekirdek listeyi sayfalı döndürür; toplam sayfa sayısından fazlası Önceki/Sonraki ile gezilir. */}
      {list.data && (total > UI_COVERAGE_PAGE_LIMIT || offset > 0) && (
        <div className="flex items-center justify-between gap-2 text-sm">
          <span className="text-muted">{pages.length > 0 ? cs.range(offset + 1, offset + pages.length, total) : null}</span>
          <span className="flex gap-2">
            <Button size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - UI_COVERAGE_PAGE_LIMIT))}>{cs.prev}</Button>
            <Button size="sm" disabled={offset + UI_COVERAGE_PAGE_LIMIT >= total} onClick={() => setOffset(offset + UI_COVERAGE_PAGE_LIMIT)}>{cs.next}</Button>
          </span>
        </div>
      )}
    </div>
  );
}

function CoverageSummaryCard({ projectId }: { projectId: number }) {
  const summary = useUiCoverageSummary(projectId);
  const run = useRunUiCoverage(projectId);
  const engineOff = useEngineOff("uitest");
  const [open, setOpen] = useState(false);
  const d = summary.data;
  return (
    <Card title={cs.title} actions={
      <Button size="sm" variant="primary" busy={run.isPending} disabled={engineOff}
        title={engineOff ? s.disabledNote : undefined} onClick={() => setOpen(true)}>
        {cs.runNow}
      </Button>
    }>
      <div className="space-y-3">
        <p className="text-sm text-muted">{cs.intro}</p>
        <p className="text-xs text-muted">{cs.nightNote}</p>
        {engineOff && <OffNote>{s.disabledNote}</OffNote>}
        {summary.isLoading ? <Spinner /> : summary.error ? <ErrorNote error={summary.error} /> : d && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-medium">{cs.approvedPct(d.approved_pct)}</span>
            <span className="text-muted">{cs.totalPages(d.total)}</span>
            {Object.entries(d.counts).filter(([, n]) => n > 0).map(([k, n]) => (
              <Badge key={k} tone={cs.statusTone[k as UiCoverageStatus]}>
                {cs.statusCount(cs.status[k as UiCoverageStatus] ?? k, n)}
              </Badge>
            ))}
          </div>
        )}
        <JobWatch jobId={run.data?.job_id ?? null} refresh={COVERAGE_REFRESH} queuedText={cs.runQueued} />
        <ErrorNote error={run.error} />
        <CoverageList projectId={projectId} />
      </div>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={cs.runConfirmTitle}
        footer={
          <>
            <Button variant="ghost" onClick={() => setOpen(false)}>{tr.overview.cancel}</Button>
            <Button variant="primary" busy={run.isPending} onClick={() => run.mutate(undefined, { onSuccess: () => setOpen(false) })}>
              {tr.overview.confirm}
            </Button>
          </>
        }
      >
        <p className="text-sm">{cs.runConfirmBody}</p>
      </Dialog>
    </Card>
  );
}

export function UiTestsTab({ projectId }: { projectId: number }) {
  const latest = useUiTestLatest(projectId);
  const run = useRunUiTest(projectId);
  const engineOff = useEngineOff("uitest");
  const data = latest.data;
  const results = data?.results ?? [];
  const pages = new Set(results.map((r) => r.url)).size;
  const count = (st: UiTestResult["status"]) => results.filter((r) => r.status === st).length;
  return (
    <div className="space-y-4">
      <CoverageSummaryCard projectId={projectId} />
      <Card
        title={s.latestTitle}
        actions={
          <Button size="sm" variant="primary" busy={run.isPending || Boolean(data?.running)} disabled={engineOff}
            title={engineOff ? s.disabledNote : undefined} onClick={() => run.mutate(undefined)}>
            {s.runNow}
          </Button>
        }
      >
        <div className="mb-3 space-y-2">
          <p className="text-sm text-muted">{s.intro}</p>
          <p className="text-xs text-muted">{s.budgetNote}</p>
          {engineOff && <OffNote>{s.disabledNote}</OffNote>}
          <JobWatch jobId={run.data?.job_id ?? null} refresh={REFRESH} queuedText={s.runQueued} />
          {data?.running && !run.data && <p className="text-xs text-muted">{s.runningNow(tarihSaat(data.running.started_at))}</p>}
          <ErrorNote error={latest.error ?? run.error} />
        </div>
        {latest.isLoading ? <Spinner /> : !data?.run ? (
          <EmptyState title={s.noRuns} />
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-muted">{tarihSaat(data.run.started_at)}</span>
              <Badge tone={data.run.status === "done" ? "ok" : "bad"}>{s.runStatus[data.run.status] ?? data.run.status}</Badge>
              {results.length > 0 && <span>{s.pagesTitle(pages)}{" · "}{s.summary(count("ok"), count("fail"), count("error"))}</span>}
            </div>
            {data.run.status === "failed" && data.run.note_tr && <ErrorNote error={new Error(s.runFailed(data.run.note_tr))} />}
            {results.length > 0 && <Results projectId={projectId} results={results} />}
          </div>
        )}
      </Card>
      <ConfigCard projectId={projectId} />
    </div>
  );
}
