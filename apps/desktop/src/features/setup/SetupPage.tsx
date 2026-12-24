// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sistem > Kurulum (Faz 83): DevKubbe'yi başlık başlık kurma sayfası. Her başlık tek başına çalışır; hiçbiri sunucu
 * gerektirmez. Durum rozetleri yalnız ölçülmüş veriden gelir (steps.ts). Sıradaki adım önerilir, açılışta yalnız o
 * açık gelir; tamamlanan başlıklar özet satırına iner. */
import { Sparkles } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { useCore } from "@/api/core";
import { useCoolifyOverview, useHostingConnections, useIndexingStatus, useSetupStatus } from "@/api/hooks";
import type { Connection } from "@/bridge/shell";
import { Button, Card, Page, PageHeader, Progress } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { allDone } from "@/features/onboarding/firstSteps";
import { useFirstSteps } from "@/features/onboarding/useFirstSteps";
import { useUpdateInfo } from "@/features/system/updates";
import { tr } from "@/i18n/tr";
import { PUBLIC_UPDATE_CONFIGURED } from "@/lib/updateSource";
import { APP_VERSION, isOlder } from "@/lib/version";
import { setFirstSteps } from "@/lib/workspace";
import { AssistantPage } from "./assistant/AssistantFlow";
import { GscStep } from "./GscStep";
import { HostingStep } from "./HostingStep";
import { ProjectsStep } from "./ProjectsStep";
import { RulesStep } from "./RulesStep";
import { ServerStep } from "./ServerStep";
import { StepShell } from "./StepShell";
import { computeSteps, doneCount, nextStep, type StepKey, STEP_KEYS } from "./steps";
import { ToolsStep } from "./ToolsStep";
import { UpdatesStep } from "./UpdatesStep";

const s = tr.setup;
/** Yapay zekâ ile kurulumun adresi; karşılama ve "İlk adımlarınız" da buraya gelir. */
const ASSISTANT = "/kurulum?yontem=asistan";

export function SetupPage() {
  const [params] = useSearchParams();
  const can = useCan();
  if (params.get("yontem") !== "asistan") return <ManualSetup />;
  return can.admin ? <AssistantPage /> : <Navigate to="/kurulum" replace />;
}

/** Projesi olmayan kurulumda iki yol yan yana ve eşit durur; hiçbiri zorunlu değildir. */
function Ways({ onManual }: { onManual: () => void }) {
  const navigate = useNavigate();
  const w = s.assistant.ways;
  return (
    <Card title={w.title}>
      <div className="grid gap-3 md:grid-cols-2">
        <section className="flex flex-col items-start gap-3 rounded-lg border border-line p-4" aria-labelledby="yol-asistan">
          <h3 id="yol-asistan" className="text-sm font-semibold">{s.assistant.entry}</h3>
          <p className="flex-1 text-sm text-muted">{w.assistant}</p>
          <Button icon={<Sparkles className="size-4" />} onClick={() => navigate(ASSISTANT)}>{w.assistantGo}</Button>
        </section>
        <section className="flex flex-col items-start gap-3 rounded-lg border border-line p-4" aria-labelledby="yol-elle">
          <h3 id="yol-elle" className="text-sm font-semibold">{w.manualTitle}</h3>
          <p className="flex-1 text-sm text-muted">{w.manual}</p>
          <Button onClick={onManual}>{w.manualGo}</Button>
        </section>
      </div>
    </Card>
  );
}

function ManualSetup() {
  const { bridge } = useCore();
  const status = useSetupStatus();
  const indexing = useIndexingStatus();
  const coolify = useCoolifyOverview();
  const can = useCan();
  const panels = useHostingConnections(can.admin);
  const update = useUpdateInfo();
  const [connection, setConnection] = useState<Connection | null | undefined>(undefined);
  const [manual, setManual] = useState<Partial<Record<StepKey, boolean>>>({});

  useEffect(() => {
    if (!bridge) return;
    if (!bridge.connection.supported) {
      setConnection(null);
      return;
    }
    void bridge.connection.get().then(setConnection, () => setConnection(null));
  }, [bridge]);

  const offered = update.data?.available ? (update.data.version ?? null) : null;
  const steps = useMemo(
    () =>
      computeSteps({
        status: status.data,
        indexing: indexing.data,
        coolify: coolify.data ? { servers: coolify.data.servers, apps: coolify.data.apps.length } : undefined,
        hostingPanels: panels.data?.length,
        connection,
        updateSource: PUBLIC_UPDATE_CONFIGURED,
        updateOffer: { known: update.data !== undefined, newer: offered && isOlder(APP_VERSION, offered) ? offered : null },
        appVersion: APP_VERSION,
      }),
    [status.data, indexing.data, coolify.data, panels.data, connection, update.data, offered],
  );
  const next = nextStep(steps);
  const first = useFirstSteps(true);
  const navigate = useNavigate();
  const showFirst = () => {
    setFirstSteps("acik");
    navigate("/?gorunum=brifing");
  };
  const done = doneCount(steps);
  // `?adim=`: tanıtım sayfalarından gelen bağlantı o adımı açar; tanınmayan değer yok sayılır.
  const [params] = useSearchParams();
  const wanted = STEP_KEYS.find((k) => k === params.get("adim")) ?? null;
  useEffect(() => {
    if (!wanted) return;
    const t = window.setTimeout(() => document.getElementById(`kurulum-${wanted}`)?.scrollIntoView?.({ block: "start" }), 50);
    return () => window.clearTimeout(t);
  }, [wanted]);
  const isOpen = (key: StepKey) => manual[key] ?? key === (wanted ?? next);
  const toggle = (key: StepKey) => setManual((m) => ({ ...m, [key]: !isOpen(key) }));
  const goNext = () => {
    if (!next) return;
    setManual((m) => ({ ...m, [next]: true }));
    window.requestAnimationFrame(() => document.getElementById(`kurulum-${next}`)?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };

  const bodies: Record<StepKey, { title: string; body: ReactNode }> = {
    projects: { title: s.projects.title, body: <ProjectsStep status={status.data} /> },
    rules: { title: s.rules.title, body: <RulesStep status={status.data} /> },
    gsc: { title: s.gsc.title, body: <GscStep status={status.data} /> },
    hosting: { title: s.hosting.title, body: <HostingStep /> },
    server: { title: s.server.title, body: <ServerStep /> },
    tools: { title: s.tools.title, body: <ToolsStep status={status.data} /> },
    updates: { title: s.updates.title, body: <UpdatesStep /> },
  };

  const empty = can.admin && status.data?.projects.length === 0;
  return (
    <Page width="narrow">
      <PageHeader
        title={s.title}
        subtitle={s.subtitle}
        actions={
          <>
            {!allDone(first.steps) && <Button onClick={showFirst}>{tr.firstSteps.showOnHome}</Button>}
            {can.admin && !empty && <Button icon={<Sparkles className="size-4" />} onClick={() => navigate(ASSISTANT)}>{s.assistant.entry}</Button>}
            {next && !empty && <Button variant="primary" onClick={goNext}>{s.nextStep}</Button>}
          </>
        }
      />
      <div className="space-y-1">
        <Progress value={done / STEP_KEYS.length} />
        <p className="text-xs text-muted">{next ? s.progress(done, STEP_KEYS.length) : s.allDone}</p>
      </div>
      {empty && <Ways onManual={goNext} />}
      {steps.map((info, i) => {
        const b = bodies[info.key];
        return (
          <StepShell key={info.key} index={i + 1} title={b.title} info={info} isNext={info.key === next}
            open={isOpen(info.key)} onToggle={() => toggle(info.key)}>
            {b.body}
          </StepShell>
        );
      })}
    </Page>
  );
}
