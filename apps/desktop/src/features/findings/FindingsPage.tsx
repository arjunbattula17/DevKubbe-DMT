// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Proje ayrıntısındaki "Bulgular" sekmesi: tek proje için sorun kümeleri ve tüm bulgular (yerel durumla).
 * Tüm projeler için aynı görünüm Bulgular ve Görevler sayfasındadır (`WorkPage`, adres durumuyla). */
import { useState } from "react";
import { useFindingSummary } from "@/api/hooks";
import type { FindingStatus } from "@/api/types";
import { Segmented } from "@/components/ui";
import { CreateTaskFromClusterDialog } from "@/features/tasks/shared";
import { tr } from "@/i18n/tr";
import { FindingDetailDialog } from "./FindingDetailDialog";
import { type ClusterRef, ClustersPanel, FindingsListPanel, ScopeBar } from "./FindingsPanels";
import { type FindingScopeKey, scopeParams } from "./tabs";
import { WorkPage } from "./WorkPage";

const f = tr.findings;

export function FindingsView({ fixedProjectId }: { fixedProjectId?: number }) {
  const [view, setView] = useState<"clusters" | "list">("clusters");
  const [scope, setScope] = useState<FindingScopeKey>("site");
  const [includeDuplicates, setIncludeDuplicates] = useState(false);
  const [cluster, setCluster] = useState<{ key: string; rule: string } | null>(null);
  const [status, setStatus] = useState<FindingStatus | undefined>(undefined);
  const [severity, setSeverity] = useState<string | undefined>(undefined);
  const [openId, setOpenId] = useState<number | null>(null);
  const [taskCluster, setTaskCluster] = useState<ClusterRef | null>(null);
  const summary = useFindingSummary(fixedProjectId, { ...scopeParams(scope), includeDuplicates });
  const showProject = fixedProjectId === undefined;

  return (
    <div className="space-y-4">
      <ScopeBar
        scope={scope}
        onScope={(s) => { setScope(s); setCluster(null); }}
        includeDuplicates={includeDuplicates}
        onDuplicates={setIncludeDuplicates}
        duplicatesHidden={summary.data?.duplicates_hidden}
        extra={
          <div className="ml-auto">
            <Segmented value={view} options={{ clusters: f.workTabs.kumeler, list: f.workTabs.bulgular }} onChange={setView} />
          </div>
        }
      />
      {view === "clusters" ? (
        <ClustersPanel
          projectId={fixedProjectId}
          showProject={showProject}
          scope={scope}
          includeDuplicates={includeDuplicates}
          onViewCluster={(c) => { setCluster({ key: c.clusterKey, rule: c.ruleKey }); setView("list"); }}
          onCreateTask={setTaskCluster}
        />
      ) : (
        <FindingsListPanel
          projectId={fixedProjectId}
          showProject={showProject}
          scope={scope}
          includeDuplicates={includeDuplicates}
          cluster={cluster}
          onClearCluster={() => setCluster(null)}
          status={status}
          onStatus={setStatus}
          severity={severity}
          onSeverity={setSeverity}
          onOpen={setOpenId}
        />
      )}
      <FindingDetailDialog id={openId} onClose={() => setOpenId(null)} />
      <CreateTaskFromClusterDialog clusterKey={taskCluster?.clusterKey ?? null} projectId={taskCluster?.projectId} onClose={() => setTaskCluster(null)} />
    </div>
  );
}

/** Eski `/bulgular` rotası için: Bulgular ve Görevler sayfası. */
export function FindingsPage() {
  return <WorkPage />;
}
