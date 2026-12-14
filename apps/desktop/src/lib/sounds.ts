// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Arayüz sesleri (Faz 64): ses dosyası yok, hepsi Web Audio API ile o anda sentezlenir.
 *
 * - `success`: yükselen dört notalı çan arpeji (Do-Mi-Sol-Do, ~1 sn) — widget'ta yeni günün verisi geldi.
 * - `ring`: telefon zili; iki "zırr-zırr" çalma (iki tonlu hızlı titreşim), toplam ~3 sn. Pencereye tıklanınca,
 *   tuşa basılınca, pencere odak alınca ya da `stopRing()` ile hemen kesilir — Gelen Mesajlar.
 * - `notify`: yumuşak tek "ding" — Uygulamalar bildirimi.
 * - `alert`: alçalan iki pes ton — uyarı/hata türündeki bildirim (uygulama, deploy hatası, Claude hatası, kritik bulgu).
 * Faz 66 (bildirim olaylarına bağlı, `features/system/useNotificationSounds.ts`):
 * - `launch`: yükselen süpürme + parlak çan (~1 sn) — Coolify deploy başarıyla bitti.
 * - `siren`: iki tonlu acil alarm (~1,4 sn) — site/uygulama erişilemiyor (site alarmı, Coolify uygulaması düştü).
 * - `ping`: kısa tiz sinyal — görev atandı, bahsedildi, yorum, kontrol kuyruğuna kayıt.
 * - `complete`: yükselen iki notalı çan — Claude düzeltmesi/incelemesi hazır, site/uygulama yeniden ayakta.
 *
 * Tercihler localStorage'da (`pcc.sesler`); widget penceresi aynı kökeni paylaştığı için aynı tercihi okur.
 * Sessiz saatler çekirdek ayarından gelir (`setQuietHours`, Türkiye saati) ve tetiklenen sesleri susturur; "Dene"
 * düğmesi (`force`) tercih ve sessiz saate bakmaz. AudioContext ilk seste oluşturulur. Ortam ses desteklemiyorsa
 * (jsdom, eski WebView) ya da otomatik oynatma engellenirse hiçbir şey çalmaz ve hata fırlatılmaz.
 */

export type SoundName = "success" | "ring" | "notify" | "alert" | "launch" | "siren" | "ping" | "complete";
export type SoundEvent = "widgetDay" | "inbox" | "apps" | "tasks" | "siteAlert" | "deploy" | "claude" | "calendar" | "radar";

/** Ayarlar sırası: iletişim → izleme ve yayın → otomasyon → diğer. */
export const SOUND_EVENTS: readonly SoundEvent[] = ["inbox", "tasks", "siteAlert", "deploy", "claude", "calendar", "radar", "apps", "widgetDay"];
export const SOUND_PREFS_KEY = "pcc.sesler";
/** Her olayın "Dene" düğmesinde çalınan ses. */
export const EVENT_SOUND: Record<SoundEvent, SoundName> = {
  widgetDay: "success", inbox: "ring", apps: "notify",
  tasks: "ping", siteAlert: "siren", deploy: "launch", claude: "complete", calendar: "notify", radar: "ping",
};

export interface SoundPrefs {
  /** Ana anahtar: kapalıyken hiçbir olay ses çalmaz. */
  enabled: boolean;
  /** 0–1. */
  volume: number;
  events: Record<SoundEvent, boolean>;
}

export const DEFAULT_SOUND_PREFS: SoundPrefs = {
  enabled: true,
  volume: 0.6,
  events: { widgetDay: true, inbox: true, apps: true, tasks: true, siteAlert: true, deploy: true, claude: true, calendar: true, radar: true },
};

const CHANGE_EVENT = "pcc:sesler";

function storage(): Storage | null {
  try {
    return typeof window !== "undefined" ? window.localStorage : null;
  } catch {
    return null;
  }
}

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

/** Saklanan değeri doğrular; bozuk ya da eksik alan varsayılana döner. */
export function parseSoundPrefs(raw: string | null): SoundPrefs {
  const d = DEFAULT_SOUND_PREFS;
  if (!raw) return { ...d, events: { ...d.events } };
  let v: unknown;
  try {
    v = JSON.parse(raw);
  } catch {
    v = null;
  }
  const o = v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
  const ev = o.events && typeof o.events === "object" && !Array.isArray(o.events) ? (o.events as Record<string, unknown>) : {};
  const events = { ...d.events };
  for (const k of SOUND_EVENTS) if (typeof ev[k] === "boolean") events[k] = ev[k];
  return {
    enabled: typeof o.enabled === "boolean" ? o.enabled : d.enabled,
    volume: typeof o.volume === "number" && Number.isFinite(o.volume) ? clamp01(o.volume) : d.volume,
    events,
  };
}

let cachedRaw: string | null | undefined;
let cachedPrefs: SoundPrefs = parseSoundPrefs(null);

/** Güncel tercihler. Aynı saklı değer için aynı nesneyi döner (useSyncExternalStore için kararlı). */
export function readSoundPrefs(): SoundPrefs {
  let raw: string | null = null;
  try {
    raw = storage()?.getItem(SOUND_PREFS_KEY) ?? null;
  } catch {
    raw = null;
  }
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    cachedPrefs = parseSoundPrefs(raw);
  }
  return cachedPrefs;
}

export function writeSoundPrefs(prefs: SoundPrefs): void {
  const clean = parseSoundPrefs(JSON.stringify(prefs));
  try {
    storage()?.setItem(SOUND_PREFS_KEY, JSON.stringify(clean));
  } catch {
    // Depolama doluysa ya da kapalıysa tercih yalnız bu oturumda geçerli olmaz; ses yine varsayılanla çalışır.
  }
  if (typeof window !== "undefined") window.dispatchEvent(new Event(CHANGE_EVENT));
}

/** Tercih değişimini dinler: bu pencerede yazılan (`writeSoundPrefs`) ve diğer pencerede yazılan (`storage`). */
export function subscribeSoundPrefs(cb: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const onStorage = (e: StorageEvent) => {
    if (e.key === null || e.key === SOUND_PREFS_KEY) cb();
  };
  window.addEventListener(CHANGE_EVENT, cb);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(CHANGE_EVENT, cb);
    window.removeEventListener("storage", onStorage);
  };
}

// --- Sessiz saatler (çekirdek ayarı `notifications.quiet_*`, Türkiye saati) -----------------------------------

export interface QuietHours {
  enabled: boolean;
  start: string;
  end: string;
}

let quiet: QuietHours | null = null;

export function setQuietHours(q: QuietHours | null): void {
  quiet = q;
}

const hhmm = (s: string): number | null => {
  const m = /^(\d{1,2}):(\d{2})$/.exec(s.trim());
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  return h < 24 && min < 60 ? h * 60 + min : null;
};

/** Türkiye saatiyle günün dakikası (UTC+3, yaz saati yok). */
export function trMinuteOfDay(at: Date): number {
  return Math.floor(((at.getTime() / 60_000 + 180) % 1440 + 1440) % 1440);
}

/** Çekirdekteki `tr_window` ile aynı: [başlangıç, bitiş), gece yarısını aşabilir; başlangıç = bitiş tüm gündür. */
export function isQuietTime(q: QuietHours | null, at: Date = new Date()): boolean {
  if (!q?.enabled) return false;
  const s = hhmm(q.start);
  const e = hhmm(q.end);
  if (s === null || e === null) return false;
  const now = trMinuteOfDay(at);
  if (s < e) return now >= s && now < e;
  return now >= s || now < e;
}

// --- Ses motoru ------------------------------------------------------------------------------------------------

type Ctor = new () => AudioContext;
let ctx: AudioContext | null = null;
let ctxFailed = false;

function audio(): AudioContext | null {
  if (ctx || ctxFailed) return ctx;
  if (typeof window === "undefined") return null;
  const w = window as unknown as { AudioContext?: Ctor; webkitAudioContext?: Ctor };
  const C = w.AudioContext ?? w.webkitAudioContext;
  if (!C) {
    ctxFailed = true;
    return null;
  }
  try {
    ctx = new C();
  } catch {
    ctxFailed = true;
    ctx = null;
  }
  return ctx;
}

/** Ortam Web Audio destekliyor mu (bağlam oluşturmadan). */
export function soundSupported(): boolean {
  if (typeof window === "undefined") return false;
  const w = window as unknown as { AudioContext?: Ctor; webkitAudioContext?: Ctor };
  return Boolean(w.AudioContext ?? w.webkitAudioContext);
}

/** Otomatik oynatma kısıtı: askıdaki bağlam ilk tıklama/tuşta uyandırılır (yalnız bağlam zaten varsa). */
function unlockOnGesture(): void {
  if (typeof window === "undefined") return;
  const wake = () => {
    if (ctx?.state === "suspended") ctx.resume().catch(() => {});
  };
  window.addEventListener("pointerdown", wake, { capture: true, passive: true });
  window.addEventListener("keydown", wake, { capture: true, passive: true });
}
unlockOnGesture();

interface Tone {
  freq: number;
  start: number;
  dur: number;
  gain: number;
  type?: OscillatorType;
  attack?: number;
}

/** Tek ton: hızlı yükselen, üstel sönen zarf. */
function tone(c: AudioContext, out: AudioNode, t: Tone): void {
  const osc = c.createOscillator();
  const g = c.createGain();
  osc.type = t.type ?? "sine";
  osc.frequency.setValueAtTime(t.freq, t.start);
  const attack = t.attack ?? 0.008;
  g.gain.setValueAtTime(0.0001, t.start);
  g.gain.linearRampToValueAtTime(t.gain, t.start + attack);
  g.gain.exponentialRampToValueAtTime(0.0001, t.start + t.dur);
  osc.connect(g);
  g.connect(out);
  osc.start(t.start);
  osc.stop(t.start + t.dur + 0.05);
}

/** Frekansı zaman içinde kayan ton (süpürme). */
function sweep(c: AudioContext, out: AudioNode, from: number, to: number, start: number, dur: number, gain: number, type: OscillatorType = "sawtooth"): void {
  const osc = c.createOscillator();
  const g = c.createGain();
  const lp = c.createBiquadFilter();
  osc.type = type;
  osc.frequency.setValueAtTime(from, start);
  osc.frequency.exponentialRampToValueAtTime(to, start + dur);
  lp.type = "lowpass";
  lp.frequency.setValueAtTime(1800, start);
  g.gain.setValueAtTime(0.0001, start);
  g.gain.linearRampToValueAtTime(gain, start + 0.05);
  g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
  osc.connect(lp);
  lp.connect(g);
  g.connect(out);
  osc.start(start);
  osc.stop(start + dur + 0.05);
}

/** Çan: temel ton + iki üst kısmi (2× ve 3×), üst kısmiler daha çabuk söner. */
function bell(c: AudioContext, out: AudioNode, freq: number, start: number, dur: number, gain: number): void {
  tone(c, out, { freq, start, dur, gain });
  tone(c, out, { freq: freq * 2, start, dur: dur * 0.55, gain: gain * 0.25 });
  tone(c, out, { freq: freq * 3, start, dur: dur * 0.3, gain: gain * 0.08 });
}

/** Sesin süresi (sn) ve çizimi. */
const DESIGNS: Record<SoundName, { length: number; draw: (c: AudioContext, out: AudioNode, t0: number) => void }> = {
  success: {
    length: 1.1,
    draw: (c, out, t0) => {
      [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => bell(c, out, f, t0 + i * 0.09, i === 3 ? 0.9 : 0.5, 0.22));
    },
  },
  notify: {
    length: 0.9,
    draw: (c, out, t0) => bell(c, out, 987.77, t0, 0.85, 0.28),
  },
  alert: {
    length: 0.6,
    draw: (c, out, t0) => {
      tone(c, out, { freq: 440, start: t0, dur: 0.22, gain: 0.22, type: "triangle", attack: 0.01 });
      tone(c, out, { freq: 330, start: t0 + 0.24, dur: 0.32, gain: 0.22, type: "triangle", attack: 0.01 });
    },
  },
  // Deploy bitti: alçaktan tize süpürme, tepede parlak çan.
  launch: {
    length: 1.1,
    draw: (c, out, t0) => {
      sweep(c, out, 180, 1400, t0, 0.55, 0.12);
      bell(c, out, 1567.98, t0 + 0.5, 0.6, 0.2);
    },
  },
  // Acil alarm: iki ton (Mi5/La5) dört kez yer değiştirir; kare yerine üçgen dalga (kulak tırmalamasın).
  siren: {
    length: 1.45,
    draw: (c, out, t0) => {
      for (let k = 0; k < 6; k++) {
        tone(c, out, { freq: k % 2 ? 659.25 : 880, start: t0 + k * 0.23, dur: 0.22, gain: 0.2, type: "triangle", attack: 0.01 });
      }
    },
  },
  // Kısa sinyal: tiz ton + beşli üst kısmi.
  ping: {
    length: 0.3,
    draw: (c, out, t0) => {
      tone(c, out, { freq: 1760, start: t0, dur: 0.18, gain: 0.2 });
      tone(c, out, { freq: 2637, start: t0 + 0.02, dur: 0.12, gain: 0.06 });
    },
  },
  // Tamamlandı: Sol5 → Do6 iki çan.
  complete: {
    length: 0.9,
    draw: (c, out, t0) => {
      bell(c, out, 783.99, t0, 0.45, 0.22);
      bell(c, out, 1046.5, t0 + 0.14, 0.75, 0.24);
    },
  },
  // Telefon zili: her "zırr" 0,4 sn boyunca iki ton (Do6/Mi6) 50 ms'de bir yer değiştirir. İki çalma, her
  // çalmada iki zırr (0,4 açık · 0,2 ara · 0,4 açık), çalmalar arası 1 sn: toplam ~3 sn.
  ring: {
    length: 3.0,
    draw: (c, out, t0) => {
      const bursts = [0, 0.6, 2.0, 2.6];
      for (const b of bursts) {
        for (let k = 0; k < 8; k++) {
          tone(c, out, { freq: k % 2 ? 1318.51 : 1046.5, start: t0 + b + k * 0.05, dur: 0.06, gain: 0.16, type: "triangle", attack: 0.004 });
        }
      }
    },
  },
};

/** Her sesin süresi (sn): ayarlar ekranındaki "çalıyor" göstergesi bu süre kadar yanar. */
export const SOUND_LENGTH: Record<SoundName, number> = Object.fromEntries(
  Object.entries(DESIGNS).map(([k, d]) => [k, d.length]),
) as Record<SoundName, number>;

let ringing: { stop: () => void } | null = null;
/** Kullanıcı pencereye dokununca (tıklama, tuş) zil susar; pencerenin kendisi odak alınca da (`focus`, yakalamasız:
 * yalnız pencere olayı, sayfa içi öğe odağı değil). */
const STOP_TRIGGERS = [["pointerdown", true], ["keydown", true], ["focus", false]] as const;

/** Çalan zili hemen keser (çalmıyorsa bir şey yapmaz). */
export function stopRing(): void {
  ringing?.stop();
}

export function isRinging(): boolean {
  return ringing !== null;
}

/**
 * Sesi çalar. `force` olmadan ana anahtar ve sessiz saat denetlenir. Zil çalarken diğer sesler (ve ikinci zil)
 * çalınmaz. Çaldıysa true döner.
 */
export function playSound(name: SoundName, opts: { force?: boolean } = {}): boolean {
  try {
    const prefs = readSoundPrefs();
    if (!opts.force && (!prefs.enabled || isQuietTime(quiet))) return false;
    if (prefs.volume <= 0 || ringing) return false;
    const c = audio();
    if (!c) return false;
    if (c.state === "suspended") c.resume().catch(() => {});
    const master = c.createGain();
    master.gain.setValueAtTime(prefs.volume, c.currentTime);
    master.connect(c.destination);
    const design = DESIGNS[name];
    design.draw(c, master, c.currentTime + 0.02);
    const cleanup = () => {
      try {
        master.disconnect();
      } catch {
        // zaten bağlı değil
      }
    };
    if (name === "ring") {
      let done = false;
      const stop = () => {
        if (done) return;
        done = true;
        window.clearTimeout(timer);
        for (const [t, capture] of STOP_TRIGGERS) window.removeEventListener(t, stop, capture);
        try {
          master.gain.cancelScheduledValues(c.currentTime);
          master.gain.setValueAtTime(0, c.currentTime);
        } catch {
          // bağlam kapanmış olabilir
        }
        cleanup();
        ringing = null;
      };
      const timer = window.setTimeout(stop, (design.length + 0.3) * 1000);
      for (const [t, capture] of STOP_TRIGGERS) window.addEventListener(t, stop, capture);
      ringing = { stop };
    } else {
      window.setTimeout(cleanup, (design.length + 0.3) * 1000);
    }
    return true;
  } catch {
    return false;
  }
}

/** Olay sesi: ilgili olay anahtarı kapalıysa çalmaz. */
export function playEventSound(event: SoundEvent, name: SoundName = EVENT_SOUND[event]): boolean {
  if (!readSoundPrefs().events[event]) return false;
  return playSound(name);
}

/** Yalnız testler için: motor durumunu sıfırlar. */
export function resetSoundEngineForTests(): void {
  ringing?.stop();
  ringing = null;
  ctx = null;
  ctxFailed = false;
  quiet = null;
  cachedRaw = undefined;
}
