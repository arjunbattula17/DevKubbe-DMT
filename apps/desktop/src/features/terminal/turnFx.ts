// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Yapay zeka oturumunda "tur" görselleri (Faz 84e): mesaj gönderilince (Enter) iletim dalgası, çıktı akarken tarama ışığı
 * ve dönen çerçeve, çıktı durunca "sıra sizde" süpürmesi. Hepsi yalnız ÖLÇÜLMÜŞ olaydan: kullanıcının bastığı Enter ve
 * bu ekrana gerçekten gelen çıktı baytları. Aracın ne düşündüğü uydurulmaz; çıktı durursa "sıra sizde" denir (bitti değil).
 * React yeniden çizimi yapılmaz: denetleyici kendi DOM düğümlerine öznitelik/metin yazar (çıktı saniyede yüzlerce parça).
 */
import { tr } from "@/i18n/tr";

export type TurnPhase = "idle" | "sent" | "working" | "waiting";

export interface TurnState {
  phase: TurnPhase;
  /** Enter'a basılan an; tur yoksa null. */
  sentAt: number | null;
  /** Son Enter anı (iletim dalgası bundan sayılır). */
  firedAt: number;
  /** Son çıktının geldiği an. */
  lastOut: number;
  /** Bu turda gelen bayt. */
  bytes: number;
  /** Tur bittiyse süresi (ilk Enter → son çıktı) ve bitiş anı. */
  doneMs: number | null;
  doneAt: number | null;
}

/** İletim dalgasının süresi. */
export const SENT_MS = 650;
/** Bu kadar çıktı gelmezse tur biter ("sıra sizde"). */
export const QUIET_MS = 1800;
/** "Sıra sizde" göstergesinin ekranda kalma süresi. */
export const WAIT_SHOW_MS = 4500;

export const initialTurn = (): TurnState => ({ phase: "idle", sentAt: null, firedAt: 0, lastOut: 0, bytes: 0, doneMs: null, doneAt: null });

export function turnSend(s: TurnState, now: number): TurnState {
  // Çalışırken yeniden Enter: tur sürer (süre ilk Enter'dan sayılır), dalga yine oynar.
  if (s.sentAt !== null) return { ...s, phase: "sent", firedAt: now, lastOut: now };
  return { phase: "sent", sentAt: now, firedAt: now, lastOut: now, bytes: 0, doneMs: null, doneAt: null };
}

export function turnOutput(s: TurnState, n: number, now: number): TurnState {
  if (s.sentAt === null) return s; // tur dışı çıktı (yazarken yankı, geçmişin yeniden okunması) sayılmaz
  return { ...s, bytes: s.bytes + n, lastOut: now };
}

export function turnTick(s: TurnState, now: number): TurnState {
  if (s.sentAt === null) {
    if (s.phase === "waiting" && s.doneAt !== null && now - s.doneAt >= WAIT_SHOW_MS) return { ...s, phase: "idle" };
    return s;
  }
  if (s.phase === "sent" && now - s.firedAt < SENT_MS) return s;
  if (now - s.lastOut < QUIET_MS) return s.phase === "working" ? s : { ...s, phase: "working" };
  return { ...s, phase: "waiting", sentAt: null, doneMs: Math.max(0, s.lastOut - s.sentAt), doneAt: now };
}

export function fmtElapsed(ms: number): string {
  const sec = ms / 1000;
  if (sec < 60) return `${sec.toFixed(1)} sn`;
  const m = Math.floor(sec / 60);
  return `${m} dk ${String(Math.floor(sec % 60)).padStart(2, "0")} sn`;
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

const BINS = 40;
const TICK_MS = 100;

/** Tur görsellerinin DOM denetleyicisi. `root` = `.trm-view`; içindeki `.trm-fx-*` düğümleri React çizer. */
export class TurnFx {
  private s = initialTurn();
  private bins: number[] = new Array<number>(BINS).fill(0);
  private acc = 0;
  private timer: ReturnType<typeof setInterval> | null = null;
  private typingTimer: ReturnType<typeof setTimeout> | null = null;
  private readonly label: HTMLElement | null;
  private readonly time: HTMLElement | null;
  private readonly size: HTMLElement | null;
  private readonly wave: HTMLCanvasElement | null;

  constructor(private readonly root: HTMLElement, private accent: string) {
    this.label = root.querySelector(".trm-fx-label");
    this.time = root.querySelector(".trm-fx-time");
    this.size = root.querySelector(".trm-fx-size");
    this.wave = root.querySelector(".trm-fx-wave");
    root.dataset.phase = "idle";
  }

  setAccent(accent: string) {
    this.accent = accent;
  }

  /** Enter: iletim dalgası imlecin olduğu yerden yükselir. */
  send(x: number, y: number) {
    this.s = turnSend(this.s, Date.now());
    this.root.style.setProperty("--fx-x", `${Math.round(x)}px`);
    this.root.style.setProperty("--fx-y", `${Math.round(y)}px`);
    // Animasyonu yeniden başlat (öznitelik kaldır → yeniden akış → koy).
    delete this.root.dataset.fire;
    void this.root.offsetWidth;
    this.root.dataset.fire = String(Date.now() % 2);
    this.bins.fill(0);
    this.acc = 0;
    this.render();
    this.start();
  }

  /** Yazarken giriş satırı parlar (Enter'sız tuş). */
  typing() {
    this.root.dataset.typing = "1";
    if (this.typingTimer) clearTimeout(this.typingTimer);
    this.typingTimer = setTimeout(() => {
      delete this.root.dataset.typing;
      this.typingTimer = null;
    }, 550);
  }

  output(n: number) {
    if (this.s.sentAt === null) return;
    this.s = turnOutput(this.s, n, Date.now());
    this.acc += n;
  }

  private start() {
    if (this.timer) return;
    this.timer = setInterval(() => this.step(), TICK_MS);
  }

  private stop() {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }

  private step() {
    this.bins.push(this.acc);
    this.bins.shift();
    this.acc = 0;
    this.s = turnTick(this.s, Date.now());
    this.render();
    if (this.s.phase === "idle") this.stop();
  }

  private render() {
    const s = this.s;
    const L = tr.terminal.fx;
    if (this.root.dataset.phase !== s.phase) this.root.dataset.phase = s.phase;
    if (this.label) this.label.textContent = s.phase === "idle" ? "" : L.phase[s.phase];
    const elapsed = s.sentAt !== null ? Date.now() - s.sentAt : s.doneMs;
    if (this.time) this.time.textContent = elapsed === null ? "" : fmtElapsed(elapsed);
    if (this.size) this.size.textContent = s.phase === "idle" ? "" : L.received(fmtBytes(s.bytes));
    this.draw();
  }

  private draw() {
    const c = this.wave;
    if (!c) return;
    const ctx = c.getContext?.("2d");
    if (!ctx) return; // jsdom / çizim yok
    const dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth || 96;
    const h = c.clientHeight || 18;
    if (c.width !== Math.round(w * dpr)) c.width = Math.round(w * dpr);
    if (c.height !== Math.round(h * dpr)) c.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const max = Math.max(...this.bins, 1);
    const bw = w / BINS;
    for (let i = 0; i < BINS; i++) {
      const v = this.bins[i] ?? 0;
      // Karekök ölçek: küçük çıktı da görünsün; hiç çıktı yoksa yalnız taban noktası.
      const bh = v > 0 ? Math.max(2, Math.sqrt(v / max) * (h - 2)) : 1;
      ctx.globalAlpha = 0.25 + 0.75 * (i / BINS);
      ctx.fillStyle = this.accent;
      ctx.fillRect(i * bw + 0.5, (h - bh) / 2, Math.max(1, bw - 1.5), bh);
    }
    ctx.globalAlpha = 1;
  }

  dispose() {
    this.stop();
    if (this.typingTimer) clearTimeout(this.typingTimer);
  }
}
