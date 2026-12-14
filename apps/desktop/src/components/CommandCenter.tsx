// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Komut merkezi (Faz 85, Ctrl+K): sayfa, sekme, ayar bölümü, proje, çekirdek araması ve uygulama komutları tek kutuda.
 * Raycast/Linear tarzı: yazdıkça süzülür (Türkçe harf duyarsız, kısaltma eşleşmeli — lib/fuzzy.ts), ok tuşları + Enter,
 * Esc kapatır. Boşken sabitlenenler, son kullanılanlar ve komutlar listelenir.
 *
 * Yerel `<dialog>` (showModal): odak pencerede kalır, Esc'yi tarayıcı yönetir, arka plan erişilemez. Listede yalnız
 * gerçekten çalışan hedefler vardır: sayfalar menüden üretilir, projeler çekirdekten okunur, komutlar mevcut tercihleri
 * değiştirir (tema ayarı yalnız değiştirme yetkisi olana gösterilir — sunucuda ayar yazmak yöneticinindir).
 */
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  BellOff,
  CornerDownLeft,
  FolderKanban,
  Gauge,
  Keyboard,
  type LucideIcon,
  PanelLeftClose,
  PanelLeftOpen,
  Pin,
  PinOff,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Target,
  Trash2,
} from "lucide-react";
import { useDeferredValue, useEffect, useId, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { actions, useAction, useNotifications, useProjects, useSearch } from "@/api/hooks";
import { useAuth } from "@/features/auth/context";
import { canonicalHref, findEntry, type PageEntry, pageCatalog, projectIdOf } from "@/features/command/catalog";
import { tr } from "@/i18n/tr";
import { rank } from "@/lib/fuzzy";
import { QUALITIES, useMotion, usePageOpen } from "@/lib/motion";
import { MAX_PINS, useWorkspace } from "@/lib/workspace";
import { COMMAND_EVENTS, openCommandCenter, openShortcuts } from "@/lib/commandBus";
import "./command.css";

const t = tr.command;
const KW = tr.command.cmdKeywords;
const COMBO = tr.shortcuts.combo;
/** Sorguda her bölümün en çok satır sayısı. */
const LIMIT = 8;

type SectionKey = keyof typeof t.sections;

interface Item {
  id: string;
  section: SectionKey;
  label: string;
  hint?: string;
  icon: LucideIcon;
  /** Aramada eşleşen ek sözcükler. */
  keywords?: string;
  /** Sağda gösterilen kısa işaret (kısayol, "Sabitli", "Şu an seçili"). */
  meta?: string;
  run: () => void;
}

/** Bölümler listedeki ilk görünüş sırasıyla çizilir: ok tuşlarıyla gezinme sırası ekrandaki sırayla aynı kalır. */
function sectionsOf(items: readonly Item[]): SectionKey[] {
  const out: SectionKey[] = [];
  for (const i of items) if (!out.includes(i.section)) out.push(i.section);
  return out;
}
/** Sorgu boşken gösterilen komutlar (diğerleri yazınca bulunur). */
const FEATURED = ["cmd:pin", "cmd:narrow", "cmd:read", "cmd:shortcuts", "cmd:settings", "cmd:refresh"];

/** Üst çubuktaki tetikleyici: arama kutusu görünümünde düğme. */
export function CommandTrigger() {
  return (
    // Görünen metin erişilebilir addır (WCAG 2.5.3); açıklama ipucunda.
    <button type="button" className="cmd-trigger" onClick={openCommandCenter} title={t.triggerHint} aria-keyshortcuts="Control+K">
      <Search className="size-4 shrink-0" aria-hidden />
      <span className="cmd-trigger-text">{t.trigger}</span>
      <span className="cmd-kbds" aria-hidden>
        <kbd className="cmd-kbd">{t.keys.ctrl}</kbd>
        <kbd className="cmd-kbd">{t.keys.k}</kbd>
      </span>
    </button>
  );
}

export function CommandCenter() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(COMMAND_EVENTS.open, show);
    return () => window.removeEventListener(COMMAND_EVENTS.open, show);
  }, []);
  // Kapalıyken hiçbir sorgu ve liste hesabı yok: içerik yalnız açıkken kurulur (her açılışta sorgu boş başlar).
  return open ? <CommandDialog onClose={() => setOpen(false)} /> : null;
}

function CommandDialog({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const deferred = useDeferredValue(query);
  const listId = useId();
  const { items, searching, searchFailed } = useItems(deferred);
  const hasQuery = deferred.trim().length > 0;
  // Ekran okuyucuya duyurulan durum (odak arama kutusunda kalır; liste canlı bölge değildir).
  const status = !hasQuery ? "" : searching && !items.length ? t.searching : items.length ? t.resultCount(items.length) : t.empty(deferred.trim());

  useEffect(() => {
    // Kapanınca odak açılıştan önceki öğeye döner (klavyeyle çalışan kullanıcı yerini kaybetmez).
    const prev = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const d = ref.current;
    if (d && !d.open) d.showModal();
    input.current?.focus();
    return () => {
      if (prev?.isConnected) prev.focus({ preventScroll: true });
    };
  }, []);

  // Seçili satır görünür alanda kalır.
  useEffect(() => {
    list.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView?.({ block: "nearest" });
  }, [index, items]);

  const run = (item: Item | undefined) => {
    if (!item) return;
    onClose();
    item.run();
  };
  const safeIndex = Math.min(index, Math.max(0, items.length - 1));
  const active = items[safeIndex];

  return (
    <dialog
      ref={ref}
      className="cmd-dialog"
      aria-label={t.title}
      onClose={onClose}
      onMouseDown={(e) => {
        // Pencere dışına (yarı saydam zemine) tıklama kapatır.
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="cmd-box">
        <div className="cmd-search">
          <Search className="size-4.5 shrink-0" aria-hidden />
          <input
            ref={input}
            className="cmd-input"
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={active ? `${listId}-${active.id}` : undefined}
            aria-label={t.placeholder}
            placeholder={t.placeholder}
            value={query}
            spellCheck={false}
            autoComplete="off"
            onChange={(e) => {
              setQuery(e.target.value);
              setIndex(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setIndex((v) => (items.length ? (Math.min(v, items.length - 1) + 1) % items.length : 0));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setIndex((v) => (items.length ? (Math.min(v, items.length - 1) - 1 + items.length) % items.length : 0));
              } else if (e.key === "Home" && e.ctrlKey) {
                setIndex(0);
              } else if (e.key === "End" && e.ctrlKey) {
                setIndex(Math.max(0, items.length - 1));
              } else if (e.key === "Enter") {
                e.preventDefault();
                run(active);
              }
            }}
          />
          <kbd className="cmd-kbd">{t.keys.esc}</kbd>
        </div>
        <p className="sr-only" role="status" aria-live="polite">{status}</p>
        {items.length === 0 && (
          // Liste dışında: listbox yalnız seçenek taşır. Çekirdek araması sürerken "sonuç yok" denmez (kural 6).
          searching ? (
            <div className="cmd-empty"><p className="cmd-empty-title">{t.searching}</p></div>
          ) : (
            <EmptyResult query={deferred} failed={searchFailed} />
          )
        )}
        <div ref={list} id={listId} role="listbox" aria-label={t.title} className="cmd-list" hidden={items.length === 0}>
          {(
            sectionsOf(items).map((sec) => {
              const rows = items.filter((i) => i.section === sec);
              if (!rows.length) return null;
              return (
                <div key={sec} role="group" aria-labelledby={`${listId}-${sec}`} className="cmd-group">
                  <div id={`${listId}-${sec}`} className="cmd-group-title" role="presentation">{t.sections[sec]}</div>
                  {rows.map((item) => {
                    const n = items.indexOf(item);
                    const selected = n === safeIndex;
                    return (
                      <div
                        key={item.id}
                        id={`${listId}-${item.id}`}
                        role="option"
                        aria-selected={selected}
                        className="cmd-item"
                        onMouseMove={() => {
                          if (!selected) setIndex(n);
                        }}
                        onClick={() => run(item)}
                      >
                        <span className="cmd-item-icon" aria-hidden><item.icon className="size-4" /></span>
                        <span className="cmd-item-text">
                          <span className="cmd-item-label">{item.label}</span>
                          {item.hint && <span className="cmd-item-hint">{item.hint}</span>}
                        </span>
                        {item.meta && <span className="cmd-item-meta">{item.meta}</span>}
                        {selected && <CornerDownLeft className="cmd-item-enter size-3.5" aria-hidden />}
                      </div>
                    );
                  })}
                </div>
              );
            })
          )}
        </div>
        <footer className="cmd-foot" aria-hidden>
          {searching && items.length > 0 && <span className="cmd-foot-busy">{t.searching}</span>}
          <span><kbd className="cmd-kbd">{t.keys.up}</kbd><kbd className="cmd-kbd">{t.keys.down}</kbd>{t.foot.move}</span>
          <span><kbd className="cmd-kbd">{t.keys.enter}</kbd>{t.foot.open}</span>
          <span><kbd className="cmd-kbd">{t.keys.esc}</kbd>{t.foot.close}</span>
        </footer>
      </div>
    </dialog>
  );
}

function EmptyResult({ query, failed }: { query: string; failed: boolean }) {
  return (
    <div className="cmd-empty">
      <Search className="size-5" aria-hidden />
      <p className="cmd-empty-title">{t.empty(query.trim())}</p>
      <p className="cmd-empty-hint">{failed ? t.searchFailed : t.emptyHint}</p>
    </div>
  );
}

/** Listenin tamamı. Boş sorguda: sabitlenenler, son kullanılanlar, öne çıkan komutlar, bütün sayfalar. Sorguda: sayfalar,
 * projeler, komutlar, çekirdek araması (her biri en çok LIMIT satır, puana göre). */
function useItems(query: string): { items: Item[]; searching: boolean; searchFailed: boolean } {
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  const auth = useAuth();
  const qc = useQueryClient();
  const ws = useWorkspace();
  const motion = useMotion();
  const pageOpen = usePageOpen();
  const projects = useProjects();
  const notes = useNotifications();
  const q = query.trim();
  const found = useSearch(q.length >= 2 ? q : "");
  const markAll = useAction(() => actions.post("/api/notifications/read", {}), [["notifications"]]);

  const catalog = useMemo(() => pageCatalog(auth), [auth]);
  const here = `${pathname}${search}`;
  const currentEntry = findEntry(catalog, here);
  const go = (href: string) => () => navigate(href);

  const items = useMemo(() => {
    const projectList = projects.data ?? [];
    const projectName = (href: string) => {
      const id = projectIdOf(href);
      return id === null ? undefined : projectList.find((p) => p.id === id)?.name;
    };
    const pageItem = (e: PageEntry, section: SectionKey, idp = section): Item => ({
      id: `${idp}:${e.href}`,
      section,
      label: e.label,
      hint: e.hint ?? e.group,
      icon: e.icon,
      keywords: `${e.group} ${e.keywords ?? ""}`,
      meta: section === "pages" && ws.pins.includes(e.href) ? t.pinnedMark : undefined,
      run: go(e.href),
    });
    // Sabitlenen / son kullanılan yol: katalog sayfası ya da proje sayfası; çözülemeyen (silinmiş proje…) atlanır.
    const linkItem = (href: string, section: SectionKey): Item | null => {
      const e = findEntry(catalog, href);
      if (e) return pageItem({ ...e, href }, section);
      const name = projectName(href);
      return name ? { id: `${section}:${href}`, section, label: name, hint: t.entity.project, icon: FolderKanban, run: go(href) } : null;
    };

    const commands: Item[] = [];
    const cmd = (id: string, label: string, icon: LucideIcon, run: () => void, extra: Partial<Item> = {}) =>
      commands.push({ id: `cmd:${id}`, section: "commands", label, icon, run, ...extra });
    for (const level of QUALITIES) {
      cmd(`quality-${level}`, t.cmd.quality(tr.hud.quality[level] ?? level), Gauge, () => motion.setQuality(level), {
        hint: tr.settings.qualityHints[level],
        meta: motion.quality === level ? t.cmdHint.current : undefined,
        keywords: KW.quality,
      });
    }
    cmd("page-open", pageOpen.on ? t.cmd.pageOpenOff : t.cmd.pageOpenOn, Sparkles, () => pageOpen.set(!pageOpen.on), { hint: t.cmdHint.local, keywords: KW.pageOpen });
    cmd("narrow", ws.narrow ? t.cmd.narrowOff : t.cmd.narrowOn, ws.narrow ? PanelLeftOpen : PanelLeftClose, () => ws.setNarrow(!ws.narrow), {
      meta: COMBO.narrow,
      keywords: KW.narrow,
    });
    // Sabitlenen anahtar menü ve ayarlarla aynı çözümleyiciden (proje sekmesi ya da site ayrıntısı tek kayıt).
    const pinHref = canonicalHref(catalog, here);
    if (pinHref && (currentEntry || projectName(here))) {
      const pinned = ws.pins.includes(pinHref);
      const full = !pinned && ws.pins.length >= MAX_PINS;
      cmd("pin", pinned ? t.cmd.unpin : full ? t.menu.pinFull(MAX_PINS) : t.cmd.pin, pinned ? PinOff : Pin,
        full ? go("/ayarlar/genel") : () => ws.togglePinned(pinHref), {
          hint: currentEntry?.label ?? projectName(here),
          keywords: KW.pin,
        });
    }
    if ((notes.data?.unread ?? 0) > 0) cmd("read", t.cmd.markRead, BellOff, () => markAll.mutate(undefined), { keywords: KW.read });
    cmd("refresh", t.cmd.refresh, RefreshCw, () => void qc.invalidateQueries(), { keywords: KW.refresh });
    cmd("back", t.cmd.back, ArrowLeft, () => navigate(-1), { meta: COMBO.back });
    cmd("forward", t.cmd.forward, ArrowRight, () => navigate(1), { meta: COMBO.forward });
    cmd("shortcuts", t.cmd.shortcuts, Keyboard, openShortcuts, { meta: COMBO.help, keywords: KW.shortcuts });
    cmd("settings", t.cmd.settings, SlidersHorizontal, go("/ayarlar/genel"), { meta: COMBO.settings, keywords: KW.settings });
    if (ws.recent.length) cmd("clear-recent", t.cmd.clearRecent, Trash2, ws.clearRecent, { hint: t.cmdHint.local });

    const out: Item[] = [];
    if (!q) {
      for (const href of ws.pins) {
        const it = linkItem(href, "pinned");
        if (it) out.push(it);
      }
      // Eski kayıtlarda aynı sayfanın sekme türevleri olabilir: çözülmüş anahtara göre tekrarsız.
      const seen = new Set<string>([canonicalHref(catalog, here) ?? here, ...ws.pins]);
      for (const href of ws.recent) {
        const key = canonicalHref(catalog, href) ?? href;
        if (seen.has(key)) continue;
        seen.add(key);
        const it = linkItem(href, "recent");
        if (it) out.push(it);
        if (out.filter((i) => i.section === "recent").length >= 5) break;
      }
      out.push(...FEATURED.map((id) => commands.find((c) => c.id === id)).filter((c): c is Item => c !== undefined));
      out.push(...catalog.filter((e) => !e.href.includes("?")).map((e) => pageItem(e, "pages")));
      return out;
    }
    const label = (i: Item) => i.label;
    const kw = (i: Item) => `${i.hint ?? ""} ${i.keywords ?? ""}`;
    out.push(...rank(catalog.map((e) => pageItem(e, "pages")), q, label, kw).slice(0, LIMIT));
    const projectItems: Item[] = projectList.map((p) => ({
      id: `project:${p.id}`,
      section: "projects",
      label: p.name,
      hint: t.projectHint(p.primary_domain),
      icon: FolderKanban,
      keywords: `${p.slug} ${p.primary_domain ?? ""} ${p.tags.join(" ")}`,
      run: go(`/projeler/${p.id}`),
    }));
    out.push(...rank(projectItems, q, label, kw).slice(0, LIMIT));
    out.push(...rank(commands, q, label, kw).slice(0, LIMIT));
    // Çekirdek araması: projeler zaten yerelde süzüldü; burada stratejiler ve projede geçen diğer kayıtlar.
    for (const hit of found.data ?? []) {
      if (hit.entity_type === "project" && projectList.some((p) => String(p.id) === hit.entity_id)) continue;
      const href = hit.entity_type === "strategy" ? `/stratejiler/${hit.entity_id}` : hit.entity_type === "project" ? `/projeler/${hit.entity_id}` : null;
      if (!href) continue;
      out.push({
        id: `search:${hit.entity_type}:${hit.entity_id}`,
        section: "search",
        label: hit.title,
        hint: `${t.entity[hit.entity_type] ?? hit.entity_type} · ${hit.preview}`,
        icon: hit.entity_type === "strategy" ? Target : FolderKanban,
        run: go(href),
      });
    }
    return out;
    // `go`/`navigate` her çizimde yeni ama davranışı aynı; liste yalnız veri değişince yeniden kurulur.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, catalog, ws.pins, ws.recent, ws.narrow, here, currentEntry, projects.data, notes.data, found.data, motion.quality, pageOpen.on, auth]);
  const remote = q.length >= 2;
  return { items, searching: remote && found.isFetching, searchFailed: remote && found.isError };
}
