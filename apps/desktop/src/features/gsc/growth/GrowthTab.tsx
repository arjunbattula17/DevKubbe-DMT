// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Faz 80: Trafik > Büyüme Deneyleri. Fırsat → Claude hazırlığı → inceleme → push → canlı → ölçüm → karar →
 * (zararlıda) geri alma → öğrenme. Tahmin (beklenen ek tık) ile ölçülen (sonuçlanan deneyin ek tıkı) hep ayrı yazılır;
 * ölçülmeyen değer "—" (kural 6). */
import { useEffect, useMemo, useState } from "react";
import { FlaskConical, Play, RefreshCw } from "lucide-react";
import {
  type GrowthStep,
  useGrowthAllSettings,
  useGrowthBulkAutopilot,
  useGrowthCandidates,
  useGrowthCycle,
  useGrowthExperiments,
  useGrowthOverview,
  useGrowthSettings,
  useGrowthStart,
  useGrowthStep,
  useGrowthUpdateSettings,
  useProjects,
} from "@/api/hooks";
import type { GrowthAction, GrowthCandidate, GrowthExperiment } from "@/api/types";
import { useCan } from "@/features/auth/context";
import { Badge, Button, Card, Dialog, EmptyState, ErrorNote, Select, Spinner, StatCard, Switch, Table, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { ondalik, sayi, tarih, tarihSaat, yuzde } from "@/lib/format";
import { ExperimentDetail } from "./ExperimentDetail";
import { stateTone, verdictTone } from "./tones";

const t = tr.growth;
const ACTIONS: GrowthAction[] = ["snippet", "content"];
const STORE = "pcc.buyume.proje";
// 1–10 arası her değer, sonra çekirdeğin sınırına (20) kadar seyrek; kayıtlı değer listede yoksa o da eklenir.
const MAX_ACTIVE_BASE = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15, 20];
function maxActiveChoices(current: number): number[] {
  return MAX_ACTIVE_BASE.includes(current) ? MAX_ACTIVE_BASE : [...MAX_ACTIVE_BASE, current].sort((a, b) => a - b);
}

/** Dönem bitişi dışlayıcıdır ([başlangıç, bitiş)); ekranda son gün (bitişten bir önceki gün) yazılır. */
function lastDay(isoDay: string): string {
  const d = new Date(`${isoDay}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return isoDay;
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

function storedProject(): number | null {
  try {
    const v = Number(localStorage.getItem(STORE));
    return Number.isFinite(v) && v > 0 ? v : null;
  } catch {
    return null;
  }
}

export function GrowthTab() {
  const can = useCan();
  const projects = useProjects();
  const [projectId, setProjectId] = useState<number | null>(storedProject);
  const [detail, setDetail] = useState<number | null>(null);
  useEffect(() => {
    try {
      if (projectId) localStorage.setItem(STORE, String(projectId));
      else localStorage.removeItem(STORE);
    } catch {
      /* depolama kapalı: seçim yalnız bu oturumda kalır */
    }
  }, [projectId]);
  const overview = useGrowthOverview(projectId);
  const cycle = useGrowthCycle();
  const ov = overview.data;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">{t.intro}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Select className="w-auto" aria-label={t.project} value={projectId ?? ""} onChange={(e) => setProjectId(Number(e.target.value) || null)}>
          <option value="">{t.allProjects}</option>
          {(projects.data ?? []).map((p) => (
            <option key={p.id} value={p.id}>{p.name}</option>
          ))}
        </Select>
        {can.admin && (
          <Button size="sm" icon={<RefreshCw className="size-4" />} busy={cycle.isPending} title={t.runCycleHint} onClick={() => cycle.mutate(undefined)}>
            {t.runCycle}
          </Button>
        )}
        {cycle.isSuccess && <span className="text-xs text-muted">{t.cycleQueued}</span>}
      </div>
      <ErrorNote error={overview.error ?? cycle.error} />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label={t.stats.active} value={ov ? sayi(ov.active) : undefined} />
        <StatCard label={t.stats.waiting} value={ov ? sayi(ov.waiting_user) : undefined} hint={t.stats.waitingHint} tone={ov && ov.waiting_user > 0 ? "warn" : undefined} />
        <StatCard label={t.stats.decided} value={ov ? sayi(ov.decided) : undefined} />
        <StatCard label={t.stats.gained} value={ov ? sayi(ov.measured_extra_clicks) : undefined} hint={t.stats.gainedHint} />
      </div>
      {projectId ? (
        <>
          {can.admin && <SettingsCard projectId={projectId} />}
          <CandidatesCard projectId={projectId} admin={can.admin} />
        </>
      ) : (
        <EmptyState icon={<FlaskConical className="size-6" />} title={t.pickProject} />
      )}
      <ExperimentsCard projectId={projectId} admin={can.admin} onDetail={setDetail} />
      {ov && <LearningCard learning={ov.learning} />}
      <ProjectsCard admin={can.admin} onOpen={setProjectId} />
      {detail !== null && <ExperimentDetail id={detail} onClose={() => setDetail(null)} />}
    </div>
  );
}

function SettingsCard({ projectId }: { projectId: number }) {
  const s = useGrowthSettings(projectId);
  const update = useGrowthUpdateSettings(projectId);
  const can = useCan();
  const data = s.data;
  return (
    <Card title={t.settings.title}>
      <ErrorNote error={s.error ?? update.error} />
      {!data ? (
        s.isLoading ? <Spinner /> : null
      ) : (
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap items-center gap-3">
            <Switch checked={data.autopilot} label={t.settings.autopilot} disabled={update.isPending} onChange={(v) => update.mutate({ autopilot: v })} />
            <span className="font-medium">{t.settings.autopilot}</span>
            <span className="text-muted">{t.settings.maxActive}</span>
            <Select className="w-auto" aria-label={t.settings.maxActive} value={data.max_active} onChange={(e) => update.mutate({ max_active: Number(e.target.value) })}>
              {maxActiveChoices(data.max_active).map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </Select>
          </div>
          <p className="text-xs text-muted">{t.settings.autopilotHint}</p>
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-muted">{t.settings.actions}</span>
            {ACTIONS.map((a) => {
              const on = data.actions.includes(a);
              const next = on ? data.actions.filter((x) => x !== a) : [...data.actions, a];
              return (
                <label key={a} className="flex items-center gap-1.5" title={t.actionHint[a]}>
                  <Switch checked={on} label={t.actions[a] ?? a} disabled={update.isPending || (on && next.length === 0)} onChange={() => update.mutate({ actions: next })} />
                  {t.actions[a]}
                </label>
              );
            })}
          </div>
          {can.server && <p className="text-xs text-muted">{t.settings.serverNote}</p>}
          {data.updated_by && data.updated_at && <p className="text-xs text-muted">{t.settings.updated(data.updated_by, tarihSaat(data.updated_at))}</p>}
        </div>
      )}
    </Card>
  );
}

function CandidatesCard({ projectId, admin }: { projectId: number; admin: boolean }) {
  const list = useGrowthCandidates(projectId);
  const start = useGrowthStart(projectId);
  const [note, setNote] = useState<string | null>(null);
  const data = list.data;
  const skipped = useMemo(() => {
    const parts = Object.entries(data?.skipped ?? {}).filter(([, n]) => n > 0).map(([k, n]) => `${t.candidates.skipped[k] ?? k} ${sayi(n)}`);
    return parts.length ? t.candidates.skippedLine(parts.join(" · ")) : null;
  }, [data]);
  const run = (c: GrowthCandidate) => {
    setNote(null);
    start.mutate({ page_key: c.page_key, action: c.action }, { onSuccess: (r) => setNote(r.skipped_tr ?? t.candidates.started) });
  };
  return (
    <Card title={t.candidates.title}>
      <p className="mb-2 text-xs text-muted">{t.candidates.hint}</p>
      <ErrorNote error={list.error ?? start.error} />
      {note && <p className="mb-2 text-sm">{note}</p>}
      {list.isLoading ? (
        <Spinner />
      ) : !data || data.candidates.length === 0 ? (
        <EmptyState title={data?.reason_tr ?? t.candidates.empty} hint={skipped ?? undefined} />
      ) : (
        <>
          <Table head={[t.candidates.columns.post, t.candidates.columns.action, t.candidates.columns.now, t.candidates.columns.expected, t.candidates.columns.prob, t.candidates.columns.queries, t.candidates.columns.act]}>
            {data.candidates.map((c) => (
              <tr key={`${c.page_key}:${c.action}`}>
                <Td>
                  <div className="font-medium">{c.post_title}</div>
                  <div className="text-xs text-muted">{c.page_key}</div>
                </Td>
                <Td>
                  <Badge tone="info" title={t.actionHint[c.action]}>{t.actions[c.action]}</Badge>
                  {c.autopilot_blocked && <div className="mt-1 text-xs text-warn">{t.candidates.blocked}</div>}
                </Td>
                <Td className="whitespace-nowrap text-xs">{t.candidates.now(sayi(c.impressions), sayi(c.clicks), ondalik(c.position))}</Td>
                <Td className="whitespace-nowrap">{t.candidates.perMonth(sayi(Math.round(c.expected_clicks)))}</Td>
                <Td>{yuzde(c.win_prob)}</Td>
                <Td className="text-xs">
                  <details>
                    <summary className="cursor-pointer">{t.candidates.queriesToggle(c.queries.length)}</summary>
                    <ul className="mt-1 space-y-0.5">
                      {c.queries.map((q) => (
                        <li key={q.query}>{t.candidates.query(q.query, sayi(q.impressions), ondalik(q.position))}</li>
                      ))}
                    </ul>
                    {(c.question_share ?? 0) >= 0.3 && <p className="mt-1 text-warn">{t.candidates.questionShare(yuzde(c.question_share))}</p>}
                    {c.live_title && <p className="mt-1">{`${t.candidates.liveTitle}: ${c.live_title}`}</p>}
                    {c.live_description && <p>{`${t.candidates.liveDesc}: ${c.live_description}`}</p>}
                  </details>
                </Td>
                <Td>
                  {admin && (
                    <Button size="sm" icon={<Play className="size-3.5" />} busy={start.isPending && start.variables?.page_key === c.page_key} title={t.candidates.startHint} onClick={() => run(c)}>
                      {t.candidates.start}
                    </Button>
                  )}
                </Td>
              </tr>
            ))}
          </Table>
          <div className="mt-2 flex flex-wrap gap-x-4 text-xs text-muted">
            {data.period && <span>{t.candidates.period(tarih(data.period.start), tarih(lastDay(data.period.end)))}</span>}
            {skipped && <span>{skipped}</span>}
          </div>
        </>
      )}
    </Card>
  );
}

const CONFIRM: Partial<Record<GrowthStep, string>> = {
  reject: t.experiments.rejectConfirm,
  revert: t.experiments.revertConfirm,
};

function ExperimentsCard({ projectId, admin, onDetail }: { projectId: number | null; admin: boolean; onDetail: (id: number) => void }) {
  const list = useGrowthExperiments(projectId);
  const step = useGrowthStep();
  const [ask, setAsk] = useState<{ id: number; step: GrowthStep; body?: Record<string, unknown> } | null>(null);
  const go = (id: number, s: GrowthStep, body?: Record<string, unknown>) => {
    if (CONFIRM[s]) setAsk({ id, step: s, body });
    else step.mutate({ id, step: s, body });
  };
  return (
    <Card title={t.experiments.title}>
      <ErrorNote error={list.error ?? step.error} />
      {list.isLoading ? (
        <Spinner />
      ) : !list.data || list.data.length === 0 ? (
        <EmptyState title={t.experiments.empty} />
      ) : (
        <Table head={[t.experiments.columns.post, t.experiments.columns.action, t.experiments.columns.state, t.experiments.columns.result, t.experiments.columns.extra, t.experiments.columns.date, t.experiments.columns.act]}>
          {list.data.map((e) => (
            <tr key={e.id}>
              <Td>
                <div className="font-medium">{e.post_slug}</div>
                <div className="text-xs text-muted">{[e.project_name, t.experiments.origin[e.origin]].filter(Boolean).join(" · ")}</div>
              </Td>
              <Td className="text-xs">{e.action_tr}</Td>
              <Td>
                <Badge tone={stateTone(e.state)}>{e.state_tr}</Badge>
                {e.state === "push_bekliyor" && <div className="mt-1 text-xs text-muted">{t.experiments.pushHint}</div>}
                {e.warning_tr && <div className="mt-1 text-xs text-warn">{e.warning_tr}</div>}
                {e.note_tr && e.note_tr !== e.warning_tr && <div className="mt-1 text-xs text-muted">{e.note_tr}</div>}
                {e.revert_reason_tr && e.revert_reason_tr !== e.verdict_tr && (
                  <div className="mt-1 text-xs text-muted">{t.experiments.revertReason(e.revert_reason_tr)}</div>
                )}
              </Td>
              <Td className="text-xs">
                {e.verdict ? <Badge tone={verdictTone(e.verdict)} title={e.verdict_tr ?? undefined}>{e.verdict_label_tr}</Badge> : tr.common.dash}
                {e.verdict_tr && <div className="mt-1 text-muted">{e.verdict_tr}</div>}
              </Td>
              <Td className="whitespace-nowrap">
                {e.extra_clicks !== null ? sayi(Math.round(e.extra_clicks)) : tr.common.dash}
                {e.expected_clicks !== null && <div className="text-xs text-muted">{t.experiments.expectedShort(sayi(Math.round(e.expected_clicks)))}</div>}
              </Td>
              <Td className="whitespace-nowrap text-xs text-muted">{tarih(e.created_at)}</Td>
              <Td>
                <div className="flex flex-wrap gap-1.5">
                  <Button size="sm" variant="ghost" onClick={() => onDetail(e.id)}>{t.experiments.detail}</Button>
                  {admin && <Steps e={e} busy={step.isPending} go={go} />}
                </div>
              </Td>
            </tr>
          ))}
        </Table>
      )}
      <Dialog
        open={ask !== null}
        onClose={() => setAsk(null)}
        title={ask?.step === "reject" ? t.experiments.reject : t.experiments.revert}
        footer={
          <>
            <Button variant="ghost" onClick={() => setAsk(null)}>{t.detail.close}</Button>
            <Button variant="primary" busy={step.isPending} onClick={() => ask && step.mutate(ask, { onSettled: () => setAsk(null) })}>
              {ask?.step === "reject" ? t.experiments.reject : t.experiments.revert}
            </Button>
          </>
        }
      >
        <p className="text-sm">{ask ? CONFIRM[ask.step] : ""}</p>
      </Dialog>
    </Card>
  );
}

function Steps({ e, busy, go }: { e: GrowthExperiment; busy: boolean; go: (id: number, s: GrowthStep, body?: Record<string, unknown>) => void }) {
  const ex = t.experiments;
  const failedRevert = e.verdict === "zararli" && (e.state === "olculuyor" || e.state === "izleniyor");
  return (
    <>
      {e.state === "inceleme" && (
        <>
          <Button size="sm" variant="primary" disabled={busy} onClick={() => go(e.id, "approve")}>{ex.approve}</Button>
          <Button size="sm" disabled={busy} onClick={() => go(e.id, "reject")}>{ex.reject}</Button>
        </>
      )}
      {e.state === "push_bekliyor" && (
        <>
          <Button size="sm" disabled={busy} title={ex.liveHint} onClick={() => go(e.id, "live")}>{ex.live}</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => go(e.id, "reject")}>{ex.reject}</Button>
        </>
      )}
      {e.state === "geri_alma_hazir" && (
        <Button size="sm" disabled={busy} title={ex.liveHint} onClick={() => go(e.id, "live")}>{ex.live}</Button>
      )}
      {e.state === "hazirlaniyor" && (
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => go(e.id, "cancel")}>{ex.cancel}</Button>
      )}
      {(e.state === "olculuyor" || e.state === "izleniyor") && (
        <Button size="sm" disabled={busy} onClick={() => go(e.id, "revert")}>{ex.revert}</Button>
      )}
      {failedRevert && (
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => go(e.id, "revert", { use_claude: true })}>{ex.revertClaude}</Button>
      )}
      {e.state === "izleniyor" && (
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => go(e.id, "close")}>{ex.close}</Button>
      )}
    </>
  );
}

function LearningCard({ learning }: { learning: { action: string; decided: number; win_rate: number | null; harm_rate: number | null; avg_extra_clicks: number | null; win_prob: number | null; autopilot_blocked: boolean }[] }) {
  const l = t.learning;
  return (
    <Card title={l.title}>
      <p className="mb-2 text-xs text-muted">{l.hint}</p>
      <Table head={[l.columns.action, l.columns.decided, l.columns.win, l.columns.harm, l.columns.avg, l.columns.prob]}>
        {learning.map((r) => (
          <tr key={r.action}>
            <Td>
              {t.actions[r.action]}
              {r.autopilot_blocked && <div className="text-xs text-warn">{l.blocked}</div>}
            </Td>
            <Td>{sayi(r.decided)}</Td>
            <Td>{yuzde(r.win_rate)}</Td>
            <Td>{yuzde(r.harm_rate)}</Td>
            <Td>{r.avg_extra_clicks !== null ? ondalik(r.avg_extra_clicks) : tr.common.dash}</Td>
            <Td>{yuzde(r.win_prob)}</Td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function ProjectsCard({ admin, onOpen }: { admin: boolean; onOpen: (id: number) => void }) {
  const list = useGrowthAllSettings();
  const bulk = useGrowthBulkAutopilot();
  const p = t.projects;
  const rows = list.data ?? [];
  const on = rows.filter((r) => r.autopilot).length;
  return (
    <Card
      title={p.title}
      actions={admin && rows.length > 0 && (
        <>
          <span className="text-xs text-muted">{p.summary(on, rows.length)}</span>
          <Button size="sm" disabled={bulk.isPending || on === rows.length} onClick={() => bulk.mutate({ autopilot: true })}>{p.allOn}</Button>
          <Button size="sm" variant="ghost" disabled={bulk.isPending || on === 0} onClick={() => bulk.mutate({ autopilot: false })}>{p.allOff}</Button>
        </>
      )}
    >
      <p className="mb-2 text-xs text-muted">{p.hint}</p>
      <ErrorNote error={list.error ?? bulk.error} />
      {list.isLoading ? (
        <Spinner />
      ) : (
        <Table head={[p.columns.project, p.columns.autopilot, p.columns.status, p.columns.active, p.columns.posts]}>
          {rows.map((r) => (
            <tr key={r.project_id}>
              <Td>
                <button type="button" className="font-medium hover:underline" onClick={() => onOpen(r.project_id)}>{r.name}</button>
              </Td>
              <Td>
                <Switch checked={r.autopilot} label={`${p.columns.autopilot}: ${r.name}`} disabled={!admin || bulk.isPending}
                  onChange={(v) => bulk.mutate({ autopilot: v, project_ids: [r.project_id] })} />
              </Td>
              <Td className="text-xs">{r.eligible ? <Badge tone="ok">{p.ready}</Badge> : <span className="text-muted">{r.reason_tr}</span>}</Td>
              <Td>{sayi(r.active)}</Td>
              <Td title={p.postsHint}>{p.posts(sayi(r.posts_with_file), sayi(r.published_posts))}</Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}
