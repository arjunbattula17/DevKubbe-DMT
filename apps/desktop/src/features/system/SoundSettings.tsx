// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Ses ayarları (Faz 64; Faz 66: HUD "ses konsolu"): ana anahtar, ses düzeyi ve olay başına anahtar + "Dene".
 * Tercihler localStorage'da (`pcc.sesler`, bkz. lib/sounds.ts); widget penceresi aynı tercihi okur. Ayarlar
 * sayfasına yerleşimi ana sayfa yapar. Olaylar gruplu (iletişim / izleme ve yayın / otomasyon / diğer); her satırda
 * sesin adı ve dalga imzası, "Dene"ye basınca sesin süresi boyunca satırın ekolayzırı oynar. Stiller `sound-hud.css`.
 */
import { Play } from "lucide-react";
import { type CSSProperties, useState, useSyncExternalStore } from "react";
import { useSettings } from "@/api/hooks";
import { Button, Switch } from "@/components/ui";
import { tr } from "@/i18n/tr";
import {
  EVENT_SOUND,
  isQuietTime,
  playSound,
  readSoundPrefs,
  SOUND_LENGTH,
  type SoundEvent,
  type SoundName,
  type SoundPrefs,
  soundSupported,
  subscribeSoundPrefs,
  writeSoundPrefs,
} from "@/lib/sounds";
import "./sound-hud.css";

const s = tr.sounds;

/** Olay grupları (ayarlar sırası `SOUND_EVENTS` ile aynı). */
const GROUPS: { key: string; events: SoundEvent[] }[] = [
  { key: "contact", events: ["inbox", "tasks"] },
  { key: "watch", events: ["siteAlert", "deploy"] },
  // Kontrol Takvimi sesi yok: takvim bildirimleri akışa girmez (2026-11-23, `notifications.FEED_HIDDEN_KINDS`).
  { key: "auto", events: ["claude", "radar"] },
  { key: "other", events: ["apps", "widgetDay"] },
];

/** Sesin görsel imzası (12 çubuk, 0–8): sesin biçimini anımsatır; süs, ölçüm değil. */
const SIGNATURE: Record<SoundName, number[]> = {
  success: [2, 3, 4, 5, 6, 7, 8, 7, 6, 5, 4, 3],
  ring: [8, 2, 8, 2, 0, 0, 8, 2, 8, 2, 0, 0],
  notify: [8, 7, 6, 5, 4, 3, 2, 2, 1, 1, 1, 0],
  alert: [7, 7, 7, 0, 5, 5, 5, 5, 0, 0, 0, 0],
  launch: [1, 2, 3, 4, 5, 6, 7, 8, 8, 6, 4, 2],
  siren: [6, 3, 6, 3, 6, 3, 6, 3, 6, 3, 6, 3],
  ping: [8, 4, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  complete: [5, 5, 4, 3, 0, 7, 7, 6, 5, 4, 3, 2],
};

function useSoundPrefs(): [SoundPrefs, (next: SoundPrefs) => void] {
  const prefs = useSyncExternalStore(subscribeSoundPrefs, readSoundPrefs, readSoundPrefs);
  return [prefs, writeSoundPrefs];
}

function Wave({ sound, playing }: { sound: SoundName; playing: boolean }) {
  return (
    <span className="snd-wave" data-playing={playing} aria-hidden>
      {SIGNATURE[sound].map((h, i) => (
        <i key={i} style={{ "--h": h, "--i": i } as CSSProperties} />
      ))}
    </span>
  );
}

export function SoundSettingsCard() {
  const [prefs, save] = useSoundPrefs();
  const [playing, setPlaying] = useState<SoundEvent | null>(null);
  const settings = useSettings().data;
  const quiet =
    settings !== undefined &&
    isQuietTime({
      enabled: Boolean(settings["notifications.quiet_enabled"]),
      start: String(settings["notifications.quiet_start"] ?? ""),
      end: String(settings["notifications.quiet_end"] ?? ""),
    });
  const supported = soundSupported();
  const percent = Math.round(prefs.volume * 100);
  const setEvent = (key: SoundEvent, on: boolean) => save({ ...prefs, events: { ...prefs.events, [key]: on } });
  const test = (key: SoundEvent) => {
    const sound = EVENT_SOUND[key];
    if (!playSound(sound, { force: true })) return;
    setPlaying(key);
    window.setTimeout(() => setPlaying((p) => (p === key ? null : p)), SOUND_LENGTH[sound] * 1000);
  };

  return (
    <section className="ui-card snd-console" data-on={prefs.enabled} aria-label={s.title}>
      <header className="snd-head">
        <div className="snd-head-title">
          <span className="snd-console-tag">{s.hud.console}</span>
          <h2 className="snd-h2">{s.title}</h2>
        </div>
        <span className="snd-led" data-state={!prefs.enabled ? "off" : quiet ? "quiet" : "on"} aria-hidden />
        <Switch checked={prefs.enabled} label={s.master} title={s.master} onChange={(enabled) => save({ ...prefs, enabled })} />
      </header>
      <div className="snd-body">
        <p className="snd-intro">{s.intro}</p>
        {!supported ? (
          <p className="snd-note" data-tone="warn">{s.unsupported}</p>
        ) : !prefs.enabled ? (
          <p className="snd-note">{s.masterOff}</p>
        ) : quiet ? (
          <p className="snd-note" data-tone="info">{s.quietNow}</p>
        ) : null}

        <label className="snd-volume">
          <span className="snd-label">{s.volume}</span>
          <input
            type="range"
            min={0}
            max={100}
            step={5}
            value={percent}
            aria-label={s.volume}
            className="snd-range"
            style={{ "--p": `${percent}%` } as CSSProperties}
            onChange={(e) => save({ ...prefs, volume: Number(e.target.value) / 100 })}
          />
          <span className="snd-level" aria-hidden>
            {Array.from({ length: 10 }, (_, i) => <i key={i} data-lit={i < Math.round(percent / 10)} />)}
          </span>
          <span className="snd-percent hud-mono">{s.volumeValue(percent)}</span>
        </label>

        {GROUPS.map((g) => (
          <div key={g.key} className="snd-group">
            <h3 className="snd-group-title">{s.hud.groups[g.key]}</h3>
            <ul className="snd-rows">
              {g.events.map((key) => {
                const ev = s.events[key];
                const sound = EVENT_SOUND[key];
                const on = prefs.enabled && prefs.events[key];
                return (
                  <li key={key} className="snd-row" data-on={on} data-playing={playing === key}>
                    <Switch checked={prefs.events[key]} label={ev.label} disabled={!prefs.enabled} onChange={(v) => setEvent(key, v)} />
                    <span className="snd-row-text">
                      <span className="snd-row-label">{ev.label}</span>
                      <span className="snd-row-hint">{ev.hint}</span>
                    </span>
                    <span className="snd-row-sound">
                      <Wave sound={sound} playing={playing === key} />
                      <span className="snd-tag hud-mono">{playing === key ? s.hud.playing : s.hud.sound[sound]}</span>
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={<Play className="size-3.5" />}
                      title={s.testHint(ev.label)}
                      aria-label={s.testHint(ev.label)}
                      disabled={!supported || prefs.volume <= 0}
                      onClick={() => test(key)}
                    >
                      {s.test}
                    </Button>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}
