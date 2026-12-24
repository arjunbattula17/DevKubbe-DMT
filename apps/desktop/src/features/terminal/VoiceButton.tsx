// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Terminal penceresindeki mikrofon: bas → konuş → yeniden bas; ses yerel çekirdekte Whisper ile yazıya çevrilir ve
 * oturumun yazma satırına yapıştırılır (Enter'a kullanıcı basar). Model kurulu değilse önce kurulum penceresi açılır.
 * Esc kaydı iptal eder. Düzey göstergesi DOM'a doğrudan yazılır (React çizimi yok).
 */
import { useQueryClient } from "@tanstack/react-query";
import { Mic, Square, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { CoreEndpoint } from "@/bridge/shell";
import { Button, Dialog, ErrorNote, Field, Progress, Select } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { terminalApi, useSpeechStatus, type SpeechStatus } from "./api";
import { MAX_SECONDS, MicUnavailable, startRecording, type Recording } from "./voice";

const t = tr.terminal.voice;
const LANG_KEY = "pcc.terminal.sesDili";
const LANGS = ["tr", "en", "ar", "auto"];

function readLang(): string {
  try {
    const v = window.localStorage.getItem(LANG_KEY);
    return v && LANGS.includes(v) ? v : "tr";
  } catch {
    return "tr";
  }
}

const mb = (bytes: number | null | undefined) => (bytes ? String(Math.round(bytes / 1_000_000)) : "0");
const clock = (sec: number) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;

type Phase = "idle" | "recording" | "working";

export function VoiceButton({ ep, disabled, onText, onNote }: {
  ep: CoreEndpoint;
  disabled?: boolean;
  /** Çevrilen metin (boş değil): yazma satırına yapıştırılır. */
  onText: (text: string) => void;
  /** Kısa durum bildirimi (çubuktaki not alanı). */
  onNote: (msg: string) => void;
}) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [setupOpen, setSetupOpen] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [seconds, setSeconds] = useState(0);
  const [lang, setLang] = useState(readLang);
  const rec = useRef<Recording | null>(null);
  const btn = useRef<HTMLDivElement>(null);
  const status = useSpeechStatus(ep, true);

  // Sayfadan çıkılırsa açık kayıt atılır (mikrofon kapanır).
  useEffect(() => () => rec.current?.cancel(), []);

  const begin = async () => {
    setError(null);
    void terminalApi.speechWarm(ep).catch(() => undefined);
    try {
      rec.current = await startRecording();
      setSeconds(0);
      setPhase("recording");
    } catch (e) {
      setError(e instanceof MicUnavailable ? new Error(e.reason === "nomic" ? t.noMic : t.micDenied) : e);
    }
  };

  const finish = async () => {
    const r = rec.current;
    if (!r) return;
    rec.current = null;
    setPhase("working");
    try {
      const wav = await r.stop();
      const res = await terminalApi.transcribe(ep, wav, lang);
      if (res.text) {
        onText(res.text);
        onNote(t.inserted);
      } else {
        onNote(t.empty);
      }
    } catch (e) {
      setError(e);
    } finally {
      setPhase("idle");
    }
  };

  const cancel = () => {
    rec.current?.cancel();
    rec.current = null;
    setPhase("idle");
  };

  // Kayıt sürerken süre ve düzey (CSS değişkeni) güncellenir; süre dolunca kendiliğinden biter.
  useEffect(() => {
    if (phase !== "recording") return;
    const started = Date.now();
    let raf = 0;
    const tick = () => {
      const level = rec.current?.level() ?? 0;
      btn.current?.style.setProperty("--trm-mic-level", level.toFixed(3));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    const timer = window.setInterval(() => {
      const s = Math.floor((Date.now() - started) / 1000);
      setSeconds(s);
      if (s >= MAX_SECONDS) void finish();
    }, 250);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        cancel();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      cancelAnimationFrame(raf);
      window.clearInterval(timer);
      window.removeEventListener("keydown", onKey, true);
    };
    // finish/cancel yalnız kayıt başında bağlanır (ref üzerinden çalışırlar).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase]);

  const click = () => {
    if (phase === "recording") return void finish();
    if (phase === "working") return;
    if (status.data?.state !== "ready") {
      setSetupOpen(true);
      return;
    }
    void begin();
  };

  const label = phase === "recording" ? t.stop : t.start;
  return (
    <>
      <div ref={btn} className="trm-mic" data-phase={phase}>
        {phase === "recording" && (
          <>
            <span className="trm-mic-time hud-mono" role="status">{t.recording(clock(seconds))}</span>
            <button type="button" className="trm-mic-cancel" aria-label={t.cancel} title={t.cancel} onClick={cancel}>
              <X className="size-3" aria-hidden />
            </button>
          </>
        )}
        {phase === "working" && <span className="trm-mic-time hud-mono" role="status">{t.working}</span>}
        {phase === "idle" && (
          <button type="button" className="trm-mic-lang hud-mono" title={t.language} aria-label={t.language} onClick={() => setSetupOpen(true)}>
            {lang === "auto" ? "AUTO" : lang.toUpperCase()}
          </button>
        )}
        <button type="button" className="trm-mic-btn" aria-label={label} title={phase === "idle" ? t.startHint : label}
          aria-pressed={phase === "recording"} disabled={disabled || phase === "working"} onClick={click}>
          {phase === "recording" ? <Square className="size-3.5" aria-hidden /> : <Mic className="size-4" aria-hidden />}
        </button>
      </div>
      {Boolean(error) && (
        <div className="trm-mic-error"><ErrorNote error={error} /></div>
      )}
      <SetupDialog open={setupOpen} ep={ep} status={status.data} lang={lang}
        onLang={(v) => {
          setLang(v);
          try { window.localStorage.setItem(LANG_KEY, v); } catch { /* yalnız bu açılış */ }
        }}
        onClose={() => setSetupOpen(false)}
        onStart={() => { setSetupOpen(false); void begin(); }} />
    </>
  );
}

function SetupDialog({ open, ep, status, lang, onLang, onClose, onStart }: {
  open: boolean;
  ep: CoreEndpoint;
  status: SpeechStatus | undefined;
  lang: string;
  onLang: (v: string) => void;
  onClose: () => void;
  onStart: () => void;
}) {
  const qc = useQueryClient();
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const state = status?.state;
  const downloading = Boolean(status?.downloading) || state === "downloading";
  const install = async (model: string) => {
    setErr(null);
    setBusy(model);
    try {
      qc.setQueryData(["terminal", "speech"], await terminalApi.speechInstall(ep, model));
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(null);
    }
  };
  const ratio = status?.downloaded_bytes && status.size_bytes ? Math.min(1, status.downloaded_bytes / status.size_bytes) : null;
  return (
    <Dialog open={open} onClose={onClose} title={t.setupTitle}
      footer={(
        <>
          <Button variant="ghost" onClick={onClose}>{tr.common.close}</Button>
          {state === "ready" ? (
            <Button variant="primary" icon={<Mic className="size-4" />} onClick={onStart}>{t.start}</Button>
          ) : (
            <Button variant="primary" disabled={!status?.available || downloading} busy={busy === "turbo" || downloading}
              onClick={() => void install("turbo")}>
              {t.installRecommended}
            </Button>
          )}
        </>
      )}>
      <div className="space-y-3 text-sm">
        <p>{t.setupIntro}</p>
        {status && !status.available && <p className="text-warn">{t.setupUnavailable}</p>}
        {status?.available && state !== "ready" && !downloading && <p className="text-warn">{t.needModel}</p>}
        <div className="space-y-2">
          <p className="hud-mono text-xs text-muted">{t.modelsTitle}</p>
          {(status?.models ?? []).map((m) => {
            const info = t.models[m.id];
            const loading = downloading && status?.target === m.id;
            return (
              <div key={m.id} className="trm-mic-model" data-active={status?.model === m.id ? "" : undefined}>
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{info?.name ?? m.id}</p>
                  <p className="text-xs text-muted">{info?.note} {t.modelSize(mb(m.size_bytes))}</p>
                  {loading && (
                    <div className="mt-1 space-y-1">
                      <Progress value={ratio} />
                      <p className="hud-mono text-xs text-muted">{t.downloading(mb(status?.downloaded_bytes), mb(status?.size_bytes))}</p>
                    </div>
                  )}
                </div>
                {status?.model === m.id ? (
                  <span className="hud-mono text-xs text-ok">{t.modelActive}</span>
                ) : m.installed ? (
                  <span className="hud-mono text-xs text-muted">{t.modelInstalled}</span>
                ) : (
                  <Button size="sm" variant={m.id === "turbo" ? "primary" : "secondary"}
                    disabled={!status?.available || downloading} busy={busy === m.id || loading}
                    onClick={() => void install(m.id)}>
                    {t.install}
                  </Button>
                )}
              </div>
            );
          })}
          {state === "ready" && status?.model !== "turbo" && <p className="text-xs text-muted">{t.modelBetter}</p>}
          {status?.gpu?.present && (
            <div className="trm-mic-model" data-active={status.gpu.active ? "" : undefined}>
              <div className="min-w-0 flex-1">
                <p className="font-medium">{t.gpuTitle}</p>
                <p className="text-xs text-muted">{t.gpuNote} {t.gpuSize(mb(status.gpu.size_bytes))}</p>
                {status.gpu.failed && <p className="text-xs text-warn">{status.gpu.failed}</p>}
                {downloading && status.target === "gpu" && (
                  <div className="mt-1 space-y-1">
                    <Progress value={ratio} />
                    <p className="hud-mono text-xs text-muted">{t.downloading(mb(status.downloaded_bytes), mb(status.size_bytes))}</p>
                  </div>
                )}
              </div>
              {status.gpu.active ? (
                <span className="hud-mono text-xs text-ok">{t.gpuActive}</span>
              ) : status.gpu.installed ? (
                <span className="hud-mono text-xs text-muted">{t.gpuReady}</span>
              ) : (
                <Button size="sm" variant="primary" disabled={!status.available || downloading}
                  busy={busy === "gpu" || (downloading && status.target === "gpu")} onClick={() => void install("gpu")}>
                  {t.install}
                </Button>
              )}
            </div>
          )}
        </div>
        {state === "ready" && <p className="text-ok">{t.ready}</p>}
        {status?.error && <p className="text-bad">{status.error}</p>}
        <Field label={t.language}>
          <Select value={lang} onChange={(e) => onLang(e.target.value)}>
            {LANGS.map((l) => <option key={l} value={l}>{t.languages[l] ?? l}</option>)}
          </Select>
        </Field>
        {Boolean(err) && <ErrorNote error={err} />}
      </div>
    </Dialog>
  );
}
