// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ayarlar › Menü düzeni: kullanım amacı, sayfaları göster/gizle, grup içinde sırala, varsayılana dön. Tercih bu
 * bilgisayarda saklanır (`pcc.menu.duzen`), ayar taslağına yazılmaz. */
import { ChevronDown, ChevronUp } from "lucide-react";
import { useLayoutEffect, useRef, useState } from "react";
import { PurposePicker } from "@/components/PurposePicker";
import { Button, Card, Page, PageHeader, Switch } from "@/components/ui";
import { useAuth } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { type MenuLayout, setMenuLayout, useWorkspaceValue } from "@/lib/workspace";
import { NAV, navVisible } from "@/nav";
import { canHide, choosePurposes, isEdited, orderItems, purposeLayout, withHidden, withMove } from "@/navLayout";

const t = tr.menuEdit;

export function MenuSettings() {
  const auth = useAuth();
  const layout = useWorkspaceValue("menu");
  const purposes = useWorkspaceValue("purposes");
  const [ask, setAsk] = useState(false);
  const [moved, setMoved] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const focus = useRef<string | null>(null);
  // Taşınan satır DOM'da yer değiştirince odak düşer: aynı düğmeye geri verilir, art arda basılabilsin.
  useLayoutEffect(() => {
    if (focus.current) list.current?.querySelector<HTMLElement>(`[data-move="${focus.current}"]`)?.focus();
    focus.current = null;
  }, [layout]);

  const save = (next: MenuLayout | null) => {
    setMenuLayout(next);
    setAsk(false);
  };
  // Gizli sayfalar da listede yerinde durur: anahtar açılınca nereye döneceği bellidir.
  const groups = NAV.map((g) => ({ ...g, items: orderItems(g, layout).filter((i) => navVisible(i.scope, auth)) })).filter((g) => g.items.length > 0);

  return (
    <Page>
      <PageHeader title={tr.settings.menu.items.menu} subtitle={tr.settings.pageIntro.menu} />
      <Card title={t.purposeCard}>
        <PurposePicker title={t.purposeTitle} hint={t.purposeHint} value={purposes}
          onChange={(next) => setAsk(!choosePurposes(next) && next.length > 0)} />
        {purposes.length > 0 && isEdited(layout, purposes) && (
          <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
            {ask && <p role="status" className="w-full text-sm">{t.ask}</p>}
            <Button size="sm" variant={ask ? "primary" : "secondary"} onClick={() => save(purposeLayout(purposes))}>{t.apply}</Button>
            <span className="text-xs text-muted">{t.applyHint}</span>
          </div>
        )}
      </Card>
      <Card title={t.pagesCard} actions={<Button size="sm" disabled={!layout} onClick={() => save(null)}>{t.reset}</Button>}>
        <p className="mb-3 text-sm text-muted">{t.pagesIntro}</p>
        <div ref={list} className="grid gap-x-6 gap-y-4 lg:grid-cols-2">
          {groups.map((g) => {
            const among = g.items.map((i) => i.path);
            const move = (path: string, label: string, dir: 1 | -1) => {
              const next = withMove(layout, path, dir, among);
              if (!next) return;
              focus.current = `${path}:${dir}`;
              save(next);
              setMoved(t.moved(label, among.indexOf(path) + 1 + dir, among.length));
            };
            return (
              <section key={g.key} aria-label={g.label}>
                <h3 className="mb-1 text-sm font-medium">{g.label}</h3>
                <ul className="divide-y divide-line rounded-lg border border-line">
                  {g.items.map((item, i) => {
                    const Icon = item.icon;
                    // Kenardaki düğme odağını yitirmesin diye `disabled` değil `aria-disabled`.
                    const arrow = (dir: 1 | -1) => {
                      const off = among[i + dir] === undefined;
                      return (
                        <Button size="sm" variant="ghost" data-move={`${item.path}:${dir}`} aria-disabled={off} className={off ? "opacity-40" : undefined}
                          aria-label={(dir === -1 ? t.up : t.down)(item.label)} onClick={() => move(item.path, item.label, dir)}>
                          {dir === -1 ? <ChevronUp className="size-4" aria-hidden /> : <ChevronDown className="size-4" aria-hidden />}
                        </Button>
                      );
                    };
                    return (
                      <li key={item.path} className="flex items-center gap-2 px-3 py-1.5">
                        <Icon className="size-4 shrink-0 text-muted" aria-hidden />
                        <span className="min-w-0 flex-1 truncate text-sm">{item.label}</span>
                        {canHide(item.path) ? (
                          <Switch checked={!layout?.hidden.includes(item.path)} label={t.show(item.label)}
                            onChange={(on) => save(withHidden(layout, item.path, !on))} />
                        ) : (
                          <span className="text-xs text-muted">{t.fixed}</span>
                        )}
                        {arrow(-1)}
                        {arrow(1)}
                      </li>
                    );
                  })}
                </ul>
              </section>
            );
          })}
        </div>
        <p className="sr-only" aria-live="polite">{moved}</p>
        <p className="mt-3 text-xs text-muted">{tr.settings.localNote}</p>
      </Card>
    </Page>
  );
}
