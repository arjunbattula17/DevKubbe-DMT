// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ana sayfadaki "İlk adımlarınız" listesi: sıradaki adımda ana düğme, diğer yapılabilir adımlarda sade düğme. Kişinin
 * yapamayacağı adımda düğme yerine kimin yapacağı yazar. */
import { ArrowRight, Sparkles, X } from "lucide-react";
import { useNavigate } from "react-router";
import { Button } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { setFirstSteps } from "@/lib/workspace";
import { type FirstStep, nextFirstStep } from "./firstSteps";
import { REQ_ICON } from "./reqIcon";
import { canComplete, reqTarget } from "./requirements";
import "./intro.css";

const g = tr.guide;
const f = tr.firstSteps;

function textOf(step: FirstStep): string | null {
  switch (step.state) {
    case "ok":
    case "loading": return null;
    case "error": return g.readError;
    case "unknown": return f.unknown;
    case "waiting": return f.waiting;
    case "collecting": return f.collecting;
    case "failed": return step.project ? g.crawlFailed(step.project.name) : g.crawlFailedPlain;
    default:
      if (step.blocked) return f.blocked;
      if (step.target === "domain" && step.project) return g.domainMissing(step.project.name);
      return step.detail ?? g.req[step.target].missing;
  }
}

export function FirstSteps({ steps }: { steps: readonly FirstStep[] }) {
  const next = nextFirstStep(steps);
  return (
    <section className="hud-panel fst" aria-labelledby="fst-title">
      <header className="pgi-head">
        <div className="min-w-0">
          <h2 id="fst-title" className="pgi-title">{f.title}</h2>
          <p className="fst-sub">{f.intro}</p>
        </div>
        <div className="fst-tools">
          <span className="hud-mono">{f.progress(steps.filter((s) => s.state === "ok").length, steps.length)}</span>
          <Button variant="ghost" icon={<X className="size-3.5" />} title={f.closeHint} onClick={() => setFirstSteps("kapali")}>{f.close}</Button>
        </div>
      </header>
      <ol className="fst-list">
        {steps.map((step) => <Step key={step.key} step={step} main={step === next} />)}
      </ol>
    </section>
  );
}

function Step({ step, main }: { step: FirstStep; main: boolean }) {
  const can = useCan();
  const navigate = useNavigate();
  const Icon = REQ_ICON[step.state];
  const text = textOf(step);
  const watch = step.state === "waiting" || step.state === "collecting";
  const todo = !step.blocked && (step.state === "missing" || step.state === "failed");
  const allowed = watch || canComplete(step.target, can);
  const label = watch ? g.collecting.crawl.action : step.state === "failed" ? g.openProject : g.req[step.target].action;
  return (
    <li data-state={step.state} data-main={main || undefined}>
      <Icon aria-hidden className="size-5" />
      <div className="min-w-0">
        <h3>{`${f.steps[step.key]} `}<em>{g.reqState[step.state]}</em></h3>
        {text && <p>{todo && !allowed ? `${text} ${g.askAdmin}` : text}</p>}
      </div>
      {(watch || todo) && allowed && (
        <div className="fst-act">
          {step.key === "project" && can.admin && (
            <Button variant={main ? "primary" : "secondary"} icon={<Sparkles className="size-4" />}
              onClick={() => navigate("/kurulum?yontem=asistan")}>
              {tr.setup.assistant.entry}
            </Button>
          )}
          <Button variant={main ? "primary" : "secondary"} icon={<ArrowRight className="size-4" />}
            onClick={() => navigate(reqTarget(step.target, { projectId: step.project?.id, server: can.server }))}>
            {label}
          </Button>
        </div>
      )}
    </li>
  );
}
