// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum > Kurallar: hazır SEO stratejilerini etkinleştirir ve tüm projelere atar (var olan "hızlı kurulum"). */
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useStrategyQuickSetup } from "@/api/hooks";
import type { SetupStatus, StrategyQuickSetupResult } from "@/api/types";
import { Button, ErrorNote } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";

const s = tr.setup.rules;

export function RulesStep({ status }: { status: SetupStatus | undefined }) {
  const setup = useStrategyQuickSetup();
  const qc = useQueryClient();
  const can = useCan();
  const [result, setResult] = useState<StrategyQuickSetupResult | null>(null);
  const active = status?.rules.active_assignments ?? 0;
  const noProject = (status?.projects.length ?? 0) === 0;
  const available = status?.rules.quick_setup_available ?? false;
  const run = () =>
    setup.mutate(undefined, {
      onSuccess: (r) => {
        setResult(r);
        void qc.invalidateQueries({ queryKey: ["setup"] });
      },
    });
  return (
    <>
      <p className="text-sm">{s.intro}</p>
      {noProject && <p className="text-sm text-muted">{s.needProject}</p>}
      {active > 0 && <p className="text-sm text-ok">{s.done}</p>}
      {active === 0 && !available && !noProject && <p className="text-sm text-muted">{s.unavailable}</p>}
      {result && <p className="text-sm text-ok">{s.result(result.activated.length, result.assigned.length)}</p>}
      {result && result.problems.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-bad">{result.problems.map((p) => <li key={p}>{p}</li>)}</ul>
      )}
      <ErrorNote error={setup.error} />
      {can.edit && available && (
        <Button variant="primary" busy={setup.isPending} disabled={noProject} onClick={run}>
          {s.enable}
        </Button>
      )}
    </>
  );
}
