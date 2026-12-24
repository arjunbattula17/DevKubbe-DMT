// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Ayarlar bölümleri (bkz. SettingsLayout.tsx): her biri kendi başlığıyla Ayarlar düzeninin sağında çizilir.
 * Alanlar ortak taslağa yazar; kaydetme çubuğu düzenin altındadır. */
import { Camera, FolderKanban, FolderOpen, Keyboard, KeyRound, PinOff, Trash2 } from "lucide-react";
import { type ReactNode, useEffect, useId, useMemo, useState } from "react";
import { Link } from "react-router";
import { useCore } from "@/api/core";
import { actions, persistLanguage, useAction, useAiModels, useCredentials, useLegacy, useNotificationRules, useProjects, useSettings, useSystemInfo } from "@/api/hooks";
import type { TelegramTestResult } from "@/api/types";
import { ShortcutTable } from "@/components/Shortcuts";
import { openShortcuts } from "@/lib/commandBus";
import { SHORTCUT_GROUPS } from "@/lib/shortcuts";
import { Badge, Button, Card, ErrorNote, Field, Input, Page, PageHeader, Segmented, Select, Spinner, Switch, Textarea } from "@/components/ui";
import { useAuth } from "@/features/auth/context";
import { findEntry, pageCatalog, projectIdOf } from "@/features/command/catalog";
import { hasQualityChoice, type Quality, QUALITIES, usePageOpen, useMotion } from "@/lib/motion";
import { useWorkspace } from "@/lib/workspace";
import { NightlyNowButton } from "@/features/crawl/NightlyNowButton";
import { tr } from "@/i18n/tr";
import { APP_VERSION } from "@/lib/version";
import { LANG, LANGS, type Lang, switchLanguage } from "@/i18n/lang";
import { once, sayi } from "@/lib/format";
import { GitHubCard } from "./GitHubCard";
import { ConnectionCard, LocalAgentCard, TransferCard, UpdatesCard } from "./ServerCards";
import { useSettingsDraft } from "./SettingsLayout";

const s = tr.settings;

function Row({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="grid items-center gap-2 py-2 md:grid-cols-[240px_1fr]">
      <div className="text-sm text-muted">{label}</div>
      <div className="min-w-0 break-words text-sm">{children}</div>
    </div>
  );
}

/** Onay kutusu: tıklanabilir metin eylemi söyler ("… kullan"); açıklama ve bağlı alanlar altta, metinle aynı
 * hizada (ızgara: kutunun genişliği ne olursa olsun kayma olmaz). */
function Check({ checked, onChange, label, hint, disabled, children }: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: ReactNode;
  hint?: ReactNode;
  disabled?: boolean;
  children?: ReactNode;
}) {
  const id = useId();
  return (
    <div className="grid grid-cols-[auto_1fr] items-center gap-x-2 py-1.5">
      <input id={id} type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      {hint && <p className="col-start-2 mt-0.5 text-xs text-muted">{hint}</p>}
      {children && <div className="col-start-2 mt-1.5">{children}</div>}
    </div>
  );
}

/** Saat aralığı: Field ile aynı görünüm; içinde iki alan olduğu için <label> değil (her alanın kendi adı var). */
function RangeField({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <div className="space-y-1">
      <span className="block text-ui font-medium">{label}</span>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
      {hint && <span className="block text-xs text-muted">{hint}</span>}
    </div>
  );
}

/** Bölüm iskeleti: başlık + açıklama; taslak gelene kadar alanlar boş değerle (NaN) çizilmesin. */
function Section({ title, subtitle, actions, children }: { title: string; subtitle?: string; actions?: ReactNode; children: ReactNode }) {
  const d = useSettingsDraft();
  // Taslağın kaynağıyla aynı sorgu (react-query isteği paylaşır): ayarlar okunamazsa süresiz bekleme yerine hata.
  const settings = useSettings();
  return (
    <Page>
      <PageHeader title={title} subtitle={subtitle} actions={actions} />
      {d ? children : settings.error ? <ErrorNote error={settings.error} /> : <Spinner />}
    </Page>
  );
}

/** Taslak: bölüm gövdesi yalnız taslak hazırken çizildiği için burada boş değildir. */
function useDraft() {
  const d = useSettingsDraft();
  if (!d) throw new Error("Ayar taslağı hazır değil");
  return d;
}

function Credentials() {
  const auth = useAuth();
  const creds = useCredentials();
  const [f, setF] = useState({ label: "", kind: "api_key", secret: "" });
  const [test, setTest] = useState<Record<string, boolean>>({});
  const save = useAction(() => actions.put(`/api/credentials/${encodeURIComponent(f.label)}`, { kind: f.kind, secret: f.secret }), [["credentials"]]);
  const remove = useAction((label: string) => actions.del(`/api/credentials/${encodeURIComponent(label)}`), [["credentials"]]);
  const check = useAction((label: string) => actions.post<{ ok: boolean }>(`/api/credentials/${encodeURIComponent(label)}/test`));
  return (
    <Card title={s.sections.credentials}>
      <p className="mb-3 text-sm text-muted">{auth.server ? s.credentialsIntroServer : s.credentialsIntro}</p>
      {/* Liste gelmeden (yükleniyor ya da hata) "kayıtlı kimlik bilgisi yok" yazılmaz. */}
      {!creds.data && !creds.error && <Spinner />}
      <ul className="mb-4 divide-y divide-line">
        {creds.data?.length === 0 && <li className="py-2 text-sm text-muted">{s.credEmpty}</li>}
        {(creds.data ?? []).map((c) => (
          <li key={c.id} className="flex items-center justify-between gap-3 py-2">
            <span className="flex items-center gap-2 text-sm">
              <KeyRound className="size-4 text-muted" />
              <span className="font-mono">{c.label}</span>
              <Badge>{s.credKinds[c.kind] ?? c.kind}</Badge>
              {!c.usable && <Badge tone="warn">{s.credUnusable}</Badge>}
              <span className="text-xs text-muted">{once(c.rotated_at ?? c.created_at)}</span>
            </span>
            <span className="flex items-center gap-2">
              {test[c.label] !== undefined && <Badge tone={test[c.label] ? "ok" : "bad"}>{test[c.label] ? s.credTestOk : s.credTestFail}</Badge>}
              <Button size="sm" busy={check.isPending && check.variables === c.label}
                onClick={() => check.mutate(c.label, { onSuccess: (r) => setTest((t) => ({ ...t, [c.label]: r.ok })) })}>
                {s.credTest}
              </Button>
              {/* Gizli değer geri getirilemez: silme onay ister. */}
              <Button size="sm" variant="ghost" aria-label={tr.common.remove}
                onClick={() => { if (window.confirm(s.credRemoveConfirm(c.label))) remove.mutate(c.label); }}>
                <Trash2 className="size-3.5" />
              </Button>
            </span>
          </li>
        ))}
      </ul>
      <div className="grid gap-3 md:grid-cols-[1fr_160px_1fr_auto] md:items-end">
        <Field label={s.credLabel}><Input value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} /></Field>
        <Field label={s.credKind}>
          <Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
            {Object.entries(s.credKinds).map(([k, v]) => (
              <option key={k} value={k}>{v}</option>
            ))}
          </Select>
        </Field>
        <Field label={s.credSecret}><Input type="password" autoComplete="off" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} /></Field>
        <Button variant="primary" disabled={!f.label || !f.secret} busy={save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => setF({ ...f, label: "", secret: "" }) })}>
          {s.credAdd}
        </Button>
      </div>
      <div className="mt-2"><ErrorNote error={save.error ?? remove.error ?? check.error ?? creds.error} /></div>
    </Card>
  );
}

function NotificationRules() {
  const rules = useNotificationRules();
  const setRule = useAction(
    ({ kind, enabled, toast_enabled }: { kind: string; enabled: boolean; toast_enabled: boolean }) =>
      actions.put(`/api/notifications/rules/${encodeURIComponent(kind)}`, { enabled, toast_enabled }),
    [["notification-rules"]],
  );
  return (
    <Card title={s.notifyRulesTitle}>
      <p className="mb-3 text-sm text-muted">{s.notifyRulesIntro}</p>
      {rules.isLoading && <Spinner />}
      <ul className="divide-y divide-line">
        {(rules.data ?? []).map((r) => (
          <li key={r.kind} className="flex items-center justify-between gap-3 py-2">
            <span className="text-sm">{r.title_tr}</span>
            <span className="flex items-center gap-4 text-xs text-muted">
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={r.enabled} onChange={(e) => setRule.mutate({ kind: r.kind, enabled: e.target.checked, toast_enabled: r.toast_enabled })} />
                {s.notifyRuleEnabled}
              </label>
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={r.toast_enabled} disabled={!r.enabled} onChange={(e) => setRule.mutate({ kind: r.kind, enabled: r.enabled, toast_enabled: e.target.checked })} />
                {s.notifyRuleToast}
              </label>
            </span>
          </li>
        ))}
      </ul>
      <ErrorNote error={rules.error ?? setRule.error} />
    </Card>
  );
}

function TelegramCard() {
  const d = useDraft();
  const [result, setResult] = useState<TelegramTestResult | null>(null);
  const test = useAction(() => actions.post<TelegramTestResult>("/api/telegram/test"), []);
  return (
    <Card title={s.telegramTitle}>
      <p className="mb-3 text-sm text-muted">{s.telegramIntro}</p>
      <Check checked={Boolean(d.val("telegram.enabled"))} label={s.telegramEnabled} onChange={(v) => d.set("telegram.enabled", v)} />
      <Field label={s.telegramChatId}>
        <Input className="font-mono text-xs" value={String(d.val("telegram.chat_id") ?? "")} onChange={(e) => d.set("telegram.chat_id", e.target.value)} />
      </Field>
      <div className="mt-2 flex items-center gap-2">
        <Button size="sm" busy={test.isPending} onClick={() => test.mutate(undefined, { onSuccess: setResult, onError: () => setResult(null) })}>{s.telegramTest}</Button>
        {result && <Badge tone={result.ok ? "ok" : "bad"}>{s.telegramTestResult(result.ok, result.message_tr ?? "")}</Badge>}
      </div>
      <div className="mt-2"><ErrorNote error={test.error} /></div>
    </Card>
  );
}

function GeneralBody() {
  const d = useDraft();
  const { bridge, core } = useCore();
  // Yerel çekirdeğe bağlı masaüstü uygulaması mı (başlangıç ayarları yalnızca burada anlamlı)?
  const localDesktop = bridge?.kind === "tauri" && core.state === "ready" && core.endpoint.kind === "local";
  const [autostart, setAutostart] = useState<boolean | null>(null);
  useEffect(() => {
    if (bridge?.autostart.supported) void bridge.autostart.isEnabled().then(setAutostart);
  }, [bridge]);
  return (
    <>
      <Card title={s.sections.region}>
        <Field label={s.language} hint={s.languageHint}>
          <Select className="w-72" aria-label={s.language} value={LANG}
            onChange={(e) => { if (e.target.value !== LANG) switchLanguage(e.target.value as Lang, persistLanguage); }}>
            {LANGS.map((l) => <option key={l} value={l}>{s.languages[l]}</option>)}
          </Select>
        </Field>
        <Field label={s.timezone} hint={s.timezoneHint}>
          <Input className="w-72 font-mono text-xs" placeholder={s.timezonePlaceholder} value={String(d.val("app.timezone") ?? "")}
            onChange={(e) => d.set("app.timezone", e.target.value.trim())} />
        </Field>
        <Check checked={Boolean(d.val("impact.islamic_calendar"))} label={s.islamicCalendar} hint={s.islamicCalendarHint}
          onChange={(v) => d.set("impact.islamic_calendar", v)} />
        <Row label={s.radarPack}>
          <Select className="w-72" aria-label={s.radarPack} value={String(d.val("radar.source_pack") ?? "")}
            onChange={(e) => d.set("radar.source_pack", e.target.value)}>
            {Object.entries(s.radarPacks).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Row>
        <p className="text-xs text-muted">{s.radarPackHint}</p>
      </Card>
      <Card title={s.sections.experimental}>
        <Check checked={Boolean(d.val("experimental.chrome_automation"))} label={s.experimentalChrome}
          hint={s.experimentalChromeHint}
          onChange={(v) => { if (!v || window.confirm(s.experimentalChromeConfirm)) d.set("experimental.chrome_automation", v); }} />
      </Card>
      <MotionCard />
      <WorkspaceCard />
      <Card title={s.sections.shortcuts} actions={<Button size="sm" icon={<Keyboard className="size-4" />} onClick={openShortcuts}>{s.shortcutsOpen}</Button>}>
        <p className="mb-2 text-sm text-muted">{s.shortcutsIntro}</p>
        <ShortcutTable groups={SHORTCUT_GROUPS.slice(0, 1)} />
        <SingleKeyRow />
      </Card>
      {localDesktop && (
        <Card title={s.sections.startup}>
          {bridge?.autostart.supported ? (
            <Check checked={Boolean(autostart)} label={s.autostart} hint={s.autostartHint} onChange={(v) => void (async () => {
              await bridge.autostart.set(v);
              setAutostart(await bridge.autostart.isEnabled());
            })()} />
          ) : (
            <Row label={s.autostart}><span className="text-muted">{s.autostartWeb}</span></Row>
          )}
          <Check checked={Boolean(d.val("app.start_in_tray"))} label={s.startInTray} onChange={(v) => d.set("app.start_in_tray", v)} />
        </Card>
      )}
    </>
  );
}

/** Faz 85: animasyon kalitesi (4 kademe) ve sayfa açılış animasyonu; bu bilgisayarda saklanır. */
const REPO_URL = "https://github.com/kubilaytinmaz/DevKubbe-DMT";

/** Hakkında kartındaki lisans notu (açık kaynak): MIT, telif, marka ve resmî kaynak. */
function LicenseNotes() {
  const { bridge } = useCore();
  const open = (url: string) => (bridge ? void bridge.openUrl(url) : window.open(url, "_blank", "noopener"));
  return (
    <div className="mt-3 border-t border-line pt-3">
      <p className="text-sm font-medium">{s.aboutVersion(APP_VERSION)}</p>
      <p className="mt-2 text-sm text-muted">{s.aboutLicense}</p>
      <p className="mt-1 text-sm text-muted">{s.aboutCopyright}</p>
      <p className="mt-1 text-sm text-muted">{s.aboutTrademark}</p>
      <p className="mt-1 text-sm text-muted">{s.aboutOfficial}</p>
      <div className="mt-3 flex gap-2">
        <Button size="sm" onClick={() => open(`${REPO_URL}/blob/main/LICENSE`)}>{s.aboutLicenseLink}</Button>
        <Button size="sm" onClick={() => open(REPO_URL)}>{s.aboutSourceLink}</Button>
      </div>
    </div>
  );
}

function MotionCard() {
  const motion = useMotion();
  const pageOpen = usePageOpen();
  const options = Object.fromEntries(QUALITIES.map((q) => [q, tr.hud.quality[q] ?? q])) as Record<Quality, string>;
  return (
    <Card title={s.sections.motion}>
      <Row label={s.quality}>
        <div className="space-y-1.5">
          <Segmented label={s.quality} value={motion.quality} options={options} onChange={motion.setQuality} />
          <p className="text-xs text-muted">{s.qualityHints[motion.quality]}</p>
          {!hasQualityChoice() && <p className="text-xs text-muted">{s.qualitySystem}</p>}
        </div>
      </Row>
      <Row label={s.pageOpen}>
        <div className="flex items-start gap-3">
          <Switch checked={pageOpen.on} onChange={pageOpen.set} label={s.pageOpen} />
          <p className="text-xs text-muted">{s.pageOpenHint}</p>
        </div>
      </Row>
      <p className="mt-2 text-xs text-muted">{s.localNote}</p>
    </Card>
  );
}

/** Tek harfli kısayolları kapatma (WCAG 2.1.4). */
function SingleKeyRow() {
  const ws = useWorkspace();
  return (
    <div className="mt-3">
      <Row label={tr.shortcuts.singleKey}>
        <div className="flex items-start gap-3">
          <Switch checked={ws.singleKey} onChange={ws.setSingleKey} label={tr.shortcuts.singleKey} />
          <p className="text-xs text-muted">{tr.shortcuts.singleKeyHint}</p>
        </div>
      </Row>
    </div>
  );
}

/** Faz 85: dar menü, oturumu geri yükleme, sabitlenen sayfalar ve son kullanılanlar. */
function WorkspaceCard() {
  const ws = useWorkspace();
  const auth = useAuth();
  const projects = useProjects();
  const catalog = useMemo(() => pageCatalog(auth), [auth]);
  const labelOf = (href: string) => {
    const id = projectIdOf(href);
    if (id === null) {
      const e = findEntry(catalog, href);
      if (e) return { label: e.label, icon: e.icon };
    }
    const p = id === null ? undefined : (projects.data ?? []).find((x) => x.id === id);
    return { label: p?.name ?? href, icon: FolderKanban };
  };
  return (
    <Card title={s.sections.workspace}>
      <Row label={s.narrowMenu}>
        <div className="flex items-start gap-3">
          <Switch checked={ws.narrow} onChange={ws.setNarrow} label={s.narrowMenu} />
          <p className="text-xs text-muted">{s.narrowMenuHint}</p>
        </div>
      </Row>
      <Row label={s.restore}>
        <div className="flex items-start gap-3">
          <Switch checked={ws.restore} onChange={ws.setRestore} label={s.restore} />
          <p className="text-xs text-muted">{s.restoreHint}</p>
        </div>
      </Row>
      <Row label={s.pins}>
        <div className="space-y-1.5">
          {ws.pins.length === 0 ? (
            <p className="text-sm text-muted">{s.pinsEmpty}</p>
          ) : (
            <ul className="divide-y divide-line rounded-lg border border-line">
              {ws.pins.map((href) => {
                const { label, icon: Icon } = labelOf(href);
                return (
                  <li key={href} className="flex items-center gap-2 px-3 py-1.5">
                    <Icon className="size-4 text-muted" aria-hidden />
                    <Link to={href} className="min-w-0 flex-1 truncate text-sm hover:underline">{label}</Link>
                    <Button size="sm" variant="ghost" aria-label={`${tr.command.menu.unpin}: ${label}`} title={tr.command.menu.unpin} onClick={() => ws.togglePinned(href)}>
                      <PinOff className="size-3.5" />
                    </Button>
                  </li>
                );
              })}
            </ul>
          )}
          <p className="text-xs text-muted">{s.pinsHint}</p>
        </div>
      </Row>
      <Row label={s.recent}>
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm text-muted">{s.recentHint(ws.recent.length)}</span>
          <Button size="sm" disabled={ws.recent.length === 0} onClick={ws.clearRecent}>{s.recentClear}</Button>
        </div>
      </Row>
      <p className="mt-2 text-xs text-muted">{s.localNote}</p>
    </Card>
  );
}

export function GeneralSettings() {
  return <Section title={s.menu.items.genel} subtitle={s.pageIntro.genel}><GeneralBody /></Section>;
}

function NotificationsBody({ sounds }: { sounds?: ReactNode }) {
  const d = useDraft();
  const quietOn = Boolean(d.val("notifications.quiet_enabled"));
  return (
    <>
      <Card title={s.sections.notifications}>
        <Check checked={Boolean(d.val("notifications.os_enabled"))} label={s.notifyOsEnabled} hint={s.notifyOsEnabledHint}
          onChange={(v) => d.set("notifications.os_enabled", v)} />
        {/* Saat aralığı kutu kapalıyken de görünür (açıklama ona atıf yapıyor), ama devre dışıdır. */}
        <Check checked={quietOn} label={s.notifyQuietEnabled} hint={s.notifyQuietHint}
          onChange={(v) => d.set("notifications.quiet_enabled", v)}>
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-32">
              <Input type="time" aria-label={s.notifyQuietStart} disabled={!quietOn} value={String(d.val("notifications.quiet_start") ?? "")}
                onChange={(e) => d.set("notifications.quiet_start", e.target.value)} />
            </div>
            <span className="text-muted">—</span>
            <div className="w-32">
              <Input type="time" aria-label={s.notifyQuietEnd} disabled={!quietOn} value={String(d.val("notifications.quiet_end") ?? "")}
                onChange={(e) => d.set("notifications.quiet_end", e.target.value)} />
            </div>
          </div>
        </Check>
        <Check checked={Boolean(d.val("notifications.daily_summary_enabled"))} label={s.notifyDailySummary} hint={s.notifyDailySummaryHint}
          onChange={(v) => d.set("notifications.daily_summary_enabled", v)} />
      </Card>
      {sounds}
      <NotificationRules />
      <TelegramCard />
    </>
  );
}

export function NotificationSettings({ sounds }: { sounds?: ReactNode }) {
  return <Section title={s.menu.items.bildirimler} subtitle={s.pageIntro.bildirimler}><NotificationsBody sounds={sounds} /></Section>;
}

function CrawlBody() {
  const d = useDraft();
  const auth = useAuth();
  const { val, num, set } = d;
  return (
    <Card title={s.crawlNightTitle} actions={<NightlyNowButton />}>
      <p className="mb-2 text-sm text-muted">{s.crawlIntro}</p>
      <Check checked={Boolean(val("crawl.enabled"))} label={s.crawlEnabled} hint={s.crawlEnabledHint} onChange={(v) => set("crawl.enabled", v)} />
      <div className="mt-3">
        <RangeField label={s.crawlWindow} hint={s.crawlWindowHint}>
          <div className="w-32">
            <Input type="time" aria-label={s.crawlWindowStart} value={String(val("crawl.window_start") ?? "")} onChange={(e) => set("crawl.window_start", e.target.value)} />
          </div>
          <span className="text-muted">—</span>
          <div className="w-32">
            <Input type="time" aria-label={s.crawlWindowEnd} value={String(val("crawl.window_end") ?? "")} onChange={(e) => set("crawl.window_end", e.target.value)} />
          </div>
        </RangeField>
      </div>
      <h3 className="mb-2 mt-5 text-sm font-semibold">{s.crawlSpeedTitle}</h3>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label={s.crawlConcurrency}><Input type="number" min={1} max={4} value={Number(val("crawl.concurrency"))} onChange={num("crawl.concurrency")} /></Field>
        <Field label={s.crawlInterval} hint={s.crawlIntervalHint}><Input type="number" min={250} max={10000} step={250} value={Number(val("crawl.min_interval_ms"))} onChange={num("crawl.min_interval_ms")} /></Field>
        <Field label={s.crawlDepth}><Input type="number" min={0} max={5} value={Number(val("crawl.max_depth"))} onChange={num("crawl.max_depth")} /></Field>
        <Field label={s.crawlMaxDiscovered}><Input type="number" min={0} max={20000} step={100} value={Number(val("crawl.max_discovered"))} onChange={num("crawl.max_discovered")} /></Field>
        <Field label={s.crawlRecheck} hint={s.crawlRecheckHint}><Input type="number" min={1} max={168} value={Number(val("crawl.recheck_hours"))} onChange={num("crawl.recheck_hours")} /></Field>
        <Field label={s.crawlKeep}><Input type="number" min={1} max={20} value={Number(val("crawl.keep_snapshots"))} onChange={num("crawl.keep_snapshots")} /></Field>
      </div>
      <h3 className="mb-2 mt-5 text-sm font-semibold">{s.crawlWatchTitle}</h3>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label={s.crawlUptime}><Input type="number" min={1} max={60} value={Number(val("crawl.uptime_minutes"))} onChange={num("crawl.uptime_minutes")} /></Field>
        {!auth.server && (
          <Field label={s.crawlGit}><Input type="number" min={5} max={120} value={Number(val("crawl.git_minutes"))} onChange={num("crawl.git_minutes")} /></Field>
        )}
        <Field label={s.crawlQuiet} hint={s.crawlQuietHint}><Input type="number" min={0} max={120} value={Number(val("crawl.deploy_quiet_minutes"))} onChange={num("crawl.deploy_quiet_minutes")} /></Field>
      </div>
    </Card>
  );
}

export function CrawlSettings() {
  return <Section title={s.menu.items.tarama} subtitle={s.pageIntro.tarama}><CrawlBody /></Section>;
}

function LegacyCard() {
  const d = useDraft();
  const auth = useAuth();
  const legacy = useLegacy();
  const snapshot = useAction(() => actions.post("/api/legacy/gsc/snapshot"), [["jobs"]]);
  // Eski aracı hiç kullanmamış kurulumda kutu görünmez; bilgiyi vermeyen eski çekirdekte görünür kalır.
  if (!legacy.data || legacy.data.configured === false) return null;
  return (
    <Card
      title={s.sections.legacy}
      actions={<Button icon={<Camera className="size-4" />} busy={snapshot.isPending} onClick={() => snapshot.mutate(undefined)}>{s.snapshotNow}</Button>}
    >
      {auth.server ? (
        <p className="text-sm text-muted">{s.legacyServerHint}</p>
      ) : (
        <Field label={s.legacyPath} hint={s.legacyPathHint}>
          <Input className="font-mono text-xs" value={String(d.val("legacy.gsc_db_path") ?? "")} onChange={(e) => d.set("legacy.gsc_db_path", e.target.value)} />
        </Field>
      )}
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <Field label={s.legacyInterval}><Input type="number" min={1} max={168} value={Number(d.val("legacy.snapshot_interval_hours"))} onChange={d.num("legacy.snapshot_interval_hours")} /></Field>
        <Field label={s.legacyRetention}><Input type="number" min={3} max={365} value={Number(d.val("legacy.snapshot_retention"))} onChange={d.num("legacy.snapshot_retention")} /></Field>
      </div>
      {legacy.data && (
        <p className="mt-3 text-xs text-muted">{`${s.legacyStatus(legacy.data.snapshot_count, legacy.data.history_rows)} · ${once(legacy.data.latest?.created_at)}`}</p>
      )}
      {legacy.data?.latest && (
        <p className="mt-1 text-xs text-muted">{Object.entries(legacy.data.latest.counts).map(([k, v]) => `${s.legacyTables[k] ?? k}: ${sayi(v)}`).join(" · ")}</p>
      )}
      <ErrorNote error={snapshot.error} />
    </Card>
  );
}

function IndexingBody() {
  const d = useDraft();
  return (
    <>
      <Card title={s.sections.indexing}>
        <Check checked={Boolean(d.val("indexing.auto_approve"))} label={s.indexingAutoApprove} hint={s.indexingAutoApproveHint}
          onChange={(v) => d.set("indexing.auto_approve", v)} />
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          <Field label={s.inspectDailyLimit} hint={s.inspectDailyLimitHint}><Input type="number" min={0} max={2000} step={50} value={Number(d.val("indexing.inspect_daily_limit"))} onChange={d.num("indexing.inspect_daily_limit")} /></Field>
          <Field label={s.gscAccountIndex} hint={s.gscAccountIndexHint}><Input type="number" min={0} max={9} value={Number(d.val("gsc.account_index"))} onChange={d.num("gsc.account_index")} /></Field>
        </div>
      </Card>
      <LegacyCard />
    </>
  );
}

export function IndexingSettings() {
  return <Section title={s.menu.items.indeksleme} subtitle={s.pageIntro.indeksleme}><IndexingBody /></Section>;
}

function AiCard() {
  const d = useDraft();
  const auth = useAuth();
  const on = Boolean(d.val("rules.ai.enabled"));
  const aiModels = useAiModels(on);
  return (
    <Card title={s.sections.rules}>
      <Check checked={on} label={s.aiEnabled} hint={auth.server ? `${s.aiHint} ${s.aiServerHint}` : s.aiHint} onChange={(v) => d.set("rules.ai.enabled", v)} />
      {on && (
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          <Field label={s.aiEndpoint}>
            <Input className="font-mono text-xs" value={String(d.val("rules.ai.endpoint") ?? "")} onChange={(e) => d.set("rules.ai.endpoint", e.target.value)} />
          </Field>
          <Field label={s.aiModel} error={aiModels.data && !aiModels.data.available ? s.aiModelsUnavailable : null}>
            <Select value={String(d.val("rules.ai.model") ?? "")} onChange={(e) => d.set("rules.ai.model", e.target.value)}>
              <option value="">{s.aiModelNone}</option>
              {(aiModels.data?.models ?? []).map((m) => (
                <option key={m.name} value={m.name}>{`${m.name}${m.parameters ? ` · ${m.parameters}` : ""} · ${m.size_gb} GB`}</option>
              ))}
            </Select>
          </Field>
        </div>
      )}
    </Card>
  );
}

export function ConnectionsSettings() {
  return (
    <Section title={s.menu.items.baglantilar} subtitle={s.pageIntro.baglantilar}>
      <Credentials />
      <GitHubCard />
      <AiCard />
    </Section>
  );
}

export function ServerSettings() {
  return (
    <Section title={s.menu.items.sunucu} subtitle={s.pageIntro.sunucu}>
      <ConnectionCard />
      <LocalAgentCard />
    </Section>
  );
}

export function UpdatesSettings() {
  const info = useSystemInfo();
  return (
    <Section title={s.menu.items.guncellemeler} subtitle={s.pageIntro.guncellemeler}>
      <Card title={s.sections.updates}>
        <Row label={s.version}>{info.data?.version ?? tr.common.dash}</Row>
        <p className="text-sm text-muted">{s.updatesHint}</p>
        <p className="mt-1 text-xs text-muted">{s.updatesSigningStatus}</p>
      </Card>
      <UpdatesCard />
    </Section>
  );
}

/** Yedekler sayfasının altında: zamanlanmış yedek ayarı ve taşıma paketi. */
export function BackupSettingsCards() {
  const d = useSettingsDraft();
  const settings = useSettings();
  return (
    <>
      {/* Ayarlar okunamazsa kart sessizce kaybolmaz: hata görünür. */}
      {!d && settings.error && <Card title={s.sections.backup}><ErrorNote error={settings.error} /></Card>}
      {d && (
        <Card title={s.sections.backup}>
          <div className="grid gap-3 md:grid-cols-2">
            <Field label={s.backupInterval}><Input type="number" min={1} max={168} value={Number(d.val("backup.interval_hours"))} onChange={d.num("backup.interval_hours")} /></Field>
            <Field label={s.backupRetention}><Input type="number" min={3} max={365} value={Number(d.val("backup.retention"))} onChange={d.num("backup.retention")} /></Field>
          </div>
        </Card>
      )}
      <TransferCard />
    </>
  );
}

/** Projeler sayfasının altında: proje keşfinin taradığı klasörler. */
export function DiscoveryRootsCard() {
  const d = useSettingsDraft();
  const auth = useAuth();
  if (!d) return null;
  return (
    <Card title={s.sections.discovery}>
      {auth.server ? (
        <p className="text-sm text-muted">{s.discoveryServerHint}</p>
      ) : (
        <Field label={s.discoveryRoots} hint={s.discoveryRootsHint}>
          <Textarea className="font-mono text-xs" value={((d.val("discovery.roots") as string[]) ?? []).join("\n")}
            onChange={(e) => d.set("discovery.roots", e.target.value.split("\n").map((x) => x.trim()).filter(Boolean))} />
        </Field>
      )}
    </Card>
  );
}

export function AboutSettings() {
  const info = useSystemInfo();
  const { bridge, core } = useCore();
  const localDesktop = bridge?.kind === "tauri" && core.state === "ready" && core.endpoint.kind === "local";
  return (
    <Section title={s.menu.items.hakkinda} subtitle={s.aboutText}>
      <Card title={s.sections.data}>
        {!info.data ? (info.error ? <ErrorNote error={info.error} /> : <Spinner />) : (
          <>
            <Row label={s.dataRoot}>
              <span className="flex items-center gap-2 break-all font-mono text-xs">
                {info.data.data_root}
                {localDesktop && bridge && (
                  <Button size="sm" variant="ghost" icon={<FolderOpen className="size-3.5" />} onClick={() => void bridge.openPath(info.data.data_root)}>
                    {tr.common.openFolder}
                  </Button>
                )}
              </span>
            </Row>
            <Row label={s.dbPath}><span className="break-all font-mono text-xs">{info.data.db_path}</span></Row>
            <Row label={s.logsDir}><span className="break-all font-mono text-xs">{info.data.logs_dir}</span></Row>
            <Row label={s.backupsDir}><span className="break-all font-mono text-xs">{info.data.backups_dir}</span></Row>
          </>
        )}
      </Card>
      <Card title={s.sections.about}>
        {info.data && (
          <>
            <Row label={s.version}>{info.data.version}</Row>
            <Row label={s.python}>{info.data.python}</Row>
            <Row label={s.sqlite}>{info.data.sqlite}</Row>
            <Row label={s.schema}>{info.data.schema_version}</Row>
          </>
        )}
        <LicenseNotes />
      </Card>
    </Section>
  );
}
