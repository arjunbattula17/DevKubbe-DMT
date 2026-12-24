// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Terminaller: yapay zeka asistanlarını (Claude Code, Codex, Gemini…) ve kabukları DevKubbe'nin içinde çalıştırır.
 * Oturumlar yerel çekirdeğe bağlıdır (ConPTY); DevKubbe kapanınca hepsi sonlanır, pencere tepsiye gizlenince sürer.
 * Stiller `terminal-hud.css` (`trm-` öneki). Çekirdek: core/src/pcc/terminal.
 */
import { useQueryClient } from "@tanstack/react-query";
import { ArrowDownToLine, ClipboardPaste, Columns2, Command, Copy, Eraser, Minus, Plus, RotateCcw, Search, X } from "lucide-react";
import { type CSSProperties, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError } from "@/api/client";
import { useProjects } from "@/api/hooks";
import { HudBackdrop } from "@/components/HudBackdrop";
import { Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { PageHelp } from "@/features/onboarding/PageHelp";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { ConnectDialog, InstallDialog } from "./AgentDialogs";
import {
  terminalApi, type TerminalSession, type TerminalTool, useActivity, useTerminalEndpoint, useTerminalSessions, useTerminalTools,
} from "./api";
import { AgentRail, Eq, type FolderChoice, sessionState, Spark, ToolChip } from "./Launcher";
import { type StreamState, TerminalView, type TerminalHandle } from "./TerminalView";
import { Palette, type PaletteItem } from "./Palette";
import { TerminalNotice } from "./TerminalNotice";
import { VoiceButton } from "./VoiceButton";
import { toolStyle } from "./toolStyle";
import "./terminal-hud.css";
import { LOCALE, TIME_ZONE } from "@/i18n/lang";

const t = tr.terminal;

const FONT_KEY = "pcc.terminal.yazi";
const FOLDER_KEY = "pcc.terminal.klasor";
const FONT_MIN = 10;
const FONT_MAX = 24;

function readFont(): number {
  try {
    const v = Number(window.localStorage.getItem(FONT_KEY));
    if (Number.isFinite(v) && v >= FONT_MIN && v <= FONT_MAX) return v;
  } catch {
    /* depolama kapalı */
  }
  return 14;
}

function readFolder(): FolderChoice {
  try {
    const raw = window.localStorage.getItem(FOLDER_KEY);
    const v: unknown = raw ? JSON.parse(raw) : null;
    if (v && typeof v === "object") {
      const o = v as Record<string, unknown>;
      if (o.kind === "project" && typeof o.id === "number") return { kind: "project", id: o.id };
      if (o.kind === "path" && typeof o.path === "string") return { kind: "path", path: o.path };
    }
  } catch {
    /* bozuk kayıt */
  }
  return { kind: "home" };
}

function shortPath(p: string): string {
  const parts = p.split(/[\\/]/).filter(Boolean);
  return parts.length > 2 ? `…\\${parts.slice(-2).join("\\")}` : p;
}

function uptime(createdAt: string, now: number): string {
  const sec = Math.max(0, Math.floor((now - new Date(createdAt).getTime()) / 1000));
  if (Number.isNaN(sec)) return tr.common.dash;
  if (sec < 60) return `${sec} ${t.units.sec}`;
  const min = Math.floor(sec / 60);
  if (min < 60) return `${min} ${t.units.min}`;
  return `${Math.floor(min / 60)} ${t.units.hour} ${String(min % 60).padStart(2, "0")} ${t.units.min}`;
}

const accentVar = (s: Pick<TerminalSession, "tool" | "label" | "kind">) =>
  ({ "--trm-accent": toolStyle(s.tool, s.label, s.kind).accent }) as CSSProperties;

function rateText(bytesPerSec: number): string {
  if (bytesPerSec < 1024) return t.hud.rate(`${Math.round(bytesPerSec)} B`);
  return t.hud.rate(`${(bytesPerSec / 1024).toFixed(1)} KB`);
}

const RAIL_KEY = "pcc.terminal.liste-kapali";

const CLOCK = new Intl.DateTimeFormat(LOCALE, { timeZone: TIME_ZONE, hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });

/** Alt çubuktaki canlı saat (Türkiye saati); kendi durumunu tuttuğu için sayfayı her saniye yeniden çizdirmez. */
function LiveClock() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  return <span className="trm-clock" aria-hidden>{CLOCK.format(now)}</span>;
}

export function TerminalPage() {
  const ep = useTerminalEndpoint();
  const qc = useQueryClient();
  const tools = useTerminalTools(ep);
  const sessions = useTerminalSessions(ep);
  const projects = useProjects();

  const [leftId, setLeftId] = useState<string | null>(null);
  const [rightId, setRightId] = useState<string | null>(null);
  const [split, setSplit] = useState(false);
  const [side, setSide] = useState<"left" | "right">("left");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [fontSize, setFontSize] = useState(readFont);
  const [folder, setFolder] = useState<FolderChoice>(readFolder);
  const [installTool, setInstallTool] = useState<TerminalTool | null>(null);
  const [connectOpen, setConnectOpen] = useState(false);
  const [renaming, setRenaming] = useState<{ id: string; value: string } | null>(null);
  const [streams, setStreams] = useState<Record<string, StreamState>>({});
  const [exits, setExits] = useState<Record<string, number | null>>({});
  const [seen, setSeen] = useState<Record<string, number>>({});
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<{ current: number; total: number } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  // "Araç bağla" penceresinin kendi hatası: sayfanın oturum hatası pencerede, pencerenin hatası sayfada tekrarlanmaz.
  const [connectError, setConnectError] = useState<unknown>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [railCollapsed, setRailCollapsed] = useState(() => {
    try {
      return window.localStorage.getItem(RAIL_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [busy, setBusy] = useState(false);
  const autoExpanded = useRef(false);
  const [picking, setPicking] = useState(false);
  const [connectBusy, setConnectBusy] = useState(false);
  const handles = useRef(new Map<string, TerminalHandle>());
  const lastSize = useRef({ cols: 120, rows: 30 });
  const searchInput = useRef<HTMLInputElement>(null);
  const noteTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const list = useMemo(() => sessions.data ?? [], [sessions.data]);
  const toolList = useMemo(() => tools.data?.tools ?? [], [tools.data]);
  const toolById = useMemo(() => new Map(toolList.map((x) => [x.id, x])), [toolList]);
  // Odaktaki oturum: bölünmüşken odaklı taraf, değilken soldaki. Araç çubuğu, arama ve alt çubuk bunu izler.
  const activeId = split && side === "right" ? rightId : leftId;
  const active = list.find((s) => s.id === activeId) ?? null;
  const setActiveId = useCallback((id: string | null) => {
    if (split) {
      const other = side === "right" ? leftId : rightId;
      if (id !== null && id === other) {
        setSide(side === "right" ? "left" : "right"); // aynı oturum iki panelde olmaz: o panele geçilir
        return;
      }
    }
    if (split && side === "right") setRightId(id);
    else setLeftId(id);
  }, [split, side, leftId, rightId]);
  const visibleIds = useMemo(
    () => new Set([leftId, ...(split ? [rightId] : [])].filter((x): x is string => x !== null)),
    [leftId, rightId, split],
  );
  const running = list.filter((s) => s.state === "running").length;
  const working = list.filter((s) => s.state === "running" && s.busy).length;
  const activity = useActivity(list, sessions.dataUpdatedAt);
  const now = sessions.dataUpdatedAt || 0;

  const flash = useCallback((text: string) => {
    setNote(text);
    if (noteTimer.current) clearTimeout(noteTimer.current);
    noteTimer.current = setTimeout(() => setNote(null), 1600);
  }, []);
  useEffect(() => () => { if (noteTimer.current) clearTimeout(noteTimer.current); }, []);

  // İlk listede oturumu olan araçlar açık gelir.
  useEffect(() => {
    if (autoExpanded.current || !sessions.data) return;
    autoExpanded.current = true;
    const open: Record<string, boolean> = {};
    for (const x of sessions.data) open[x.tool] = true;
    setExpanded(open);
  }, [sessions.data]);

  useEffect(() => {
    try {
      window.localStorage.setItem(RAIL_KEY, railCollapsed ? "1" : "0");
    } catch {
      /* depolama kapalı */
    }
  }, [railCollapsed]);

  const refresh = useCallback(() => qc.invalidateQueries({ queryKey: ["terminal"] }), [qc]);

  // Etkin sekme listeden düştüyse (kapandı) sonuncuya geçilir; hiç seçili yokken ilk oturum seçilir.
  useEffect(() => {
    if (list.length === 0) {
      if (leftId !== null) setLeftId(null);
      if (rightId !== null) setRightId(null);
      return;
    }
    if (!list.some((s) => s.id === leftId)) {
      setLeftId(list.find((s) => s.id !== rightId)?.id ?? list[list.length - 1]?.id ?? null);
    }
    if (rightId !== null && !list.some((s) => s.id === rightId)) setRightId(null);
  }, [list, leftId, rightId]);

  const toggleSplit = useCallback(() => {
    if (split) {
      setSplit(false);
      setSide("left");
      return;
    }
    // Açılırken sağ panele sol dışındaki ilk oturum konur (yoksa boş kalır, sıradaki seçim oraya gider).
    setRightId(list.find((s) => s.id !== leftId)?.id ?? null);
    setSide("right");
    setSplit(true);
  }, [split, list, leftId]);

  // "Görüldü" işareti: etkin sekmenin çıktısı okunmuş sayılır; yeni oturumlar okunmamış başlamaz.
  useEffect(() => {
    setSeen((prev) => {
      let changed = false;
      const next = { ...prev };
      for (const s of list) {
        if (s.id === activeId || next[s.id] === undefined) {
          if (next[s.id] !== s.bytes) {
            next[s.id] = s.bytes;
            changed = true;
          }
        }
      }
      return changed ? next : prev;
    });
  }, [list, activeId]);

  useEffect(() => {
    try {
      window.localStorage.setItem(FONT_KEY, String(fontSize));
      window.localStorage.setItem(FOLDER_KEY, JSON.stringify(folder));
    } catch {
      /* depolama kapalı */
    }
  }, [fontSize, folder]);

  // Seçili proje artık listede yoksa ya da klasörü kalmadıysa kullanıcı klasörüne dönülür.
  useEffect(() => {
    if (folder.kind !== "project" || !projects.data) return;
    const p = projects.data.find((x) => x.id === folder.id);
    if (!p || !(p.local_repo_path || p.repo_path)) setFolder({ kind: "home" });
  }, [folder, projects.data]);

  const open = useCallback(async (tool: TerminalTool) => {
    if (!ep) return;
    setBusy(true);
    setActionError(null);
    try {
      const s = await terminalApi.open(ep, {
        tool: tool.id,
        project_id: folder.kind === "project" ? folder.id : null,
        cwd: folder.kind === "path" ? folder.path : null,
        cols: lastSize.current.cols,
        rows: lastSize.current.rows,
      });
      await refresh();
      setActiveId(s.id);
      setExpanded((p) => ({ ...p, [tool.id]: true }));
    } catch (e) {
      setActionError(e);
    } finally {
      setBusy(false);
    }
  }, [ep, folder, refresh, setActiveId]);

  const closeSession = useCallback(async (s: TerminalSession) => {
    if (!ep) return;
    if (s.state === "running" && !window.confirm(t.tabs.closeConfirm(s.title))) return;
    setActionError(null);
    try {
      await terminalApi.close(ep, s.id);
      await refresh();
    } catch (e) {
      setActionError(e);
    }
  }, [ep, refresh]);

  const restartSession = useCallback(async (s: TerminalSession) => {
    if (!ep) return;
    setActionError(null);
    try {
      const n = await terminalApi.restart(ep, s.id);
      await refresh();
      setActiveId(n.id);
    } catch (e) {
      setActionError(e);
    }
  }, [ep, refresh, setActiveId]);

  const commitRename = useCallback(async () => {
    if (!ep || !renaming) return;
    const { id, value } = renaming;
    setRenaming(null);
    const title = value.trim();
    if (!title || title === list.find((s) => s.id === id)?.title) return;
    try {
      await terminalApi.rename(ep, id, title);
      await refresh();
    } catch (e) {
      setActionError(e);
    }
  }, [ep, renaming, list, refresh]);

  const pickFolder = useCallback(async () => {
    if (!ep) return;
    setPicking(true);
    setActionError(null);
    try {
      const r = await terminalApi.pickFolder(ep);
      if (r.path) setFolder({ kind: "path", path: r.path });
    } catch (e) {
      setActionError(e);
    } finally {
      setPicking(false);
    }
  }, [ep]);

  const addAgent = useCallback(async (label: string, command: string): Promise<boolean> => {
    if (!ep) return false;
    setConnectBusy(true);
    setConnectError(null);
    try {
      await terminalApi.addAgent(ep, label, command);
      await refresh();
      return true;
    } catch (e) {
      setConnectError(e);
      return false;
    } finally {
      setConnectBusy(false);
    }
  }, [ep, refresh]);

  const removeAgent = useCallback(async (tool: TerminalTool) => {
    if (!ep) return;
    setConnectError(null);
    try {
      await terminalApi.removeAgent(ep, tool.label);
      await refresh();
    } catch (e) {
      setConnectError(e);
    }
  }, [ep, refresh]);

  const handle = (id: string | null) => (id ? handles.current.get(id) : undefined);
  const activeHandle = () => handle(activeId);

  const doSearch = (direction: "next" | "prev") => {
    const h = activeHandle();
    if (!h || !query) return;
    if (!h.find(query, direction)) setFound({ current: 0, total: 0 });
  };

  const openSearch = useCallback(() => {
    setSearchOpen(true);
    requestAnimationFrame(() => searchInput.current?.select());
  }, []);
  const closeSearch = () => {
    setSearchOpen(false);
    setFound(null);
    activeHandle()?.clearFind();
    activeHandle()?.focus();
  };

  // Sekmeler arası: Ctrl+Tab / Ctrl+Shift+Tab (sayfa açıkken).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!e.ctrlKey || e.key !== "Tab" || list.length < 2) return;
      e.preventDefault();
      const i = list.findIndex((s) => s.id === activeId);
      const n = (i + (e.shiftKey ? -1 : 1) + list.length) % list.length;
      setActiveId(list[n]?.id ?? null);
    };
    const onPalette = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "p") {
        e.preventDefault();
        setPaletteOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("keydown", onPalette);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keydown", onPalette);
    };
  }, [list, activeId, setActiveId]);

  const paletteItems = (): PaletteItem[] => {
    const items: PaletteItem[] = [];
    for (const s of list) {
      const tool = toolById.get(s.tool) ?? { id: s.tool, label: s.label, kind: s.kind };
      items.push({
        id: `s:${s.id}`, group: t.palette.sessions, label: s.title, lead: <ToolChip tool={tool} size="sm" />,
        hint: `${s.state === "exited" ? t.bar.done : s.busy ? t.bar.working : t.bar.idle} · ${s.project_name ?? shortPath(s.cwd)}`,
        run: () => setActiveId(s.id),
      });
    }
    const where = folder.kind === "project" ? (projects.data?.find((p) => p.id === folder.id)?.name ?? "")
      : folder.kind === "path" ? shortPath(folder.path) : t.launcher.home;
    for (const tool of toolList.filter((x) => x.available)) {
      items.push({ id: `t:${tool.id}`, group: t.palette.newGroup, label: t.palette.open(tool.label), lead: <ToolChip tool={tool} size="sm" />,
        hint: where, run: () => void open(tool) });
    }
    const act = (id: string, label: string, lead: React.ReactNode, run: () => void) =>
      items.push({ id: `a:${id}`, group: t.palette.actions, label, lead, run });
    act("split", split ? t.palette.splitOff : t.palette.splitOn, <Columns2 className="size-4" />, toggleSplit);
    act("rail", railCollapsed ? t.rail.expand : t.rail.collapse, null, () => setRailCollapsed((v) => !v));
    act("search", t.bar.searchHint, <Search className="size-4" />, openSearch);
    act("clear", t.bar.clearHint, <Eraser className="size-4" />, () => activeHandle()?.clear());
    act("bigger", t.bar.larger, <Plus className="size-4" />, () => setFontSize((v) => Math.min(FONT_MAX, v + 1)));
    act("smaller", t.bar.smaller, <Minus className="size-4" />, () => setFontSize((v) => Math.max(FONT_MIN, v - 1)));
    return items;
  };

  if (!ep) {
    return (
      <div className="hud-page dark trm-page">
        <HudBackdrop />
        <h1 className="sr-only">{t.title}</h1>
        <section className="hud-panel trm-notice">
          <EmptyState title={t.unsupported.title} hint={t.unsupported.hint} />
          <PageHelp />
        </section>
      </div>
    );
  }

  const unreadOf = (s: TerminalSession) => s.id !== activeId && s.bytes > (seen[s.id] ?? s.bytes);
  const stream = activeId ? streams[activeId] : undefined;
  const activeState = active ? sessionState(active) : null;
  const exitCode = active ? (exits[active.id] ?? active.exit_code) : null;

  return (
    <div className="hud-page dark trm-page">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      <TerminalNotice />
      <h1 className="sr-only">{t.title}</h1>
      <header className="hud-panel hud-page-top trm-top" data-working={working > 0 ? "1" : "0"}>
        <div className="hud-brand" title={t.subtitle}>
          <span className="hud-glyph" aria-hidden>{tr.hud.glyph}</span>
          <span>{t.hud.brand}</span>
          <em>{t.hud.brandSub}</em>
        </div>
        <PageHelp extra={t.subtitle} />
        <div className="trm-telemetry">
          <div className="trm-wave" aria-hidden title={t.hud.waveHint}>
            <Spark values={activity.total} busy={working > 0} width={150} height={26} />
          </div>
          <div className="hud-status">
            <span className="hud-pill hud-mono" data-tone={working > 0 ? "warn" : undefined}><Eq on={working > 0} />{t.hud.working(working)}</span>
            <span className="hud-pill hud-mono" data-tone={running > 0 ? "ok" : undefined}><i aria-hidden className="hud-dot" />{t.hud.running(running)}</span>
            <span className="hud-pill hud-mono" title={t.hud.rateHint}>{rateText(activity.rate)}</span>
            <span className="hud-pill hud-mono" title={t.hud.boundHint}>{t.hud.bound}</span>
            <button type="button" className="trm-cmd hud-mono" onClick={() => setPaletteOpen(true)} title={t.palette.title}>
              <Command className="size-3.5" aria-hidden />{t.palette.button}<kbd className="trm-kbd">{t.palette.keys.open}</kbd>
            </button>
          </div>
        </div>
      </header>
      <ErrorNote error={tools.error ?? actionError ?? sessions.error} />

      <div className="trm-main" data-collapsed={railCollapsed ? "1" : "0"}>
        {!tools.data ? (
          <section className="hud-panel trm-rail"><Spinner /></section>
        ) : (
          <AgentRail
            tools={toolList}
            sessions={list}
            history={activity.per}
            activeId={activeId}
            expanded={expanded}
            unread={unreadOf}
            onToggle={(id) => setExpanded((p) => ({ ...p, [id]: !p[id] }))}
            onOpen={(tool) => void open(tool)}
            onSelect={setActiveId}
            onClose={(x) => void closeSession(x)}
            onInstall={setInstallTool}
            onConnect={() => { setConnectError(null); setConnectOpen(true); }}
            projects={projects.data ?? []}
            folder={folder}
            onFolder={setFolder}
            onPick={() => void pickFolder()}
            picking={picking}
            busy={busy}
            collapsed={railCollapsed}
            onCollapse={() => setRailCollapsed((v) => !v)}
          />
        )}

      <section className="hud-panel trm-workspace" aria-label={t.workspace} data-busy={activeState === "busy" ? "1" : "0"} data-state={activeState ?? "none"}
          style={active ? accentVar(active) : undefined}>
        <div className="trm-tabs" role="tablist" aria-label={t.tabs.label}>
          {list.map((s) => {
            const tool = toolById.get(s.tool) ?? { id: s.tool, label: s.label, kind: s.kind };
            const unread = s.id !== activeId && s.bytes > (seen[s.id] ?? s.bytes);
            const state = s.state === "exited" ? "exited" : s.busy ? "busy" : "idle";
            return (
              <div key={s.id} role="presentation" className="trm-tab-wrap" data-active={s.id === activeId ? "1" : "0"} data-shown={visibleIds.has(s.id) ? "1" : "0"} style={accentVar(s)}>
                <div role="tab" tabIndex={0} aria-selected={s.id === activeId} className="trm-tab" data-state={state} data-unread={unread ? "1" : "0"}
                  title={`${s.label} — ${s.cwd}`} onClick={() => setActiveId(s.id)}
                  onKeyDown={(e) => {
                    if (e.target !== e.currentTarget) return;
                    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setActiveId(s.id); }
                    if (e.key === "F2") setRenaming({ id: s.id, value: s.title });
                  }}
                  onAuxClick={(e) => { if (e.button === 1) void closeSession(s); }}
                  onDoubleClick={() => setRenaming({ id: s.id, value: s.title })}>
                  <ToolChip tool={tool} size="sm" />
                  {renaming?.id === s.id ? (
                    <input className="trm-rename" autoFocus value={renaming.value} maxLength={60} aria-label={t.tabs.rename}
                      onChange={(e) => setRenaming({ id: s.id, value: e.target.value })}
                      onClick={(e) => e.stopPropagation()}
                      onBlur={() => void commitRename()}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void commitRename();
                        if (e.key === "Escape") setRenaming(null);
                        e.stopPropagation();
                      }} />
                  ) : (
                    <span className="trm-tab-title">{s.title}</span>
                  )}
                  {s.project_name && <span className="trm-tab-project hud-mono">{s.project_name}</span>}
                  {state === "busy" ? <Eq on /> : <i className="trm-tab-dot" aria-hidden title={t.tabs.state[state]} />}
                </div>
                <button type="button" className="trm-tab-close" aria-label={t.tabs.close(s.title)} onClick={() => void closeSession(s)}>
                  <X className="size-3" aria-hidden />
                </button>
              </div>
            );
          })}
          {list.length === 0 && <span className="trm-tabs-empty hud-mono">{t.tabs.none}</span>}
        </div>

        {active && (
          <div className="trm-bar">
            <div className="trm-bar-info">
              <span className="trm-bar-meta hud-mono" title={active.command}>{active.label}</span>
              <span className="trm-bar-meta hud-mono">{t.bar.tty(active.id.slice(0, 6))}</span>
              <span className="trm-bar-meta hud-mono">{t.bar.uptime(uptime(active.created_at, Math.max(now, Date.parse(active.created_at))))}</span>
            </div>
            <div className="trm-bar-actions">
              {note && <span className="trm-note hud-mono" role="status">{note}</span>}
              <Button size="sm" variant="ghost" icon={<Search className="size-3.5" />} aria-label={t.bar.search} title={t.bar.searchHint} onClick={openSearch} />
              <Button size="sm" variant="ghost" icon={<Copy className="size-3.5" />} aria-label={t.bar.copy} title={t.bar.copy}
                onClick={() => void activeHandle()?.copy().then((ok) => flash(ok ? t.bar.copied : t.bar.nothingSelected))} />
              <Button size="sm" variant="ghost" icon={<ClipboardPaste className="size-3.5" />} aria-label={t.bar.paste} title={t.bar.paste}
                disabled={active.state !== "running"}
                onClick={() => void activeHandle()?.paste().then(() => activeHandle()?.focus()).catch(() => flash(t.bar.pasteDenied))} />
              <Button size="sm" variant="ghost" icon={<ArrowDownToLine className="size-3.5" />} aria-label={t.bar.bottom} title={t.bar.bottom}
                onClick={() => activeHandle()?.scrollToBottom()} />
              <Button size="sm" variant="ghost" icon={<Eraser className="size-3.5" />} aria-label={t.bar.clear} title={t.bar.clearHint}
                onClick={() => activeHandle()?.clear()} />
              <span className="trm-sep" aria-hidden />
              <Button size="sm" variant={split ? "secondary" : "ghost"} icon={<Columns2 className="size-3.5" />} aria-label={t.bar.split}
                aria-pressed={split} title={t.bar.splitHint} onClick={toggleSplit} />
              <Button size="sm" variant="ghost" icon={<Minus className="size-3.5" />} aria-label={t.bar.smaller} disabled={fontSize <= FONT_MIN}
                onClick={() => setFontSize((v) => Math.max(FONT_MIN, v - 1))} />
              <span className="trm-font hud-mono" title={t.bar.fontSize}>{fontSize}</span>
              <Button size="sm" variant="ghost" icon={<Plus className="size-3.5" />} aria-label={t.bar.larger} disabled={fontSize >= FONT_MAX}
                onClick={() => setFontSize((v) => Math.min(FONT_MAX, v + 1))} />
            </div>
          </div>
        )}

        {searchOpen && active && (
          <div className="trm-search" role="search">
            <Search className="size-3.5" aria-hidden />
            <input ref={searchInput} className="trm-search-input" autoFocus value={query} placeholder={t.search.placeholder} aria-label={t.search.placeholder}
              onChange={(e) => {
                setQuery(e.target.value);
                setFound(null);
                if (e.target.value) activeHandle()?.find(e.target.value, "next");
                else activeHandle()?.clearFind();
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") doSearch(e.shiftKey ? "prev" : "next");
                if (e.key === "Escape") closeSearch();
              }} />
            <span className="trm-search-count hud-mono">
              {query ? (found && found.total === 0 ? t.search.none : found ? t.search.count(found.current, found.total) : "") : ""}
            </span>
            <Button size="sm" variant="ghost" onClick={() => doSearch("prev")}>{t.search.prev}</Button>
            <Button size="sm" variant="ghost" onClick={() => doSearch("next")}>{t.search.next}</Button>
            <Button size="sm" variant="ghost" icon={<X className="size-3.5" />} aria-label={t.search.close} onClick={closeSearch} />
          </div>
        )}

        <div className="trm-stage" data-split={split ? "1" : "0"}>
          {list.length === 0 && (
            <div className="trm-empty">
              <div className="trm-orbit" aria-hidden><i /><i /><i /><b>{tr.hud.glyph}</b></div>
              <EmptyState title={t.empty.title} hint={t.empty.hint} />
            </div>
          )}
          {list.map((s) => (
            <div key={s.id} className="trm-pane" data-slot={s.id === leftId ? "left" : "right"} data-focused={s.id === activeId ? "1" : "0"}
              role="tabpanel" aria-label={s.title} hidden={!visibleIds.has(s.id)} style={accentVar(s)}
              onMouseDownCapture={() => { if (split) setSide(s.id === leftId ? "left" : "right"); }}>
              <div className="trm-win" data-kind={s.kind} data-state={sessionState(s)}>
                <div className="trm-win-head">
                  <ToolChip tool={toolById.get(s.tool) ?? { id: s.tool, label: s.label, kind: s.kind }} size="sm" />
                  <span className="trm-win-kind hud-mono">{t.win[s.kind] ?? t.win.prompt}</span>
                  <span className="trm-win-title">{s.title}</span>
                  <span className="trm-win-path hud-mono" title={s.cwd}>{s.project_name ?? shortPath(s.cwd)}</span>
                  <span className="trm-win-state hud-mono" data-state={sessionState(s)}>
                    <Eq on={sessionState(s) === "busy"} />{sessionState(s) === "busy" ? t.bar.working : sessionState(s) === "exited" ? t.bar.done : t.bar.idle}
                  </span>
                </div>
                <div className="trm-win-body">
              <TerminalView
                ref={(h) => {
                  if (h) handles.current.set(s.id, h);
                  else handles.current.delete(s.id);
                }}
                ep={ep}
                sessionId={s.id}
                active={visibleIds.has(s.id)}
                focused={s.id === activeId}
                accent={toolStyle(s.tool, s.label, s.kind).accent}
                fx={s.kind !== "shell"}
                onPaletteKey={() => setPaletteOpen(true)}
                fontSize={fontSize}
                running={s.state === "running"}
                onStream={(state) => setStreams((p) => (p[s.id] === state ? p : { ...p, [s.id]: state }))}
                onExit={(code) => { setExits((p) => ({ ...p, [s.id]: code })); void refresh(); }}
                onSize={(cols, rows) => { lastSize.current = { cols, rows }; }}
                onSearchKey={openSearch}
                onSearchResults={(current, total) => setFound({ current, total })}
                onError={(e) => { if (!(e instanceof ApiError && e.status === 400)) setActionError(e); }}
              />
              {s.kind !== "shell" && s.state === "running" && (
                <VoiceButton ep={ep} onNote={flash} onText={(text) => handles.current.get(s.id)?.insert(text)} />
              )}
                </div>
              </div>
            </div>
          ))}
          {split && rightId === null && list.length > 0 && (
            <div className="trm-pane-empty hud-mono" onMouseDown={() => setSide("right")}>{t.bar.splitEmpty}</div>
          )}
          {active?.state === "exited" && (
            <div className="trm-exited" role="status">
              <span>{exitCode === null || exitCode === undefined ? t.exited.noCode : t.exited.code(exitCode)}</span>
              <Button size="sm" variant="primary" icon={<RotateCcw className="size-3.5" />} onClick={() => void restartSession(active)}>{t.exited.restart}</Button>
              <Button size="sm" variant="ghost" onClick={() => void closeSession(active)}>{t.exited.remove}</Button>
            </div>
          )}
        </div>

        <footer className="trm-foot hud-mono">
          {active ? (
            <>
              <span className="trm-foot-state" data-state={active.state === "exited" ? "exited" : (stream ?? "connecting")}>
                {active.state === "exited" ? t.foot.exited : t.foot.stream[stream ?? "connecting"]}
              </span>
              <span title={active.command}>{active.command}</span>
              <span>{t.foot.size(active.cols, active.rows)}</span>
              <span className="trm-foot-bound">{t.foot.bound}</span>
              <LiveClock />
            </>
          ) : (
            <span>{t.foot.idle}</span>
          )}
        </footer>
      </section>
      </div>

      <Palette open={paletteOpen} onClose={() => { setPaletteOpen(false); activeHandle()?.focus(); }} getItems={paletteItems} />
      <InstallDialog tool={installTool} onClose={() => setInstallTool(null)} />
      <ConnectDialog open={connectOpen} onClose={() => setConnectOpen(false)} custom={toolList.filter((x) => x.kind === "custom")}
        busy={connectBusy} error={connectError} onAdd={addAgent} onRemove={(x) => void removeAgent(x)} />
      <span className={cn("sr-only")} aria-live="polite">{note}</span>
    </div>
  );
}
