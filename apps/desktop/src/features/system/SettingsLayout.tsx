// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ayarlar: solda gruplu bölüm menüsü, sağda seçili bölüm. Ayar alanlarının taslağı bölümler arasında ortaktır:
 * bir bölümde değiştirilip başka bölüme geçilince kaybolmaz; kaydetme çubuğu her bölümde altta görünür.
 * Projeler, Kullanıcılar, Claude, Kurallar, Stratejiler, Yedekler ve Denetim Kaydı eski adreslerinde (ör. /projeler)
 * açılır ama bu düzenin içinde çizilir; eski bağlantılar bozulmaz. */
import { createContext, type ReactNode, useContext, useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { actions, useAction, useSettings } from "@/api/hooks";
import { Button, ErrorNote } from "@/components/ui";
import { useAuth } from "@/features/auth/context";
import { HudBackdrop } from "@/components/HudBackdrop";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { SETTINGS_MENU } from "./settingsMenu";

const s = tr.settings;

/** Eski "/ayarlar#tarama" bağlantılarının yeni bölüm adresi. */
const HASH_SECTIONS: Record<string, string> = { tarama: "/ayarlar/tarama" };

interface SettingsDraft {
  data: Record<string, unknown>;
  draft: Record<string, unknown>;
  val: (key: string) => unknown;
  set: (key: string, value: unknown) => void;
  /** Sayı alanının değişim işleyicisi. */
  num: (key: string) => (e: { target: { value: string } }) => void;
}

const DraftContext = createContext<SettingsDraft | null>(null);

/** Ayar alanı taslağı; yalnız Ayarlar düzeninin içinde ve veri geldikten sonra çağrılır. */
export function useSettingsDraft(): SettingsDraft | null {
  return useContext(DraftContext);
}

function SettingsMenu() {
  const auth = useAuth();
  const { pathname } = useLocation();
  return (
    <nav aria-label={s.menu.title} className="space-y-4">
      {SETTINGS_MENU.map((group) => {
        const items = group.items.filter((i) => !i.show || i.show(auth));
        if (items.length === 0) return null;
        return (
          <div key={group.key}>
            <div className="px-2 pb-1 text-micro font-semibold uppercase tracking-wider text-muted">{s.menu.groups[group.key]}</div>
            <ul className="space-y-0.5">
              {items.map((item) => {
                // Kural/strateji ayrıntısı ve proje keşfi de kendi bölümünü seçili gösterir.
                const active = pathname === item.path || pathname.startsWith(`${item.path}/`);
                return (
                  <li key={item.key}>
                    <NavLink
                      to={item.path}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "flex items-center gap-2 rounded-lg px-2 py-1.5 text-ui transition-colors",
                        active ? "bg-accent-soft font-medium text-accent" : "text-ink/85 hover:bg-panel-2",
                      )}
                    >
                      <item.icon className="size-4 shrink-0" />
                      <span className="truncate">{s.menu.items[item.key]}</span>
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function DraftProvider({ children }: { children: ReactNode }) {
  const settings = useSettings();
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const save = useAction((changes: Record<string, unknown>) => actions.patch("/api/settings", { changes }), [["settings"], ["jobs"], ["health"]],
    { success: tr.toast.saved });

  // Sunucu verisi yenilenince (ör. canlı olayla) kaydedilmemiş değişiklikler korunur: yalnız kullanıcının
  // dokunmadığı alanlar sunucudaki değere çekilir.
  const base = useRef<Record<string, unknown> | null>(null);
  useEffect(() => {
    const data = settings.data;
    if (!data) return;
    const prev = base.current;
    base.current = data;
    setDraft((d) => (prev === null ? data : {
      ...data,
      ...Object.fromEntries(Object.entries(d).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(prev[k]))),
    }));
  }, [settings.data]);

  const data = settings.data;
  const ready = Boolean(data) && Object.keys(draft).length > 0;
  const changes = () => Object.fromEntries(Object.entries(draft).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(data?.[k])));
  const dirty = ready && JSON.stringify(draft) !== JSON.stringify(data);
  const value: SettingsDraft | null = ready && data ? {
    data,
    draft,
    val: (k) => draft[k],
    set: (k, v) => setDraft((d) => ({ ...d, [k]: v })),
    num: (k) => (e) => setDraft((d) => ({ ...d, [k]: Number(e.target.value) })),
  } : null;

  return (
    <DraftContext.Provider value={value}>
      {children}
      <div className="mt-3"><ErrorNote error={save.error} /></div>
      {/* Bölümler uzun: değişiklik varken kaydetme çubuğu altta sabit durur. */}
      {dirty && (
        <div className="sticky bottom-4 z-10 mt-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-accent bg-panel px-4 py-3 shadow-lg">
          <span className="text-sm font-medium">{s.unsaved}</span>
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={() => setDraft(data ?? {})}>{s.discard}</Button>
            <Button variant="primary" busy={save.isPending} onClick={() => save.mutate(changes())}>{tr.common.save}</Button>
          </div>
        </div>
      )}
    </DraftContext.Provider>
  );
}

export function SettingsLayout() {
  const { pathname, hash } = useLocation();
  const navigate = useNavigate();
  useEffect(() => {
    if (pathname !== "/ayarlar") return;
    navigate(HASH_SECTIONS[decodeURIComponent(hash.slice(1))] ?? "/ayarlar/genel", { replace: true });
  }, [pathname, hash, navigate]);
  return (
    // Faz 66: Ayarlar düzeni de HUD zemininde; içteki bölüm sayfaları (Page) ikinci zemin çizmez.
    <div className="hud-page dark hud-skin hud-settings">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      <div className="relative mx-auto flex w-full max-w-[96rem] items-start gap-4">
      <aside className="hud-settings-menu sticky top-3 w-52 shrink-0">
        <h1 className="ui-page-title mb-3 px-2 text-xl font-semibold tracking-tight">{s.menu.title}</h1>
        <SettingsMenu />
      </aside>
      <div className="min-w-0 flex-1">
        <DraftProvider>
          <Outlet />
        </DraftProvider>
      </div>
      </div>
    </div>
  );
}
