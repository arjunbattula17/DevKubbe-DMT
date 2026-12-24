// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Commit & Push & Deploy yayın hattı (Faz 66 tasarımı; yalnız görünüm, veri ve davranış aynı).
 * YEREL → COMMIT → PUSH · GITHUB → COOLIFY → CANLI. Her durakta sayı ve proje ışıkları (her ışık bir proje, adı
 * ipucunda) gerçek veriden: yerel depo durumu, uzak tarama, Coolify uygulamaları ve deploy sırası. Ölçülmemiş durak
 * "—" yazar ve soluk kalır (kural 6); bant yalnız o aşamada gerçekten bekleyen iş varsa akar, paket yalnız gerçek
 * geçişte (ör. commit/push bekleyen azaldı, deploy başladı) oynar.
 * `RowTrack`: proje satırındaki 5 bölmeli küçük aşama göstergesi (metin düğümü yok, adı satırda zaten yazılı).
 * Fikir: CI/CD aşama hatları (GitHub Actions/ArgoCD senkron + sağlık ayrımı, ServiceNow renk kodlu aşamalar);
 * kod bu proje için yazıldı, yalnız CSS + rAF. Stiller `release-hud.css` (`rel-` öneki). */
import { useEffect, useRef, useState } from "react";
import type { DeployQueueTrain } from "@/api/types";
import { tr } from "@/i18n/tr";
import { sayi } from "@/lib/format";
import { useMotion } from "@/lib/motion";
import { appProblem, type Filter, isDeadApp, isNewRepo, type ReleaseRow, stuckMinutes } from "./release";

const h = tr.localrepo.hud;

export type StageKey = "local" | "commit" | "push" | "coolify" | "live";
export const STAGES: StageKey[] = ["local", "commit", "push", "coolify", "live"];
/** ok: hazır · dirty/ahead: bekliyor · pull: uzakta yeni · run: deploy sürüyor · wait: sırada · bad · drift · live · off: yok · unknown: ölçülmedi */
export type Light = "ok" | "dirty" | "ahead" | "pull" | "run" | "wait" | "bad" | "drift" | "live" | "off" | "unknown";

export interface PipeContext { remotePending: boolean; livePending: boolean; configured: boolean; queued: ReadonlySet<number> }

/** Bir projenin her aşamadaki durumu (yalnız ölçülmüş veriden). */
export function rowLights(row: ReleaseRow, ctx: PipeContext): Record<StageKey, Light> {
  const repo = row.repo;
  const usable = !!repo && !repo.error;
  const local: Light = !repo ? "off" : repo.error ? "bad" : "ok";
  const commit: Light = !usable || isNewRepo(repo) ? "off" : repo.dirty_count > 0 ? "dirty" : "ok";
  let push: Light = "off";
  if (usable && !isNewRepo(repo)) {
    if (repo.fetch_error) push = "bad";
    else if (repo.ahead > 0) push = "ahead";
    else if (ctx.remotePending) push = repo.dirty_count > 0 ? "off" : "unknown";
    else if (repo.behind > 0) push = "pull";
    else push = repo.dirty_count > 0 ? "off" : "ok";
  }
  let coolify: Light = "off";
  let live: Light = "off";
  if (ctx.livePending) {
    coolify = "unknown";
    live = "unknown";
  } else if (ctx.configured && row.apps.length) {
    const used = row.apps.filter((a) => !isDeadApp(a));
    if (used.some((a) => stuckMinutes(a.latest) !== null)) coolify = "bad";
    else if (row.deploying) coolify = "run";
    else if (ctx.queued.has(row.id)) coolify = "wait";
    else if (used.some((a) => a.latest?.status === "failed")) coolify = "bad";
    else if (row.drift.length) coolify = "drift";
    else if (used.some((a) => a.latest)) coolify = "ok";
    if (used.some(appProblem)) live = "bad";
    else if (used.some((a) => a.deployments.some((d) => d.status === "finished"))) live = row.drift.length ? "drift" : "live";
  }
  return { local, commit, push, coolify, live };
}

export interface Station { key: StageKey; value: number | undefined; sub: string; lights: { id: number; name: string; light: Light }[]; filter: Filter }

/** Durak özetleri: sayı ölçülmediyse `undefined` ("—"). */
export function stations(rows: ReleaseRow[], trains: DeployQueueTrain[], ctx: PipeContext): Station[] {
  const per = rows.map((row) => ({ row, l: rowLights(row, ctx) }));
  const pick = (k: StageKey, keep: (l: Light) => boolean) =>
    per.filter((p) => keep(p.l[k])).map((p) => ({ id: p.row.id, name: p.row.name, light: p.l[k] }));
  const repos = rows.filter((r) => r.repo);
  const errors = repos.filter((r) => r.repo?.error).length;
  const dirty = repos.filter((r) => r.repo && !r.repo.error && !isNewRepo(r.repo) && r.repo.dirty_count > 0);
  const ahead = repos.filter((r) => r.repo && !r.repo.error && r.repo.ahead > 0);
  const pull = rows.filter((r) => r.pull).length;
  const liveKnown = !ctx.livePending && ctx.configured;
  const queuedCount = trains.reduce((a, t) => a + t.items.length, 0);
  const moving = per.filter((p) => p.l.coolify === "run" || p.l.coolify === "wait").length;
  const liveOk = per.filter((p) => p.l.live === "live").length;
  const liveBad = per.filter((p) => p.l.live === "bad").length;
  const drift = per.filter((p) => p.l.live === "drift").length;
  const coolSub = ctx.livePending ? h.sub.reading : !ctx.configured ? h.sub.noCoolify : queuedCount ? h.sub.queue(queuedCount) : moving ? h.sub.deploying : h.sub.none;
  const liveSub = ctx.livePending ? h.sub.reading : !ctx.configured ? h.sub.noCoolify
    : liveBad ? h.sub.problems(liveBad) : drift ? h.sub.drift(drift) : h.sub.none;
  return [
    { key: "local", value: repos.length, sub: errors ? h.sub.errors(errors) : h.sub.folders(repos.length), filter: "all",
      lights: pick("local", (l) => l !== "off") },
    { key: "commit", value: dirty.length, sub: dirty.length ? h.sub.files(dirty.reduce((a, r) => a + (r.repo?.dirty_count ?? 0), 0)) : h.sub.none,
      filter: "push", lights: pick("commit", (l) => l === "dirty") },
    { key: "push", value: ahead.length,
      sub: ahead.length ? h.sub.commits(ahead.reduce((a, r) => a + (r.repo?.ahead ?? 0), 0)) : ctx.remotePending ? h.sub.scanning : pull ? h.sub.pull(pull) : h.sub.none,
      filter: "push", lights: pick("push", (l) => l === "ahead" || l === "pull" || l === "bad") },
    { key: "coolify", value: liveKnown ? moving : undefined, sub: coolSub, filter: "deploying",
      lights: liveKnown ? pick("coolify", (l) => l === "run" || l === "wait" || l === "bad") : [] },
    { key: "live", value: liveKnown ? liveOk : undefined, sub: liveSub, filter: "problem",
      lights: liveKnown ? pick("live", (l) => l !== "off" && l !== "unknown") : [] },
  ];
}

/** Değer değişince eskisinden yeniye sayar; ilk çizimde doğrudan gerçek değer. */
function Ticker({ value, reduced }: { value: number; reduced: boolean }) {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    const start = from.current;
    from.current = value;
    if (start === value) return;
    if (reduced || typeof requestAnimationFrame === "undefined") {
      const id = setTimeout(() => setShown(value), 0);
      return () => clearTimeout(id);
    }
    const t0 = performance.now();
    let raf = 0;
    const step = (now: number) => {
      const k = Math.min(1, (now - t0) / 600);
      setShown(Math.round(start + (value - start) * (1 - (1 - k) ** 3)));
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, reduced]);
  return <>{sayi(shown)}</>;
}

const MAX_LIGHTS = 18;

function StationCell({ st, active, onPick, reduced }: { st: Station; active: boolean; onPick?: (f: Filter) => void; reduced: boolean }) {
  const label = h.stations[st.key];
  const shown = st.lights.slice(0, MAX_LIGHTS);
  const more = st.lights.length - shown.length;
  const tone = st.value === undefined ? "unknown"
    : st.lights.some((l) => l.light === "bad") ? "bad"
    : st.key === "coolify" && st.value > 0 ? "run"
    : (st.key === "commit" || st.key === "push") && st.value > 0 ? "warn"
    : st.value > 0 ? "ok" : "idle";
  return (
    <button type="button" className="rel-station" data-stage={st.key} data-tone={tone} aria-pressed={active}
      title={`${h.stationTitle(label, st.value === undefined ? tr.common.dash : sayi(st.value))} · ${h.filterHint}`}
      onClick={() => onPick?.(active ? "all" : st.filter)}>
      <span className="rel-station-label">{label}</span>
      <b className="rel-station-value">{st.value === undefined ? tr.common.dash : <Ticker value={st.value} reduced={reduced} />}</b>
      <small className="rel-station-sub">{st.sub}</small>
      <span className="rel-lights" aria-hidden>
        {shown.map((l, i) => (
          <i key={l.id} data-light={l.light} title={h.lightTitle(l.name, h.state[l.light] ?? l.light)} style={{ animationDelay: `${i * 30}ms` }} />
        ))}
        {more > 0 && <em>{h.more(more)}</em>}
      </span>
    </button>
  );
}

type BeltState = "warn" | "on" | "off" | "unknown" | "drift";

function Belt({ state, moved, reduced, title }: { state: BeltState; moved: number; reduced: boolean; title: string }) {
  return (
    <div className="rel-belt" data-state={state} title={title} aria-hidden>
      <i className="rel-belt-track" />
      <i className="rel-belt-arrow" />
      {moved > 0 && !reduced && <span key={moved} className="rel-belt-packet" />}
    </div>
  );
}

export function ReleasePipeline({ rows, trains, ctx, filter, onPick }: {
  rows: ReleaseRow[]; trains: DeployQueueTrain[]; ctx: PipeContext; filter: Filter; onPick?: (f: Filter) => void;
}) {
  const { reduced } = useMotion();
  const st = stations(rows, trains, ctx);
  const [local, commit, push, coolify, live] = st as [Station, Station, Station, Station, Station];
  const drift = rows.filter((r) => r.drift.length).length;

  // Gerçek geçiş algılama: önceki ölçümle karşılaştırılır, yalnız iki ölçüm de biliniyorsa paket oynar.
  const key = st.map((x) => x.value ?? -1).join(",");
  const prev = useRef<number[] | null>(null);
  const [moves, setMoves] = useState([0, 0, 0, 0]);
  useEffect(() => {
    const now = key.split(",").map(Number);
    const p = prev.current;
    prev.current = now;
    if (!p) return;
    const known = (i: number) => (now[i] ?? -1) >= 0 && (p[i] ?? -1) >= 0;
    const up = (i: number) => known(i) && (now[i] ?? 0) > (p[i] ?? 0);
    const down = (i: number) => known(i) && (now[i] ?? 0) < (p[i] ?? 0);
    const next = [up(1) ? 1 : 0, down(1) || down(2) ? 1 : 0, up(3) ? 1 : 0, down(3) && !down(4) ? 1 : 0];
    if (!next.some(Boolean)) return;
    const id = requestAnimationFrame(() => setMoves((m) => m.map((v, i) => v + (next[i] ?? 0))));
    return () => cancelAnimationFrame(id);
  }, [key]);

  const belt = (s: Station, active: BeltState): BeltState => (s.value === undefined ? "unknown" : (s.value ?? 0) > 0 ? active : "off");
  const belts: BeltState[] = [
    belt(commit, "warn"),
    belt(push, "warn"),
    coolify.value === undefined ? "unknown" : coolify.value > 0 ? "on" : drift ? "drift" : "off",
    belt(coolify, "on"),
  ];
  const beltTitle = (b: BeltState) => (b === "unknown" ? h.belt.unknown : b === "drift" ? h.belt.drift(drift) : b === "off" ? h.belt.idle : h.belt.flowing);
  const busy = belts.some((b) => b === "on" || b === "warn");
  const pressed = (s: Station) => filter !== "all" && filter === s.filter;

  return (
    <section className="rel-pipe hud-panel" aria-label={h.label} data-busy={busy}>
      <header className="rel-pipe-head">
        <span className="rel-pipe-title">{h.title}</span>
        <span className="rel-pipe-hint">{busy ? h.hint : h.hintIdle}</span>
      </header>
      <div className="rel-pipe-line">
        <StationCell st={local} active={pressed(local)} onPick={onPick} reduced={reduced} />
        <Belt state={belts[0] ?? "off"} moved={moves[0] ?? 0} reduced={reduced} title={beltTitle(belts[0] ?? "off")} />
        <StationCell st={commit} active={pressed(commit)} onPick={onPick} reduced={reduced} />
        <Belt state={belts[1] ?? "off"} moved={moves[1] ?? 0} reduced={reduced} title={beltTitle(belts[1] ?? "off")} />
        <StationCell st={push} active={pressed(push)} onPick={onPick} reduced={reduced} />
        <Belt state={belts[2] ?? "off"} moved={moves[2] ?? 0} reduced={reduced} title={beltTitle(belts[2] ?? "off")} />
        <StationCell st={coolify} active={pressed(coolify)} onPick={onPick} reduced={reduced} />
        <Belt state={belts[3] ?? "off"} moved={moves[3] ?? 0} reduced={reduced} title={beltTitle(belts[3] ?? "off")} />
        <StationCell st={live} active={pressed(live)} onPick={onPick} reduced={reduced} />
      </div>
    </section>
  );
}

/** Proje satırındaki aşama izi: 5 bölme, her biri o aşamadaki gerçek durum. Yalnız görsel (ad satırda yazılı). */
export function RowTrack({ row, ctx }: { row: ReleaseRow; ctx: PipeContext }) {
  const l = rowLights(row, ctx);
  const title = h.track(STAGES.map((k) => `${h.stations[k]} ${h.state[l[k]] ?? l[k]}`).join(" · "));
  return (
    <span className="rel-track" title={title} aria-hidden>
      {STAGES.map((k) => <i key={k} data-light={l[k]} />)}
    </span>
  );
}
