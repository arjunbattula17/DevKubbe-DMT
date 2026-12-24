// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Planın önizlemesi ve onayı. Plandaki her metin (ad, not, hata) yardımcınındır: düz metin olarak yazılır, bağlantıya
 * ya da biçimli metne çevrilmez. Hiçbir şey onay düğmesine basılmadan eklenmez. */
import { forwardRef, useEffect, useRef, useState } from "react";
import type { SetupPlanProject, SetupPlanView } from "@/api/types";
import { Badge, Button, Card, ErrorNote, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { useWorkspaceValue } from "@/lib/workspace";
import { CopyButton } from "./CopyButton";

const a = tr.setup.assistant;
const p = a.plan;
const TONE: Record<SetupPlanProject["state"], Tone> = { new: "ok", exists: "neutral", problem: "warn" };
/** Plan ekrandayken değişince düğme bu kadar bekler: eskiyi onaylamak için basan yenisini onaylamış olmasın. */
const SETTLE_MS = 800;
const PLAIN = "whitespace-pre-wrap [overflow-wrap:anywhere]";

/** Belgenin tamamını gösteren yollar: "(belge)" ve ayrıştırıcının "satır 1, sütun 1"i. */
const WHOLE = /^(\(|satır \d)/;

/** "projects[0].domain" gibi yolu "1. proje · site adresi" yapar; tanınmayan yol olduğu gibi kalır. */
export function errorPlace(path: string): string {
  const m = /^projects\[(\d+)\](?:\.(\w+))?/.exec(path);
  const fields = p.fields as Record<string, string>;
  if (m) return [p.projectNo(Number(m[1]) + 1), m[2] ? (fields[m[2]] ?? m[2]) : null].filter(Boolean).join(" · ");
  if (WHOLE.test(path)) return p.whole;
  return fields[path.replace(/\[\d+\]$/, "")] ?? path;
}

/** Yardımcıya yapıştırılacak düzeltme isteği; plan geçerliyse sorunlu projeleri, değilse hataları sayar. */
export function fixText(view: SetupPlanView): string {
  const rows = view.state === "invalid"
    ? view.errors.map((e) => `- ${WHOLE.test(e.path) ? p.whole : e.path}: ${e.message}`)
    : (view.plan?.projects ?? []).filter((x) => x.state === "problem").map((x) => `- ${x.name}: ${x.problem_tr ?? p.state.problem}`);
  return rows.length ? [p.fixIntro, ...rows].join("\n") : "";
}

interface Props {
  view: SetupPlanView;
  busy: boolean;
  /** Çekirdek planı değişmiş buldu (409); hiçbir şey uygulanmadı. */
  conflict: boolean;
  error: unknown;
  onApply: (digest: string) => void;
}

export const PlanPreview = forwardRef<HTMLSpanElement, Props>(function PlanPreview({ view, busy, conflict, error, onApply }, ref) {
  const current = useWorkspaceValue("purposes");
  const shown = useRef(view.digest);
  const [changed, setChanged] = useState(false);
  const [settling, setSettling] = useState(false);
  useEffect(() => {
    if (shown.current === view.digest) return;
    const had = shown.current !== null;
    shown.current = view.digest;
    if (!had || view.digest === null) {
      setSettling(false);
      return;
    }
    setChanged(true);
    setSettling(true);
    const t = window.setTimeout(() => setSettling(false), SETTLE_MS);
    return () => window.clearTimeout(t);
  }, [view.digest]);

  const plan = view.state === "ready" ? view.plan : null;
  const fresh = plan?.projects.filter((x) => x.state === "new") ?? [];
  const crawls = fresh.filter((x) => x.will_crawl).length;
  const purposesDiffer = plan !== null && [...plan.purposes].sort().join() !== [...current].sort().join();
  const label = fresh.length ? p.apply(fresh.length, crawls) : purposesDiffer ? p.applyPurposes : null;
  const fix = fixText(view);
  return (
    <Card title={<span ref={ref} tabIndex={-1} className="outline-none">{plan ? p.title : p.invalidTitle}</span>}>
      <div className="space-y-4">
        {(changed || conflict) && <p role="alert" className="rounded-lg border border-warn/40 bg-warn-soft px-3 py-2 text-sm">{p.changed}</p>}
        {plan ? (
          <>
            <p className="text-sm text-muted">{p.intro}</p>
            {plan.projects.length > 0 && (
              <ul className="divide-y divide-line rounded-lg border border-line">
                {plan.projects.map((x, i) => <Row key={`${i}-${x.name}`} project={x} />)}
              </ul>
            )}
            {!plan.projects.length && <p className="text-sm">{p.noProjects}</p>}
            <div className="space-y-1 text-sm">
              <p><span className="text-muted">{p.purposes}</span>{` ${plan.purposes.map((x) => tr.welcome.purposes[x]).join(", ")}`}</p>
              {purposesDiffer && current.length > 0 && (
                <p className="text-xs text-muted">{p.purposesNow(current.map((x) => tr.welcome.purposes[x]).join(", "))}</p>
              )}
            </div>
            {plan.notes && (
              <div className="space-y-1 rounded-lg border border-line p-3 text-sm">
                <h3 className="text-xs text-muted">{p.notes}</h3>
                <p className={PLAIN}>{plan.notes}</p>
              </div>
            )}
          </>
        ) : (
          <>
            <p className="text-sm text-muted">{p.invalidIntro}</p>
            <ul className="space-y-1 rounded-lg border border-line p-3 text-sm">
              {view.errors.map((e, i) => (
                <li key={`${i}-${e.path}`} className={PLAIN}><span className="font-medium">{`${errorPlace(e.path)}: `}</span>{e.message}</li>
              ))}
            </ul>
          </>
        )}
        {fix && (
          <div className="space-y-2">
            {plan && <p className="text-sm text-muted">{p.problemHint}</p>}
            <CopyButton text={fix} label={p.copyFix} />
          </div>
        )}
        <ErrorNote error={error} />
        {plan && (label && view.digest ? (
          <div className="space-y-1">
            <Button variant="primary" busy={busy} disabled={settling} onClick={() => { if (view.digest) onApply(view.digest); }}>{label}</Button>
            <p className="text-xs text-muted">{p.applyHint}</p>
          </div>
        ) : <p className="text-sm">{p.nothingNew}</p>)}
      </div>
    </Card>
  );
});

function Row({ project: x }: { project: SetupPlanProject }) {
  return (
    <li className="space-y-1 px-3 py-2 text-sm">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Badge tone={TONE[x.state]}>{p.state[x.state]}</Badge>
        <span className={`font-medium ${PLAIN}`}>{x.name}</span>
        {x.domain && <span className={`text-muted ${PLAIN}`}>{x.domain}</span>}
      </div>
      {x.folder && <p className={`text-xs text-muted ${PLAIN}`}>{x.folder}</p>}
      {x.state === "new" && <p className="text-xs">{x.will_crawl ? p.willCrawl : p.noCrawl}</p>}
      {x.state === "exists" && x.project_name && <p className={`text-xs text-muted ${PLAIN}`}>{p.existsAs(x.project_name)}</p>}
      {x.problem_tr && <p className={`text-warn ${PLAIN}`}>{x.problem_tr}</p>}
      {x.notes_tr.map((n, i) => <p key={`${i}-${n}`} className={`text-xs text-muted ${PLAIN}`}>{n}</p>)}
    </li>
  );
}
