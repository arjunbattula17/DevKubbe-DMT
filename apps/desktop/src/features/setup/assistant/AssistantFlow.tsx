// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Yapay zekâ ile kurulum (`/kurulum?yontem=asistan`, yalnız yönetici): yardımcı seç, sohbet et, planı gör ve onayla.
 * Yardımcı yalnız plan yazar; projeyi DevKubbe, kullanıcı onaylayınca ekler. Görünen adım kayıtlı durumdan (oturum,
 * plan, sonuç) hesaplanır: sayfadan çıkıp dönünce akış kaldığı yerden sürer. */
import { useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Sparkles } from "lucide-react";
import { lazy, Suspense, useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { ApiError } from "@/api/client";
import type { SetupAssistantSession, SetupAssistantStatus } from "@/api/types";
import type { CoreEndpoint } from "@/bridge/shell";
import { Button, Card, ErrorNote, Page, PageHeader, Spinner } from "@/components/ui";
import { terminalApi, useTerminalEndpoint } from "@/features/terminal/api";
import { tr } from "@/i18n/tr";
import { setFirstSteps } from "@/lib/workspace";
import { type ApplyBody, useApplyPlan, useAssistantDraft, useAssistantPlan, useCheckPlan, useSetupAssistant, useStartAssistant } from "./api";
import { ApplyResult } from "./ApplyResult";
import { CopyButton } from "./CopyButton";
import { PastePlan } from "./PastePlan";
import { PlanPreview } from "./PlanPreview";

const AssistantTerminal = lazy(() => import("./AssistantTerminal"));

const a = tr.setup.assistant;
const STEPS = ["tool", "chat", "review", "result"] as const;
type StepName = (typeof STEPS)[number];

export function AssistantPage() {
  const navigate = useNavigate();
  return (
    <Page width="narrow">
      <PageHeader title={a.title} subtitle={a.subtitle}
        actions={<Button onClick={() => navigate("/kurulum")}>{a.manual}</Button>} />
      <AssistantFlow />
    </Page>
  );
}

function AssistantFlow() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const status = useSetupAssistant();
  const ep = useTerminalEndpoint();
  const [draft, setDraft] = useAssistantDraft();
  const start = useStartAssistant();
  const check = useCheckPlan();
  const apply = useApplyPlan();
  const [fresh, setFresh] = useState<string | null>(null);
  const [live, setLive] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [chatError, setChatError] = useState<unknown>(null);
  const [closing, setClosing] = useState(false);
  // Kutunun değeri yerelde: önbellek bir adım geç yazılır, yazarken imleç sona atlardı.
  const [text, setText] = useState(draft.text);
  const latest = useRef(text);
  const lock = useRef(false);
  const preview = useRef<HTMLSpanElement>(null);
  /** "Planı kontrol et"ten sonra: önizleme kutunun üstünde açılır, kullanıcı oraya götürülür. */
  const reveal = useRef(false);
  useEffect(() => {
    if (!reveal.current || !draft.checked || !preview.current) return;
    reveal.current = false;
    showPreview(preview.current);
  });

  const st = status.data;
  const session = ep ? (st?.session ?? null) : null;
  const running = session?.state === "running";
  const { result, checked } = draft;
  const file = useAssistantPlan(session?.id ?? null, !result && !checked, running);

  useEffect(() => {
    if (running && session) setLive(session.id);
  }, [running, session]);

  if (!st && !status.error) return <Spinner />;

  // Biten sohbetten kalan, hepsi zaten eklenmiş plan yeni bir iş değildir; akışı üçüncü adımda açmaz.
  const filePlan = file.data && file.data.state !== "none" ? file.data : null;
  const counts = filePlan?.plan?.counts;
  const finished = !running && counts !== undefined && counts.exists > 0 && counts.new === 0 && counts.problem === 0;
  const view = checked ?? (finished ? null : filePlan);
  const source = checked ? "text" : "file";
  const chatShown = session !== null && (running || session.id === live);
  const step: StepName = result ? "result" : view ? "review" : chatShown ? "chat" : "tool";
  const canChat = Boolean(st?.can_start && ep);

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["setup", "assistant"] });
    void qc.invalidateQueries({ queryKey: ["setup", "assistant-plan"] });
  };
  const closeChat = async () => {
    if (!ep || !session) return;
    setClosing(true);
    setChatError(null);
    try {
      await terminalApi.close(ep, session.id, false);
    } catch (e) {
      setChatError(e);
    }
    setClosing(false);
    refresh();
  };
  const write = (value: string) => {
    latest.current = value;
    setText(value);
    setDraft({ text: value, checked: null });
  };
  // Denetim sürerken metin değiştiyse gelen sonuç eski metnindir; gösterilmez.
  const recheck = (value: string, show = false) => check.mutate(value, {
    onSuccess: (v) => {
      if (latest.current !== value) return;
      reveal.current = show;
      setDraft({ checked: v });
    },
  });
  const run = (digest: string) => {
    if (lock.current) return; // çift tıklama: düğme kapanmadan gelen ikinci basış
    lock.current = true;
    setConflict(false);
    const body: ApplyBody = source === "text" ? { source, digest, text } : { source: "file", digest };
    apply.mutate(body, {
      onError: (e) => {
        if (!(e instanceof ApiError) || e.status !== 409) return;
        setConflict(true);
        if (body.source === "text") recheck(body.text);
        else void file.refetch();
      },
      onSettled: () => {
        lock.current = false;
      },
    });
  };
  const endChat = running ? (
    <div className="flex flex-wrap items-center gap-3 border-t border-line pt-3 text-sm">
      <span className="min-w-0 flex-1 text-muted">{a.result.chatOpen}</span>
      <Button busy={closing} onClick={() => void closeChat()}>{a.chat.close}</Button>
    </div>
  ) : null;

  if (result) {
    const clear = () => {
      apply.reset();
      setConflict(false);
      write("");
      setDraft({ result: null });
    };
    return (
      <>
        <Steps now={step} />
        <ApplyResult result={result} chat={endChat} onAgain={clear}
          onHome={() => {
            clear();
            setFirstSteps("acik");
            navigate("/?gorunum=brifing");
          }}
          onBack={() => {
            apply.reset();
            setDraft({ result: null });
            if (checked) recheck(text);
            else void file.refetch();
          }} />
      </>
    );
  }

  const conflicted = apply.error instanceof ApiError && apply.error.status === 409;
  return (
    <>
      <Steps now={step} />
      <ErrorNote error={status.error} />
      {chatShown && ep && st && (
        <ChatCard ep={ep} st={st} session={session} focused={fresh === session.id} closing={closing} error={chatError}
          ready={view ? view.state : null} onReview={() => showPreview(preview.current)}
          onEnded={refresh} onClose={() => void closeChat()} onError={setChatError} />
      )}
      {conflict && !view && <p role="alert" className="rounded-lg border border-warn/40 bg-warn-soft px-3 py-2 text-sm">{a.plan.changed}</p>}
      {view && (
        <PlanPreview key={source} ref={preview} view={view} busy={apply.isPending} conflict={conflict}
          error={conflicted ? null : apply.error} onApply={run} />
      )}
      {st && !running && (
        <ToolCard st={st} canChat={canChat} again={chatShown} busy={start.isPending} error={start.error}
          onStart={(tool) => start.mutate(tool, { onSuccess: (r) => { setChatError(null); setFresh(r.session.id); } })} />
      )}
      <PasteCard collapsible={canChat || chatShown} forced={text !== ""}>
        <PastePlan text={text} busy={check.isPending} error={check.error}
          onText={(value) => {
            setConflict(false);
            apply.reset();
            write(value);
          }}
          onCheck={() => recheck(text, true)} />
      </PasteCard>
    </>
  );
}

function showPreview(title: HTMLElement | null) {
  title?.scrollIntoView?.({ block: "center" });
  title?.focus({ preventScroll: true });
}

function Steps({ now }: { now: StepName }) {
  const at = STEPS.indexOf(now);
  return (
    <ol className="flex flex-wrap gap-2 text-xs" aria-label={a.stepsLabel}>
      {STEPS.map((key, i) => (
        <li key={key} aria-current={key === now ? "step" : undefined}
          className={`rounded-md border px-2.5 py-1 ${key === now ? "border-accent font-semibold" : "border-line text-muted"}`}>
          {a.step(i + 1, a.steps[key])}
          {i < at && <span className="sr-only">{` ${a.stepDone}`}</span>}
        </li>
      ))}
    </ol>
  );
}

function ToolCard({ st, canChat, again, busy, error, onStart }: {
  st: SetupAssistantStatus;
  canChat: boolean;
  again: boolean;
  busy: boolean;
  error: unknown;
  onStart: (tool: string) => void;
}) {
  const tools = [...st.tools].sort((x, y) => Number(y.available) - Number(x.available));
  const [picked, setPicked] = useState<string | null>(null);
  const tool = tools.find((x) => x.available && x.id === picked) ?? tools.find((x) => x.available);
  return (
    <Card title={a.pick.title}>
      <div className="space-y-4">
        <p className="text-sm">{a.pick.intro}</p>
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
          {a.pick.facts.map((x) => <li key={x}>{x}</li>)}
        </ul>
        {!canChat && <p role="status" className="rounded-lg border border-warn/40 bg-warn-soft px-3 py-2 text-sm">{st.reason_tr ? `${st.reason_tr}.` : a.desktopOnly} {a.pasteBelow}</p>}
        {tools.length > 0 && (
          <fieldset className="rounded-lg border border-line">
            <legend className="sr-only">{a.pick.title}</legend>
            <div className="divide-y divide-line">
              {tools.map((x) => (
                <label key={x.id} className={`flex items-start gap-3 px-3 py-2 text-sm ${x.available && canChat ? "cursor-pointer" : "text-muted"}`}>
                  <input type="radio" name="kurulum-yardimcisi" className="mt-1" value={x.id} disabled={!x.available || !canChat}
                    checked={canChat && x.id === tool?.id} onChange={() => setPicked(x.id)} />
                  <span className="min-w-0">
                    <span className="font-medium">{x.label}</span>
                    {!x.available && <span className="block text-xs [overflow-wrap:anywhere]">{x.hint ? a.pick.missingHint(x.hint) : a.pick.missing}</span>}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        )}
        <ErrorNote error={error} />
        {canChat && (
          <Button variant="primary" icon={<Sparkles className="size-4" />} busy={busy} disabled={!tool} onClick={() => { if (tool) onStart(tool.id); }}>
            {again ? a.pick.again : a.pick.start}
          </Button>
        )}
      </div>
    </Card>
  );
}

function ChatCard({ ep, st, session, focused, closing, error, ready, onReview, onEnded, onClose, onError }: {
  ep: CoreEndpoint;
  st: SetupAssistantStatus;
  session: SetupAssistantSession;
  focused: boolean;
  closing: boolean;
  error: unknown;
  ready: "none" | "invalid" | "ready" | null;
  onReview: () => void;
  onEnded: () => void;
  onClose: () => void;
  onError: (e: unknown) => void;
}) {
  const strip = useRef<HTMLDivElement>(null);
  const running = session.state === "running";
  // Bazı araçlar ilk iletiyi açılışta alamaz: kullanıcı kendisi yapıştırır (terminale kendiliğinden yazılmaz).
  const manual = running && !st.tools.find((x) => x.id === session.tool)?.auto_start;
  const text = ready === "ready" ? a.chat.ready : ready === "invalid" ? a.chat.invalid : running ? a.chat.waiting : a.chat.endedNoPlan;
  return (
    <Card title={a.chat.title(session.label)} actions={running && <Button size="sm" busy={closing} onClick={onClose}>{a.chat.close}</Button>}>
      <div className="space-y-3">
        {/* Yüksekliği sabit: plan gelince terminal kaymaz, yazan kişinin odağı alınmaz. */}
        <div ref={strip} tabIndex={-1} className="flex min-h-11 flex-wrap items-center gap-3 rounded-lg border border-line px-3 py-1.5 text-sm outline-none focus-visible:border-accent">
          <span role="status" className="min-w-0 flex-1">{text}</span>
          {ready && <Button size="sm" onClick={onReview}>{a.chat.review}</Button>}
        </div>
        {manual && (
          <div className="space-y-2 rounded-lg border border-line p-3 text-sm">
            <p>{a.chat.firstMessage}</p>
            <p className="font-mono text-xs [overflow-wrap:anywhere]">{st.first_message}</p>
            <CopyButton text={st.first_message} label={a.chat.copyFirst} />
          </div>
        )}
        <Suspense fallback={<Spinner />}>
          <AssistantTerminal ep={ep} session={session} focused={focused} onEnded={onEnded} onLeave={() => strip.current?.focus()} onError={onError} />
        </Suspense>
        <ErrorNote error={error} />
        <p className="text-xs text-muted">{running ? a.chat.hint : a.chat.endedHint}</p>
      </div>
    </Card>
  );
}

/** Sohbet yapılabiliyorken ikinci yol olarak kapalı durur; yapılamıyorken tek yol budur ve açıktır. */
function PasteCard({ collapsible, forced, children }: { collapsible: boolean; forced: boolean; children: React.ReactNode }) {
  const id = useId();
  const [open, setOpen] = useState(forced);
  const shown = !collapsible || open;
  return (
    <Card title={a.paste.title} actions={collapsible && (
      <Button size="sm" variant="ghost" aria-expanded={open} aria-controls={id} onClick={() => setOpen((v) => !v)}
        icon={open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}>
        {open ? a.paste.close : a.paste.open}
      </Button>
    )}>
      <p className="text-sm text-muted">{a.paste.intro}</p>
      <div id={id} hidden={!shown} className="mt-4">{shown && children}</div>
    </Card>
  );
}
