// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum sohbetinin gömülü terminali. Yalnız `lazy()` ile yüklenir: xterm ana pakete ve Kurulum parçasına girmez.
 * Çıktıdaki adresler tıklanmaz (`links={false}`): burada yazan metin yardımcınındır. */
import type { CSSProperties } from "react";
import type { SetupAssistantSession } from "@/api/types";
import type { CoreEndpoint } from "@/bridge/shell";
import { TerminalView } from "@/features/terminal/TerminalView";
import { toolStyle } from "@/features/terminal/toolStyle";
import "@/features/terminal/terminal-hud.css";
import { tr } from "@/i18n/tr";

const a = tr.setup.assistant;
const none = () => undefined;

export default function AssistantTerminal({ ep, session, focused, onEnded, onLeave, onError }: {
  ep: CoreEndpoint;
  session: SetupAssistantSession;
  /** Yalnız bu ziyarette başlatılan sohbette: açık sohbete dönünce odak sayfanın başında kalır. */
  focused: boolean;
  onEnded: () => void;
  onLeave: () => void;
  onError: (e: unknown) => void;
}) {
  const accent = toolStyle(session.tool, session.label, "ai").accent;
  const running = session.state === "running";
  return (
    <div className="trm-win" data-kind="ai" data-state={running ? "idle" : "exited"} role="group" aria-label={a.chat.terminal(session.label)}
      style={{ "--trm-accent": accent, height: "clamp(320px, 50vh, 560px)" } as CSSProperties}>
      <div className="trm-win-head">
        <span className="trm-win-title">{session.label}</span>
        <span className="trm-win-state hud-mono" data-state={running ? "idle" : "exited"}>{running ? a.chat.running : a.chat.ended}</span>
      </div>
      <div className="trm-win-body">
        <TerminalView ep={ep} sessionId={session.id} active fontSize={14} running={running} focused={focused} accent={accent} fx={false}
          links={false} onPaletteKey={onLeave} onStream={(s) => { if (s === "gone") onEnded(); }} onExit={onEnded} onSize={none}
          onSearchKey={none} onSearchResults={none} onError={onError} />
      </div>
    </div>
  );
}
