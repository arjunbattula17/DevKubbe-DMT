// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Sesle yazma kaydı: mikrofonun ham örnekleri (yankı/gürültü bastırma kapalı — Whisper'ın sesini siliyordu) doğrudan
 * toplanır, bitince tarayıcıda 16 kHz tek kanala indirilip düzeyi ayarlanır ve 16 bit WAV'a çevrilir (çekirdekte ffmpeg
 * gerekmesin). Ses yalnız yerel çekirdeğe gider; burada saklanmaz.
 */

export const TARGET_RATE = 16_000;
export const MAX_SECONDS = 120;

/** Float32 örnekleri (−1…1) 16 bit PCM WAV'a çevirir. */
export function encodeWav(samples: Float32Array, rate = TARGET_RATE): Blob {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const str = (o: number, s: string) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  str(0, "RIFF");
  v.setUint32(4, 36 + samples.length * 2, true);
  str(8, "WAVE");
  str(12, "fmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true);          // PCM
  v.setUint16(22, 1, true);          // tek kanal
  v.setUint32(24, rate, true);
  v.setUint32(28, rate * 2, true);
  v.setUint16(32, 2, true);
  v.setUint16(34, 16, true);
  str(36, "data");
  v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const x = Math.max(-1, Math.min(1, samples[i] ?? 0));
    v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}

/** Örnekleri 16 kHz'e indirir. */
async function resample(samples: Float32Array, rate: number): Promise<Float32Array> {
  if (rate === TARGET_RATE || samples.length === 0) return samples;
  const off = new OfflineAudioContext(1, Math.max(1, Math.ceil((samples.length / rate) * TARGET_RATE)), TARGET_RATE);
  const buf = off.createBuffer(1, samples.length, rate);
  buf.copyToChannel(new Float32Array(samples), 0);
  const src = off.createBufferSource();
  src.buffer = buf;
  src.connect(off.destination);
  src.start();
  return (await off.startRendering()).getChannelData(0);
}

/**
 * Kısık kaydı yükseltir (hedef ~0,9; en çok 8 kat). Tepe değeri olarak %99,9'luk dilim alınır: mikrofon açılışındaki
 * tek bir çıtırtı yükseltmeyi engellemesin. Sessizlik yükseltilmez; taşan örnek kırpılır.
 */
export function normalize(samples: Float32Array): Float32Array {
  if (samples.length === 0) return samples;
  const step = Math.max(1, Math.floor(samples.length / 20_000));
  const mags: number[] = [];
  for (let i = 0; i < samples.length; i += step) mags.push(Math.abs(samples[i] ?? 0));
  mags.sort((a, b) => a - b);
  const peak = mags[Math.min(mags.length - 1, Math.floor(mags.length * 0.999))] ?? 0;
  if (peak < 0.01 || peak >= 0.7) return samples;
  const gain = Math.min(8, 0.9 / peak);
  return samples.map((x) => Math.max(-1, Math.min(1, x * gain)));
}

export type MicError = "denied" | "nomic" | "unsupported";

export class MicUnavailable extends Error {
  constructor(public reason: MicError) {
    super(reason);
  }
}

export interface Recording {
  /** Kaydı bitirir; 16 kHz WAV döner. */
  stop(): Promise<Blob>;
  /** Kaydı atar (gönderilmez). */
  cancel(): void;
  /** Anlık ses düzeyi 0…1 (dalga göstergesi için). */
  level(): number;
}

/** Son sözcük kesilmesin diye bırakıldıktan sonra kısa bir süre daha dinlenir. */
const TAIL_MS = 250;

/**
 * Mikrofonu açar; ilk ses örneği gelince döner (arayüz "dinliyor"u ancak ses akarken gösterir, baştaki sözcük
 * kaybolmaz).
 */
export async function startRecording(): Promise<Recording> {
  if (!navigator.mediaDevices?.getUserMedia || typeof AudioContext === "undefined") throw new MicUnavailable("unsupported");
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true },
    });
  } catch (e) {
    const name = e instanceof DOMException ? e.name : "";
    throw new MicUnavailable(name === "NotFoundError" || name === "OverconstrainedError" ? "nomic" : "denied");
  }
  const ctx = new AudioContext();
  if (ctx.state === "suspended") await ctx.resume().catch(() => undefined);
  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 512;
  source.connect(analyser);
  // Ham örnekler: ScriptProcessor (AudioWorklet ayrı modül dosyası ister; WebView2 ve Chrome'da çalışır).
  const proc = ctx.createScriptProcessor(4096, 1, 1);
  const chunks: Float32Array[] = [];
  let taking = true;
  let first: (() => void) | null = null;
  const firstChunk = new Promise<void>((resolve) => { first = resolve; });
  proc.onaudioprocess = (e) => {
    if (!taking) return;
    chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    first?.();
    first = null;
  };
  source.connect(proc);
  proc.connect(ctx.destination); // çıkış sıfırdır; bağlanmazsa işleyici çağrılmaz
  await Promise.race([firstChunk, new Promise((r) => setTimeout(r, 1500))]);

  const data = new Uint8Array(analyser.fftSize);
  const release = () => {
    taking = false;
    proc.onaudioprocess = null;
    source.disconnect();
    proc.disconnect();
    stream.getTracks().forEach((t) => t.stop());
    void ctx.close();
  };
  return {
    stop: async () => {
      await new Promise((r) => setTimeout(r, TAIL_MS));
      const rate = ctx.sampleRate;
      release();
      const all = new Float32Array(chunks.reduce((n, c) => n + c.length, 0));
      let o = 0;
      for (const c of chunks) { all.set(c, o); o += c.length; }
      return encodeWav(normalize(await resample(all, rate)));
    },
    cancel: release,
    level: () => {
      analyser.getByteTimeDomainData(data);
      let peak = 0;
      for (const b of data) peak = Math.max(peak, Math.abs(b - 128));
      return Math.min(1, peak / 90);
    },
  };
}
