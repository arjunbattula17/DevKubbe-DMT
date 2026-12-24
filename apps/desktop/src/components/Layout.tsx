// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { ArrowDown, ArrowUp, Bell, ChevronDown, CircleDot, Command, Eye, EyeOff, FolderKanban, LayoutGrid, LogOut, PanelLeftClose, PanelLeftOpen, Pin, PinOff, Server, SlidersHorizontal, Sparkles, UserRound, WifiOff } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useCore } from "@/api/core";
import { actions, useAction, useCalendarSummary, useCoolifyOverview, useLocalRepoNav, useNotifications, useProjects } from "@/api/hooks";
import { isTauri } from "@/bridge/shell";
import { canonicalHref, findEntry, pageCatalog, projectIdOf } from "@/features/command/catalog";
import { useAppNotificationSound } from "@/features/apps/useAppNotificationSound";
import { homeViewFrom } from "@/features/dashboard/map/ViewSwitch";
import { hostOf, useLogout } from "@/features/auth/AuthGate";
import { useAuth } from "@/features/auth/context";
import { useScopeKey } from "@/features/auth/scope";
import { SiteSubNav } from "@/features/gsc/SiteNav";
import { useInboxRinger } from "@/features/inbox/useInboxRinger";
import { useNotificationSounds } from "@/features/system/useNotificationSounds";
import { UpdateToasts } from "@/features/system/updates";
import { PageGate } from "@/features/onboarding/PageGate";
import { useSetupPending } from "@/features/onboarding/useFirstSteps";
import { problemCount, pushWaiting } from "@/features/localrepo/release";
import { useReviewQueueCount } from "@/features/queue/api";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { pageOpenActive, useMotion, usePageOpen } from "@/lib/motion";
import { MAX_PINS, recordVisit, setMenuLayout, setNarrow, setPinned, setWorkspaceScope, useWorkspaceValue } from "@/lib/workspace";
import { activeSubValue, NAV, type NavItem, navGroupOf, navItemActive, navVisible, readCollapsedGroups, saveCollapsedGroups, subSearch } from "@/nav";
import { arrangeNav, canHide, withHidden, withMove } from "@/navLayout";
import { openCommandCenter } from "@/lib/commandBus";
import { useGlobalShortcuts } from "@/lib/shortcuts";
import { CommandCenter, CommandTrigger } from "./CommandCenter";
import { type MenuAction, useContextMenu } from "./ContextMenu";
import { NoteList } from "./NoteFeed";
import { ShortcutsDialog } from "./Shortcuts";
import { WelcomeDialog } from "./WelcomeDialog";
import { Button, ErrorNote, Select, Spinner } from "./ui";

/** Yayın Merkezi menüsünde başarısız deploy / duran uygulama sayısı. */
function ReleaseNavBadge() {
  const n = problemCount(useCoolifyOverview().data?.apps ?? []);
  if (!n) return null;
  return (
    <span title={tr.release.navProblems(n)} className="rounded-full bg-bad px-1.5 text-micro font-semibold leading-4 text-bad-ink">
      {n}
    </span>
  );
}

/** Yayın Merkezi menüsünde commit/push bekleyen proje sayısı: kehribar, yanıp sönen rozet (gözden kaçmasın).
 * Ölçülemediyse (çekirdek/ajan yanıt vermedi) hiç gösterilmez; "bekleyen yok" sayılmaz. */
function PushNavBadge() {
  const w = pushWaiting(useLocalRepoNav().data);
  if (!w.projects) return null;
  return (
    <span title={tr.release.navPush(w.projects, w.commits, w.dirty)} className="hud-nav-push">
      <ArrowUp aria-hidden className="size-3" />
      {w.projects}
    </span>
  );
}

/** Kontrol Takvimi menüsünde gecikmiş + bugün vadesi gelen madde sayısı. */
function CalendarNavBadge() {
  const c = useCalendarSummary().data?.counts;
  const n = c ? c.overdue + c.today : 0;
  if (!n) return null;
  return (
    <span title={tr.calendar.navBadge(c?.overdue ?? 0, c?.today ?? 0)}
      className={cn("rounded-full px-1.5 text-micro font-semibold leading-4", c?.overdue ? "bg-bad text-bad-ink" : "bg-warn text-warn-ink")}>
      {n}
    </span>
  );
}

/** Kontrol Kuyruğu menüsünde açık inceleme sayısı; sorunlu kayıt varsa kırmızı. */
function QueueNavBadge() {
  const c = useReviewQueueCount().data;
  if (!c?.open) return null;
  return (
    <span title={tr.queue.navBadge(c.open, c.sorunlu)}
      className={cn("rounded-full px-1.5 text-micro font-semibold leading-4", c.sorunlu ? "bg-bad text-bad-ink" : "bg-side-hover text-side-ink")}>
      {c.open}
    </span>
  );
}

/** Menü öğesinin sayı rozeti. Grup kapalıyken grup başlığında gösterilir; uyarı kapalı grupta kaybolmaz. */
function NavBadge({ path }: { path: string }) {
  if (path === "/yayin") return (
    <>
      <PushNavBadge />
      <ReleaseNavBadge />
    </>
  );
  if (path === "/takvim") return <CalendarNavBadge />;
  if (path === "/kontrol-kuyrugu") return <QueueNavBadge />;
  return null;
}

/** Seçili sayfanın sekmeleri, menü öğesinin altında girintili liste. Trafik'te bir site açıkken (`?site=`),
 * site ayrıntısının bölümleri (bkz. SiteNav.tsx) seçili sekmenin altına ikinci bir girintili liste olarak eklenir. */
function NavSubList({ item }: { item: NavItem }) {
  const { pathname, search } = useLocation();
  const sub = item.sub;
  if (!sub || !navItemActive(item, pathname)) return null;
  const current = activeSubValue(sub, search);
  const siteId = item.path === "/trafik" ? Number(new URLSearchParams(search).get("site")) || 0 : 0;
  return (
    <ul aria-label={item.label} className="hud-side-sub">
      {sub.items.map((s) => {
        const active = s.value === current;
        return (
          <li key={s.value}>
            <Link
              to={{ pathname: item.path, search: subSearch(sub, search, s.value) }}
              aria-current={active ? "true" : undefined}
              className={cn("hud-side-subitem", active && "hud-side-subitem-active text-white")}
            >
              {s.label}
            </Link>
            {active && siteId > 0 && <SiteSubNav siteId={siteId} />}
          </li>
        );
      })}
    </ul>
  );
}

export function Sidebar() {
  const auth = useAuth();
  const visible = (scope?: NavItem["scope"]) => navVisible(scope, auth);
  const { pathname } = useLocation();
  // Kişinin düzeni: gizlenen sayfalar en alttaki "Tüm sayfalar"da. Kayıt yoksa menü NAV ile aynıdır.
  const layout = useWorkspaceValue("menu");
  const nav = arrangeNav(NAV, layout, (i) => visible(i.scope));
  const hiddenActive = nav.hidden.some((i) => navItemActive(i, pathname));
  const activeGroup = hiddenActive ? undefined : navGroupOf(pathname);
  const [collapsed, setCollapsed] = useState(() => {
    const keys = readCollapsedGroups();
    if (activeGroup) keys.delete(activeGroup);
    return keys;
  });
  // Bağlantıdan, aramadan ya da bildirimden açılan sayfanın grubu kapalıysa açılır: seçili öğe hep görünür.
  useEffect(() => {
    if (!activeGroup) return;
    setCollapsed((prev) => {
      if (!prev.has(activeGroup)) return prev;
      const next = new Set(prev);
      next.delete(activeGroup);
      return next;
    });
  }, [pathname, activeGroup]);
  useEffect(() => saveCollapsedGroups(collapsed), [collapsed]);
  // "Tüm sayfalar" açılışta kapalıdır; adresle ya da aramayla açılan gizli sayfa orada seçili görünsün diye açılır.
  const [allOpen, setAllOpen] = useState(hiddenActive);
  useEffect(() => {
    if (hiddenActive) setAllOpen(true);
  }, [pathname, hiddenActive]);
  const aside = useRef<HTMLElement>(null);
  const refocus = useRef<string | null>(null);
  // Gizlenen / geri alınan öğe başka listeye geçer: klavye odağı onunla gider.
  useEffect(() => {
    if (refocus.current) aside.current?.querySelector<HTMLElement>(`[data-nav="${refocus.current}"]`)?.focus({ preventScroll: true });
    refocus.current = null;
  }, [layout]);
  const toggle = (key: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  const motion = useMotion();
  // Yalnız gereken alanlara abone: son kullanılanlar her sayfa geçişinde yazılır, menü bunun için yeniden çizilmez.
  const pins = useWorkspaceValue("pins");
  const narrow = useWorkspaceValue("narrow");
  const { search } = useLocation();
  const projects = useProjects();
  const setupPending = useSetupPending();
  const ctx = useContextMenu();
  const catalog = useMemo(() => pageCatalog(auth), [auth]);
  const navigate = useNavigate();
  const groupCount = nav.groups.length;
  const pageCount = nav.groups.reduce((sum, g) => sum + g.items.length, 0);
  const qualityLabel = tr.hud.quality[motion.quality] ?? motion.quality;

  // Sabitlenen yollar: menü/ayar sayfası ya da proje sayfası; çözülemeyen (silinmiş proje, kalkmış sayfa) gösterilmez.
  const pinned = pins.flatMap((href) => {
    const id = projectIdOf(href);
    if (id !== null) {
      const project = (projects.data ?? []).find((p) => p.id === id);
      return project ? [{ href, label: project.name, icon: FolderKanban, hint: project.primary_domain ?? undefined }] : [];
    }
    const entry = findEntry(catalog, href);
    return entry ? [{ href, label: entry.label, icon: entry.icon, hint: entry.hint }] : [];
  });
  // Kurulumun temel adımları eksikken Kurulum, kapalı gelen Sistem grubunda kaybolmaz: menünün başında da durur.
  const setup = setupPending && !pins.includes("/kurulum") ? findEntry(catalog, "/kurulum") : undefined;
  // Üstte görünürken grubunda (ve "Tüm sayfalar"da) ikinci kez çizilmez; adres ve komut merkezi değişmez.
  const notOnTop = (item: NavItem) => !setup || item.path !== "/kurulum";
  // Sağ tık: sabitle / sabitlemeyi kaldır, komut merkezi. Sınır doluysa neden sabitlenemediği yazılır.
  const menuFor = (href: string): MenuAction[] => [
    pins.includes(href)
      ? { id: "unpin", label: tr.command.menu.unpin, icon: PinOff, run: () => setPinned(href, false) }
      : pins.length >= MAX_PINS
        ? { id: "pin", label: tr.command.menu.pinFull(MAX_PINS), icon: Pin, disabled: true, run: () => undefined }
        : { id: "pin", label: tr.command.menu.pin, icon: Pin, run: () => setPinned(href, true) },
    { id: "cmd", label: tr.command.menu.command, icon: Command, meta: tr.shortcuts.combo.command, run: openCommandCenter },
  ];
  // Menü öğesinde ek olarak: taşı, gizle / geri al, düzenle. `siblings`: gruptaki görünen sayfalar; boşsa öğe "Tüm
  // sayfalar"dadır. Klavyede Shift+F10 / menü tuşu aynı menüyü açar.
  const editFor = (path: string, siblings: string[]): MenuAction[] => {
    const m = tr.command.menu;
    const move = (id: string, label: string, icon: typeof ArrowUp, dir: 1 | -1): MenuAction => {
      const next = withMove(layout, path, dir, siblings);
      return { id, label, icon, disabled: !next, run: () => next && setMenuLayout(next) };
    };
    const hide = () => {
      setAllOpen(true);
      refocus.current = path;
      setMenuLayout(withHidden(layout, path, true));
    };
    const show = () => {
      const group = navGroupOf(path);
      setCollapsed((prev) => new Set([...prev].filter((k) => k !== group)));
      refocus.current = path;
      setMenuLayout(withHidden(layout, path, false));
    };
    return [
      ...(siblings.length ? [move("up", m.up, ArrowUp, -1), move("down", m.down, ArrowDown, 1)] : []),
      !siblings.length
        ? { id: "show", label: m.show, icon: Eye, run: show }
        : canHide(path)
          ? { id: "hide", label: m.hide, icon: EyeOff, run: hide }
          : { id: "hide", label: m.fixed, icon: EyeOff, disabled: true, run: () => undefined },
      { id: "edit", label: m.edit, icon: SlidersHorizontal, run: () => navigate("/ayarlar/menu") },
    ];
  };
  // Dar menüde ad görünmez: üzerine gelince ad + açıklama çıkar.
  const tip = (label: string, hint?: string) => (narrow ? (hint ? `${label} — ${hint}` : label) : hint);

  const navItem = (item: NavItem, siblings: string[]) => (
    <li key={item.path}>
      <NavLink
        to={item.path}
        end={item.path === "/"}
        data-nav={item.path}
        title={tip(item.label, tr.hud.navHints[item.path])}
        onContextMenu={(e) => ctx.openAt(e, item.label, [...menuFor(item.path), ...editFor(item.path, siblings)])}
        className={({ isActive }) =>
          // `also` adresleri (ör. Ayarlar içinde açılan /projeler) de öğeyi seçili gösterir.
          cn("hud-side-item", (isActive || navItemActive(item, pathname)) && "hud-side-item-active text-white")
        }
      >
        <span aria-hidden className="hud-side-icon">
          <item.icon className="size-3.5" />
        </span>
        <span className="hud-side-text flex-1 truncate">{item.label}</span>
        <NavBadge path={item.path} />
      </NavLink>
      {!narrow && <NavSubList item={item} />}
    </li>
  );

  // Faz 66 (HUD): menü ekranın içinde çerçeveli bir paneldir (kesik köşe, parantez, "MENÜ" etiketi). Grup numaraları
  // süstür (aria-hidden): erişilebilir ad grup adıyla başlar. Her öğenin üzerine gelince ne işe yaradığı yazar.
  // Faz 85: dar kip (Ctrl+B) yalnız simgeler; gruplar ince çizgiyle ayrılır, hepsi açık; sekme alt listeleri gizli.
  return (
    <aside ref={aside} className={cn("hud-side", narrow && "hud-side-rail")} aria-label={tr.hud.menuTag}>
      <div className="hud-side-brand">
        <img src="/icon.png" alt="" className="hud-side-logo" />
        <div className="hud-side-brandtext min-w-0 leading-tight">
          <div className="hud-side-name">
            <span className="hud-glyph" aria-hidden>{tr.hud.glyph}</span>
            <span>{tr.app.name}</span>
          </div>
          <div className="hud-side-tag">{tr.hud.sideSub}</div>
        </div>
      </div>
      {/* Sağdaki panellerle aynı başlık: dolgulu etiket + sağda soluk açıklama. */}
      <h2 className="hud-h2 hud-side-h2">
        <span>{tr.hud.menuTag}</span>
        <small>{tr.hud.menuSub(groupCount, pageCount)}</small>
      </h2>
      <nav className="hud-side-nav">
        {setup && (
          <div className="hud-side-group hud-side-pins">
            {!narrow && (
              <div className="hud-side-head hud-side-head-static">
                <span className="hud-side-label">{tr.firstSteps.menu}</span>
                <span aria-hidden className="hud-side-rule" />
              </div>
            )}
            <ul aria-label={tr.firstSteps.menu} className="hud-side-list">
              <li>
                <NavLink to="/kurulum" title={tip(setup.label, setup.hint)}
                  className={({ isActive }) => cn("hud-side-item", isActive && "hud-side-item-active text-white")}>
                  <span aria-hidden className="hud-side-icon"><setup.icon className="size-3.5" /></span>
                  <span className="hud-side-text flex-1 truncate">{setup.label}</span>
                </NavLink>
              </li>
            </ul>
          </div>
        )}
        {pinned.length > 0 && (
          <div className="hud-side-group hud-side-pins">
            {narrow ? (
              <div aria-hidden className="hud-side-railsep" />
            ) : (
              <div className="hud-side-head hud-side-head-static">
                <Pin aria-hidden className="size-3 shrink-0 text-[var(--hud-magenta)]" />
                <span className="hud-side-label">{tr.hud.side.pinned}</span>
                <span aria-hidden className="hud-side-rule" />
              </div>
            )}
            <ul aria-label={tr.hud.side.pinned} className="hud-side-list">
              {pinned.map((p) => {
                const active = p.href.includes("?") ? `${pathname}${search}` === p.href : pathname === p.href;
                return (
                  <li key={p.href}>
                    <Link
                      to={p.href}
                      title={tip(p.label, p.hint)}
                      aria-current={active ? "page" : undefined}
                      onContextMenu={(e) => ctx.openAt(e, p.label, menuFor(p.href))}
                      className={cn("hud-side-item", active && "hud-side-item-active text-white")}
                    >
                      <span aria-hidden className="hud-side-icon">
                        <p.icon className="size-3.5" />
                      </span>
                      <span className="hud-side-text flex-1 truncate">{p.label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
        {nav.groups.map((group, gi) => {
          const items = group.items;
          const siblings = items.map((i) => i.path);
          const open = narrow || !collapsed.has(group.key);
          const listId = `menu-${group.key}`;
          return (
            <div key={group.key} className="hud-side-group">
              {narrow ? (
                <div aria-hidden className="hud-side-railsep" />
              ) : (
                <button
                  type="button"
                  aria-expanded={open}
                  aria-controls={listId}
                  title={open ? tr.nav.groupCollapse : tr.nav.groupExpand}
                  onClick={() => toggle(group.key)}
                  className={cn(
                    "hud-side-head",
                    // Açık sayfa kapalı gruptaysa başlık vurgulu kalır: kullanıcı nerede olduğunu kaybetmez.
                    !open && group.key === activeGroup && "hud-side-head-current text-white",
                  )}
                >
                  <span aria-hidden className="hud-side-num">{String(gi + 1).padStart(2, "0")}</span>
                  <span className="hud-side-label">{group.label}</span>
                  <span aria-hidden className="hud-side-rule" />
                  {!open && items.filter(notOnTop).map((item) => <NavBadge key={item.path} path={item.path} />)}
                  <ChevronDown className={cn("size-3.5 shrink-0 transition-transform", !open && "-rotate-90")} />
                </button>
              )}
              <ul id={listId} hidden={!open} aria-label={narrow ? group.label : undefined} className="hud-side-list">
                {items.filter(notOnTop).map((item) => navItem(item, siblings))}
              </ul>
            </div>
          );
        })}
        {nav.hidden.length > 0 && (
          <div className="hud-side-group">
            {narrow && <div aria-hidden className="hud-side-railsep" />}
            {/* Kapalıyken gizli sayfaların rozetleri başlıkta: uyarı kaybolmaz. Dar menüde de açılıp kapanır. */}
            <button
              type="button"
              aria-expanded={allOpen}
              aria-controls="menu-all"
              title={narrow ? tr.hud.side.all : tr.hud.side.allHint}
              onClick={() => setAllOpen(!allOpen)}
              className={cn(
                narrow ? "hud-side-item w-full" : "hud-side-head",
                !allOpen && hiddenActive && (narrow ? "hud-side-item-active text-white" : "hud-side-head-current text-white"),
              )}
            >
              <span aria-hidden className={narrow ? "hud-side-icon" : "hud-side-num"}><LayoutGrid className={narrow ? "size-3.5" : "size-3"} /></span>
              <span className={narrow ? "hud-side-text" : "hud-side-label"}>{tr.hud.side.all}</span>
              {!narrow && <span aria-hidden className="hud-side-rule" />}
              {!allOpen && nav.hidden.map((item) => <NavBadge key={item.path} path={item.path} />)}
              {!narrow && <ChevronDown aria-hidden className={cn("size-3.5 shrink-0 transition-transform", !allOpen && "-rotate-90")} />}
            </button>
            <ul id="menu-all" hidden={!allOpen} aria-label={tr.hud.side.all} className="hud-side-list">
              {nav.hidden.filter(notOnTop).map((item) => navItem(item, []))}
            </ul>
          </div>
        )}
        {/* Alt kenarda solma: pencere kısaysa menünün aşağıda devam ettiği görünür. */}
        <div aria-hidden className="hud-side-fade" />
      </nav>
      <div className="hud-side-foot">
        <button
          type="button"
          className="hud-side-motion"
          data-quality={motion.quality}
          title={tr.hud.qualityCycleHint(qualityLabel)}
          onClick={motion.cycle}
        >
          <i aria-hidden className="hud-dot" />
          <span className="hud-side-text">{tr.hud.qualityTag(qualityLabel)}</span>
        </button>
        <span className="hud-side-ver">{tr.hud.version(__APP_VERSION__)}</span>
        <button
          type="button"
          className="hud-side-collapse"
          aria-pressed={narrow}
          aria-keyshortcuts="Control+B"
          aria-label={tr.hud.side.toggle}
          title={narrow ? tr.hud.side.expand : tr.hud.side.collapse}
          onClick={() => setNarrow(!narrow)}
        >
          {narrow ? <PanelLeftOpen className="size-3.5" /> : <PanelLeftClose className="size-3.5" />}
        </button>
      </div>
      {ctx.menu}
    </aside>
  );
}

function ProjectSelector() {
  const projects = useProjects();
  const navigate = useNavigate();
  // Gezinme menüsüdür, filtre değil: seçim projenin sayfasını açar; sayfa içi "Tüm projeler" süzgeçlerinden
  // ayırmak için kendi simgesi ve "Projeye git…" yazısı var.
  return (
    <div className="relative">
      <FolderKanban className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted" />
      <Select
        className="w-48 [&]:pl-8"
        aria-label={tr.topbar.projectGo}
        title={tr.topbar.projectGoHint}
        value=""
        onChange={(e) => {
          if (e.target.value) navigate(`/projeler/${e.target.value}`);
        }}
      >
        <option value="">{tr.topbar.projectGo}</option>
        {(projects.data ?? []).map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </Select>
    </div>
  );
}

/** Zil + açılır panel (Faz 66): ana sayfadaki HUD paneli; kartlar `NoteFeed` (animasyonlu liste). */
/** Üst çubuk: sayfa açılış animasyonu aç/kapa (0.7.49). Yalnız sayfaya girerken oynayan eski TV açılışı; diğer
 * animasyonlar menü altındaki HAREKET düğmesindedir. */
function PageOpenSwitch() {
  const { on, set } = usePageOpen();
  return (
    <button type="button" role="switch" aria-checked={on} className="hud-anim-switch"
      title={on ? tr.shell.pageOpenOn : tr.shell.pageOpenOff} aria-label={tr.shell.pageOpen}
      onClick={() => set(!on)}>
      <Sparkles className="size-4" aria-hidden />
      <span className="hud-anim-label">{tr.shell.pageOpen}</span>
      <span className="hud-anim-track" aria-hidden><span className="hud-anim-knob" /></span>
    </button>
  );
}

function NotificationBell() {
  const [open, setOpen] = useState(false);
  const notes = useNotifications();
  const navigate = useNavigate();
  const box = useRef<HTMLDivElement>(null);
  const markAll = useAction(() => actions.post("/api/notifications/read", {}), [["notifications"]]);
  const unread = notes.data?.unread ?? 0;
  const items = notes.data?.items ?? [];
  // Dışarı tıklama ya da Esc paneli kapatır (dinleyici yalnız panel açıkken).
  useEffect(() => {
    if (!open) return;
    const down = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", down);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", down);
      document.removeEventListener("keydown", key);
    };
  }, [open]);
  return (
    <div ref={box} className="relative">
      <Button variant="ghost" size="sm" onClick={() => setOpen((o) => !o)} aria-label={tr.topbar.notifications} aria-expanded={open} className="relative">
        <Bell className="size-4" />
        {unread > 0 && <span className="hud-bell-badge hud-mono">{unread > 99 ? tr.topbar.unreadMax : unread}</span>}
      </Button>
      {open && (
        <div className="hud-panel hud-notepop" role="dialog" aria-label={tr.topbar.notifications}>
          <h2 className="hud-h2">
            <span>{tr.notifications.hud.brand}</span>
            <small>{tr.notifications.hud.popUnread(unread)}</small>
          </h2>
          <div className="hud-notepop-list">
            {/* Bildirimler okunamadıysa "bildirim yok" denmez: hata gösterilir. */}
            {notes.isLoading ? (
              <Spinner />
            ) : notes.isError ? (
              <ErrorNote error={notes.error} />
            ) : items.length === 0 ? (
              <p className="hud-empty">{tr.topbar.noNotifications}</p>
            ) : (
              <NoteList items={items.slice(0, 12)} label={tr.topbar.notifications} />
            )}
          </div>
          <ErrorNote error={markAll.error} />
          <div className="hud-notepop-foot">
            <button type="button" className="hud-btn" onClick={() => markAll.mutate(undefined)} disabled={unread === 0 || markAll.isPending}>
              {tr.topbar.markAllRead}
            </button>
            <button
              type="button"
              className="hud-btn"
              onClick={() => {
                setOpen(false);
                navigate("/bildirimler");
              }}
            >
              {tr.topbar.seeAll}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function ConnectionPill() {
  const { core, online, live } = useCore();
  const ready = core.state === "ready";
  const remote = ready && core.endpoint.kind !== "local";
  const host = ready ? (core.endpoint.kind === "web" ? window.location.host : hostOf(core.endpoint.baseUrl)) : "";
  // Canlı olay akışı koptuysa (yeniden bağlanılıyor) ekrandaki veriler kendiliğinden tazelenmez: küçük uyarı.
  const liveDown = ready && !live;
  const title = remote ? tr.topbar.serverPill(host) : tr.topbar.localPill;
  return (
    <div className="flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1 text-xs" title={liveDown ? `${title} · ${tr.topbar.liveDownHint}` : title}>
      {remote ? <Server className="size-3.5 text-accent" /> : null}
      <CircleDot className={cn("size-3.5", ready && online && !liveDown ? "text-ok" : ready ? "text-warn" : "text-bad")} />
      <span>{!ready ? tr.topbar.coreDown : remote ? host : online ? tr.topbar.online : tr.topbar.offline}</span>
      {liveDown && <span className="text-warn">{tr.topbar.liveDown}</span>}
    </div>
  );
}

/** Sunucuya bağlıyken: oturumdaki kullanıcı, rolü, hesap sayfası ve çıkış. Dışarı tıklama ya da Esc kapatır. */
function UserMenu() {
  const auth = useAuth();
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const logout = useLogout();
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const down = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      // Panel kapanınca odak belgenin başına düşmesin: açan düğmeye döner.
      trigger.current?.focus();
    };
    document.addEventListener("pointerdown", down);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", down);
      document.removeEventListener("keydown", key);
    };
  }, [open]);
  if (!auth.server || !auth.me) return null;
  const me = auth.me;
  return (
    <div ref={box} className="relative">
      <Button ref={trigger} variant="ghost" size="sm" aria-label={tr.topbar.userMenu} aria-expanded={open} aria-controls="pcc-user-panel" onClick={() => setOpen((o) => !o)} icon={<UserRound className="size-4" />}>
        <span className="max-w-32 truncate">{me.display_name || me.username}</span>
      </Button>
      {open && (
        // Düz açılır panel: düğmeler doğal Tab sırasında (menü rolü ok tuşu modeli ister, burada gerek yok).
        <div id="pcc-user-panel" role="group" aria-label={tr.topbar.userMenu} className="ctx-menu ctx-drop w-64">
          <div className="border-b border-[var(--hud-edge-soft)] px-2.5 pb-2 pt-1.5">
            <div className="truncate text-sm font-semibold text-white">{me.display_name || me.username}</div>
            <div className="text-xs text-[var(--hud-dim)]">
              {me.username}
              {" · "}
              {tr.auth.roles[me.role] ?? me.role}
            </div>
          </div>
          <button
            type="button"
            className="ctx-item mt-1"
            onClick={() => {
              setOpen(false);
              navigate("/hesap");
            }}
          >
            <UserRound className="size-3.5" />
            {tr.auth.account}
          </button>
          <button type="button" className="ctx-item text-[var(--hud-red)]" disabled={logout.isPending} onClick={() => logout.mutate()}>
            <LogOut className="size-3.5" />
            {tr.auth.logout}
          </button>
        </div>
      )}
    </div>
  );
}

/** Kendi HUD zeminini çizen sayfalar (Faz 66): ana alan saydam, kenar boşluğunu sayfa verir. */
const HUD_PAGES = new Set(["/takvim", "/bildirimler", "/gelen-mesajlar", "/terminaller"]);
/** Alt adresleriyle birlikte HUD olan bölümler (Uygulamalar: liste + /uygulamalar/:id ayrıntı). */
const HUD_SECTIONS = ["/uygulamalar", "/blog"];
const isHudPage = (p: string) => HUD_PAGES.has(p) || HUD_SECTIONS.some((s) => p === s || p.startsWith(`${s}/`));

/** Sayfa açılışı (Orbiterm panel açılışı). Sayfa ilk kurulurken ana iş parçacığı yüzlerce ms donar; animasyon o
 * sırada başlarsa nokta → çizgi aşaması donmuş karede kaybolur. Bu yüzden içerik gizli bekler, iş parçacığı
 * sakinleşince (art arda iki donmasız kare ya da en çok 0,9 sn) animasyon başlar. Bitince `resize` gönderilir:
 * animasyon sırasında ölçen bileşen (getBoundingClientRect) küçültülmüş kutuyu okur, ResizeObserver bunu görmez. */
/** Açılış bitti: animasyon ve parlama katmanı kalkar (görünmez katman sayfanın üstünde kalmaz), ölçenler yenilenir. */
function finish(el: HTMLElement) {
  if (el.dataset.crt !== "on") return;
  el.dataset.crt = "done";
  window.dispatchEvent(new Event("resize"));
}

function PageOpen({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    // Tercih kökten değil doğrudan okunur: ilk açılışta kök işareti henüz yazılmamış olabilir.
    if (typeof requestAnimationFrame !== "function" || !pageOpenActive()) {
      el.dataset.crt = "off";
      return;
    }
    el.dataset.crt = "wait";
    const start = performance.now();
    let last = start;
    let calm = 0;
    let raf = 0;
    let guard = 0;
    const tick = (now: number) => {
      // Kurulum donması tek uzun karedir (300 ms+). Eşik kare hızına sabitlenmez: yavaş makinede (60–80 ms'lik kareler)
      // "sakin" hiç gelmez, her sayfa üst sınır kadar gizli bekler.
      calm = now - last < 100 ? calm + 1 : 0;
      last = now;
      if (calm >= 2 || now - start > 900) {
        el.dataset.crt = "on";
        // animationend gelmezse (pencere gizli, animasyon kapatıldı) açılış yine de biter.
        guard = window.setTimeout(() => finish(el), 1500);
        return;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(guard);
    };
  }, []);
  return (
    <div ref={ref} className="hud-page-crt h-full" onAnimationEnd={(e) => {
      // Yalnız açılışın kendisi (sarmalayıcı ya da ana sayfada panel katmanı); ::after parlaması ve iç animasyonlar değil.
      if (e.animationName === "hud-crt-scale" && !e.pseudoElement) finish(e.currentTarget);
    }}>
      {children}
    </div>
  );
}

/** Masaüstü uygulamasında (paketli sürüm) tarayıcının sağ tık menüsü (Geri, Yenile, Yazdır…) gösterilmez: o
 * komutlar bir masaüstü uygulamasında anlamsız ya da zararlı (Yenile açık işleri ve yazılanları kaybettirir). Yazı
 * alanı, seçili metin, kod düzenleyici ve terminal kendi menüsünü korur (kopyala/yapıştır). Geliştirmede kapalı. */
function useDesktopContextMenu() {
  useEffect(() => {
    if (!isTauri() || import.meta.env.DEV) return;
    const onMenu = (e: MouseEvent) => {
      if (e.defaultPrevented) return;
      const target = e.target instanceof Element ? e.target : null;
      // Yazı alanı, kod düzenleyici, terminal, bağlantı (adresi kopyala) ve görsel yerel menüsünü korur.
      if (target?.closest("input, textarea, [contenteditable='true'], .cm-editor, .xterm, a[href], img")) return;
      // Seçili metin üzerinde sağ tık: kopyala. Başka yerde seçim kalmış olması tarayıcı menüsünü geri getirmez.
      const sel = window.getSelection();
      if (sel && !sel.isCollapsed && target && sel.rangeCount > 0 && sel.getRangeAt(0).intersectsNode(target)) return;
      e.preventDefault();
    };
    document.addEventListener("contextmenu", onMenu);
    return () => document.removeEventListener("contextmenu", onMenu);
  }, []);
}

export function Layout() {
  useInboxRinger();
  useAppNotificationSound();
  useNotificationSounds();
  useGlobalShortcuts();
  useDesktopContextMenu();
  const { online, core } = useCore();
  // Sayfa değişince içerik başa döner (sekme değişiminde, yani yalnız ?sekme= değişince konum korunur).
  const { pathname, search } = useLocation();
  // Son kullanılanlar ve "kaldığım sayfadan devam et" (Faz 85, yalnız bu bilgisayarda).
  const auth = useAuth();
  const catalog = useMemo(() => pageCatalog(auth), [auth]);
  // Sabitlenenler ve son kullanılanlar bağlı çekirdeğe ve kullanıcıya göre ayrı (yerelde ek yok). Çizimden önce:
  // menü ilk karede doğru kapsamı göstersin.
  const scopeKey = useScopeKey();
  useLayoutEffect(() => setWorkspaceScope(scopeKey), [scopeKey]);
  useEffect(() => {
    const href = `${pathname}${search}`;
    recordVisit(href, canonicalHref(catalog, href));
  }, [pathname, search, catalog]);
  // Ana sayfada harita görünümleri (Ziyaretçi ve Proje Haritası) 3B sahne gibi tam ekran sabit değil, Kontrol Takvimi
  // gibi akış içinde kaydırılan bir HUD sayfasıdır; ana alan ona göre kaydırılabilir/saydam olmalı.
  const isHomeMap = pathname === "/" && homeViewFrom(search) !== "beyin";
  const mainRef = useRef<HTMLElement>(null);
  useEffect(() => {
    mainRef.current?.scrollTo({ top: 0 });
  }, [pathname]);
  return (
    // Faz 66: koyu HUD zemini üzerinde paneller (menü, üst çubuk, içerik) aralarında boşlukla ekranın içinde durur.
    // Ana sayfada 3B sahne pencerenin tamamındadır; menü ve üst çubuk onun üstünde cam panel olarak yüzer.
    <div className={cn("hud-shell flex h-full", pathname === "/" && !isHomeMap && "hud-shell-home")}>
      <Sidebar />
      <div className="hud-shell-main flex min-w-0 flex-1 flex-col">
        {/* Üst çubuk her temada koyu HUD (menüyle bir bütün): `dark` alt ağaçta koyu renk değişkenlerini açar. */}
        <header className="hud-header dark flex items-center gap-3 px-5 py-2.5 text-ink">
          <div className="min-w-0 flex-1 basis-0">
            <CommandTrigger />
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <ProjectSelector />
            <PageOpenSwitch />
            <NotificationBell />
            <ConnectionPill />
            <UserMenu />
          </div>
        </header>
        {core.state === "ready" && !online && (
          <div className="flex items-center gap-2 border-b border-warn/30 bg-warn-soft px-5 py-2 text-sm text-warn">
            <WifiOff className="size-4" />
            {tr.shell.offlineBanner}
          </div>
        )}
        {/* Ana sayfa (Komuta Merkezi) kenar boşluksuz, tam yükseklikte çizilir. */}
        {/* HUD görünümlü sayfalar (Kontrol Takvimi) kendi koyu zeminini çizer; ana alan saydam kalır. */}
        <main ref={mainRef} className={cn("hud-main", pathname === "/" && !isHomeMap ? "hud-main-home relative min-h-0 flex-1 overflow-hidden"
          : cn("min-h-0 flex-1 overflow-auto", isHudPage(pathname) || isHomeMap ? "hud-main-hud" : "px-6 py-5"))}>
          {/* Sayfa açılışı Orbiterm panel açılışıyla aynı "eski TV açılışı"dır; yalnız adres değişince oynar
              (?sekme= değişimi yeniden oynatmaz). Stil: hud.css `.hud-page-crt`. */}
          <PageOpen key={pathname}>
            {/* Şartı eksik sayfa hiç kurulmaz, yerine tanıtımı çizilir. */}
            <PageGate><Outlet /></PageGate>
          </PageOpen>
        </main>
      </div>
      {/* Güncelleme panelleri sağ altta yüzer (şerit değil). .hud-shell-main dışında durur: ana sayfada oradaki
          çocuklar `position: relative` olur ve yığın akışa girip ana alanı aşağı iterdi (0.7.44–0.7.46). */}
      <UpdateToasts />
      {/* Faz 85: Ctrl+K komut merkezi ve ? kısayol listesi (kapalıyken hiçbir şey çizmez). */}
      <CommandCenter />
      <ShortcutsDialog />
      {/* İlk açılış: proje yoksa bir kez karşılama (Kurulum'a götürür). */}
      <WelcomeDialog />
    </div>
  );
}
