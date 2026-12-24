// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Gelen Mesajlar (Faz 59): projelerin sitelerindeki iletişim/talep formlarından gelen kayıtlar tek listede.
 * Siteler salt-okunur gelen kutusu adresiyle bağlanır; durum ve not yalnız DevKubbe'de tutulur (siteye yazılmaz). */
import {
  Bell,
  CheckCheck,
  ClipboardList,
  Copy,
  FileText,
  HandHeart,
  Inbox,
  KeyRound,
  type LucideIcon,
  Mail,
  MessageCircle,
  Phone,
  PlugZap,
  RefreshCw,
  Search,
} from "lucide-react";
import { type CSSProperties, memo, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import {
  type InboxFilter,
  useInboxMarkRead,
  useInboxMessages,
  useInboxOverview,
  useInboxPoll,
  useSaveInboxSource,
  useSetInboxStatus,
  useTestInboxSource,
} from "@/api/hooks";
import type { InboxKind, InboxMessage, InboxProject, InboxStatus, InboxTestResult } from "@/api/types";
import { JobWatch } from "@/components/JobWatch";
import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  Segmented,
  Select,
  Spinner,
  Switch,
  Table,
  Td,
  Textarea,
  type Tone,
} from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { InboxFlow } from "./InboxFlow";
import { HudBackdrop } from "@/components/HudBackdrop";
import { PageHelp } from "@/features/onboarding/PageHelp";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { once, sayi, tarihSaat } from "@/lib/format";
import { useTabParam } from "@/lib/useTabParam";

const t = tr.inbox;
const PAGE = 50;
const STATUS_ORDER: InboxStatus[] = ["okundu", "yanitlandi", "kapandi", "spam", "yeni"];
type StatusFilter = keyof typeof t.statusOptions;
type View = keyof typeof t.views;
const VIEWS: readonly View[] = ["messages", "sources"];

export function InboxPage() {
  const can = useCan();
  const overview = useInboxOverview();
  const [view, setView] = useTabParam<View>(VIEWS, "messages");
  const [jobId, setJobId] = useState<number | null>(null);
  const poll = useInboxPoll();
  const markRead = useInboxMarkRead();
  const [filter, setFilter] = useState<InboxFilter>({ projectId: null, status: "acik", kind: "", q: "", offset: 0 });

  const projects = overview.data?.projects ?? [];
  const connected = projects.filter((p) => p.connected && p.enabled);
  const counts = overview.data?.counts;
  const newCount = filter.projectId === null ? (counts?.new ?? 0) : (projects.find((p) => p.id === filter.projectId)?.new_count ?? 0);
  const startPoll = (projectId: number | null) => poll.mutate({ projectId }, { onSuccess: (r) => setJobId(r.job_id) });

  return (
    <div className="hud-page dark">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      <h1 className="sr-only">{t.title}</h1>
      <header className="hud-panel hud-page-top">
        <div className="hud-brand" title={t.subtitle}>
          <span className="hud-glyph" aria-hidden>{tr.hud.glyph}</span>
          <span>{t.hud.brand}</span>
          <em>{t.hud.brandSub}</em>
        </div>
        <PageHelp extra={t.subtitle} />
        {counts && (
          <div className="hud-status">
            <span className="hud-pill hud-mono" data-tone={counts.new > 0 ? "warn" : "ok"}><i aria-hidden className="hud-dot" />{t.hud.pillNew(counts.new)}</span>
            <span className="hud-pill hud-mono">{t.hud.pillDay(counts.last_day)}</span>
            <span className="hud-pill hud-mono">{t.hud.pillWeek(counts.last_week)}</span>
          </div>
        )}
        <div className="hud-page-actions">
          <Segmented value={view} options={t.views} onChange={setView} label={t.title} />
          {can.edit && newCount > 0 && (
            <Button
              size="sm"
              icon={<CheckCheck className="size-3.5" />}
              busy={markRead.isPending}
              onClick={() => {
                if (window.confirm(t.markAllReadConfirm(newCount))) markRead.mutate({ projectId: filter.projectId });
              }}
            >
              {t.markAllRead}
            </Button>
          )}
          {can.edit && connected.length > 0 && (
            <Button size="sm" variant="primary" icon={<RefreshCw className="size-3.5" />} busy={poll.isPending} onClick={() => startPoll(null)}>
              {t.pollAll}
            </Button>
          )}
        </div>
      </header>
      {overview.error ? (
        <div className="mt-3"><ErrorNote error={overview.error} /></div>
      ) : !overview.data || !counts ? (
        <Spinner />
      ) : (
        <div className="hud-inbox">
          <InboxFlow
            overview={overview.data}
            projectId={filter.projectId}
            onProject={(id) => setFilter({ ...filter, projectId: id, offset: 0 })}
            status={filter.status}
            onStatus={(s) => setFilter({ ...filter, status: filter.status === s ? "acik" : s, offset: 0 })}
          />
          <JobWatch jobId={jobId} refresh={[["inbox"]]} queuedText={t.pollQueued} />
          <ErrorNote error={poll.error ?? markRead.error} />
          {view === "messages" ? (
            <Messages filter={filter} setFilter={setFilter} projects={projects} kinds={overview.data.kinds} hasSources={connected.length > 0} hasMessages={counts.total > 0} />
          ) : (
            <section className="hud-panel">
              <Sources projects={projects} onPoll={startPoll} />
            </section>
          )}
        </div>
      )}
    </div>
  );
}

const KIND_ICON: Record<InboxKind, LucideIcon> = { iletisim: Mail, talep: FileText, basvuru: ClipboardList, kurban: HandHeart, bildirim: Bell, diger: Inbox };

/** Mesaj kartı: yeni mesajın simgesi atar; sonradan gelen kart yer açarak girer, üstünden ışık geçer. */
const MessageCard = memo(function MessageCard({ m, i, enter, onOpen }: { m: InboxMessage; i: number; enter: "pop" | "push"; onOpen: (m: InboxMessage) => void }) {
  const Icon = KIND_ICON[m.kind] ?? Inbox;
  return (
    <li className="hud-msg" data-status={m.status} data-enter={enter} style={{ "--i": Math.min(i, 12) } as CSSProperties}>
      <div className="hud-note-clip">
        <div className="hud-msg-card" role="button" tabIndex={0} onClick={() => onOpen(m)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(m); } }}>
          <span className="hud-msg-icon" aria-hidden><Icon className="size-4" /></span>
          <div className="hud-msg-main">
            <div className="hud-msg-head">
              <span className="hud-msg-name">{m.name ?? t.noName}</span>
              {(m.phone ?? m.email) && <span className="hud-msg-contact hud-mono">{m.phone ?? m.email}</span>}
              <time className="hud-note-time" dateTime={m.received_at} title={tarihSaat(m.received_at)}>{once(m.received_at)}</time>
            </div>
            <div className="hud-msg-meta">
              <span className="hud-kind">{m.form ?? m.kind_tr}</span>
              <span className="hud-msg-project">{m.project_name}</span>
            </div>
            {m.subject && <div className="hud-msg-subject">{m.subject}</div>}
            {m.body && <p className="hud-msg-body">{m.body}</p>}
          </div>
          <span className="hud-msg-status hud-mono" data-status={m.status}>{m.status_tr}</span>
        </div>
      </div>
    </li>
  );
});

/** Süzgeç değişince `key` ile yeniden kurulur: ilk çizim sırayla belirir, sonradan gelenler "push". */
function MessageList({ items, onOpen }: { items: InboxMessage[]; onOpen: (m: InboxMessage) => void }) {
  const [initial] = useState(() => new Set(items.map((m) => m.id)));
  return (
    <ul className="hud-notes">
      {items.map((m, i) => <MessageCard key={m.id} m={m} i={i} enter={initial.has(m.id) ? "pop" : "push"} onOpen={onOpen} />)}
    </ul>
  );
}

function Messages({ filter, setFilter, projects, kinds, hasSources, hasMessages }: {
  filter: InboxFilter;
  setFilter: (f: InboxFilter) => void;
  projects: InboxProject[];
  kinds: { key: InboxKind; label: string }[];
  hasSources: boolean;
  hasMessages: boolean;
}) {
  const [query, setQuery] = useState(filter.q);
  // Açık pencere, durumu değişip süzgecin dışına düşen mesajda da açık kalır (son bilinen hâli gösterilir).
  const [open, setOpen] = useState<InboxMessage | null>(null);
  const list = useInboxMessages(filter, PAGE);
  // Yazarken her harfte istek atılmasın.
  useEffect(() => {
    const id = window.setTimeout(() => {
      if (query !== filter.q) setFilter({ ...filter, q: query, offset: 0 });
    }, 300);
    return () => window.clearTimeout(id);
  }, [query, filter, setFilter]);

  const statusValue = (filter.status === "" ? "tum" : filter.status) as StatusFilter;
  const items = list.data?.items ?? [];
  const total = list.data?.total ?? 0;
  const opened = open ? (items.find((m) => m.id === open.id) ?? open) : null;

  return (
    <>
      <div className="hud-page-tools">
        <div className="relative w-72">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" />
          <Input className="w-72 pl-8" value={query} placeholder={t.searchPlaceholder} aria-label={t.searchPlaceholder} onChange={(e) => setQuery(e.target.value)} />
        </div>
        <Select className="w-52" aria-label={t.allProjects} value={filter.projectId ?? ""} onChange={(e) => setFilter({ ...filter, projectId: e.target.value ? Number(e.target.value) : null, offset: 0 })}>
          <option value="">{t.allProjects}</option>
          {projects.filter((p) => p.connected || p.message_count > 0).map((p) => (
            <option key={p.id} value={p.id}>{p.name}</option>
          ))}
        </Select>
        <Select className="w-44" aria-label={t.allKinds} value={filter.kind} onChange={(e) => setFilter({ ...filter, kind: e.target.value as InboxKind | "", offset: 0 })}>
          <option value="">{t.allKinds}</option>
          {kinds.map((k) => (
            <option key={k.key} value={k.key}>{k.label}</option>
          ))}
        </Select>
        <Segmented
          value={statusValue}
          options={t.statusOptions}
          label={t.statusFilter}
          onChange={(k) => setFilter({ ...filter, status: k === "tum" ? "" : k, offset: 0 })}
        />
      </div>
      {list.error ? (
        <ErrorNote error={list.error} />
      ) : !list.data ? (
        <Spinner />
      ) : total === 0 ? (
        <section className="hud-panel">
          <EmptyState
            icon={<Inbox className="size-8" />}
            title={hasMessages ? t.noMatch : t.empty}
            hint={hasSources ? undefined : t.emptyHint}
          />
        </section>
      ) : (
        <>
          <section className="hud-panel" aria-label={t.hud.list}>
            <h2 className="hud-h2"><span>{t.hud.list}</span><small>{t.hud.listSub(total)}</small></h2>
            <MessageList key={JSON.stringify(filter)} items={items} onOpen={setOpen} />
          </section>
          <div className="flex items-center justify-end gap-2 text-sm text-muted">
            <span>{t.range(filter.offset + 1, filter.offset + items.length, total)}</span>
            <Button size="sm" disabled={filter.offset === 0} onClick={() => setFilter({ ...filter, offset: Math.max(0, filter.offset - PAGE) })}>{t.prev}</Button>
            <Button size="sm" disabled={filter.offset + PAGE >= total} onClick={() => setFilter({ ...filter, offset: filter.offset + PAGE })}>{t.next}</Button>
          </div>
        </>
      )}
      {opened && <MessageDialog message={opened} onChanged={setOpen} onClose={() => setOpen(null)} />}
    </>
  );
}

function waLink(phone: string): string | null {
  let digits = phone.replace(/\D/g, "");
  if (digits.startsWith("00")) digits = digits.slice(2);
  else if (digits.startsWith("0")) digits = `90${digits.slice(1)}`;
  else if (digits.length === 10 && digits.startsWith("5")) digits = `90${digits}`;
  return digits.length >= 10 ? `https://wa.me/${digits}` : null;
}

function MessageDialog({ message: m, onChanged, onClose }: { message: InboxMessage; onChanged: (m: InboxMessage) => void; onClose: () => void }) {
  const can = useCan();
  const setStatus = useSetInboxStatus();
  const [note, setNote] = useState(m.note ?? "");
  const { mutate } = setStatus;
  // Açılan yeni mesaj bir kez okundu sayılır (yalnız değiştirme yetkisi olan kullanıcıda); sonra elle "Yeni"
  // yapılırsa yeniden okundu sayılmaz.
  const autoRead = useRef(false);
  useEffect(() => {
    if (autoRead.current) return;
    autoRead.current = true;
    if (can.edit && m.status === "yeni") mutate({ id: m.id, status: "okundu" }, { onSuccess: onChanged });
  }, [can.edit, m.id, m.status, mutate, onChanged]);
  const wa = m.phone ? waLink(m.phone) : null;
  const extra = Object.entries(m.extra);
  const rows: [string, ReactNode][] = [
    [t.detail.received, tarihSaat(m.received_at)],
    [t.detail.project, m.project_name],
    [t.detail.form, m.form ?? m.kind_tr],
  ];
  if (m.page) rows.push([t.detail.page, m.page]);
  if (m.site_status) rows.push([t.detail.siteStatus, m.site_status]);

  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={`${m.name ?? t.noName}${m.subject ? ` — ${m.subject}` : ""}`}
      footer={<Button onClick={onClose}>{t.detail.close}</Button>}
    >
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap gap-2">
          {m.email && (
            <a href={`mailto:${m.email}`} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1 hover:bg-panel-2">
              <Mail className="size-4" />
              {m.email}
            </a>
          )}
          {m.phone && (
            <a href={`tel:${m.phone.replace(/\s/g, "")}`} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1 hover:bg-panel-2">
              <Phone className="size-4" />
              {m.phone}
            </a>
          )}
          {wa && (
            <a href={wa} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1 hover:bg-panel-2">
              <MessageCircle className="size-4" />
              {t.detail.whatsapp}
            </a>
          )}
        </div>
        <dl className="grid grid-cols-[10rem_1fr] gap-x-3 gap-y-1.5">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted">{k}</dt>
              <dd className="min-w-0 break-words">{v}</dd>
            </div>
          ))}
        </dl>
        <div>
          <h3 className="mb-1 text-xs font-medium text-muted">{t.detail.message}</h3>
          <p className="whitespace-pre-wrap break-words rounded-lg bg-panel-2 p-3">{m.body ?? t.detail.noMessage}</p>
        </div>
        {extra.length > 0 && (
          <div>
            <h3 className="mb-1 text-xs font-medium text-muted">{t.detail.extra}</h3>
            <dl className="grid grid-cols-[10rem_1fr] gap-x-3 gap-y-1">
              {extra.map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-muted">{k}</dt>
                  <dd className="min-w-0 break-words">{v}</dd>
                </div>
              ))}
            </dl>
          </div>
        )}
        {can.edit && (
          <div className="space-y-2 border-t border-line pt-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted">{t.detail.setStatus}</span>
              {STATUS_ORDER.map((s) => (
                <Button key={s} size="sm" variant={m.status === s ? "primary" : "secondary"} disabled={setStatus.isPending} onClick={() => setStatus.mutate({ id: m.id, status: s }, { onSuccess: onChanged })}>
                  {t.statusLabels[s]}
                </Button>
              ))}
            </div>
            <Field label={t.detail.note}>
              <Textarea rows={3} value={note} placeholder={t.detail.notePlaceholder} onChange={(e) => setNote(e.target.value)} />
            </Field>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs text-muted">{m.status_by && m.status_at ? t.detail.changedBy(m.status_by, tarihSaat(m.status_at)) : null}</span>
              <Button size="sm" disabled={note === (m.note ?? "")} busy={setStatus.isPending} onClick={() => setStatus.mutate({ id: m.id, status: m.status, note }, { onSuccess: onChanged })}>
                {t.detail.saveNote}
              </Button>
            </div>
            <ErrorNote error={setStatus.error} />
          </div>
        )}
        {!can.edit && m.note && (
          <div>
            <h3 className="mb-1 text-xs font-medium text-muted">{t.detail.note}</h3>
            <p className="whitespace-pre-wrap">{m.note}</p>
          </div>
        )}
        <p className="text-caption text-muted">{`${t.detail.remoteId}: ${m.remote_id}`}</p>
      </div>
    </Dialog>
  );
}

function sourceState(p: InboxProject): { tone: Tone; label: string } {
  if (!p.connected) return { tone: "neutral", label: t.sources.notConnected };
  if (!p.enabled) return { tone: "side", label: t.sources.off };
  if (p.last_error) return { tone: "bad", label: t.sources.error };
  if (!p.last_ok_at) return { tone: "warn", label: t.sources.waiting };
  return { tone: "ok", label: t.sources.ok };
}

function Sources({ projects, onPoll }: { projects: InboxProject[]; onPoll: (projectId: number) => void }) {
  const can = useCan();
  const test = useTestInboxSource();
  const [editing, setEditing] = useState<InboxProject | null>(null);
  const [results, setResults] = useState<Record<number, InboxTestResult>>({});
  return (
    <>
      <p className="text-sm text-muted">{t.sources.intro}</p>
      {!can.admin && <p className="text-sm text-muted">{t.sources.adminOnly}</p>}
      <Table head={[t.sources.head.project, t.sources.head.url, t.sources.head.state, t.sources.head.lastRun, t.sources.head.messages, t.sources.head.actions]}>
        {projects.map((p) => {
          const state = sourceState(p);
          const result = results[p.id];
          return (
            <tr key={p.id}>
              <Td className="whitespace-nowrap font-medium">{p.name}</Td>
              <Td className="max-w-[22rem] break-all text-xs text-muted">{p.endpoint_url ?? p.default_url}</Td>
              <Td>
                <Badge tone={state.tone}>{state.label}</Badge>
                {p.last_error && <div className="mt-1 max-w-[22rem] text-xs text-bad">{p.last_error}</div>}
                {result && <div className={cn("mt-1 max-w-[22rem] text-xs", result.ok ? "text-ok" : "text-bad")}>{result.message_tr}</div>}
              </Td>
              <Td className="whitespace-nowrap text-muted" title={tarihSaat(p.last_run_at)}>{p.last_run_at ? once(p.last_run_at) : tr.common.dash}</Td>
              <Td className="whitespace-nowrap">
                {sayi(p.message_count)}
                {p.new_count > 0 && <Badge tone="accent" className="ml-2">{t.sources.newCount(p.new_count)}</Badge>}
              </Td>
              <Td className="whitespace-nowrap text-right">
                <div className="flex justify-end gap-1.5">
                  {can.admin && (
                    <Button size="sm" icon={p.connected ? <KeyRound className="size-4" /> : <PlugZap className="size-4" />} onClick={() => setEditing(p)}>
                      {p.connected ? t.sources.edit : t.sources.connect}
                    </Button>
                  )}
                  {can.admin && p.connected && (
                    <Button
                      size="sm"
                      busy={test.isPending && test.variables?.projectId === p.id}
                      onClick={() => test.mutate({ projectId: p.id }, { onSuccess: (r) => setResults((prev) => ({ ...prev, [p.id]: r })) })}
                    >
                      {t.sources.test}
                    </Button>
                  )}
                  {can.edit && p.connected && p.enabled && (
                    <Button size="sm" icon={<RefreshCw className="size-4" />} onClick={() => onPoll(p.id)}>
                      {t.sources.poll}
                    </Button>
                  )}
                </div>
              </Td>
            </tr>
          );
        })}
      </Table>
      <ErrorNote error={test.error} />
      {editing && <ConnectDialog project={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

/** Tarayıcıda üretilen rastgele anahtar (48 karakter, URL-güvenli): çekirdeğe yalnız gönderilir, geri okunmaz. */
export function newToken(): string {
  const bytes = new Uint8Array(36);
  crypto.getRandomValues(bytes);
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function ConnectDialog({ project, onClose }: { project: InboxProject; onClose: () => void }) {
  const save = useSaveInboxSource();
  const [url, setUrl] = useState(project.endpoint_url ?? project.default_url ?? "");
  const [token, setToken] = useState("");
  const [enabled, setEnabled] = useState(project.connected ? project.enabled : true);
  const [copied, setCopied] = useState(false);
  const canSave = useMemo(() => url.trim().length > 0 && (project.connected || token.length >= 32), [url, token, project.connected]);
  const submit = () =>
    save.mutate(
      { projectId: project.id, body: { endpoint_url: url.trim(), token: token || null, enabled } },
      { onSuccess: onClose },
    );
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={t.connect.title(project.name)}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t.connect.cancel}</Button>
          <Button variant="primary" disabled={!canSave} busy={save.isPending} onClick={submit}>{t.connect.save}</Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label={t.connect.url} hint={t.connect.urlHint}>
          <Input value={url} onChange={(e) => setUrl(e.target.value)} spellCheck={false} />
        </Field>
        <Field label={t.connect.token} hint={project.connected ? t.connect.tokenHintKeep : t.connect.tokenHintNew}>
          <div className="flex gap-2">
            <Input className="font-mono" value={token} onChange={(e) => { setToken(e.target.value.trim()); setCopied(false); }} spellCheck={false} autoComplete="off" />
            <Button icon={<KeyRound className="size-4" />} onClick={() => { setToken(newToken()); setCopied(false); }}>{t.connect.generate}</Button>
            <Button icon={<Copy className="size-4" />} disabled={!token} onClick={() => void navigator.clipboard?.writeText(token).then(() => setCopied(true))}>
              {copied ? t.connect.copied : t.connect.copy}
            </Button>
          </div>
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <Switch checked={enabled} onChange={setEnabled} label={t.connect.enabled} />
          {t.connect.enabled}
        </label>
        <ErrorNote error={save.error} />
      </div>
    </Dialog>
  );
}
