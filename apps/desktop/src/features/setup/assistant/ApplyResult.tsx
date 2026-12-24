// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Uygulama sonucu, proje proje. Başarısız olanın nedeni kendi satırında yazar; diğerleri eklenmiş kalır. */
import { type ReactNode, useEffect, useRef } from "react";
import { Link } from "react-router";
import type { SetupApplyRow } from "@/api/types";
import { Badge, Button, Card, type Tone } from "@/components/ui";
import { tr } from "@/i18n/tr";
import type { Applied } from "./api";

const r = tr.setup.assistant.result;
const TONE: Record<SetupApplyRow["state"], Tone> = { created: "ok", exists: "neutral", failed: "bad" };
const PLAIN = "whitespace-pre-wrap [overflow-wrap:anywhere]";

export function ApplyResult({ result, onHome, onBack, onAgain, chat }: {
  result: Applied;
  onHome: () => void;
  onBack: () => void;
  onAgain: () => void;
  /** Sohbet sürüyorsa bitirme düğmesi. */
  chat?: ReactNode;
}) {
  const title = useRef<HTMLSpanElement>(null);
  useEffect(() => title.current?.focus(), []);
  const { counts } = result;
  return (
    <Card title={<span ref={title} tabIndex={-1} className="outline-none">{counts.failed ? r.titlePartial : r.title}</span>}>
      <div className="space-y-4">
        <p role="status" className="text-sm">{r.summary(counts.created, counts.exists, counts.failed, counts.crawls)}</p>
        {result.results.length > 0 && (
          <ul className="divide-y divide-line rounded-lg border border-line">
            {result.results.map((x, i) => (
              <li key={`${i}-${x.name}`} className="space-y-1 px-3 py-2 text-sm">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <Badge tone={TONE[x.state]}>{r.state[x.state]}</Badge>
                  {x.project_id === null ? <span className={`font-medium ${PLAIN}`}>{x.name}</span>
                    : <Link className={`font-medium underline underline-offset-2 ${PLAIN}`} to={`/projeler/${x.project_id}`}>{x.name}</Link>}
                  {x.domain && <span className={`text-muted ${PLAIN}`}>{x.domain}</span>}
                </div>
                {x.crawl_started && <p className="text-xs">{r.crawlStarted}</p>}
                {x.error_tr && <p className={`text-bad ${PLAIN}`}>{x.error_tr}</p>}
                {x.notes_tr.map((n, j) => <p key={`${j}-${n}`} className={`text-xs text-muted ${PLAIN}`}>{n}</p>)}
              </li>
            ))}
          </ul>
        )}
        {result.purposes.length > 0 && (
          <p className="text-sm">
            {r.purposes(result.purposes.map((x) => tr.welcome.purposes[x]).join(", "))}
            {result.menuKept && <>{` ${r.menuKept} `}<Link className="underline underline-offset-2" to="/ayarlar/menu">{r.menuLink}</Link></>}
          </p>
        )}
        <p className="text-sm text-muted">{r.next}</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={onHome}>{r.home}</Button>
          {counts.failed > 0 && <Button onClick={onBack}>{r.back}</Button>}
          <Button variant="ghost" onClick={onAgain}>{r.again}</Button>
        </div>
        {chat}
      </div>
    </Card>
  );
}
