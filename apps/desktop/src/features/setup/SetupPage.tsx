// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sistem > Kurulum (Faz 83): DevKubbe'yi başlık başlık kurma sayfası. Her başlık tek başına çalışır; hiçbiri sunucu
 * gerektirmez. Durum rozetleri yalnız ölçülmüş veriden gelir (steps.ts). Sıradaki adım önerilir, açılışta yalnız o
 * açık gelir; tamamlanan başlıklar özet satırına iner. */
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { useCore } from "@/api/core";
import { useCoolifyOverview, useHostingConnections, useIndexingStatus, useSetupStatus } from "@/api/hooks";
import type { Connection } from "@/bridge/shell";
import { Button, Page, PageHeader, Progress } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { useUpdateInfo } from "@/features/system/updates";
import { tr } from "@/i18n/tr";
import { PUBLIC_UPDATE_CONFIGURED } from "@/lib/updateSource";
import { APP_VERSION, isOlder } from "@/lib/version";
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

export function SetupPage() {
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
  const done = doneCount(steps);
  const isOpen = (key: StepKey) => manual[key] ?? key === next;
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

  return (
    <Page width="narrow">
      <PageHeader
        title={s.title}
        subtitle={s.subtitle}
        actions={next ? <Button variant="primary" onClick={goNext}>{s.nextStep}</Button> : undefined}
      />
      <div className="space-y-1">
        <Progress value={done / STEP_KEYS.length} />
        <p className="text-xs text-muted">{next ? s.progress(done, STEP_KEYS.length) : s.allDone}</p>
      </div>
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
