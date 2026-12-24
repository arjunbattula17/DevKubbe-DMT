// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** HUD sinyal parçaları (Faz 66): sayfalara gerçek durumu gösteren küçük, hafif animasyonlar.
 * - `HudPulse`: EKG nabız çizgisi (Sistem Durumu). Renk ve hız yalnız ölçülmüş durumdan; ölçülmediyse düz, soluk çizgi.
 * - `HudQueue`: kuyruk şeridi (Arka Plan İşleri). Her ışık gerçek bir iş: çalışan dönen halka, bekleyen yanıp söner;
 *   kapasite uydurulmaz (boş yuva çizilmez).
 * Yalnız CSS (stroke-dashoffset / transform / opacity); azaltılmış harekette durur. Stiller `hud-skin.css`. */
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";

const s = tr.hud.signals;

export type PulseTone = "ok" | "warn" | "bad" | "idle";

export function HudPulse({ tone }: { tone: PulseTone }) {
  return (
    <span className="hud-pulse" data-tone={tone} role="img" aria-label={s.pulse[tone]} title={s.pulse[tone]}>
      <svg viewBox="0 0 120 28" preserveAspectRatio="none" aria-hidden>
        <path className="hud-pulse-base" d="M0 14 H120" />
        {tone !== "idle" && (
          <path
            className="hud-pulse-line"
            pathLength={100}
            d="M0 14 H34 L40 14 L44 4 L50 24 L55 9 L59 14 H80 L84 11 L88 14 H120"
          />
        )}
      </svg>
    </span>
  );
}

const MAX_LIGHTS = 24;

export function HudQueue({ running, queued, retrying = 0 }: { running: number; queued: number; retrying?: number }) {
  const r = Math.min(running, MAX_LIGHTS);
  const w = Math.min(retrying, MAX_LIGHTS - r);
  const q = Math.min(queued, MAX_LIGHTS - r - w);
  const more = running + retrying + queued - r - w - q;
  const idle = running + retrying + queued === 0;
  return (
    <div className="hud-queue" data-idle={idle}>
      <span className="hud-queue-label">{s.queue}</span>
      <div className="hud-queue-lights" role="img" aria-label={idle ? s.queueIdle : s.queueState(running, queued, retrying)}>
        {idle && <span className="hud-queue-idle">{s.queueIdle}</span>}
        {Array.from({ length: r }, (_, i) => <i key={`r${i}`} data-k="run" />)}
        {Array.from({ length: w }, (_, i) => <i key={`w${i}`} data-k="retry" />)}
        {Array.from({ length: q }, (_, i) => <i key={`q${i}`} data-k="wait" style={{ animationDelay: `${(i * 0.15).toFixed(2)}s` }} />)}
        {more > 0 && <span className="hud-queue-more">{s.more(more)}</span>}
      </div>
      {!idle && <span className="hud-queue-count hud-mono">{sayi(running + retrying + queued)}</span>}
    </div>
  );
}

export type LinkState = "on" | "warn" | "off";

/** Hat şeridi: adlandırılmış duraklar ve aralarında bant. Bant yalnız gerçekten bekleyen/süren iş varsa akar
 * (`on`/`warn`); bilinmiyorsa ya da iş yoksa durur (`off`). Ör. Yayın: YEREL → GITHUB → COOLIFY → CANLI. */
export function HudFlow({ label, nodes, links, title, on }: { label: string; nodes: readonly string[]; links: LinkState[]; title?: string; on?: boolean[] }) {
  return (
    <div className="hud-flowline" role="img" aria-label={title ?? label} title={title}>
      <span className="hud-queue-label">{label}</span>
      <div className="hud-flowline-track">
        {nodes.map((n, i) => (
          <span key={n} className="hud-flowline-seg">
            <span className="hud-flowline-node" data-on={on ? on[i] : i > 0 ? links[i - 1] !== "off" : links[0] !== "off"}>{n}</span>
            {i < nodes.length - 1 && <i className="hud-flowline-belt" data-state={links[i] ?? "off"} />}
          </span>
        ))}
      </div>
    </div>
  );
}

export type MeterTone = "cyan" | "teal" | "amber" | "red" | "magenta" | "dim";
export interface MeterPart { key: string; label: string; /** null: ölçülmedi, "—" yazılır. */ value: number | null; tone: MeterTone }

/** Dağılım ölçeği: parçalar gerçek sayılarla orantılı, girişte soldan dolar; toplam 0 ise boş ve sakin (uydurma yok).
 * Lejant parçaları `onPick` verilirse süzgeç düğmesidir. */
export function HudMeter({ label, parts, onPick, active, legend = true }: {
  label: string; parts: MeterPart[]; onPick?: (key: string) => void; active?: string | null;
  /** false: lejant çizilmez (aynı sayılar sayfada zaten kartlarda yazıyorsa); çubuğun erişilebilir adı yine tam. */
  legend?: boolean;
}) {
  const total = parts.reduce((a, p) => a + (p.value ?? 0), 0);
  const yaz = (p: MeterPart) => (p.value === null ? tr.common.dash : sayi(p.value));
  return (
    <div className="hud-meter" data-empty={total === 0}>
      <span className="hud-queue-label">{label}</span>
      <div className="hud-meter-bar" role="img" aria-label={`${label}: ${parts.map((p) => `${p.label} ${yaz(p)}`).join(", ")}`}>
        {total > 0 && parts.filter((p) => (p.value ?? 0) > 0).map((p, i) => (
          <i key={p.key} data-tone={p.tone} style={{ flexGrow: p.value ?? 0, animationDelay: `${(i * 0.08).toFixed(2)}s` }} />
        ))}
      </div>
      {legend && <ul className="hud-meter-legend">
        {parts.map((p) => (
          <li key={p.key} data-tone={p.tone}>
            {onPick ? (
              <button type="button" aria-pressed={active === p.key} onClick={() => onPick(p.key)}>
                <i aria-hidden />{p.label}<b className="hud-mono">{yaz(p)}</b>
              </button>
            ) : (
              <span><i aria-hidden />{p.label}<b className="hud-mono">{yaz(p)}</b></span>
            )}
          </li>
        ))}
      </ul>}
    </div>
  );
}

/** Mini radar: tarama durumu. clean = turkuaz tarama, issues = kırmızı yanıp sönen hedef, idle = taranmadı (dönmez). */
export function HudRadar({ state, title }: { state: "clean" | "issues" | "idle"; title?: string }) {
  return (
    <span className="hud-radar" data-state={state} title={title} aria-hidden>
      <i className="hud-radar-sweep" />
      {state === "issues" && <i className="hud-radar-blip" />}
    </span>
  );
}

/** Bağlantı sinyali: bağlıysa iki uç arasında dalga akar; bağlı değilse kesik çizgi. */
export function HudLink({ connected, from, to, title }: { connected: boolean; from: string; to: string; title: string }) {
  return (
    <div className="hud-link-sig" data-on={connected} role="img" aria-label={title} title={title}>
      <span className="hud-flowline-node" data-on={connected}>{from}</span>
      <span className="hud-link-wire"><i /><i /><i /></span>
      <span className="hud-flowline-node" data-on={connected}>{to}</span>
    </div>
  );
}

/** Trend çizgisi: değerler gerçek seriden; girişte soldan çizilir, son nokta atar. Seri yoksa çizilmez. */
export function HudSpark({ label, values, caption }: { label: string; values: number[]; caption?: string }) {
  if (values.length < 2) return null;
  const max = Math.max(...values, 1);
  const pts = values.map((v, i) => `${((i / (values.length - 1)) * 300).toFixed(1)},${(38 - (v / max) * 34).toFixed(1)}`);
  const last = (pts[pts.length - 1] ?? "300,38").split(",");
  return (
    <div className="hud-spark">
      <span className="hud-queue-label">{label}</span>
      <svg viewBox="0 0 300 40" preserveAspectRatio="none" role="img" aria-label={caption ?? label}>
        <polygon className="hud-spark-area" points={`0,40 ${pts.join(" ")} 300,40`} />
        <polyline className="hud-spark-line" pathLength={100} points={pts.join(" ")} />
        <circle className="hud-spark-dot" cx={last[0]} cy={last[1]} r={3} />
      </svg>
      {caption && <span className="hud-spark-cap hud-mono">{caption}</span>}
    </div>
  );
}
