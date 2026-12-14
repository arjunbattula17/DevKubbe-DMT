// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { Archive, Copy, Download, FilePlus2, FlaskConical, ListChecks, Pencil, PlayCircle, Plus, Trash2 } from "lucide-react";
import { Fragment, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import {
  actions,
  useAction,
  useProjects,
  useStrategy,
  usePageTypeName,
  useStrategyCatalog,
  useSelftestPreview,
  useStrategyDiff,
  useStrategyExport,
  useStrategyVersion,
} from "@/api/hooks";
import type { SelfTestPreview, StrategyDetail, StrategyVersion, ValidationResult } from "@/api/types";
import { severityTone, UnavailableBadge } from "@/components/status";
import { Badge, Button, Card, Dialog, ErrorNote, Field, Input, Page, PageHeader, Select, Spinner, Table, Td, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { tarihSaat } from "@/lib/format";
import { ReliabilityBadge, TestResultsTable } from "@/features/rules/shared";
import { CodeEditor } from "./CodeEditor";
import { ValidationList } from "./StrategiesPage";

const STATUS_TONE: Record<string, Tone> = { draft: "warn", active: "ok", retired: "neutral" };

function bumpMinor(v: string): string {
  const [a, b] = v.split(".").map(Number);
  return `${a}.${(b ?? 0) + 1}.0`;
}

function EditorDialog({ v, open, onClose }: { v: StrategyVersion; open: boolean; onClose: () => void }) {
  const [text, setText] = useState(v.source_text);
  const [result, setResult] = useState<ValidationResult | null>(null);
  useEffect(() => {
    if (open) {
      setText(v.source_text);
      setResult(null);
    }
  }, [open, v.source_text]);
  const validate = useAction(() => actions.post<ValidationResult>("/api/strategies/validate", { text, format: v.source_format }));
  const save = useAction(() => actions.put(`/api/strategies/${v.key}/versions/${v.version}`, { text, format: v.source_format }), [["strategies"]]);
  const dirty = text !== v.source_text;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      wide
      title={tr.strategies.editorTitle(v.key, v.version)}
      footer={
        <>
          {dirty && <span className="mr-auto self-center text-xs text-warn">{tr.strategies.editorUnsaved}</span>}
          <Button onClick={onClose}>{tr.common.close}</Button>
          <Button busy={validate.isPending} onClick={() => validate.mutate(undefined, { onSuccess: setResult })}>{tr.strategies.validate}</Button>
          <Button variant="primary" disabled={!dirty} busy={save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onClose })}>
            {tr.strategies.save}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <CodeEditor value={text} onChange={(t) => { setText(t); setResult(null); }} format={v.source_format} />
        <ValidationList result={result} />
        <ErrorNote error={save.error ?? validate.error} />
      </div>
    </Dialog>
  );
}

function ExportDialog({ k, version, open, onClose }: { k: string; version: string; open: boolean; onClose: () => void }) {
  const [format, setFormat] = useState<"yaml" | "json">("yaml");
  const exp = useStrategyExport(k, version, format, open);
  const data = exp.data ?? null;
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (open) setCopied(false);
  }, [open, k, version, format]);
  const download = () => {
    if (!data) return;
    const url = URL.createObjectURL(new Blob([data.text], { type: "text/plain;charset=utf-8" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: data.filename });
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      wide
      title={`${tr.strategies.export} · ${data?.filename ?? ""}`}
      footer={
        <>
          {copied && <span className="mr-auto self-center text-xs text-ok">{tr.strategies.exported}</span>}
          <Button onClick={onClose}>{tr.common.close}</Button>
          <Button icon={<Copy className="size-4" />} onClick={() => data && void navigator.clipboard.writeText(data.text).then(() => setCopied(true))}>
            {tr.strategies.copyExport}
          </Button>
          <Button variant="primary" icon={<Download className="size-4" />} onClick={download}>{tr.strategies.export}</Button>
        </>
      }
    >
      <div className="space-y-3">
        <Select className="w-32" value={format} onChange={(e) => setFormat(e.target.value as "yaml" | "json")} aria-label={tr.strategies.format}>
          <option value="yaml">{"YAML"}</option>
          <option value="json">{"JSON"}</option>
        </Select>
        {data ? <CodeEditor value={data.text} format={format} readOnly height="50vh" /> : exp.error ? <ErrorNote error={exp.error} /> : <Spinner />}
      </div>
    </Dialog>
  );
}

function RulesTable({ v, preview }: { v: StrategyVersion; preview?: SelfTestPreview }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const tested = useMemo(() => Object.fromEntries((preview?.rules ?? []).map((r) => [r.rule_key, r])), [preview]);
  const c = tr.strategies.columns;
  const docRules = useMemo(() => Object.fromEntries(v.document.rules.map((r) => [r.id, r])), [v.document.rules]);
  return (
    <Card title={`${tr.strategies.rulesTitle} (${v.rules.length})`}>
      <p className="mb-3 text-xs text-muted">{tr.strategies.rulesHint}</p>
      <Table head={[c.id, c.name, c.category, c.severity, c.risk, c.detector, c.tests, c.reliability, c.automation]}>
        {v.rules.map((r) => {
          const doc = docRules[r.id];
          return (
            <Fragment key={r.id}>
              <tr className={cn("cursor-pointer hover:bg-panel-2", !r.enabled && "opacity-50")} onClick={() => setOpenId(openId === r.id ? null : r.id)}>
                <Td className="whitespace-nowrap font-mono text-xs">{r.id}</Td>
                <Td>
                  <div className="font-medium">{r.name}</div>
                  {!r.enabled && <Badge>{tr.strategies.disabled}</Badge>}
                </Td>
                <Td>{tr.labels.category[r.category] ?? r.category}</Td>
                <Td><Badge tone={severityTone(r.severity)}>{tr.labels.severity[r.severity] ?? r.severity}</Badge></Td>
                <Td><Badge tone={r.risk === "C" ? "bad" : r.risk === "B" ? "warn" : "neutral"}>{tr.labels.risk[r.risk] ?? r.risk}</Badge></Td>
                <Td>
                  <span className="flex items-center gap-1.5 whitespace-nowrap text-xs" title={`${r.detector} · ${r.detector_tr}`}>
                    {tr.rules.detectorNames[r.detector] ?? r.detector}
                    {!r.executable && <UnavailableBadge title={tr.rules.notExecutableHint} />}
                  </span>
                </Td>
                <Td className="tabular">{r.tests}</Td>
                <Td><ReliabilityBadge value={tested[r.id]?.verdict ?? r.reliability} title={tested[r.id]?.reason_tr} /></Td>
                <Td>{r.automation === "blocked" ? <Badge tone="warn">{tr.strategies.automationBlocked}</Badge> : <Badge tone="ok">{tr.strategies.automationAllowed}</Badge>}</Td>
              </tr>
              {openId === r.id && doc && (
                <tr className="bg-panel-2">
                  <td colSpan={9} className="space-y-2 px-4 py-3 text-sm">
                    <p className="text-muted">{r.detector_tr}</p>
                    {doc.recommendation && <p><span className="font-medium">{`${tr.strategies.recommendation}: `}</span>{doc.recommendation}</p>}
                    {doc.note && <p className="text-warn"><span className="font-medium">{`${tr.strategies.note}: `}</span>{doc.note}</p>}
                    <details>
                      <summary className="cursor-pointer text-xs text-muted">{tr.strategies.params}</summary>
                      <pre className="mt-1 max-h-48 overflow-auto rounded bg-panel p-2 font-mono text-caption">{JSON.stringify(doc.detector, null, 2)}</pre>
                    </details>
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </Table>
    </Card>
  );
}

function SelfTestSummary({ preview }: { preview: SelfTestPreview }) {
  const t = tr.rules.selftest;
  const unreliable = preview.rules.filter((r) => r.verdict === "unreliable" && !r.blocking);
  return (
    <div className="space-y-2 text-sm">
      <p className={cn("rounded-lg px-3 py-2", preview.can_activate ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad")}>
        {preview.can_activate ? t.ok : t.blocking}
      </p>
      <p className="text-muted">{t.summary(preview.counts.reliable, preview.counts.unreliable, preview.counts.untested)}</p>
      {preview.problems.length > 0 && (
        <ul className="list-disc space-y-0.5 pl-5 text-xs text-bad">{preview.problems.map((p) => <li key={p}>{p}</li>)}</ul>
      )}
      {unreliable.length > 0 && (
        <div className="text-xs">
          <p className="text-warn">{t.unreliableWarn}</p>
          <ul className="mt-1 list-disc pl-5 text-muted">{unreliable.map((r) => <li key={r.rule_key}>{`${r.rule_key} · ${r.name ?? ""} — ${r.reason_tr}`}</li>)}</ul>
        </div>
      )}
    </div>
  );
}

function SelfTestCard({ preview, loading }: { preview?: SelfTestPreview; loading: boolean }) {
  const [openKey, setOpenKey] = useState<string | null>(null);
  return (
    <Card title={tr.rules.selftest.title}>
      {loading || !preview ? <Spinner label={tr.rules.selftest.running} /> : (
        <div className="space-y-3">
          <SelfTestSummary preview={preview} />
          <div className="divide-y divide-line rounded-lg border border-line">
            {preview.rules.map((r) => (
              <div key={r.rule_key}>
                <button type="button" className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-panel-2"
                  onClick={() => setOpenKey(openKey === r.rule_key ? null : r.rule_key)}>
                  <span className="font-mono text-xs text-muted">{r.rule_key}</span>
                  <span className="flex-1">{r.name}</span>
                  <span className="tabular text-xs text-muted">{`${r.passed}/${r.total}`}</span>
                  <ReliabilityBadge value={r.verdict} title={r.reason_tr} />
                </button>
                {openKey === r.rule_key && (
                  <div className="space-y-2 px-3 pb-3">
                    <p className="text-xs text-muted">{r.reason_tr}</p>
                    {r.results.length > 0 && <TestResultsTable results={r.results} />}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}

function DiffCard({ k, versions, selected }: { k: string; versions: string[]; selected: string }) {
  const idx = versions.indexOf(selected);
  const [from, setFrom] = useState<string | null>(versions[idx + 1] ?? null);
  const [to, setTo] = useState<string | null>(selected);
  useEffect(() => {
    setTo(selected);
    setFrom(versions[versions.indexOf(selected) + 1] ?? null);
  }, [selected, versions]);
  const diff = useStrategyDiff(k, from, to);
  const s = tr.strategies;
  if (versions.length < 2) return null;
  const d = diff.data;
  const empty = d && !d.added.length && !d.removed.length && !d.changed.length && !d.strategy_fields.length;
  return (
    <Card
      title={s.diff}
      actions={
        <>
          <Select className="w-28" value={from ?? ""} onChange={(e) => setFrom(e.target.value)} aria-label={s.diffFrom}>
            {versions.map((v) => <option key={v} value={v}>{v}</option>)}
          </Select>
          <span className="text-muted">{"→"}</span>
          <Select className="w-28" value={to ?? ""} onChange={(e) => setTo(e.target.value)} aria-label={s.diffTo}>
            {versions.map((v) => <option key={v} value={v}>{v}</option>)}
          </Select>
        </>
      }
    >
      {!d ? <p className="text-sm text-muted">{tr.common.dash}</p> : empty ? <p className="text-sm text-muted">{s.diffNone}</p> : (
        <div className="space-y-3 text-sm">
          {d.strategy_fields.length > 0 && <p>{`${s.strategyFields}: ${d.strategy_fields.join(", ")}`}</p>}
          {d.added.length > 0 && (
            <div>
              <div className="font-medium text-ok">{`${s.diffAdded} (${d.added.length})`}</div>
              <ul className="mt-1 space-y-0.5">{d.added.map((r) => <li key={r.id} className="font-mono text-xs">{`+ ${r.id} · ${r.name}`}</li>)}</ul>
            </div>
          )}
          {d.removed.length > 0 && (
            <div>
              <div className="font-medium text-bad">{`${s.diffRemoved} (${d.removed.length})`}</div>
              <ul className="mt-1 space-y-0.5">{d.removed.map((r) => <li key={r.id} className="font-mono text-xs">{`− ${r.id} · ${r.name}`}</li>)}</ul>
            </div>
          )}
          {d.changed.length > 0 && (
            <div>
              <div className="font-medium text-warn">{`${s.diffChanged} (${d.changed.length})`}</div>
              <ul className="mt-1 space-y-0.5">
                {d.changed.map((r) => (
                  <li key={r.id} className="text-xs">
                    <span className="font-mono">{`~ ${r.id} · ${r.name}: ${r.fields.join(", ")}`}</span>
                    {r.logic_changed && <Badge tone="warn" className="ml-2">{s.logicChanged}</Badge>}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p className="text-xs text-muted">{s.diffUnchanged(d.unchanged)}</p>
        </div>
      )}
    </Card>
  );
}

function AssignmentsCard({ st }: { st: StrategyDetail }) {
  const projects = useProjects();
  const catalog = useStrategyCatalog();
  const [f, setF] = useState({ project: "", pageType: "", url: "", pinned: "", schedule: "manual" });
  const add = useAction(() => actions.post("/api/strategy-assignments", {
    strategy_key: st.key, project_id: f.project ? Number(f.project) : null, page_type_key: f.pageType || null,
    url_pattern: f.url || null, pinned_version: f.pinned || null, schedule: f.schedule,
  }), [["strategies"]]);
  const toggle = useAction((a: { id: number; enabled: boolean }) => actions.patch(`/api/strategy-assignments/${a.id}`, { enabled: a.enabled }), [["strategies"]]);
  const remove = useAction((id: number) => actions.del(`/api/strategy-assignments/${id}`), [["strategies"]]);
  const s = tr.strategies;
  const nonDraft = st.versions.filter((v) => v.status !== "draft");
  return (
    <Card title={s.assignments}>
      <p className="mb-3 text-xs text-muted">{s.assignmentsHint}</p>
      {st.assignments.length > 0 && (
        <Table head={[s.project, s.pageType, s.urlPattern, s.pinned, s.schedule, s.enabled, ""]}>
          {st.assignments.map((a) => (
            <tr key={a.id}>
              <Td>{a.project_name ?? s.allProjects}</Td>
              <Td className="text-xs">{a.page_type_key ? (catalog.data?.page_type_keys[a.page_type_key] ?? a.page_type_key) : s.anyPageType}</Td>
              <Td className="font-mono text-xs">{a.url_pattern ?? tr.common.dash}</Td>
              <Td>{a.pinned_version ?? s.latestActive}</Td>
              <Td>{s.schedules[a.schedule]}</Td>
              <Td><input type="checkbox" checked={Boolean(a.enabled)} onChange={(e) => toggle.mutate({ id: a.id, enabled: e.target.checked })} /></Td>
              <Td>
                <Button size="sm" variant="ghost" aria-label={tr.common.remove} onClick={() => remove.mutate(a.id)}>
                  <Trash2 className="size-3.5" />
                </Button>
              </Td>
            </tr>
          ))}
        </Table>
      )}
      <div className="mt-4 grid gap-3 md:grid-cols-5 md:items-start">
        <Field label={s.project}>
          <Select value={f.project} onChange={(e) => setF({ ...f, project: e.target.value })}>
            <option value="">{s.allProjects}</option>
            {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label={s.pageType}>
          <Select value={f.pageType} onChange={(e) => setF({ ...f, pageType: e.target.value })}>
            <option value="">{s.anyPageType}</option>
            {Object.entries(catalog.data?.page_type_keys ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Field>
        <Field label={s.urlPattern} hint={s.urlPatternHint}>
          <Input className="font-mono text-xs" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
        </Field>
        <Field label={s.pinned}>
          <Select value={f.pinned} onChange={(e) => setF({ ...f, pinned: e.target.value })}>
            <option value="">{s.latestActive}</option>
            {nonDraft.map((v) => <option key={v.version} value={v.version}>{`${v.version} · ${s.status[v.status]}`}</option>)}
          </Select>
        </Field>
        <Field label={s.schedule}>
          <Select value={f.schedule} onChange={(e) => setF({ ...f, schedule: e.target.value })}>
            {Object.entries(s.schedules).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Field>
      </div>
      <div className="mt-3 flex items-center gap-3">
        <Button icon={<Plus className="size-4" />} busy={add.isPending} onClick={() => add.mutate(undefined, { onSuccess: () => setF({ ...f, url: "" }) })}>
          {s.addAssignment}
        </Button>
        <ErrorNote error={add.error} />
      </div>
    </Card>
  );
}

export function StrategyDetailPage() {
  const key = useParams().key ?? "";
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const st = useStrategy(key);
  const versions = (st.data?.versions ?? []).map((v) => v.version);
  const preferred = st.data?.versions.find((v) => v.status === "draft")?.version ?? st.data?.versions.find((v) => v.status === "active")?.version ?? versions[0] ?? null;
  const selected = params.get("v") ?? preferred;
  const v = useStrategyVersion(key, selected);
  const [dialog, setDialog] = useState<"edit" | "activate" | "new" | "export" | null>(null);
  const [newVer, setNewVer] = useState("");
  const [showTests, setShowTests] = useState(false);
  const preview = useSelftestPreview(key, selected, dialog === "activate" || showTests);
  const s = tr.strategies;
  const pageTypeName = usePageTypeName();

  const activate = useAction(() => actions.post(`/api/strategies/${key}/versions/${selected}/activate`), [["strategies"]]);
  const retire = useAction(() => actions.post(`/api/strategies/${key}/versions/${selected}/retire`), [["strategies"]]);
  const delDraft = useAction(() => actions.del(`/api/strategies/${key}/versions/${selected}`), [["strategies"]]);
  const create = useAction(
    () => actions.post<StrategyVersion>(`/api/strategies/${key}/versions`, { from_version: selected, new_version: newVer }),
    [["strategies"]],
  );

  if (st.isLoading) return <Spinner />;
  if (!st.data) return <ErrorNote error={st.error} />;
  const meta = st.data.versions.find((x) => x.version === selected);
  const hasDraft = st.data.versions.some((x) => x.status === "draft");
  const error = activate.error ?? retire.error ?? delDraft.error ?? create.error;

  return (
    <Page>
      <PageHeader
        title={<span className="flex items-center gap-3">{st.data.name}{st.data.builtin ? <Badge title={s.builtinHint}>{s.builtin}</Badge> : null}</span>}
        subtitle={st.data.description ?? st.data.key}
      />

      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-muted">{s.versions}</span>
        {st.data.versions.map((x) => (
          <button
            key={x.version}
            onClick={() => setParams({ v: x.version })}
            className={cn("flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-sm", x.version === selected ? "border-accent bg-accent-soft" : "border-line hover:bg-panel-2")}
          >
            <span className="font-mono">{x.version}</span>
            <Badge tone={STATUS_TONE[x.status]}>{s.status[x.status]}</Badge>
          </button>
        ))}
      </div>

      {meta && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="text-sm">
              <div className="flex items-center gap-2">
                <span className="font-mono font-medium">{meta.version}</span>
                <Badge tone={STATUS_TONE[meta.status]}>{s.status[meta.status]}</Badge>
                <span className="text-muted">{s.rules(meta.rule_count)}</span>
              </div>
              <div className="mt-1 text-xs text-muted">
                {`${tarihSaat(meta.activated_at ?? meta.updated_at)} · ${meta.created_by} · ${s.content_hash}: ${meta.content_hash.slice(0, 12)}`}
              </div>
              {meta.changelog && <div className="mt-1 text-xs">{meta.changelog}</div>}
            </div>
            <div className="flex flex-wrap gap-2">
              {meta.status === "draft" && (
                <>
                  <Button icon={<Pencil className="size-4" />} onClick={() => setDialog("edit")}>{s.edit}</Button>
                  <Button variant="primary" icon={<PlayCircle className="size-4" />} onClick={() => setDialog("activate")}>{s.activate}</Button>
                  {/* Taslak kalıcı silinir (son sürümse strateji arşivlenir): onay ister. */}
                  <Button icon={<Trash2 className="size-4 text-bad" />} busy={delDraft.isPending}
                    onClick={() => {
                      if (!window.confirm(s.confirmDeleteDraft(meta.version))) return;
                      delDraft.mutate(undefined, { onSuccess: (r) => ((r as { strategy_archived: boolean }).strategy_archived ? navigate("/stratejiler") : setParams({})) });
                    }}>
                    {s.deleteDraft}
                  </Button>
                </>
              )}
              {meta.status !== "draft" && !hasDraft && (
                <Button icon={<FilePlus2 className="size-4" />} onClick={() => { setNewVer(bumpMinor(versions[0] ?? meta.version)); setDialog("new"); }}>
                  {s.newVersion}
                </Button>
              )}
              {meta.status === "active" && (
                // Emekliye ayrılan sürüm yeniden etkinleştirilemez ve kuralları hemen durur: onay ister.
                <Button variant="ghost" icon={<Archive className="size-4" />} busy={retire.isPending}
                  onClick={() => { if (window.confirm(s.confirmRetire(meta.version))) retire.mutate(undefined); }}>{s.retire}</Button>
              )}
              <Button icon={<ListChecks className="size-4" />} onClick={() => { setShowTests(true); void preview.refetch(); }}>
                {tr.rules.selftest.run}
              </Button>
              <Button icon={<FlaskConical className="size-4" />} onClick={() => navigate(`/kurallar?sekme=laboratuvar&strateji=${key}`)}>
                {tr.rules.tryInLab}
              </Button>
              <Button icon={<Download className="size-4" />} onClick={() => setDialog("export")}>{s.export}</Button>
            </div>
          </div>
          {v.data?.document.applies_to?.page_types && (
            <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-muted">{s.appliesTo}</span>
              {v.data.document.applies_to.page_types.map((p) => <Badge key={p}>{pageTypeName(p)}</Badge>)}
            </div>
          )}
          <div className="mt-3"><ErrorNote error={error} /></div>
        </Card>
      )}

      {showTests && <SelfTestCard preview={preview.data} loading={preview.isFetching} />}
      {v.data && <RulesTable v={v.data} preview={preview.data} />}
      {selected && <DiffCard k={key} versions={versions} selected={selected} />}
      <AssignmentsCard st={st.data} />

      {v.data && <EditorDialog v={v.data} open={dialog === "edit"} onClose={() => setDialog(null)} />}
      {selected && <ExportDialog k={key} version={selected} open={dialog === "export"} onClose={() => setDialog(null)} />}
      <Dialog
        open={dialog === "activate"}
        onClose={() => setDialog(null)}
        title={s.activateTitle}
        footer={
          <>
            <Button onClick={() => setDialog(null)}>{tr.common.cancel}</Button>
            <Button variant="primary" busy={activate.isPending} disabled={!preview.data?.can_activate || preview.isFetching}
              onClick={() => activate.mutate(undefined, { onSuccess: () => setDialog(null) })}>{s.activate}</Button>
          </>
        }
      >
        <div className="space-y-3">
          <p className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">{s.activateWarn(selected ?? "")}</p>
          {preview.isFetching || !preview.data ? <Spinner label={tr.rules.selftest.running} /> : <SelfTestSummary preview={preview.data} />}
          <ErrorNote error={activate.error} />
        </div>
      </Dialog>
      <Dialog
        open={dialog === "new"}
        onClose={() => setDialog(null)}
        title={s.newVersionTitle}
        footer={
          <>
            <Button onClick={() => setDialog(null)}>{tr.common.cancel}</Button>
            <Button variant="primary" busy={create.isPending} onClick={() => create.mutate(undefined, { onSuccess: (r) => { setDialog(null); setParams({ v: r.version }); } })}>
              {s.newVersion}
            </Button>
          </>
        }
      >
        <Field label={s.version} hint={s.newVersionHint}>
          <Input className="font-mono" value={newVer} onChange={(e) => setNewVer(e.target.value)} />
        </Field>
        <div className="mt-2"><ErrorNote error={create.error} /></div>
      </Dialog>
    </Page>
  );
}
