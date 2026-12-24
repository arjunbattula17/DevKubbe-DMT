// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Temel arayüz bileşenleri (bağımlılıksız, Tailwind ile). */
import { ChevronDown, Info, Loader2 } from "lucide-react";
import {
  type ButtonHTMLAttributes,
  forwardRef,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { PageHelp, PageSubtitle } from "@/features/onboarding/PageHelp";
import { HudBackdrop } from "./HudBackdrop";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { SyncLoader } from "./SyncLoader";

type Variant = "primary" | "secondary" | "ghost" | "danger";

export const Button = forwardRef<
  HTMLButtonElement,
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md"; busy?: boolean; icon?: ReactNode }
>(function Button({ variant = "secondary", size = "md", busy, icon, className, children, disabled, ...rest }, ref) {
  // Devre dışı düğme nötr görünür: soluk birincil renk koyu temada bulanık kalıyordu. Zemin saydam: dolu gri zemin
  // rozetle karışıyordu. Meşgul düğme rengini korur.
  const off = Boolean(disabled) && !busy;
  return (
    <button
      ref={ref}
      disabled={disabled || busy}
      className={cn(
        "inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg font-medium transition-colors",
        size === "sm" ? "h-8 px-2.5 text-ui" : "h-9 px-3.5 text-sm",
        off && "cursor-not-allowed",
        off && (variant === "ghost" ? "text-muted opacity-60" : "border border-line bg-transparent text-muted opacity-70"),
        busy && "cursor-wait",
        !off && variant === "primary" && "bg-accent text-accent-ink hover:brightness-110",
        !off && variant === "secondary" && "border border-line bg-panel text-ink hover:bg-panel-2",
        !off && variant === "ghost" && "text-muted hover:bg-panel-2 hover:text-ink",
        !off && variant === "danger" && "bg-bad text-bad-ink hover:brightness-110",
        className,
      )}
      {...rest}
    >
      {busy ? <Loader2 className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
});

export function Card({ className, children, title, actions, id }: { className?: string; children: ReactNode; title?: ReactNode; actions?: ReactNode; id?: string }) {
  return (
    <section id={id} className={cn("ui-card rounded-xl border border-line bg-panel shadow-sm", id && "scroll-mt-4", className)}>
      {(title || actions) && (
        <header className="ui-card-head flex min-h-14 items-center justify-between gap-3 border-b border-line px-4 py-2">
          <h2 className="text-title font-semibold">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

/** Sayı kartı. Ölçülmemiş değer (value undefined) "Ölçülmedi" yazar, asla 0 değil (kural 6).
 *  `tone` yalnız sıfırdan büyük bir sorun sayısı için verilir; sıfır her zaman nötr görünür. */
export function StatCard({ label, value, hint, tone }: { label: ReactNode; value?: ReactNode; hint?: ReactNode; tone?: "bad" | "warn" }) {
  const measured = value !== undefined;
  return (
    <div className="ui-stat rounded-xl border border-line bg-panel p-4 shadow-sm" data-tone={measured ? tone : "idle"}>
      <span className="ui-stat-label text-ui text-muted">{label}</span>
      <div className={cn("ui-stat-value tabular mt-1.5", measured ? ["text-2xl font-semibold", tone === "bad" && "text-bad", tone === "warn" && "text-warn"] : "text-base font-medium text-muted")}>
        {measured ? value : tr.common.notMeasured}
      </div>
      {hint && <div className="mt-1 text-xs text-muted">{hint}</div>}
    </div>
  );
}

export type Tone = "neutral" | "ok" | "warn" | "bad" | "critical" | "info" | "accent" | "side";

export function Badge({ tone = "neutral", children, className, title }: { tone?: Tone; children: ReactNode; className?: string; title?: string }) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap rounded-md px-1.5 py-0.5 text-xs font-medium",
        tone === "neutral" && "bg-panel-2 text-muted ring-1 ring-line",
        tone === "ok" && "bg-ok-soft text-ok",
        tone === "warn" && "bg-warn-soft text-warn",
        tone === "bad" && "bg-bad-soft text-bad",
        tone === "critical" && "bg-bad text-bad-ink",
        tone === "info" && "bg-info-soft text-info",
        tone === "accent" && "bg-accent-soft text-accent",
        tone === "side" && "bg-white/10 text-side-muted",
        className,
      )}
    >
      {children}
    </span>
  );
}

const fieldBase =
  "rounded-lg border border-field-line bg-field px-3 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-60";

/** Alanlar varsayılan olarak tam genişliktir; çağıran genişlik verdiyse (ör. "w-48", "w-auto") ona uyulur.
 * cn() sınıf çakışmasını çözmez: "w-full w-48" birlikte yazılırsa CSS sırasına göre w-full kazanıyordu. */
function fieldWidth(className?: string) {
  return className && /(^|\s)w-/.test(className) ? undefined : "w-full";
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...rest }, ref) {
  // Boş tarih alanının "gg.aa.yyyy" kalıbı soluk görünür; dolu alanla karışıyordu.
  const emptyDate = (rest.type === "date" || rest.type === "datetime-local") && !rest.value;
  return <input ref={ref} className={cn(fieldBase, fieldWidth(className), "h-9", emptyDate && "[&::-webkit-datetime-edit]:text-muted", className)} {...rest} />;
});

export function Textarea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cn(fieldBase, fieldWidth(className), "min-h-20 py-2", className)} {...rest} />;
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(fieldBase, fieldWidth(className), "h-9", className)} {...rest}>
      {children}
    </select>
  );
}

export function Field({ label, hint, children, error }: { label: ReactNode; hint?: ReactNode; children: ReactNode; error?: string | null }) {
  return (
    <label className="block space-y-1">
      <span className="text-ui font-medium">{label}</span>
      {children}
      {hint && !error && <span className="block text-xs text-muted">{hint}</span>}
      {error && <span className="block text-xs text-bad">{error}</span>}
    </label>
  );
}

/** İçinde birden çok denetim (onay kutusu çipleri, Segmented, dosya + yapıştır) olan alan: `<label>` yerine adlı grup.
 * `for`suz etiket içindeki ilk denetime bağlanır; başlığa ya da boşluğa tıklamak ilk kutuyu/düğmeyi tetikliyordu. */
export function FieldGroup({ label, hint, children, error }: { label: ReactNode; hint?: ReactNode; children: ReactNode; error?: string | null }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id} className="block space-y-1">
      <span id={id} className="block text-ui font-medium">{label}</span>
      {children}
      {hint && !error && <span className="block text-xs text-muted">{hint}</span>}
      {error && <span className="block text-xs text-bad">{error}</span>}
    </div>
  );
}

/** Veri yüklenirken: Faz 66'dan beri dönen simge yerine küçük aktarım animasyonu (bkz. SyncLoader). */
export function Spinner({ label }: { label?: string }) {
  return <SyncLoader size="compact" title={label ?? tr.common.loading} />;
}

export function EmptyState({ title, hint, action, icon }: { title: ReactNode; hint?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
      {icon && <div className="text-muted">{icon}</div>}
      <p className="font-medium">{title}</p>
      {hint && <p className="max-w-md text-sm text-muted">{hint}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/** Dış bağlantısı bu sürümde kapalı bir motorun açıklaması: her sayfada aynı kutuda görünür (kural 6). */
export function OffNote({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-start gap-2 rounded-lg border border-line bg-panel-2 px-3 py-2 text-sm text-muted", className)}>
      <Info className="mt-0.5 size-4 shrink-0" />
      <span>{children}</span>
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : tr.errors.generic;
  const problems = (error as { problems?: string[] }).problems ?? [];
  return (
    <div className="rounded-lg border border-bad/30 bg-bad-soft px-3 py-2 text-sm text-bad">
      <p>{message}</p>
      {problems.length > 0 && (
        <ul className="mt-1 list-disc pl-5 text-xs">
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Açık/kapalı anahtarı (role="switch"): tıklanınca hemen etki eden ayarlar için; durum görünür.
 * Kapalıyken kenar ve düğme soluk metin renginde (açık temada beyaz kartta da seçilir, devre dışı sanılmaz); açıkken
 * düğme vurgu zeminindeki yazı renginde (iki temada da belirgin). */
export function Switch({ checked, onChange, label, title, disabled }: {
  checked: boolean;
  onChange: (next: boolean) => void;
  /** Erişilebilir ad (görünür etiket yoksa). */
  label: string;
  title?: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      title={title}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        checked ? "border-accent bg-accent" : "border-muted bg-panel-2",
      )}
    >
      <span className={cn("inline-block size-3.5 rounded-full transition-transform", checked ? "translate-x-4.5 bg-accent-ink shadow-sm" : "translate-x-0.5 bg-muted")} />
    </button>
  );
}

/** Yerel <dialog> tabanlı modal (erişilebilir, bağımlılıksız). */
export function Dialog({ open, onClose, title, children, footer, wide }: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  // Pencerenin erişilebilir adı başlıktır: ekran okuyucu pencereyi adıyla duyurur (dialog rolü adı içerikten almaz).
  const titleId = useId();
  // Yerel `close` olayından sonra artar: `open` değişmese de etki yeniden çalışıp DOM'u `open` ile eşitler.
  const [closedTick, setClosedTick] = useState(0);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open, closedTick]);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      // Esc pencereyi tarayıcı düzeyinde kapatmaz: yalnız `onClose` istenir, kapanışa `open` karar verir. Üst bileşen
      // meşgulken (ör. push sürerken) kapatmayı reddederse pencere açık kalır; eskiden DOM'da kapanıp `open` true
      // kaldığı için bir daha açılmıyordu.
      onCancel={(e) => {
        if (e.target !== e.currentTarget) return;
        e.preventDefault();
        onClose();
      }}
      // İç içe pencerede (ör. hücre penceresinin içindeki yayın yeri penceresi) React içteki `close` olayını dıştakine
      // de iletir; Esc yalnız en üstteki pencereyi kapatmalı. Tarayıcı yine de kapattıysa (art arda Esc'te `cancel`
      // atlanabilir) ve `open` hâlâ true ise etki pencereyi yeniden açar.
      onClose={(e) => {
        if (e.target !== e.currentTarget) return;
        onClose();
        setClosedTick((n) => n + 1);
      }}
      className={cn("ui-dialog m-auto w-full rounded-xl border border-line bg-panel p-0 text-ink shadow-2xl", wide ? "max-w-3xl" : "max-w-lg")}
    >
      <header id={titleId} className="ui-dialog-head border-b border-line px-5 py-3.5 text-base font-semibold">{title}</header>
      <div className="max-h-[70vh] overflow-auto px-5 py-4">{children}</div>
      {footer && <footer className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</footer>}
    </dialog>
  );
}

/** Sayfa kapsayıcısı: tüm sayfalarda aynı genişlik ve dikey aralık. Dar sayfa da aynı sütunda soldan başlar;
 * ortalansaydı sayfa değişince başlık yer değiştiriyordu. */
export function Page({ width = "default", className, children }: { width?: "narrow" | "default" | "wide"; className?: string; children: ReactNode }) {
  return (
    // Faz 66: her iç sayfa HUD zemininde (`.hud-skin`): ortak bileşenlerin görünümü yalnız bu kapsamda değişir.
    <div className="hud-page dark hud-skin">
      <div className="hud-fx-scan" aria-hidden />
      <HudBackdrop />
      {/* Faz 85: geniş ekranda (≥1900 px) içerik 80rem'e sıkışmaz; 2K/4K'da kenarlar boş kalıyordu. */}
      <div className={cn("relative mx-auto w-full", width === "wide" ? "max-w-[96rem] min-[1900px]:max-w-[120rem]" : "max-w-7xl min-[1900px]:max-w-[104rem]")}>
        <div className={cn("space-y-4", width === "narrow" && "max-w-4xl", className)}>{children}</div>
      </div>
    </div>
  );
}

export interface TabItem<K extends string> {
  key: K;
  label: ReactNode;
  /** Sekme adının yanında küçük sayaç/rozet. */
  badge?: ReactNode;
}

const tabClass = (on: boolean) =>
  cn(
    "flex shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 px-2.5 py-2 text-ui font-medium transition-colors",
    on ? "border-accent text-accent" : "border-transparent text-muted hover:text-ink",
  );

export type TabSize = { avail: number; widths: number[]; more: number };

/** "Diğer" menüsüne giden sekmelerin sırası: seçili sekme her zaman şeritte kalır, kalan yer soldan doldurulur.
 * Ölçüm yoksa (jsdom, ilk çizim) hepsi şerittedir. */
export function overflowTabs(count: number, selected: number, size: TabSize | null): Set<number> {
  const hidden = new Set<number>();
  if (!size || size.avail <= 0 || size.widths.length !== count) return hidden;
  if (size.widths.reduce((a, b) => a + b, 0) <= size.avail) return hidden;
  let used = size.more + (size.widths[selected] ?? 0);
  size.widths.forEach((w, i) => {
    if (i === selected) return;
    if (hidden.size === 0 && used + w <= size.avail) used += w;
    else hidden.add(i);
  });
  return hidden;
}

/** Sekme şeridi (erişilebilir: tablist/tab). Seçili sekmeyi tutmak çağıranın işidir (bkz. useTabParam).
 * Tek satırdır; sığmayan sekmeler sondaki "Diğer" menüsüne taşınır. İki satıra kırılınca seçili sekmenin çizgisi
 * satır arasında kalıyordu; yatay kaydırmada da sondaki sekmeler (ör. Ayarlar) görünmüyordu.
 * Bütün sekmeler aynı yazı kalınlığında: seçili sekme kalınlaşınca komşuları kayıyordu. */
export function Tabs<K extends string>({ items, value, onChange, className }: { items: TabItem<K>[]; value: K; onChange: (key: K) => void; className?: string }) {
  const boxRef = useRef<HTMLDivElement>(null);
  const measureRef = useRef<HTMLDivElement>(null);
  const moreRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<TabSize | null>(null);
  const [open, setOpen] = useState(false);

  // Sekme genişlikleri görünmez bir kopyadan ölçülür; şerit ya da yazı genişliği değişince yeniden.
  useLayoutEffect(() => {
    const box = boxRef.current;
    const measure = measureRef.current;
    if (!box || !measure) return;
    const read = () => {
      const widths = Array.from(measure.children, (el) => (el as HTMLElement).offsetWidth);
      const more = widths.pop() ?? 0;
      const next = { avail: box.clientWidth, widths, more };
      setSize((old) => (old && old.avail === next.avail && old.more === next.more && old.widths.join() === next.widths.join() ? old : next));
    };
    read();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(read);
    ro.observe(box);
    ro.observe(measure);
    return () => ro.disconnect();
  }, [items]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!moreRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const hidden = overflowTabs(items.length, items.findIndex((t) => t.key === value), size);
  const shownItems = items.filter((_, i) => !hidden.has(i));
  const hiddenItems = items.filter((_, i) => hidden.has(i));
  return (
    <div ref={boxRef} className={cn("relative flex border-b border-line", className)}>
      <div aria-hidden className="pointer-events-none invisible absolute inset-x-0 top-0 h-0 overflow-hidden">
        <div ref={measureRef} className="flex w-max">
          {items.map((t) => (
            <span key={t.key} className={tabClass(false)}>
              {t.label}
              {t.badge}
            </span>
          ))}
          <span className={tabClass(false)}>
            {tr.common.moreTabs}
            <ChevronDown className="size-3.5" />
          </span>
        </div>
      </div>
      <div role="tablist" className="-mb-px flex min-w-0">
        {shownItems.map((t) => (
          <button key={t.key} type="button" role="tab" aria-selected={value === t.key} onClick={() => onChange(t.key)} className={tabClass(value === t.key)}>
            {t.label}
            {t.badge}
          </button>
        ))}
      </div>
      {hiddenItems.length > 0 && (
        <div ref={moreRef} className="relative -mb-px shrink-0">
          <button type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)} className={tabClass(false)}>
            {tr.common.moreTabs}
            <ChevronDown className="size-3.5" />
          </button>
          {open && (
            <div role="menu" className="absolute right-0 top-full z-30 mt-1 min-w-44 rounded-lg border border-line bg-panel p-1 shadow-lg">
              {hiddenItems.map((t) => (
                <button
                  key={t.key}
                  type="button"
                  role="menuitem"
                  className="flex w-full items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-left text-ui text-ink hover:bg-panel-2"
                  onClick={() => {
                    setOpen(false);
                    onChange(t.key);
                  }}
                >
                  {t.label}
                  {t.badge}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** Birkaç seçenekten tek seçim (görünüm, kip): bitişik düğme grubu; seçili olan vurgu renginde. Yüksekliği
 * düğme ve seçim kutularıyla aynıdır (36 px; `sm` 32 px), yan yana dizildiklerinde hizalı durur. */
export function Segmented<K extends string>({ value, options, onChange, label, size = "md" }: {
  value: K;
  options: Record<K, ReactNode>;
  onChange: (key: K) => void;
  /** Ekran okuyucu için grup adı. */
  label?: string;
  size?: "sm" | "md";
}) {
  return (
    <div role="radiogroup" aria-label={label} className="ui-seg inline-flex shrink-0 items-center rounded-lg border border-line bg-panel p-0.5">
      {(Object.keys(options) as K[]).map((k) => (
        <button
          key={k}
          type="button"
          role="radio"
          aria-checked={value === k}
          onClick={() => onChange(k)}
          className={cn(
            "flex items-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-colors",
            size === "sm" ? "h-6.5 px-2.5 text-xs" : "h-7.5 px-3 text-ui",
            value === k ? "bg-accent text-accent-ink" : "text-muted hover:bg-panel-2 hover:text-ink",
          )}
        >
          {options[k]}
        </button>
      ))}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="ui-page-header mb-5 flex flex-wrap items-start justify-between gap-3">
      {/* Başlık bloğu kalan yeri alır; düğmeler ancak başlığa 20rem'den az yer kalınca alt satıra iner. */}
      <div className="min-w-0 flex-[1_1_20rem]">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="ui-page-title text-xl font-semibold tracking-tight">{title}</h1>
          <PageHelp extra={typeof subtitle === "string" ? subtitle : undefined} />
        </div>
        {subtitle && <p className="ui-page-sub mt-1 text-sm text-muted">{typeof subtitle === "string" ? <PageSubtitle text={subtitle} /> : subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** `numeric`: sağa hizalı sayı sütunlarının sırası (başlık da değerle aynı hizada durur). */
export function Table({ head, children, empty, numeric }: { head: ReactNode[]; children: ReactNode; empty?: ReactNode; numeric?: number[] }) {
  return (
    <div className="ui-table overflow-auto rounded-lg border border-line bg-panel">
      <table className="w-full border-collapse text-sm">
        <thead className="bg-panel-2 text-left text-xs text-muted">
          <tr>
            {head.map((h, i) => (
              <th key={i} className={cn("whitespace-nowrap px-3 py-2 font-medium", numeric?.includes(i) && "text-right")}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
      {empty}
    </div>
  );
}

export function Td({ children, className, title }: { children?: ReactNode; className?: string; title?: string }) {
  return <td title={title} className={cn("px-3 py-2 align-top", className)}>{children}</td>;
}

/** Tıklanabilir tablo satırının ana hücresindeki açıcı: satır fareyle açılır, bu düğme aynı işi klavye ve ekran
 * okuyucu için yapar (Tab ile odaklanır, Enter/Space açar). Tıklama satıra geçmez: işleyici iki kez çalışmasın. */
export function RowOpen({ onOpen, children, className, title }: { onOpen: () => void; children: ReactNode; className?: string; title?: string }) {
  return (
    <button
      type="button"
      title={title}
      className={cn("max-w-full text-left hover:underline", className)}
      onClick={(e) => {
        e.stopPropagation();
        onOpen();
      }}
    >
      {children}
    </button>
  );
}

export function Progress({ value }: { value: number | null }) {
  return (
    <div className="ui-progress h-1.5 w-full overflow-hidden rounded-full bg-panel-2 ring-1 ring-line">
      <div
        className={cn("h-full rounded-full bg-accent transition-all", value === null && "w-1/3 animate-pulse")}
        style={value === null ? undefined : { width: `${Math.round(value * 100)}%` }}
      />
    </div>
  );
}
