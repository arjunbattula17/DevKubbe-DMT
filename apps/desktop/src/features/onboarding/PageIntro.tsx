// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sayfa tanıtımı: ne işe yarar, ne kazandırır, örnek görünüm, gerekenler ve ilk eksik şarta götüren tek ana düğme.
 * Örnek görünüm yalnız çizimdir; veritabanına, sayaca ya da listeye hiçbir şey yazmaz. */
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router";
import { Button, Page } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { guideText, guideTitle } from "./guideText";
import { Needs } from "./Needs";
import { canComplete, collectTarget, type PageGuide, type PageStatus, type ReqKey, reqTarget } from "./requirements";
import { SampleView } from "./SampleView";
import "./intro.css";

const g = tr.guide;

export function PageIntro({ guide, status, toolbar }: { guide: PageGuide; status: PageStatus; toolbar?: ReactNode }) {
  const text = guideText(guide);
  return (
    <Page>
      <section className="hud-panel pgi" aria-labelledby="pgi-title" data-state={status.state}>
        <header className="pgi-head">
          <div className="min-w-0">
            {status.state !== "error" && <p className="pgi-kicker">{g.kicker}</p>}
            <h1 id="pgi-title" className="pgi-title">{guideTitle(guide)}</h1>
          </div>
          {toolbar}
        </header>
        <div className="pgi-grid">
          <div className="pgi-copy">
            {text && <p className="pgi-what">{text.what}</p>}
            {text && (
              <ul className="pgi-gains">
                {text.gains.map((x) => <li key={x}><Check aria-hidden className="size-4" />{x}</li>)}
              </ul>
            )}
            <Next status={status} />
          </div>
          {text && (
            <figure className="pgi-sample">
              <figcaption><b>{g.sample}</b><span>{g.sampleNote}</span></figcaption>
              <div aria-hidden><SampleView kind={guide.sample} rows={text.rows} /></div>
            </figure>
          )}
        </div>
        <Needs status={status} />
      </section>
    </Page>
  );
}

/** Durumun açıklaması ve tek ana düğme. Kişinin yapamayacağı adımda düğme yerine kimin yapacağı yazar. */
function Next({ status }: { status: PageStatus }) {
  const can = useCan();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { target, project } = status;
  const at = { projectId: project?.id, server: can.server };
  const go = (label: string, to: string) => (
    <Button variant="primary" icon={<ArrowRight className="size-4" />} onClick={() => navigate(to)}>{label}</Button>
  );

  if (status.state === "error" && !target) {
    return (
      <Box tone="bad" text={g.readError}>
        <Button variant="primary" icon={<RefreshCw className="size-4" />}
          onClick={() => void qc.refetchQueries({ type: "active", predicate: (q) => q.state.status === "error" })}>
          {g.retry}
        </Button>
      </Box>
    );
  }
  if (!target) return null;
  if (status.state === "error") {
    return <Box tone="bad" text={project ? g.crawlFailed(project.name) : g.crawlFailedPlain}>{go(g.openProject, reqTarget("crawl", at))}</Box>;
  }
  if (status.state === "collecting") {
    const wait = g.collecting[target as keyof typeof g.collecting];
    const text = wait && (target === "crawl" && status.waiting ? g.crawlWaiting : wait.text);
    return <Box tone="info" text={text ?? g.reqState.collecting}>{go(wait?.action ?? g.open, collectTarget(target, at))}</Box>;
  }
  const req = g.req[target];
  if (!canComplete(target, can)) return <Box tone="info" text={target === "project" ? g.noProjectForYou : `${req.missing} ${g.askAdmin}`} />;
  return <Box tone="info" text={project && target === "domain" ? g.domainMissing(project.name) : req.missing}>{go(req.action, reqTarget(target as ReqKey, at))}</Box>;
}

function Box({ tone, text, children }: { tone: "info" | "bad"; text: string; children?: ReactNode }) {
  return (
    <div className="pgi-next" data-tone={tone} role={tone === "bad" ? "alert" : "status"}>
      <p>{text}</p>
      {children}
    </div>
  );
}
