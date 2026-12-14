// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Terminal ajan listesi (sol sütun): yapay zeka araçları ve kabuklar liste halinde; bir satıra basınca o aracın açık
 * oturumları açılır, "+" yeni oturum başlatır. Çalışan oturumlar canlı etkinlik grafiği ve akan çubuklarla gösterilir
 * (yalnız ölçülmüş çıktıdan: çıktı üretmeyen oturum "boşta"dır). Kurulu olmayan araç soluktur, kurulum önerisi açar. */
import { ChevronDown, ChevronRight, FolderOpen, PanelLeftClose, PanelLeftOpen, Plug, Plus, X } from "lucide-react";
import { type CSSProperties, type ReactNode } from "react";
import type { Project } from "@/api/types";
import { Button, Select } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import type { TerminalSession, TerminalTool } from "./api";
import { toolStyle } from "./toolStyle";

const t = tr.terminal;

export type FolderChoice = { kind: "home" } | { kind: "project"; id: number } | { kind: "path"; path: string };

export function ToolChip({ tool, size = "md" }: { tool: Pick<TerminalTool, "id" | "label" | "kind">; size?: "sm" | "md" }) {
  const s = toolStyle(tool.id, tool.label, tool.kind);
  return (
    <span className={cn("trm-chip", size === "sm" && "trm-chip-sm")} style={{ "--trm-accent": s.accent } as CSSProperties} aria-hidden>
      {s.mono}
    </span>
  );
}

/** Akan çubuklar: `on` iken ses ekolayzırı gibi oynar, değilken alçak ve durgundur. */
export function Eq({ on }: { on: boolean }) {
  return (
    <span className="trm-eq" data-on={on ? "1" : "0"} aria-hidden>
      <i /><i /><i /><i />
    </span>
  );
}

/** Son örneklerin çıktı hızı (bayt/örnek) — küçük alan grafiği. */
export function Spark({ values, busy, width = 64, height = 18 }: { values: number[]; busy: boolean; width?: number; height?: number }) {
  const n = values.length;
  const max = Math.max(...values, 1);
  const step = n > 1 ? width / (n - 1) : width;
  // Karekök ölçek: büyük patlama küçük çıktıyı yok etmesin.
  const pts = values.map((v, i) => `${(i * step).toFixed(1)},${(height - 1 - Math.sqrt(v / max) * (height - 3)).toFixed(1)}`);
  const line = pts.join(" ");
  return (
    <svg className="trm-spark" data-busy={busy ? "1" : "0"} width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden>
      {n > 1 && <polygon points={`0,${height} ${line} ${width},${height}`} className="trm-spark-fill" />}
      {n > 1 && <polyline points={line} className="trm-spark-line" fill="none" />}
    </svg>
  );
}

export function sessionState(s: TerminalSession): "busy" | "idle" | "exited" {
  return s.state === "exited" ? "exited" : s.busy ? "busy" : "idle";
}

interface RailProps {
  tools: TerminalTool[];
  sessions: TerminalSession[];
  history: Record<string, number[]>;
  activeId: string | null;
  expanded: Record<string, boolean>;
  unread: (s: TerminalSession) => boolean;
  onToggle: (toolId: string) => void;
  onOpen: (tool: TerminalTool) => void;
  onSelect: (id: string) => void;
  onClose: (s: TerminalSession) => void;
  onInstall: (tool: TerminalTool) => void;
  onConnect: () => void;
  projects: Project[];
  folder: FolderChoice;
  onFolder: (f: FolderChoice) => void;
  onPick: () => void;
  picking: boolean;
  busy: boolean;
  collapsed: boolean;
  onCollapse: () => void;
}

function AgentRow({ tool, index, ...p }: { tool: TerminalTool; index: number } & RailProps) {
  const mine = p.sessions.filter((s) => s.tool === tool.id);
  const live = mine.filter((s) => s.state === "running");
  const working = live.filter((s) => s.busy).length;
  const isOpen = Boolean(p.expanded[tool.id]) && tool.available;
  const style = toolStyle(tool.id, tool.label, tool.kind);
  return (
    <div className="trm-agent" data-open={isOpen ? "1" : "0"} data-busy={working > 0 ? "1" : "0"} data-available={tool.available ? "1" : "0"}
      style={{ "--trm-accent": style.accent, "--i": index } as CSSProperties}>
      <div className="trm-agent-head">
        <button type="button" className="trm-agent-row" aria-expanded={tool.available ? isOpen : undefined}
          title={tool.available ? (tool.path ?? tool.description) : t.launcher.notInstalledHint(tool.label)}
          onClick={() => (tool.available ? p.onToggle(tool.id) : p.onInstall(tool))}>
          <ToolChip tool={tool} />
          <span className="trm-agent-text">
            <span className="trm-agent-name">{tool.label}</span>
            <span className="trm-agent-meta hud-mono">
              {!tool.available ? t.launcher.missing : working > 0 ? t.rail.working(working) : live.length > 0 ? t.rail.sessions(live.length) : t.rail.ready}
            </span>
          </span>
          {tool.available && <Eq on={working > 0} />}
          {tool.available && (isOpen ? <ChevronDown className="trm-agent-caret size-3.5" aria-hidden /> : <ChevronRight className="trm-agent-caret size-3.5" aria-hidden />)}
        </button>
        {tool.available && (
          <button type="button" className="trm-agent-new" aria-label={t.launcher.open(tool.label)} title={t.launcher.open(tool.label)}
            disabled={p.busy} onClick={() => p.onOpen(tool)}>
            <Plus className="size-4" aria-hidden />
          </button>
        )}
      </div>
      {isOpen && (
        <ul className="trm-sessions">
          {mine.map((s) => {
            const state = sessionState(s);
            return (
              <li key={s.id} className="trm-sess-wrap">
                <button type="button" className="trm-sess" data-active={s.id === p.activeId ? "1" : "0"} data-state={state}
                  data-unread={p.unread(s) ? "1" : "0"} onClick={() => p.onSelect(s.id)} title={`${s.cwd}`}>
                  <i className="trm-sess-dot" aria-hidden />
                  <span className="trm-sess-title">{s.title}</span>
                  {s.project_name && <span className="trm-sess-project hud-mono">{s.project_name}</span>}
                  <Spark values={p.history[s.id] ?? []} busy={state === "busy"} width={44} height={14} />
                </button>
                <button type="button" className="trm-sess-close" aria-label={t.tabs.close(s.title)} onClick={() => p.onClose(s)}>
                  <X className="size-3" aria-hidden />
                </button>
              </li>
            );
          })}
          {mine.length === 0 && <li className="trm-sess-none hud-mono">{t.rail.none}</li>}
          <li>
            <button type="button" className="trm-sess-new hud-mono" disabled={p.busy} onClick={() => p.onOpen(tool)}>
              <Plus className="size-3" aria-hidden />{t.rail.newSession}
            </button>
          </li>
        </ul>
      )}
    </div>
  );
}

export function AgentRail(p: RailProps & { children?: ReactNode }) {
  const ai = p.tools.filter((x) => x.kind === "ai" || x.kind === "custom");
  const shells = p.tools.filter((x) => x.kind === "shell");
  const withFolder = p.projects.filter((x) => x.local_repo_path || x.repo_path);
  const folderValue = p.folder.kind === "project" ? `p:${p.folder.id}` : p.folder.kind === "path" ? "path" : "home";
  const installed = ai.filter((x) => x.available).length;
  return (
    <aside className="hud-panel trm-rail" data-collapsed={p.collapsed ? "1" : "0"} aria-label={t.rail.label}>
      <header className="trm-rail-head">
        <span className="trm-rail-title hud-mono">{t.rail.title}</span>
        <span className="trm-rail-count hud-mono" title={t.rail.installedHint}>{installed}/{ai.length}</span>
        <button type="button" className="trm-rail-toggle" aria-label={p.collapsed ? t.rail.expand : t.rail.collapse} title={p.collapsed ? t.rail.expand : t.rail.collapse}
          onClick={p.onCollapse}>
          {p.collapsed ? <PanelLeftOpen className="size-4" aria-hidden /> : <PanelLeftClose className="size-4" aria-hidden />}
        </button>
      </header>
      <div className="trm-rail-scroll">
        <div className="trm-rail-group hud-mono">{t.rail.ai}</div>
        {ai.map((tool, i) => <AgentRow key={tool.id} tool={tool} index={i} {...p} />)}
        <button type="button" className="trm-connect" onClick={p.onConnect} title={t.launcher.connectHint}>
          <Plug className="size-4" aria-hidden />
          <span className="trm-connect-text">{t.launcher.connect}</span>
        </button>
        <div className="trm-rail-group hud-mono">{t.rail.shells}</div>
        {shells.map((tool, i) => <AgentRow key={tool.id} tool={tool} index={ai.length + i} {...p} />)}
      </div>
      <footer className="trm-rail-foot">
        <span className="trm-rail-group hud-mono">{t.launcher.folder}</span>
        <Select className="trm-select" aria-label={t.launcher.folder} value={folderValue}
          onChange={(e) => {
            const v = e.target.value;
            if (v === "home") p.onFolder({ kind: "home" });
            else if (v.startsWith("p:")) p.onFolder({ kind: "project", id: Number(v.slice(2)) });
          }}>
          <option value="home">{t.launcher.home}</option>
          {p.folder.kind === "path" && <option value="path">{p.folder.path}</option>}
          {withFolder.length > 0 && (
            <optgroup label={t.launcher.projects}>
              {withFolder.map((x) => <option key={x.id} value={`p:${x.id}`}>{x.name}</option>)}
            </optgroup>
          )}
        </Select>
        <Button size="sm" variant="ghost" className="trm-pick" icon={<FolderOpen className="size-3.5" />} busy={p.picking} onClick={p.onPick}>{t.launcher.pick}</Button>
        <span className="trm-folder-hint">{t.launcher.folderHint}</span>
      </footer>
    </aside>
  );
}
