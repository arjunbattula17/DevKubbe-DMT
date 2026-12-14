// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Gündem Radarı yönetim sekmeleri (Faz 69): günlük raporlar, kaynaklar, siteler ve ayarlar. */
import { useEffect, useState } from "react";
import {
  actions,
  type RadarSourceInput,
  useAction,
  useAddRadarSource,
  useRadarFetch,
  useRadarProjects,
  useRadarReport,
  useRadarReports,
  useRadarSources,
  useSetRadarProject,
  useTestRadarSource,
  useUpdateRadarSource,
} from "@/api/hooks";
import type { RadarOverview, RadarProject, RadarSourceKind } from "@/api/types";
import { JobWatch } from "@/components/JobWatch";
import { Badge, Button, Dialog, EmptyState, ErrorNote, Field, Input, OffNote, Select, Spinner, Switch, Table, Td, Textarea } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { once, sayi, tarihSaat } from "@/lib/format";
import { TopicCard, TopicDialog } from "./RadarTopics";

const r = tr.radar;

export function ReportsTab() {
  const reports = useRadarReports();
  const [day, setDay] = useState<string | null>(null);
  const rows = reports.data ?? [];
  if (reports.isLoading) return <Spinner />;
  return (
    <div className="space-y-3">
      <ErrorNote error={reports.error} />
      {rows.length === 0 ? <EmptyState title={r.reports.empty} hint={r.reports.emptyHint} /> : (
        <Table head={[r.reports.columns.day, r.reports.columns.topics, r.reports.columns.important, r.reports.columns.unevaluated, ""]} numeric={[1, 2, 3]}>
          {rows.map((x) => (
            <tr key={x.day}>
              <Td>{x.day}</Td>
              <Td>{sayi(x.counts.topics)}</Td>
              <Td>{sayi(x.counts.important)}</Td>
              <Td>{sayi(x.counts.unevaluated)}</Td>
              <Td><Button size="sm" variant="ghost" onClick={() => setDay(x.day)}>{r.reports.show}</Button></Td>
            </tr>
          ))}
        </Table>
      )}
      <ReportDialog day={day} onClose={() => setDay(null)} />
    </div>
  );
}

function ReportDialog({ day, onClose }: { day: string | null; onClose: () => void }) {
  const rep = useRadarReport(day);
  const [openId, setOpenId] = useState<number | null>(null);
  return (
    <Dialog open={day !== null} onClose={onClose} wide title={day ? r.reports.dayTitle(day) : ""}
      footer={<Button variant="ghost" onClick={onClose}>{r.detail.close}</Button>}>
      <ErrorNote error={rep.error} />
      {rep.isLoading || !rep.data ? <Spinner /> : rep.data.topics.length === 0 ? <EmptyState title={r.topic.empty} /> : (
        <ul className="rdr-topics">
          {rep.data.topics.map((t) => <TopicCard key={t.id} topic={t} projectId={null} onOpen={setOpenId} />)}
        </ul>
      )}
      <TopicDialog id={openId} onClose={() => setOpenId(null)} />
    </Dialog>
  );
}

export function SourcesTab() {
  const can = useCan();
  const sources = useRadarSources();
  const update = useUpdateRadarSource();
  const fetchOne = useRadarFetch();
  const [jobId, setJobId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const rows = sources.data ?? [];
  return (
    <div className="space-y-3">
      <OffNote>{r.sources.politeness}</OffNote>
      <ErrorNote error={sources.error ?? update.error ?? fetchOne.error} />
      <JobWatch jobId={jobId} refresh={[["radar"]]} queuedText={r.fetchQueued} />
      {can.admin && <div className="flex justify-end"><Button size="sm" onClick={() => setAdding(true)}>{r.sources.add}</Button></div>}
      {sources.isLoading ? <Spinner /> : (
        <Table head={[r.sources.columns.name, r.sources.columns.kind, r.sources.columns.filter, r.sources.columns.last, r.sources.columns.items, r.sources.columns.enabled, ""]} numeric={[4]}>
          {rows.map((s) => (
            <tr key={s.id}>
              <Td>
                <a href={s.url} target="_blank" rel="noreferrer" className="hover:underline">{s.name}</a>
                {s.official && <Badge tone="accent" className="ml-1.5">{r.sources.official}</Badge>}
                {s.note && <span className="block text-caption text-muted">{s.note}</span>}
              </Td>
              <Td>{s.kind_tr}</Td>
              <Td>{s.filter_tr}</Td>
              <Td title={s.last_run_at ? tarihSaat(s.last_run_at) : undefined}>
                {s.last_run_at ? once(s.last_run_at) : r.sources.neverRead}
                {s.last_error ? <span className="block text-caption text-bad">{s.last_error}</span>
                  : s.last_new !== null && <span className="block text-caption text-muted">{r.sources.lastNew(s.last_new)}</span>}
              </Td>
              <Td>{sayi(s.item_count)}</Td>
              <Td>
                <Switch checked={s.enabled} label={s.name} disabled={!can.admin || update.isPending}
                  onChange={(v) => update.mutate({ id: s.id, body: { enabled: v } })} />
              </Td>
              <Td>
                {can.edit && s.enabled && (
                  <Button size="sm" variant="ghost" busy={fetchOne.isPending && fetchOne.variables === s.id}
                    onClick={() => fetchOne.mutate(s.id, { onSuccess: (res) => setJobId(res.job_id) })}>{r.sources.readNow}</Button>
                )}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      <AddSourceDialog open={adding} onClose={() => setAdding(false)} />
    </div>
  );
}

const EMPTY_SOURCE: RadarSourceInput = { name: "", kind: "rss", url: "", link_prefix: "", lang: "tr", filter: "anahtar", official: false, enabled: true };

function AddSourceDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const add = useAddRadarSource();
  const test = useTestRadarSource();
  const [v, setV] = useState<RadarSourceInput>(EMPTY_SOURCE);
  useEffect(() => {
    if (open) {
      setV(EMPTY_SOURCE);
      add.reset();
      test.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const set = (p: Partial<RadarSourceInput>) => {
    test.reset();
    setV((x) => ({ ...x, ...p }));
  };
  const body = { ...v, link_prefix: v.kind === "page" ? v.link_prefix || null : null };
  const ready = v.name.trim() !== "" && v.url.trim() !== "" && (v.kind !== "page" || Boolean(v.link_prefix?.trim()));
  return (
    <Dialog open={open} onClose={onClose} title={r.sources.addTitle}
      footer={<>
        <Button variant="ghost" onClick={onClose}>{r.sources.cancel}</Button>
        <Button disabled={!ready} busy={test.isPending} onClick={() => test.mutate({ kind: v.kind, url: v.url, link_prefix: body.link_prefix })}>{r.sources.test}</Button>
        <Button variant="primary" disabled={!ready} busy={add.isPending} onClick={() => add.mutate(body, { onSuccess: onClose })}>{r.sources.save}</Button>
      </>}>
      <div className="space-y-3">
        <Field label={r.sources.name}><Input value={v.name} onChange={(e) => set({ name: e.target.value })} /></Field>
        <Field label={r.sources.url}><Input value={v.url} inputMode="url" onChange={(e) => set({ url: e.target.value })} /></Field>
        <Field label={r.sources.kind}>
          <Select value={v.kind} onChange={(e) => set({ kind: e.target.value as RadarSourceKind })}>
            {Object.entries(r.sources.kinds).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </Select>
        </Field>
        {v.kind === "page" && (
          <Field label={r.sources.prefix} hint={r.sources.prefixHint}><Input value={v.link_prefix ?? ""} onChange={(e) => set({ link_prefix: e.target.value })} /></Field>
        )}
        <div className="grid grid-cols-2 gap-3">
          <Field label={r.sources.lang}>
            <Select value={v.lang} onChange={(e) => set({ lang: e.target.value as RadarSourceInput["lang"] })}>
              {Object.entries(r.sources.langs).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </Select>
          </Field>
          <Field label={r.sources.filter}>
            <Select value={v.filter} onChange={(e) => set({ filter: e.target.value as RadarSourceInput["filter"] })}>
              {Object.entries(r.sources.filters).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </Select>
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <Switch checked={Boolean(v.official)} label={r.sources.officialLabel} onChange={(x) => set({ official: x })} />
          {r.sources.officialLabel}
        </label>
        {test.data && (
          test.data.ok
            ? <p className="text-xs text-ok" role="status">{r.sources.testOk(test.data.total, test.data.matching)}</p>
            : <p className="text-xs text-bad" role="status">{r.sources.testFail(test.data.error_tr ?? tr.errors.generic)}</p>
        )}
        {test.data?.ok && test.data.items.length > 0 && (
          <ul className="space-y-1 text-caption text-muted">
            {test.data.items.slice(0, 5).map((it) => <li key={it.url}>{it.title}</li>)}
          </ul>
        )}
        <ErrorNote error={add.error ?? test.error} />
      </div>
    </Dialog>
  );
}

export function ProjectsTab() {
  const can = useCan();
  const projects = useRadarProjects();
  const setProject = useSetRadarProject();
  const [editing, setEditing] = useState<RadarProject | null>(null);
  const rows = projects.data ?? [];
  if (projects.isLoading) return <Spinner />;
  return (
    <div className="space-y-3">
      <ErrorNote error={projects.error ?? setProject.error} />
      <Table head={[r.projects.columns.project, r.projects.columns.enabled, r.projects.columns.keywords, r.projects.columns.topics]} numeric={[3]}>
        {rows.map((p) => (
          <tr key={p.id}>
            <Td>
              {p.name}{p.primary_domain && <span className="block text-caption text-muted">{p.primary_domain}</span>}
              {p.focus_tr && <span className="block max-w-md text-caption text-muted line-clamp-2" title={p.focus_tr}>{r.projects.focusLine(p.focus_tr)}</span>}
            </Td>
            <Td>
              <Switch checked={p.enabled} label={p.name} disabled={!can.admin || setProject.isPending}
                onChange={(v) => setProject.mutate({ projectId: p.id, body: { enabled: v } })} />
            </Td>
            <Td>
              <span className="text-xs">{p.custom_keywords ? r.projects.customKeywords(p.keywords.length) : r.projects.defaultKeywords}</span>
              {can.admin && <Button size="sm" variant="ghost" className="ml-2" onClick={() => setEditing(p)}>{r.projects.edit}</Button>}
            </Td>
            <Td>
              {sayi(p.topic_count)}
              {p.new_count > 0 && <Badge tone="accent" className="ml-1.5">{r.projects.newCount(p.new_count)}</Badge>}
            </Td>
          </tr>
        ))}
      </Table>
      <KeywordsDialog project={editing} onClose={() => setEditing(null)} />
    </div>
  );
}

function KeywordsDialog({ project, onClose }: { project: RadarProject | null; onClose: () => void }) {
  const setProject = useSetRadarProject();
  const [text, setText] = useState("");
  const [focus, setFocus] = useState("");
  useEffect(() => {
    if (project) {
      setText(project.keywords.join("\n"));
      setFocus(project.focus_tr ?? "");
      setProject.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project]);
  if (!project) return null;
  const keywords = text.split("\n").map((x) => x.trim()).filter(Boolean);
  return (
    <Dialog open onClose={onClose} title={r.projects.editTitle(project.name)}
      footer={<>
        <Button variant="ghost" onClick={onClose}>{r.projects.cancel}</Button>
        {project.custom_keywords && (
          <Button busy={setProject.isPending} onClick={() => setProject.mutate({ projectId: project.id, body: { reset_keywords: true, focus } }, { onSuccess: onClose })}>{r.projects.reset}</Button>
        )}
        <Button variant="primary" disabled={keywords.length === 0} busy={setProject.isPending}
          onClick={() => setProject.mutate({ projectId: project.id, body: { keywords, focus } }, { onSuccess: onClose })}>{r.projects.save}</Button>
      </>}>
      <div className="space-y-2">
        <p className="text-xs text-muted">{r.projects.editHint}</p>
        <Textarea rows={12} value={text} aria-label={r.projects.columns.keywords} onChange={(e) => setText(e.target.value)} />
        <Field label={r.projects.focus} hint={r.projects.focusHint}>
          <Textarea rows={3} maxLength={500} value={focus} aria-label={r.projects.focus} placeholder={r.projects.focusPlaceholder} onChange={(e) => setFocus(e.target.value)} />
        </Field>
        <ErrorNote error={setProject.error} />
      </div>
    </Dialog>
  );
}

type SettingsForm = RadarOverview["settings"];

export function SettingsTab({ overview }: { overview: RadarOverview }) {
  const can = useCan();
  const [v, setV] = useState<SettingsForm>(overview.settings);
  const [saved, setSaved] = useState(false);
  const save = useAction((changes: Record<string, unknown>) => actions.patch("/api/settings", { changes }), [["radar"], ["settings"], ["jobs"]]);
  useEffect(() => setV(overview.settings), [overview.settings]);
  const set = (p: Partial<SettingsForm>) => {
    setSaved(false);
    setV((x) => ({ ...x, ...p }));
  };
  const submit = () =>
    save.mutate({
      "radar.enabled": v.enabled,
      "radar.fetch_minutes": v.fetch_minutes,
      "radar.evaluate_at": v.evaluate_at,
      "radar.report_at": v.report_at,
      "radar.model": v.model,
      "radar.hot_enabled": v.hot_enabled,
      "radar.hot_threshold": v.hot_threshold,
    }, { onSuccess: () => setSaved(true) });
  const off = !can.admin;
  return (
    <div className="max-w-2xl space-y-4">
      <label className="flex items-center gap-2 text-sm">
        <Switch checked={v.enabled} label={r.settings.enabled} disabled={off} onChange={(x) => set({ enabled: x })} />
        {r.settings.enabled}
      </label>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label={r.settings.fetchMinutes}>
          <Input type="number" min={15} max={360} step={15} disabled={off} value={v.fetch_minutes} onChange={(e) => set({ fetch_minutes: Number(e.target.value) })} />
        </Field>
        <Field label={r.settings.evaluateAt}>
          <Input type="time" disabled={off} value={v.evaluate_at} onChange={(e) => set({ evaluate_at: e.target.value })} />
        </Field>
        <Field label={r.settings.reportAt}>
          <Input type="time" disabled={off} value={v.report_at} onChange={(e) => set({ report_at: e.target.value })} />
        </Field>
      </div>
      <Field label={r.settings.model}>
        <Select disabled={off} value={v.model} onChange={(e) => set({ model: e.target.value })}>
          {Object.entries(r.settings.models).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </Select>
      </Field>
      <label className="flex items-center gap-2 text-sm">
        <Switch checked={v.hot_enabled} label={r.settings.hotEnabled} disabled={off} onChange={(x) => set({ hot_enabled: x })} />
        {r.settings.hotEnabled}
      </label>
      <Field label={r.settings.hotThreshold}>
        <Input type="number" min={50} max={100} disabled={off} value={v.hot_threshold} onChange={(e) => set({ hot_threshold: Number(e.target.value) })} />
      </Field>
      <OffNote>{r.settings.tokenNote}</OffNote>
      <ErrorNote error={save.error} />
      {can.admin && (
        <div className="flex items-center gap-3">
          <Button variant="primary" busy={save.isPending} onClick={submit}>{r.settings.save}</Button>
          {saved && <span className="text-xs text-ok" role="status">{r.settings.saved}</span>}
        </div>
      )}
    </div>
  );
}
