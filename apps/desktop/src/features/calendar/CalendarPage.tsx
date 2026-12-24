// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kontrol Takvimi: projelerin ileri tarihli işleri (ölçüm, kontrol, bekletilen uygulama). Maddeler proje
 * klasörlerindeki `.claude/takvim.json` dosyalarından okunur (PCC dosyaya yazmaz) ya da burada elle eklenir.
 * Yapıldı/Ertele/İptal kararları yalnız PCC'de tutulur; dosya maddeyi kapatırsa dosya kazanır.
 * Faz 51: zamanı gelmiş kod işlerinde "Görevi yap" Claude'u projenin klasöründe görünür bir terminalde açar
 * (Faz 36/39 ile aynı güvenli akış: commit/push yok); sonuç maddenin altında incelenir.
 * Faz 51b: canlı kontrol maddelerinde de (Claude siteyi tarayıcı/web araçlarıyla kendisi kontrol eder) ve üstte
 * "Zamanı gelen tüm görevleri yap" (proje başına bir oturum, pencereler sırayla).
 * Faz 86: liste kimin işi olduğuna göre ayrılır (Sizin işleriniz / Claude'un işleri / Ölçümler / Tümü); kullanıcının
 * maddesinde "Yapmanız gereken" cümlesi öne çıkar, uzun teknik açıklama istenince açılır. */
import { CalendarClock, Check, ChevronLeft, ChevronRight, Plus, RefreshCw, TerminalSquare } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import {
  useCalendar, useCalendarAuto, useCalendarCreate, useCalendarPostpone, useCalendarRescan, useCalendarSetMode, useCalendarSetStatus, useClaudeFixRun,
  useProjects, useSetCalendarAuto, useStartAllCalendarTasks, useStartCalendarTask,
} from "@/api/hooks";
import type { CalendarGroup, CalendarItem, CalendarKind, CalendarMode, CalendarOwner, CalendarSource, CalendarStatus } from "@/api/types";
import { useCan } from "@/features/auth/context";
import { Badge, Button, Dialog, EmptyState, ErrorNote, Field, Input, Segmented, Select, Spinner, Switch, Textarea, type Tone } from "@/components/ui";
import { HudBackdrop } from "@/components/HudBackdrop";
import { PageHelp } from "@/features/onboarding/PageHelp";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { gun, once, tarihSaat } from "@/lib/format";
import { ClaudeFixRunDetail } from "@/features/gsc/site/ClaudeFixRuns";
import { addDays, GROUP_ORDER, groupItems, itemsOnDay, monthGrid, ownerOf, shiftMonth, userStep } from "./calendar";
import { LOCALE } from "@/i18n/lang";
import "./calendar-hud.css";

const c = tr.calendar;
const cc = c.claude;
const cf = tr.searchConsole.reasons.claudeFix;
const KINDS: CalendarKind[] = ["olcum", "uygulama", "kontrol", "hatirlatma"];
/** "Sonra" grubu uzun olabilir: ilk maddeler gösterilir, kalanı istenince açılır. */
const LATER_LIMIT = 5;
/** HUD rengi: gecikmiş kırmızı, bugün sarı, bu hafta camgöbeği, koşula bağlı eflatun, sonra/kapanan soluk. */
type HudTone = "bad" | "warn" | "info" | "dim" | undefined;
const GROUP_TONE: Record<CalendarGroup, HudTone> = {
  overdue: "bad", today: "warn", week: undefined, later: "dim", conditional: "info", closed: "dim",
};
const h = c.hud;

/** Ana sayfadaki cam panelin akış içi hâli (kesik köşe, parantez). */
function HudPanel({ title, aside, tone, children, className }: {
  title: ReactNode;
  aside?: ReactNode;
  tone?: HudTone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("hud-panel", className)} aria-label={typeof title === "string" ? title : undefined}>
      <h2 className="hud-h2" data-tone={tone}>
        <span>{title}</span>
        {aside && <small>{aside}</small>}
      </h2>
      {children}
    </section>
  );
}

/** Madde grubu (Gecikmiş, Bugün…): ince çerçeveli bölüm; başlıkta durum noktası, ad, sayı ve grup düğmeleri. */
function GroupSection({ group, count, controls, children }: {
  group: CalendarGroup;
  count: number;
  controls?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="cal-group" data-tone={GROUP_TONE[group]} aria-label={c.groups[group](count)}>
      <header className="cal-group-head">
        <i aria-hidden className="cal-group-dot" />
        <h2>{h.groups[group]}</h2>
        <span className="cal-count">{count}</span>
        {controls && <div className="cal-group-controls">{controls}</div>}
      </header>
      {children}
    </section>
  );
}

function SourceErrors({ sources }: { sources: CalendarSource[] }) {
  const bad = sources.filter((s) => s.errors.length > 0);
  if (bad.length === 0) return null;
  return (
    <HudPanel title={c.sourceErrors} tone="warn">
      <ul className="space-y-2 text-sm">
        {bad.map((s) => (
          <li key={s.project_id}>
            <div className="font-medium">
              {s.project_name} <Badge tone={s.status === "error" ? "bad" : "warn"}>{c.sourceStatus[s.status]}</Badge>
            </div>
            <div className="hud-page-note">{s.path}</div>
            <ul className="ml-4 list-disc text-xs text-bad">
              {s.errors.map((e) => <li key={e}>{e}</li>)}
            </ul>
          </li>
        ))}
      </ul>
    </HudPanel>
  );
}

function DateLine({ it }: { it: CalendarItem }) {
  if (!it.due) return <span className="text-info">{c.conditionPrefix(it.condition ?? tr.common.dash)}</span>;
  return (
    <span className={cn(it.late && "font-semibold text-bad")}>
      {it.deadline ? c.window(gun(it.due), gun(it.deadline)) : gun(it.due)}
      {it.override_due && <span className="ml-1 text-xs text-muted">{c.postponedFrom(gun(it.due_date ?? it.override_due))}</span>}
      {!it.override_due && it.claude_next && it.due === it.claude_next && it.due_date && it.due_date !== it.due && (
        <span className="ml-1 text-xs text-muted">{c.claudeDeferred(gun(it.due_date))}</span>
      )}
      {it.late && <span className="ml-1">{c.late}</span>}
    </span>
  );
}

const MODES: CalendarMode[] = ["kod", "kontrol", "panel", "yok"];
const OWNERS: CalendarOwner[] = ["kullanici", "claude", "olcum"];
type View = CalendarOwner | "list" | "month";

/** Uzun teknik açıklama ilk iki satırıyla gösterilir; ayrıntı istenince açılır. */
function Description({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const long = text.length > 160 || text.includes("\n");
  return (
    <div className="mt-1 text-sm">
      <p className={cn("whitespace-pre-line", long && !open && "line-clamp-2")}>{text}</p>
      {long && (
        <button type="button" className="text-xs text-accent hover:underline" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? c.lessDetail : c.moreDetail}
        </button>
      )}
    </div>
  );
}

/** Faz 51b: Claude maddeyi nasıl yapar (kod işi / canlı kontrol / değil) ve kaynağı; dosyada yazılı değilse
 * buradan seçilir. */
function ModeLine({ it }: { it: CalendarItem }) {
  const setMode = useCalendarSetMode();
  const can = useCan();
  return (
    <div className="mt-1 flex flex-wrap items-center gap-x-2 text-caption text-muted" title={it.mode === "yok" ? cc.notClaudeHint : undefined}>
      {/* Dosyadaki "yok" Faz 97 öncesi "dış panel" anlamında da yazıldı: DevKubbe'den değiştirilebilir. */}
      {(it.mode_source === "file" && it.mode !== "yok") || !can.edit ? <span>{cc.modes[it.mode]}</span> : (
        <Select aria-label={cc.modeLabel} value={it.mode} disabled={setMode.isPending} className="h-6 w-auto py-0 text-caption"
          onChange={(e) => setMode.mutate({ id: it.id, mode: e.target.value as CalendarMode })}>
          {MODES.map((m) => <option key={m} value={m}>{cc.modes[m]}</option>)}
        </Select>
      )}
      <span>{cc.modeSource[it.mode_source]}</span>
      {it.mode_source === "pcc" && can.edit && (
        <button type="button" className="text-accent hover:underline disabled:opacity-50" disabled={setMode.isPending}
          onClick={() => setMode.mutate({ id: it.id, mode: null })}>
          {cc.resetMode}
        </button>
      )}
      {setMode.error && <ErrorNote error={setMode.error} />}
    </div>
  );
}

/** Faz 51: maddeden açılan son Claude çalışması; sonuç (diff, onay, geri alma) istenince açılır. */
function ClaudeRunLine({ it }: { it: CalendarItem }) {
  const [open, setOpen] = useState(false);
  const run = useClaudeFixRun(open && it.claude_run ? it.claude_run.id : null);
  if (!it.claude_run || it.project_id === null) return null;
  const r = it.claude_run;
  const tone: Tone = r.status === "tamam" ? "ok" : r.status === "hata" ? "bad" : r.status === "iptal" ? "neutral" : "info";
  return (
    <div className="mt-1.5 space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Badge tone={tone}>{cc.runLine(cf.status[r.status] ?? r.status, cf.reviewState[r.review_state] ?? r.review_state)}</Badge>
        <button type="button" className="text-accent hover:underline" onClick={() => setOpen(!open)}>{open ? cc.hideResult : cc.showResult}</button>
      </div>
      {open && (run.isLoading ? <Spinner /> : run.error ? <ErrorNote error={run.error} /> : run.data && (
        <ClaudeFixRunDetail run={run.data} projectId={it.project_id} />
      ))}
    </div>
  );
}

/** Faz 77: Claude'un bu maddeye son kararı ve (bitmediyse) yeniden deneyeceği gün. */
function ClaudeVerdictLine({ it }: { it: CalendarItem }) {
  if (!it.claude_verdict) return null;
  const tone = it.claude_verdict === "yapildi" ? "text-ok" : it.claude_verdict === "kullanici" || it.claude_verdict === "sorun" ? "text-warn" : "text-muted";
  return (
    <p className={cn("mt-1 text-xs", tone)}>
      {cc.verdictLine(cc.verdicts[it.claude_verdict], it.claude_note ?? tr.common.dash)}
      {it.status === "bekliyor" && it.claude_next && <span className="ml-1 text-muted">{cc.nextTry(gun(it.claude_next))}</span>}
    </p>
  );
}

/** Aynı proje dosyasındaki maddelerin başlıkları: "Bağlı:" satırında kimlik yerine başlık gösterilir. */
const titleKey = (projectId: number | null, extId: string) => `${projectId ?? 0}:${extId}`;

function ItemRow({ it, titles, onPostpone }: { it: CalendarItem; titles: Map<string, string>; onPostpone: (it: CalendarItem) => void }) {
  // Takvim değiştiren uç noktalar EDITOR_WRITE'tadır: izleyiciye 403 alacağı düğmeler çizilmez.
  const can = useCan();
  const setStatus = useCalendarSetStatus();
  const start = useStartCalendarTask();
  const open = it.status === "bekliyor";
  const due = open && it.project_id !== null && (it.group === "overdue" || it.group === "today");
  const running = it.claude_run?.status === "kuyrukta" || it.claude_run?.status === "calisiyor";
  const mine = open && ownerOf(it) === "kullanici";
  const step = userStep(it);
  // İstek sürerken düğmeler kilitlenir; basılan düğme bekleme gösterir (çift tıklama aynı isteği yinelemez).
  const pending = setStatus.isPending;
  const busyFor = (s: CalendarStatus) => pending && setStatus.variables?.status === s;
  return (
    <li className="cal-item" data-tone={it.late ? "bad" : GROUP_TONE[it.group]} data-closed={open ? undefined : "true"}>
      <div className="cal-content">
        <div className="cal-item-title">
          <span className="cal-title" title={it.source === "file" ? c.sourceHint(it.ext_id, it.source_path ?? "") : undefined}>{it.title}</span>
          <span className="hud-kind" data-kind={it.kind}>{c.kinds[it.kind]}</span>
          {!open && <Badge tone={it.status === "yapildi" ? "ok" : "neutral"}>{c.statuses[it.status]}</Badge>}
          {it.source === "file" && !it.in_file && <Badge tone="warn" title={c.notInFileHint}>{c.notInFile}</Badge>}
          {mine && <Badge tone="warn" title={it.claude_waiting ? cc.waitingHint : c.ownerBadgeHint}>{cc.waitingBadge}</Badge>}
        </div>
        <div className="cal-meta">
          <span className="cal-project">{it.project_name ?? c.general}</span>
          <span className="cal-date"><CalendarClock aria-hidden className="size-3" /><DateLine it={it} /></span>
          {it.due && it.condition && <span className="text-info">{c.conditionPrefix(it.condition)}</span>}
          {it.deps.length > 0 && <span>{c.deps(it.deps.map((d) => titles.get(titleKey(it.project_id, d)) ?? d).join(", "))}</span>}
        </div>
        {mine && (
          <p className="cal-user-step">
            <b>{c.userStepLabel}</b>
            {step ?? <span className="text-muted">{c.userStepMissing}</span>}
          </p>
        )}
        {it.description && <Description text={it.description} />}
        {it.result && <p className="mt-1 text-sm text-ok">{c.result(it.result)}</p>}
        {it.override_note && <p className="mt-1 text-xs text-muted">{c.note(it.override_note)}</p>}
        {/* "Yapmanız gereken" Claude'un notundan geliyorsa aynı cümle ikinci kez yazılmaz. */}
        {!(mine && !it.user_step && it.claude_waiting) && <ClaudeVerdictLine it={it} />}
        {/* Dosyadan gelen madde olağan durumdur (alt başlık söyler; ayrıntı başlığın ipucunda); yalnız PCC'de
            eklenen ya da kapatılan madde not alır. */}
        {(it.source !== "file" || it.closed_by) && (
          <div className="mt-1 text-caption text-muted">
            {[it.source !== "file" ? c.sourcePcc : null, it.closed_by ? c.closedBy[it.closed_by] : null].filter(Boolean).join(" · ")}
          </div>
        )}
        {due && <ModeLine it={it} />}
        <ClaudeRunLine it={it} />
        {start.data?.skipped_tr && <p className="mt-1 text-sm text-warn">{cc.skipped(start.data.skipped_tr)}</p>}
        {start.data?.run_id && !start.data.skipped_tr && <p className="mt-1 text-sm text-ok">{cc.started}</p>}
        {start.error && <ErrorNote error={start.error} />}
      </div>
      {can.edit && (
        <div className="cal-actions">
          {open ? (
            <>
              {it.claude_ready && (
                <Button size="sm" variant="primary" icon={<TerminalSquare className="size-3.5" />} title={cc.runHint[it.mode === "yok" ? "kod" : it.mode]}
                  busy={start.isPending || running} onClick={() => start.mutate({ id: it.id })}>
                  {it.claude_run ? cc.retry : cc.run}
                </Button>
              )}
              <Button size="sm" icon={<Check className="size-3.5" />} busy={busyFor("yapildi")} disabled={pending} onClick={() => setStatus.mutate({ id: it.id, status: "yapildi" })}>{c.done}</Button>
              <Button size="sm" disabled={pending} onClick={() => onPostpone(it)}>{c.postpone}</Button>
              <Button size="sm" variant="ghost" busy={busyFor("iptal")} disabled={pending} onClick={() => setStatus.mutate({ id: it.id, status: "iptal" })}>{c.cancel}</Button>
            </>
          ) : (it.closed_by === "pcc" || it.closed_by === "claude") && (
            <Button size="sm" variant="ghost" busy={busyFor("bekliyor")} disabled={pending} onClick={() => setStatus.mutate({ id: it.id, status: "bekliyor" })}>{c.reopen}</Button>
          )}
        </div>
      )}
      {setStatus.error && <div className="cal-item-error"><ErrorNote error={setStatus.error} /></div>}
    </li>
  );
}

/** Faz 51b/77: toplu başlatmaya girecek maddeler — arka uç aynı kuralı uygular (çalışması süren ya da Claude'un
 * "senin işin" dediği madde yok; biten çalışmanın incelemesi beklenmez). */
function runAllCandidates(items: CalendarItem[]): CalendarItem[] {
  return items.filter((it) => it.claude_ready && !it.claude_waiting && !(it.claude_run && (
    it.claude_run.status === "kuyrukta" || it.claude_run.status === "calisiyor")));
}

/** Faz 78: Claude'un "senin işin" dediği, zamanı gelmiş maddeler (arka uç `waiting=true` ile aynı kuralı uygular). */
function waitingCandidates(items: CalendarItem[]): CalendarItem[] {
  return items.filter((it) => it.claude_ready && it.claude_waiting && !(it.claude_run && (
    it.claude_run.status === "kuyrukta" || it.claude_run.status === "calisiyor")));
}

/** Faz 98: "Otomatik yap" — açıkken zamanı gelen Claude görevleri (kod, canlı kontrol, Yönetim Chrome) her gün ayarlı
 * saatte "Zamanı gelen tüm görevleri yap" gibi kendiliğinden başlar. Değiştirmek yalnız yönetici. */
function AutoRunBar() {
  const can = useCan();
  const q = useCalendarAuto();
  const set = useSetCalendarAuto();
  const [at, setAt] = useState<string | null>(null);
  // Uç noktası olmayan eski sunucuda (ya da okunamazsa) şerit hiç çizilmez: durum bilinmiyorsa "kapalı" denmez.
  if (!q.data) return null;
  const a = q.data;
  const time = at ?? a.at;
  const off = !can.admin || set.isPending;
  const commit = () => { if (at && at !== a.at) set.mutate({ at }, { onSettled: () => setAt(null) }); };
  return (
    <div className="cal-auto" title={cc.autoHint}>
      <Switch checked={a.enabled} disabled={off} label={cc.autoLabel} title={can.admin ? cc.autoHint : cc.autoAdminOnly}
        onChange={(v) => set.mutate({ enabled: v })} />
      <span className="font-medium text-white">{cc.autoLabel}</span>
      <span className="hud-page-note">{cc.autoEvery}</span>
      <Input type="time" aria-label={cc.autoTime} className="h-7 w-28" disabled={off} value={time}
        onChange={(e) => setAt(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />
      <span className="hud-page-note">
        {a.enabled ? cc.autoNext(tarihSaat(a.next_run_at)) : cc.autoOff}
        {a.last_run_at ? ` · ${cc.autoLast(tarihSaat(a.last_run_at))}` : ""}
        {a.enabled && a.user_name ? ` · ${cc.autoWho(a.user_name)}` : ""}
      </span>
      {set.error && <ErrorNote error={set.error} />}
    </div>
  );
}

function RunAllDialog({ open, items, projectId, waiting = false, onClose }: { open: boolean; items: CalendarItem[]; projectId: number | null; waiting?: boolean; onClose: () => void }) {
  const runAll = useStartAllCalendarTasks();
  const close = () => { runAll.reset(); onClose(); };
  const byProject = useMemo(() => {
    const m = new Map<string, CalendarItem[]>();
    for (const it of items) {
      const name = it.project_name ?? c.general;
      m.set(name, [...(m.get(name) ?? []), it]);
    }
    return [...m.entries()];
  }, [items]);
  const res = runAll.data;
  return (
    <Dialog open={open} onClose={close} title={waiting ? cc.retryWaitingTitle : cc.runAllTitle}
      footer={res ? <Button variant="primary" onClick={close}>{tr.common.close}</Button> : (
        <>
          <Button variant="ghost" onClick={close}>{tr.common.cancel}</Button>
          <Button variant="primary" icon={<TerminalSquare className="size-4" />} disabled={items.length === 0} busy={runAll.isPending}
            onClick={() => runAll.mutate({ projectId, waiting })}>
            {cc.runAllConfirm}
          </Button>
        </>
      )}>
      {res ? (
        <div className="space-y-2 text-sm">
          <p>{cc.runAllDone(res.started.length, res.skipped.length)}</p>
          <ul className="space-y-1">
            {res.started.map((e) => <li key={`b${e.project_id}`} className="text-ok">{cc.runAllStarted(e.project_name ?? c.general, e.items, e.sessions ?? 1)}</li>)}
            {res.skipped.map((e) => <li key={`a${e.project_id}`} className="text-warn">{cc.runAllSkipped(e.project_name ?? c.general, e.text_tr ?? tr.common.dash)}</li>)}
          </ul>
          {res.started.length > 0 && <p className="text-xs text-muted">{cc.started}</p>}
        </div>
      ) : (
        <div className="space-y-3 text-sm">
          <p>{waiting ? cc.retryWaitingIntro : cc.runAllIntro}</p>
          {items.length === 0 ? <p className="text-muted">{cc.runAllNone}</p> : (
            <ul className="space-y-2">
              {byProject.map(([name, list]) => (
                <li key={name}>
                  <div className="font-medium">{cc.runAllProject(name, list.length)}</div>
                  <ul className="ml-4 list-disc text-xs text-muted">
                    {list.map((it) => <li key={it.id}>{it.title}{" · "}{cc.modes[it.mode]}</li>)}
                  </ul>
                </li>
              ))}
            </ul>
          )}
          {runAll.error && <ErrorNote error={runAll.error} />}
        </div>
      )}
    </Dialog>
  );
}

function PostponeDialog({ item, today, onClose }: { item: CalendarItem | null; today: string; onClose: () => void }) {
  const postpone = useCalendarPostpone();
  const [day, setDay] = useState("");
  const [note, setNote] = useState("");
  const close = () => { setDay(""); setNote(""); postpone.reset(); onClose(); };
  return (
    <Dialog open={item !== null} onClose={close} title={c.postponeTitle(item?.title ?? "")}
      footer={(
        <>
          <Button variant="ghost" onClick={close}>{tr.common.cancel}</Button>
          <Button variant="primary" disabled={!day} busy={postpone.isPending}
            onClick={() => item && postpone.mutate({ id: item.id, due_date: day, note: note || null }, { onSuccess: close })}>
            {c.postpone}
          </Button>
        </>
      )}>
      <div className="space-y-3">
        <div className="flex flex-wrap gap-1.5">
          {[1, 3, 7, 14, 30].map((n) => (
            <Button key={n} size="sm" onClick={() => setDay(addDays(today, n))}>{c.plusDays(n)}</Button>
          ))}
        </div>
        <Field label={c.newDate}><Input type="date" value={day} min={today} onChange={(e) => setDay(e.target.value)} /></Field>
        <Field label={c.noteLabel}><Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <p className="text-xs text-muted">{c.postponeHint}</p>
        {postpone.error && <ErrorNote error={postpone.error} />}
      </div>
    </Dialog>
  );
}

function NewItemDialog({ open, onClose, defaultProject }: { open: boolean; onClose: () => void; defaultProject: number | null }) {
  const projects = useProjects();
  const create = useCalendarCreate();
  const empty = { title: "", description: "", kind: "kontrol" as CalendarKind, project: "", due: "", deadline: "", condition: "" };
  const [f, setF] = useState(empty);
  const close = () => { setF(empty); create.reset(); onClose(); };
  const project = f.project === "" ? defaultProject : f.project === "none" ? null : Number(f.project);
  return (
    <Dialog open={open} onClose={close} title={c.newItem}
      footer={(
        <>
          <Button variant="ghost" onClick={close}>{tr.common.cancel}</Button>
          <Button variant="primary" disabled={!f.title.trim() || (!f.due && !f.condition.trim())} busy={create.isPending}
            onClick={() => create.mutate({
              title: f.title, description: f.description || null, kind: f.kind, project_id: project,
              due_date: f.due || null, deadline: f.deadline || null, condition: f.condition || null,
            }, { onSuccess: close })}>
            {tr.common.add}
          </Button>
        </>
      )}>
      <div className="space-y-3">
        <Field label={c.fields.title}><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={c.fields.project}>
            <Select value={f.project === "" ? String(defaultProject ?? "none") : f.project} onChange={(e) => setF({ ...f, project: e.target.value })}>
              <option value="none">{c.general}</option>
              {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
          <Field label={c.fields.kind}>
            <Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as CalendarKind })}>
              {KINDS.map((k) => <option key={k} value={k}>{c.kinds[k]}</option>)}
            </Select>
          </Field>
          <Field label={c.fields.due}><Input type="date" value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} /></Field>
          <Field label={c.fields.deadline} hint={c.fields.deadlineHint}>
            <Input type="date" value={f.deadline} min={f.due || undefined} onChange={(e) => setF({ ...f, deadline: e.target.value })} />
          </Field>
        </div>
        <Field label={c.fields.condition} hint={c.fields.conditionHint}>
          <Input value={f.condition} onChange={(e) => setF({ ...f, condition: e.target.value })} />
        </Field>
        <Field label={c.fields.description}><Textarea rows={3} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        {create.error && <ErrorNote error={create.error} />}
      </div>
    </Dialog>
  );
}

function MonthView({ items, today }: { items: CalendarItem[]; today: string }) {
  const [month, setMonth] = useState(today.slice(0, 7));
  const open = items.filter((it) => it.status === "bekliyor");
  return (
    <section className="hud-panel" aria-label={c.monthTitle(month)}>
      <div className="hud-h2">
        <span>{c.monthTitle(month).toLocaleUpperCase(LOCALE)}</span>
        <div className="flex items-center gap-1">
          <button type="button" className="hud-btn" aria-label={c.prevMonth} onClick={() => setMonth(shiftMonth(month, -1))}><ChevronLeft className="size-3.5" /></button>
          <button type="button" className="hud-btn" onClick={() => setMonth(today.slice(0, 7))}>{c.thisMonth}</button>
          <button type="button" className="hud-btn" aria-label={c.nextMonth} onClick={() => setMonth(shiftMonth(month, 1))}><ChevronRight className="size-3.5" /></button>
        </div>
      </div>
      <div className="hud-month">
        {c.weekdays.map((d) => <div key={d} className="hud-month-head">{d.toLocaleUpperCase(LOCALE)}</div>)}
        {monthGrid(month).flat().map((day, i) => {
          const list = day ? itemsOnDay(open, day) : [];
          return (
            <div key={day ?? `bos-${i}`} className="hud-month-day" data-empty={!day} data-today={day === today}>
              {day && <div className="hud-month-num">{Number(day.slice(8))}</div>}
              {list.map((it) => (
                <div key={it.id} className="hud-month-item" data-late={it.late} title={`${it.project_name ?? c.general}: ${it.title}`}>
                  {it.project_name ? `${it.project_name} · ` : ""}{it.title}
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** Sol sütun: grup sayaçları, türe göre dağılım ve proje süzgeci (tıklayınca yalnız o proje). */
function SummaryPanel({ items, projectId, onProject }: {
  items: CalendarItem[];
  projectId: number | null;
  onProject: (id: number | null) => void;
}) {
  const groups = useMemo(() => groupItems(items), [items]);
  const open = items.filter((it) => it.status === "bekliyor");
  const byProject = useMemo(() => {
    const m = new Map<number, { name: string; open: number; late: number }>();
    for (const it of items) {
      if (it.project_id === null) continue;
      const row = m.get(it.project_id) ?? { name: it.project_name ?? c.general, open: 0, late: 0 };
      if (it.status === "bekliyor") row.open += 1;
      if (it.status === "bekliyor" && it.late) row.late += 1;
      m.set(it.project_id, row);
    }
    return [...m.entries()].sort((a, b) => b[1].late - a[1].late || b[1].open - a[1].open || a[1].name.localeCompare(b[1].name, LOCALE));
  }, [items]);
  const kinds = KINDS.map((k) => [k, open.filter((it) => it.kind === k).length] as const);
  return (
    <>
      <HudPanel title={h.summary} aside={h.summarySub}>
        <div className="hud-count-grid">
          {GROUP_ORDER.filter((g) => g !== "closed").map((g) => (
            <div key={g} className="hud-count" data-tone={GROUP_TONE[g]} data-zero={groups[g].length === 0}>
              <b>{groups[g].length}</b>
              <span>{h.groups[g]}</span>
            </div>
          ))}
        </div>
        <h2 className="hud-h2 hud-h2-sub">
          <span>{h.kinds}</span>
          <small>{h.items(open.length)}</small>
        </h2>
        <ul className="hud-telemetry">
          {kinds.map(([k, n]) => (
            <li key={k} className="hud-tm">
              <div className="hud-tm-head">
                <span className="hud-tm-label">{c.kinds[k].toLocaleUpperCase(LOCALE)}</span>
                <span className="hud-tm-value hud-mono">{n}</span>
              </div>
              <div className="hud-tm-bar"><i style={{ transform: `scaleX(${open.length ? Math.max(0.02, n / open.length).toFixed(3) : "0.02"})` }} /></div>
            </li>
          ))}
        </ul>
      </HudPanel>
      <HudPanel title={h.projects} aside={h.projectsSub}>
        {byProject.length === 0 ? <p className="hud-empty">{h.noProjects}</p> : (
          <ul className="hud-proj">
            <li>
              <button type="button" aria-pressed={projectId === null} onClick={() => onProject(null)}>
                <span className="hud-mono text-[10.5px] tracking-widest">{h.filterAll}</span>
              </button>
            </li>
            {byProject.map(([id, p]) => (
              <li key={id}>
                <button type="button" aria-pressed={projectId === id} onClick={() => onProject(projectId === id ? null : id)}>
                  <span className="truncate">{p.name}</span>
                  <small data-tone={p.late ? "bad" : undefined}>{h.projectRow(p.open, p.late)}</small>
                </button>
              </li>
            ))}
          </ul>
        )}
      </HudPanel>
    </>
  );
}

export function CalendarPage() {
  const projects = useProjects();
  const [projectId, setProjectId] = useState<number | null>(null);
  const [view, setView] = useState<View>("kullanici");
  const [showClosed, setShowClosed] = useState(false);
  const [showAllLater, setShowAllLater] = useState(false);
  const [postponing, setPostponing] = useState<CalendarItem | null>(null);
  const [adding, setAdding] = useState(false);
  const [runningAll, setRunningAll] = useState(false);
  const [retryingWaiting, setRetryingWaiting] = useState(false);
  const can = useCan();
  const q = useCalendar(projectId);
  // Özet ve proje süzgeci her zaman tüm projelerden (süzgeç seçiliyken diğer projeler listede kalsın).
  const all = useCalendar(null);
  const rescan = useCalendarRescan();
  const groups = useMemo(() => groupItems(q.data?.items ?? []), [q.data]);
  const ownerView = view !== "list" && view !== "month";
  const ownerCounts = useMemo(() => {
    const n: Record<CalendarOwner, number> = { kullanici: 0, claude: 0, olcum: 0 };
    for (const it of q.data?.items ?? []) if (it.status === "bekliyor") n[ownerOf(it)] += 1;
    return n;
  }, [q.data]);
  const viewItems = useMemo(() => (q.data?.items ?? []).filter((it) => !ownerView || ownerOf(it) === view), [q.data, ownerView, view]);
  const shown = useMemo(() => groupItems(viewItems), [viewItems]);
  const viewOptions = useMemo(() => ({
    ...Object.fromEntries(OWNERS.map((o) => [o, c.owners[o](ownerCounts[o])])) as Record<CalendarOwner, string>,
    list: c.views.list, month: c.views.month,
  }), [ownerCounts]);
  const titles = useMemo(() => new Map((q.data?.items ?? []).map((it) => [titleKey(it.project_id, it.ext_id), it.title])), [q.data]);
  const candidates = useMemo(() => runAllCandidates(q.data?.items ?? []), [q.data]);
  const waitingItems = useMemo(() => waitingCandidates(q.data?.items ?? []), [q.data]);
  const sources = q.data?.sources ?? [];
  const sourcesOk = sources.filter((s) => s.status === "ok").length;
  const sourcesLine = c.sourcesLine(sourcesOk, sources.length, sources[0] ? once(sources[0].scanned_at) : tr.common.dash);

  return (
    <div className="hud-page dark cal-page">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      <h1 className="sr-only">{c.title}</h1>
      <header className="hud-panel hud-page-top">
        <div className="hud-brand">
          <span className="hud-glyph" aria-hidden>{tr.hud.glyph}</span>
          <span>{h.brand}</span>
          <em>{h.brandSub}</em>
        </div>
        <PageHelp />
        {q.data && (
          <div className="hud-status">
            <span className="hud-pill hud-mono">{h.today(gun(q.data.today).toLocaleUpperCase(LOCALE))}</span>
            <span className="hud-pill hud-mono" data-tone={groups.overdue.length ? "bad" : "ok"}><i aria-hidden className="hud-dot" />{h.pillOverdue(groups.overdue.length)}</span>
            <span className="hud-pill hud-mono" data-tone={groups.today.length ? "warn" : "ok"}><i aria-hidden className="hud-dot" />{h.pillToday(groups.today.length)}</span>
            <span className="hud-pill hud-mono">{h.pillWeek(groups.week.length)}</span>
            {candidates.length > 0 && <span className="hud-pill hud-mono" data-tone="warn">{h.pillClaude(candidates.length)}</span>}
            <span className="hud-pill hud-mono" data-tone={sources.length && sourcesOk < sources.length ? "warn" : undefined} title={sourcesLine}>
              {h.pillSources(sourcesOk, sources.length)}
            </span>
          </div>
        )}
        <div className="hud-page-actions">
          {can.edit && candidates.length > 0 && (
            <Button size="sm" variant="primary" icon={<TerminalSquare className="size-3.5" />} title={cc.runAllHint} onClick={() => setRunningAll(true)}>
              {cc.runAll(candidates.length)}
            </Button>
          )}
          {can.edit && waitingItems.length > 0 && (
            <Button size="sm" icon={<TerminalSquare className="size-3.5" />} title={cc.retryWaitingHint} onClick={() => setRetryingWaiting(true)}>
              {cc.retryWaiting(waitingItems.length)}
            </Button>
          )}
          {can.edit && (
            <Button size="sm" icon={<RefreshCw className="size-3.5" />} busy={rescan.isPending} onClick={() => rescan.mutate(undefined)}>{c.rescan}</Button>
          )}
          {can.edit && (
            <Button size="sm" variant="primary" icon={<Plus className="size-3.5" />} onClick={() => setAdding(true)}>{c.newItem}</Button>
          )}
        </div>
      </header>

      {/* Görünüm ve süzgeç tek araç çubuğunda; otomatik yap şeridi hemen altında (Codex/ChatGPT tasarımı, 2026-12-17). */}
      <div className="cal-toolbar">
        <Segmented value={view} options={viewOptions} onChange={setView} />
        <div className="cal-toolbar-filters">
          <Select aria-label={c.fields.project} value={projectId ?? ""} onChange={(e) => setProjectId(e.target.value ? Number(e.target.value) : null)} className="w-56">
            <option value="">{c.allProjects}</option>
            {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
          {q.data && <span className="hud-page-note">{c.todayIs(gun(q.data.today))}</span>}
          {rescan.data && <span className="hud-page-note">{c.rescanned(rescan.data.projects, rescan.data.items)}</span>}
        </div>
      </div>
      {rescan.error && <ErrorNote error={rescan.error} />}
      <AutoRunBar />

      <div className="cal-layout">
        <div className="cal-main">
          {ownerView && <p className="cal-intro">{c.ownerIntro[view]}</p>}

          {q.isLoading ? <Spinner /> : q.error ? <ErrorNote error={q.error} /> : q.data && (
            <>
              <SourceErrors sources={q.data.sources.filter((s) => projectId === null || s.project_id === projectId)} />
              {view === "month" ? <MonthView items={q.data.items} today={q.data.today} /> : q.data.items.length === 0 ? (
                <section className="cal-group cal-empty"><EmptyState icon={<CalendarClock className="size-8 text-muted" />} title={c.empty} hint={c.emptyHint} /></section>
              ) : ownerView && ownerCounts[view] === 0 ? (
                <section className="cal-group cal-empty"><EmptyState icon={<Check className="size-8 text-ok" />} title={c.ownerEmpty[view]} /></section>
              ) : (
                GROUP_ORDER.filter((g) => shown[g].length > 0 && (g !== "closed" || showClosed)).map((g) => {
                  const long = g === "later" && shown[g].length > LATER_LIMIT;
                  const list = long && !showAllLater ? shown[g].slice(0, LATER_LIMIT) : shown[g];
                  return (
                    <GroupSection key={g} group={g} count={shown[g].length} controls={long && (
                      <button type="button" className="hud-btn" onClick={() => setShowAllLater(!showAllLater)}>
                        {showAllLater ? c.showLess : c.showAll(shown[g].length)}
                      </button>
                    )}>
                      <ul className="cal-items">{list.map((it) => <ItemRow key={it.id} it={it} titles={titles} onPostpone={setPostponing} />)}</ul>
                    </GroupSection>
                  );
                })
              )}
              <div className="cal-foot">
                {view !== "month" && shown.closed.length > 0 && (
                  <button type="button" className="hud-btn" onClick={() => setShowClosed(!showClosed)}>
                    {showClosed ? c.hideClosed : c.showClosed(shown.closed.length)}
                  </button>
                )}
                <span className="hud-page-note">{sourcesLine}</span>
              </div>
            </>
          )}
        </div>

        <aside className="cal-side">
          {all.data && <SummaryPanel items={all.data.items} projectId={projectId} onProject={setProjectId} />}
        </aside>
      </div>

      <RunAllDialog open={runningAll} items={candidates} projectId={projectId} onClose={() => setRunningAll(false)} />
      <RunAllDialog open={retryingWaiting} items={waitingItems} projectId={projectId} waiting onClose={() => setRetryingWaiting(false)} />
      <PostponeDialog item={postponing} today={q.data?.today ?? ""} onClose={() => setPostponing(null)} />
      <NewItemDialog open={adding} onClose={() => setAdding(false)} defaultProject={projectId} />
    </div>
  );
}
