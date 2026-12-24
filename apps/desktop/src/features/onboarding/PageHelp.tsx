// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sayfa başlığındaki "Bu sayfa ne işe yarar?" düğmesi ve penceresi. Ortak `PageHeader` kendisi çizer; kendi başlığını
 * kuran HUD sayfaları elle ekler. Adresi tanınmayan sayfada düğme yoktur.
 * `ui.tsx` bu dosyayı, bu dosya `ui.tsx`'i içe aktarır: iki yön de yalnız çizim sırasında kullanılır. */
import { HelpCircle } from "lucide-react";
import { useState } from "react";
import { useInRouterContext, useLocation } from "react-router";
import { Button, Dialog } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { helpFor, helpOf, type HelpText, isDetail } from "./helpPages";
import { Needs } from "./Needs";
import type { PageGuide } from "./requirements";
import { TermText } from "./Term";
import { termName, termsIn, termText } from "./terms";
import { useRequirements } from "./useRequirements";
import "./intro.css";

const h = tr.guide.help;

interface Props {
  /** Adresten anlaşılmayan görünüm (ana sayfa: seçim kişinin tercihinde durur). */
  guide?: PageGuide;
  /** Başlıkta duran metin; içindeki terimler de pencerede açıklanır. */
  extra?: string;
}

export function PageHelp(props: Props) {
  return useInRouterContext() ? <HelpButton {...props} /> : null;
}

function HelpButton({ guide, extra }: Props) {
  const { pathname, search } = useLocation();
  const [open, setOpen] = useState(false);
  const help = guide ? helpOf(guide) : helpFor(pathname, search);
  if (!help) return null;
  return (
    <>
      <button type="button" className="pgh-btn" aria-haspopup="dialog" title={h.button} onClick={() => setOpen(true)}>
        <HelpCircle aria-hidden className="size-3.5" />
        <span>{h.button}</span>
      </button>
      <Dialog open={open} onClose={() => setOpen(false)} title={h.button} footer={<Button onClick={() => setOpen(false)}>{tr.common.close}</Button>}>
        {open && <HelpBody help={help} extra={extra} />}
      </Dialog>
    </>
  );
}

function HelpBody({ help, extra = "" }: { help: HelpText; extra?: string }) {
  // Eski veri aranmaz: burada sayfanın açılıp açılmayacağı değil, gerekenlerin durumu yazılır.
  const status = useRequirements(help.guide && { ...help.guide, evidence: undefined });
  const terms = termsIn([extra, help.what, ...help.gains, help.first]);
  return (
    <div className="pgh">
      <p className="pgh-what">{help.what}</p>
      {help.gains.length > 0 && <ul className="pgh-gains">{help.gains.map((x) => <li key={x}>{x}</li>)}</ul>}
      <section>
        <h2>{h.firstTitle}</h2>
        <p>{help.first}</p>
      </section>
      {status.needs.length > 0
        ? <Needs status={status} title={h.needsTitle} />
        : <section><h2>{h.needsTitle}</h2><p>{h.noNeeds}</p></section>}
      {terms.length > 0 && (
        <section>
          <h2>{h.termsTitle}</h2>
          <dl>{terms.map(({ key }) => <div key={key}><dt>{termName(key)}</dt><dd>{termText(key)}</dd></div>)}</dl>
        </section>
      )}
    </div>
  );
}

/** Ortak başlığın alt başlığı: terimleri açıklamalı. */
export function PageSubtitle({ text }: { text: string }) {
  return useInRouterContext() ? <Routed text={text} /> : text;
}
function Routed({ text }: { text: string }) {
  return isDetail(useLocation().pathname) ? text : <TermText text={text} />;
}
