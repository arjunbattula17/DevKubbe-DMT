# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80 — Büyüme Deneyleri servisi: aday → Claude hazırlığı → inceleme → push → canlı → ölçüm → karar → (zararlıda)
geri alma → toparlanma → öğrenme.

Değişmeyen kurallar: DevKubbe commit/push yapmaz (kullanıcı Yayın Merkezi'nden push eder); silme, URL/slug değişikliği
yok; ölçülmeyen değer "—"dir, tahmin ("beklenen ek tık") her yerde tahmin olarak ayrı tutulur (kural 6). Otomatik
pilot yalnız değişikliği HAZIRLAR; inceleme ve push her zaman kullanıcıdadır (kullanıcı kararı 2026-11-23).
"""

from __future__ import annotations

import json
import logging
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.agents import caps
from pcc.agents.hub import AgentCallError, AgentUnavailable, user_id_of
from pcc.claude.package import build_growth_prompt
from pcc.context import actor_name, resolve_actor
from pcc.growth import candidates as cand
from pcc.growth import learning, measure, model
from pcc.growth.revert import RevertConflict, file_section, revert_file
from pcc.team import access
from pcc.timeutil import TR_TZ, iso, now_iso, pacific_date, parse_iso, tr_now

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.growth")

SYSTEM_ACTOR = "buyume-deneyleri"
CONFOUNDER_KINDS = ("google_update", "ramadan", "hajj")


class GrowthError(ValueError):
    pass


def _loads(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value) if value else default
    except ValueError:
        return default


def _norm_path(p: str) -> str:
    return str(p).replace("\\", "/").lstrip("./")


def _ts(value: str | None) -> datetime | None:
    """Zaman damgasını karşılaştırılabilir (UTC'ye bağlı) zamana çevirir. Kaynaklar farklı biçim yazar: git
    `2026-10-30T11:08:06+03:00`, DevKubbe `...Z`, Coolify `...000000Z`; metin olarak karşılaştırılamazlar. Saat dilimi
    yazmayan değer UTC sayılır; okunamayan değer None."""
    if not value:
        return None
    try:
        dt = parse_iso(str(value))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _commit_time(row: dict[str, Any]) -> datetime | None:
    return _ts(row.get("committed_at")) or _ts(row.get("detected_at"))


class Growth:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # ==== yardımcılar ================================================================================================
    def _property(self, project_id: int) -> str | None:
        """Elle bağlanan mülk, yoksa Google hesabında alan adıyla eşleşen mülk (GSC senkronu da bunu kullanır)."""
        self.svc.projects.get(project_id)
        return self.svc.indexing.property_for(project_id)

    def _repo(self, project_id: int) -> Path | None:
        """Yazı dosyalarının okunacağı depo: masaüstünde proje klasörü, sunucuda ana dalın kopyası."""
        try:
            return self.svc.blog._repo(self.svc.projects.get(project_id))
        except Exception:
            log.debug("Depo yolu okunamadı: proje #%s", project_id, exc_info=True)
            return None

    def _load(self, experiment_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM growth_experiments WHERE id=?", (experiment_id,))
        if row is None or not access.can_see(self.db, row["project_id"]):
            raise GrowthError(f"Deney bulunamadı: {experiment_id}")
        return row

    def _event(self, c, experiment_id: int, event: str, detail_tr: str | None, *, actor: str | None = None,
               data: dict[str, Any] | None = None) -> None:
        c.execute("INSERT INTO growth_events(experiment_id, at, actor, event, detail_tr, data_json)"
                  " VALUES (?, ?, ?, ?, ?, ?)",
                  (experiment_id, now_iso(), resolve_actor(actor) or SYSTEM_ACTOR, event, detail_tr,
                   json.dumps(data or {}, ensure_ascii=False)))

    def _set(self, exp: dict[str, Any], event: str, detail_tr: str | None, *, actor: str | None = None,
             data: dict[str, Any] | None = None, **fields: Any) -> None:
        fields["updated_at"] = now_iso()
        cols = ", ".join(f"{k}=?" for k in fields)
        with self.db.tx() as c:
            c.execute(f"UPDATE growth_experiments SET {cols} WHERE id=?",  # noqa: S608
                      (*fields.values(), exp["id"]))
            self._event(c, int(exp["id"]), event, detail_tr, actor=actor, data=data)
        self.svc.audit.record(f"growth.{event}", f"Büyüme deneyi #{exp['id']}: {detail_tr or event}",
                              actor_type="system" if actor in (None, SYSTEM_ACTOR) else "user",
                              actor=actor or SYSTEM_ACTOR, project_id=exp["project_id"],
                              entity_type="growth_experiment", entity_id=exp["id"], risk="B",
                              details={"fields": {k: v for k, v in fields.items() if k != "updated_at"}})
        exp.update(fields)

    def _notify(self, kind: str, exp: dict[str, Any], title_tr: str, *, severity: str = "info",
                body_tr: str | None = None) -> None:
        name = self.svc.projects.get(exp["project_id"])["name"]
        self.svc.notifications.create(kind, f"{name}: {title_tr}", severity=severity, body_tr=body_tr,
                                      project_id=exp["project_id"], entity_type="growth_experiment",
                                      entity_id=exp["id"], dedupe_key=f"{kind}:{exp['id']}", dedupe_hours=24 * 30)

    # ==== ayarlar ====================================================================================================
    def settings(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        row = self.db.one("SELECT * FROM growth_settings WHERE project_id=?", (project_id,))
        if row is None:
            return {"project_id": project_id, "autopilot": False, "max_active": model.DEFAULT_MAX_ACTIVE,
                    "actions": list(model.ACTIONS),
                    "enabled_by_user_id": None, "updated_by": None, "updated_at": None}
        return {"project_id": project_id, "autopilot": bool(row["autopilot"]), "max_active": row["max_active"],
                "actions": [a for a in _loads(row["actions_json"], []) if a in model.ACTIONS],
                "enabled_by_user_id": row["enabled_by_user_id"], "updated_by": row["updated_by"],
                "updated_at": row["updated_at"]}

    def update_settings(self, project_id: int, *, autopilot: bool | None = None, max_active: int | None = None,
                        actions: list[str] | None = None, actor: str = "kullanici") -> dict[str, Any]:
        cur = self.settings(project_id)
        if actions is not None:
            bad = [a for a in actions if a not in model.ACTIONS]
            if bad or not actions:
                raise GrowthError("Geçersiz eylem listesi")
        if max_active is not None and not 1 <= int(max_active) <= 20:
            raise GrowthError("Aynı anda deney sayısı 1 ile 20 arasında olmalı")
        new = {
            "autopilot": cur["autopilot"] if autopilot is None else bool(autopilot),
            "max_active": cur["max_active"] if max_active is None else int(max_active),
            "actions": cur["actions"] if actions is None else list(dict.fromkeys(actions)),
        }
        enabled_by = cur["enabled_by_user_id"]
        if new["autopilot"] and (not cur["autopilot"] or enabled_by is None):
            # Sunucuda otomatik pilotun Claude oturumu açan kişinin ajanında açılır.
            enabled_by = user_id_of(self.svc, actor_name()) if self.svc.cfg.server else None
            if self.svc.cfg.server and enabled_by is None:
                raise GrowthError("Otomatik pilotu açan kişi belirlenemedi; oturum açarak yeniden deneyin")
        now = now_iso()
        with self.db.tx() as c:
            c.execute("INSERT INTO growth_settings(project_id, autopilot, max_active, actions_json, enabled_by_user_id,"
                      " updated_by, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET"
                      " autopilot=excluded.autopilot, max_active=excluded.max_active,"
                      " actions_json=excluded.actions_json, enabled_by_user_id=excluded.enabled_by_user_id,"
                      " updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                      (project_id, int(new["autopilot"]), new["max_active"], json.dumps(new["actions"]), enabled_by,
                       resolve_actor(actor), now))
        self.svc.audit.record("growth.settings", "Büyüme Deneyleri ayarı: otomatik pilot "
                              f"{'açık' if new['autopilot'] else 'kapalı'}", actor_type="user", actor=actor,
                              project_id=project_id, entity_type="growth_settings", entity_id=project_id, risk="B",
                              details=new)
        return self.settings(project_id)

    def all_settings(self) -> list[dict[str, Any]]:
        """Tüm site projelerinin (alan adı olan, arşivlenmemiş, görünür) otomatik pilot durumu ve uygunluğu — sayfanın
        altındaki liste. Uygun olmayan projede otomatik pilot açık olabilir ama aday çıkmaz;
        nedeni yazılır (kural 6)."""
        active = {r["project_id"]: r["n"] for r in self.db.query(
            f"SELECT project_id, count(*) AS n FROM growth_experiments WHERE state IN"  # noqa: S608
            f" ({','.join('?' * len(model.ACTIVE_STATES))}) GROUP BY project_id", model.ACTIVE_STATES)}
        out = []
        for p in self._site_projects():
            pid = int(p["id"])
            st = self.settings(pid)
            posts = [x for x in cand.blog_posts(self.db, pid, self._repo(pid)).values()
                     if x["status"] == "published"]
            with_file = sum(1 for x in posts if x["source_file"])
            if not self._property(pid):
                reason = "Search Console mülkü yok (Google hesabında da eşleşen mülk bulunamadı)"
            elif not posts:
                reason = "Yayında blog yazısı yok"
            elif not with_file:
                reason = "Yazılar veritabanında; depoda dosyaları bulunamadı"
            else:
                reason = None
            out.append({"project_id": pid, "name": p["name"], "autopilot": st["autopilot"],
                        "max_active": st["max_active"], "actions": st["actions"], "active": active.get(pid, 0),
                        "published_posts": len(posts), "posts_with_file": with_file, "eligible": reason is None,
                        "reason_tr": reason})
        return out

    def _site_projects(self) -> list[dict[str, Any]]:
        """Alan adı olan projeler (DevKubbe'nin kendisi gibi site olmayan projeler listede yer almaz)."""
        return [p for p in self.svc.projects.list() if p.get("primary_domain")]

    def bulk_autopilot(self, autopilot: bool, *, project_ids: list[int] | None = None,
                       actor: str = "kullanici") -> list[dict[str, Any]]:
        """Otomatik pilotu birden çok projede açar/kapatır (verilmezse tüm görünür projeler)."""
        ids = project_ids if project_ids is not None else [int(p["id"]) for p in self._site_projects()]
        for pid in ids:
            if not access.can_see(self.db, pid):
                raise GrowthError(f"Proje bulunamadı ya da bu projenin üyesi değilsiniz: {pid}")
        for pid in ids:
            self.update_settings(pid, autopilot=autopilot, actor=actor)
        return self.all_settings()

    # ==== adaylar ====================================================================================================
    def candidates(self, project_id: int, *, limit: int = 50) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        prop = self._property(project_id)
        if not prop:
            return {"period": None, "candidates": [], "skipped": {}, "total": 0,
                    "reason_tr": "Projeye bağlı Search Console mülkü yok"}
        out = cand.build(self.db, project_id, prop, limit=limit, repo=self._repo(project_id),
                         islamic_calendar=bool(self.svc.settings.get("impact.islamic_calendar")))
        blocked = {a: learning.blocked_for_autopilot(self.db, project_id, a) for a in model.ACTIONS}
        for c in out["candidates"]:
            c["autopilot_blocked"] = blocked[c["action"]]
        if out["period"] is None:
            out["reason_tr"] = "Search Console sayfa×sorgu verisi henüz çekilmedi"
        return out

    # ==== liste / ayrıntı ============================================================================================
    def _decorate(self, row: dict[str, Any]) -> dict[str, Any]:
        row["evidence"] = _loads(row.pop("evidence_json", None), {})
        row["measure"] = _loads(row.pop("measure_json", None), [])
        row["confounders"] = _loads(row.pop("confounders_json", None), [])
        row["recovery"] = _loads(row.pop("recovery_json", None), [])
        row["state_tr"] = model.STATE_TR.get(row["state"], row["state"])
        row["verdict_label_tr"] = model.VERDICT_TR.get(row["verdict"]) if row.get("verdict") else None
        row["action_tr"] = model.ACTION_TR.get(row["action"], row["action"])
        # Kararı veren ölçüm noktası (28. günde "yetersiz" çıkıp 56. günde karara bağlanan deneyde 56. gün; 14. günde
        # erken zararda 14. gün). Karar yoksa ek tık "—" (kural 6).
        point = model.decisive_point(row["measure"]) if row.get("verdict") else None
        row["extra_clicks"] = point.get("extra_clicks") if point else None
        row["relative_pct"] = point.get("relative_pct") if point else None
        return row

    def list_experiments(self, project_id: int | None = None, *, limit: int = 300) -> list[dict[str, Any]]:
        where, params = ["1=1"], []
        if project_id is not None:
            self.svc.projects.get(project_id)
            where.append("e.project_id=?")
            params.append(project_id)
        flt, fparams = access.project_filter("e.project_id", access.visible_projects(self.db), allow_null=False)
        if flt:
            where.append(flt)
            params.extend(fparams)
        rows = self.db.query(
            "SELECT e.*, p.name AS project_name FROM growth_experiments e JOIN projects p ON p.id=e.project_id"  # noqa: S608
            f" WHERE {' AND '.join(where)} ORDER BY e.id DESC LIMIT ?", (*params, limit))
        return [self._decorate(r) for r in rows]

    def get(self, experiment_id: int) -> dict[str, Any]:
        row = self._decorate(self._load(experiment_id))
        row["events"] = self.db.query("SELECT at, actor, event, detail_tr FROM growth_events WHERE experiment_id=?"
                                      " ORDER BY id", (experiment_id,))
        for key in ("claude_run_id", "revert_run_id"):
            run_id = row.get(key)
            run = self.db.one("SELECT id, status, review_state, diff_text, changed_files_json, warnings_json,"
                              " result_tr, error_tr, agent_name FROM claude_fix_runs WHERE id=?",
                              (run_id,)) if run_id else None
            if run is not None:
                run["changed_files"] = _loads(run.pop("changed_files_json"), [])
                run["warnings"] = _loads(run.pop("warnings_json"), [])
                # Deneye ait olan yalnız yazının dosyasındaki değişikliktir (bkz. run_finished).
                run["diff_text"] = file_section(run.get("diff_text") or "", row["source_file"]) or None
            row[key.replace("_id", "")] = run
        return row

    def overview(self, project_id: int | None = None) -> dict[str, Any]:
        exps = self.list_experiments(project_id)
        counts = {s: 0 for s in model.STATE_TR}
        for e in exps:
            counts[e["state"]] = counts.get(e["state"], 0) + 1
        # Karar sayısı kararın kendisinden sayılır (14. gün erken zarar da karardır); ek tık yalnız ölçülmüş olandan.
        decided = [e for e in exps if e["verdict"] in ("kazandi", "notr", "zararli")]
        wins = [e for e in decided if e["verdict"] == "kazandi" and e["extra_clicks"] is not None]
        return {
            "counts": counts,
            "active": sum(counts[s] for s in model.ACTIVE_STATES),
            "waiting_user": counts[model.REVIEW] + counts[model.PUSH_WAIT] + counts[model.REVERT_READY],
            "decided": len(decided),
            # Yalnız kararı verilmiş kazanan deneylerin ölçülmüş ek tıkı; karar yoksa None (kural 6).
            "measured_extra_clicks": round(sum(e["extra_clicks"] for e in wins), 1) if decided else None,
            "learning": learning.summary(self.db, project_id),
        }

    # ==== deney başlatma =============================================================================================
    def start(self, project_id: int, page_key: str, action: str, *, actor: str = "kullanici",
              agent_id: int | None = None, origin: str = "elle", user_id: int | None = None) -> dict[str, Any]:
        if action not in model.ACTIONS:
            raise GrowthError("Geçersiz eylem")
        if not access.can_see(self.db, project_id):
            raise GrowthError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        found = next((c for c in self.candidates(project_id, limit=10_000)["candidates"]
                      if c["page_key"] == page_key and c["action"] == action), None)
        if found is None:
            return {"experiment_id": None, "skipped_tr": "Bu sayfa şu an bu eylem için aday değil (veri, bekleme"
                                                         " süresi ya da etkin deney nedeniyle)"}
        if not self.svc.cfg.server:
            dirty = self._local_dirty(project_id, found["source_file"])
            if dirty:
                return {"experiment_id": None, "skipped_tr": dirty}
        now = now_iso()
        evidence = {k: found[k] for k in ("clicks", "impressions", "position", "ctr", "expected_ctr", "queries",
                                          "shared_file", "lang",
                                          "live_title", "live_description", "post_title", "opportunity_count")}
        try:
            with self.db.tx() as c:
                cur = c.execute(
                    "INSERT INTO growth_experiments(project_id, page_url, post_slug, source_file, action, origin,"
                    " state,"
                    " score, expected_clicks, win_prob, evidence_json, created_by, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (project_id, found["page_url"], found["post_slug"], found["source_file"], action, origin,
                     model.PREPARING, found["score"], found["expected_clicks"], found["win_prob"],
                     json.dumps(evidence, ensure_ascii=False), resolve_actor(actor), now, now))
                exp_id = int(cur.lastrowid)
                self._event(c, exp_id, "created", f"{model.ACTION_TR[action]} deneyi açıldı"
                            f" ({'otomatik pilot' if origin == 'otomatik' else 'elle'})", actor=actor)
        except Exception as exc:  # aynı sayfada etkin deney (tekil dizin) — eşzamanlı tıklama
            if "UNIQUE" in str(exc):
                return {"experiment_id": None, "skipped_tr": "Bu sayfada zaten etkin bir deney var"}
            raise
        exp = self._load(exp_id)
        project = self.svc.projects.get(project_id)
        prompt = build_growth_prompt(project["name"], found, action=action, site=project.get("primary_domain"))
        res = self.svc.claude_fix.start_growth(project_id, prompt, actor=actor, agent_id=agent_id, user_id=user_id,
                                               title_tr=f"{project['name']}: {model.ACTION_TR[action]} deneyi")
        if res.get("run_id") is None or res.get("skipped_tr"):
            self._set(exp, "cancelled", f"Claude başlatılamadı: {res.get('skipped_tr')}", state=model.CANCELLED,
                      closed_at=now_iso(), note_tr=res.get("skipped_tr"))
            return {"experiment_id": exp_id, "skipped_tr": res.get("skipped_tr")}
        self._set(exp, "claude_queued", "Claude oturumu kuyruğa alındı", actor=actor, claude_run_id=res["run_id"])
        self.svc.audit.record("growth.start", f"Büyüme deneyi #{exp_id} başlatıldı ({action})", actor_type="user"
                              if origin == "elle" else "system", actor=actor, project_id=project_id,
                              entity_type="growth_experiment", entity_id=exp_id, risk="B",
                              details={"page": found["page_url"], "action": action, "run_id": res["run_id"]})
        return {"experiment_id": exp_id, "run_id": res["run_id"], "skipped_tr": None}

    def _local_dirty(self, project_id: int, source_file: str) -> str | None:
        repo = self.svc.localrepo.repo_path(project_id)
        if repo is None:
            return None  # ön koşulu claude_fix._local_target açıklar
        try:
            out = subprocess.run(["git", "-C", str(repo), "status", "--porcelain=v1", "--", source_file],
                                 stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=False,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return None
        if out.returncode == 0 and out.stdout.strip():
            return (f"{source_file} dosyasında commit edilmemiş değişiklik var; deneyin değişikliği ayrıştırılamaz."
                    " Önce commit + push edin ya da değişikliği geri alın.")
        return None

    # ==== Claude oturumu bitti =======================================================================================
    def run_finished(self, run_id: int) -> None:
        # Geri alma rolü ve hazırlık rolü ayrı aranır: `OR` ile tek sorgu yanlış rolü ya da başka deneyin satırını
        # getirebilir.
        revert_exp = self.db.one("SELECT * FROM growth_experiments WHERE revert_run_id=? ORDER BY id DESC LIMIT 1",
                                 (run_id,))
        exp = revert_exp or self.db.one("SELECT * FROM growth_experiments WHERE claude_run_id=? ORDER BY id DESC"
                                        " LIMIT 1", (run_id,))
        if exp is None:
            return
        run = self.db.one("SELECT status, changed_files_json, warnings_json, error_tr FROM claude_fix_runs WHERE id=?",
                          (run_id,))
        if revert_exp is not None:
            self._revert_run_finished(exp, run)
            return
        if exp["state"] != model.PREPARING:
            return
        changed = _loads(run["changed_files_json"], []) if run else []
        if run is None or run["status"] != "tamam":
            self._set(exp, "cancelled", f"Claude oturumu bitmedi: {(run or {}).get('error_tr') or 'hata'}",
                      state=model.CANCELLED, closed_at=now_iso())
            return
        if not changed:
            self._set(exp, "cancelled", "Claude dosya değiştirmedi (uygun değişiklik bulamadı)", state=model.CANCELLED,
                      closed_at=now_iso(), note_tr=model.NO_CHANGE_NOTE)
            return
        src = _norm_path(exp["source_file"])
        paths = {_norm_path(f["path"]): f for f in changed}
        if src not in paths:
            # Deney yalnız yazının dosyasındaki değişikliktir. Depoda başka dosyalar değiştiyse (kullanıcının açık
            # klasöründe aynı anda çalışan başka oturumlar) bunlar deneye ait sayılmaz.
            self._set(exp, "cancelled", "Claude yazının dosyasını değiştirmedi (uygun değişiklik yok ya da kaynak"
                      " dosya yanlış)", state=model.CANCELLED, closed_at=now_iso(), note_tr=model.NO_CHANGE_NOTE)
            return
        warnings = []
        blocking = bool(paths[src].get("was_dirty_before"))
        if blocking:
            warnings.append(model.DIRTY_WARNING)
        extra = sorted(p for p in paths if p != src)
        if extra:
            warnings.append(f"Oturum sırasında depoda {len(extra)} başka dosya da değişti (başka bir çalışma"
                            " olabilir); deneye dahil değil, geri alma onlara dokunmaz")
        if blocking:
            # Yazının dosyasında Claude'dan önce başka bir değişiklik vardı: hangi değişikliğin deneye ait olduğu
            # ayrışmaz, kullanıcı bakmadan push'a geçmez.
            self._set(exp, "ready", "Değişiklik hazır; dosyada önceden değişiklik olduğu için inceleme bekliyor",
                      state=model.REVIEW, warning_tr="; ".join(warnings))
            self._notify("growth.ready", exp, "büyüme deneyi incelemeye hazır", severity="warning",
                         body_tr=f"{exp['post_slug']} · {model.ACTION_TR[exp['action']]}")
            return
        self._set(exp, "ready", "Değişiklik hazır", state=model.REVIEW, warning_tr="; ".join(warnings) or None)
        self._auto_approve(exp)

    def _auto_approve(self, exp: dict[str, Any]) -> None:
        """Kullanıcı kararı (2026-11-23, "push öncesi insan incelemesi olmasın, sorumluluk bende"): deneyler onay
        beklemez, kullanıcı yalnız push eder. Claude oturumu onaylanmış sayılır, deney "push bekliyor"a geçer;
        push'tan önce istenirse "Reddet" yine geri alır. Push edilmeyen hiçbir şey canlıya çıkmaz."""
        run = self.db.one("SELECT review_state FROM claude_fix_runs WHERE id=?", (exp["claude_run_id"],))
        if run is not None and run["review_state"] in ("reddedildi", "geri_alindi"):
            # Kullanıcı Claude çalışmasını Claude sayfasından reddetti/geri aldı: deney push'a terfi etmez.
            state_tr = "reddedildi" if run["review_state"] == "reddedildi" else "geri alındı"
            self._set(exp, "rejected", f"Claude çalışması {state_tr}; deney kapatıldı", state=model.REJECTED,
                      closed_at=now_iso(), note_tr=f"Claude çalışması {state_tr}")
            return
        if run is not None and run["review_state"] == "bekliyor":
            try:
                self.svc.claude_fix.review(int(exp["claude_run_id"]), True, actor=SYSTEM_ACTOR,
                                           note_tr="Büyüme deneyi: otomatik onay")
            except Exception:
                log.warning("Claude çalışması otomatik onaylanamadı: #%s", exp["claude_run_id"], exc_info=True)
        self._set(exp, "approved", "Otomatik onaylandı; commit + push bekleniyor", state=model.PUSH_WAIT,
                  approved_at=now_iso())
        self._notify("growth.ready", exp, "büyüme deneyi hazır, push bekliyor", severity="success",
                     body_tr=f"{exp['post_slug']} · {model.ACTION_TR[exp['action']]}")

    def _guard_pending(self, project_id: int) -> dict[str, int]:
        """Henüz push edilmemiş deneyin yazısı sonradan korumaya takıldıysa (mevsim dönemi yaklaştı, yazı en çok tık
        alanlar arasına girdi, gösterimi dalgalandı) deney reddedilir: değişiklik yazının dosyasından geri alınır,
        canlıya hiçbir şey gitmez."""
        rows = self.db.query("SELECT * FROM growth_experiments WHERE project_id=? AND state IN (?, ?)",
                             (project_id, model.REVIEW, model.PUSH_WAIT))
        if not rows:
            return {}
        prop = self._property(project_id)
        if not prop:
            return {}
        islamic = bool(self.svc.settings.get("impact.islamic_calendar"))
        blocked = cand.build(self.db, project_id, prop, limit=0, repo=self._repo(project_id),
                             islamic_calendar=islamic).get("blocked") or {}
        n = 0
        for exp in rows:
            reason = blocked.get(measure.page_key(exp["page_url"]))
            if not reason:
                continue
            if exp["action"] == "snippet" and "içerik deneyine girmez" in reason:
                continue  # koruma listesi yalnız içerik deneyini durdurur
            if self._pushed(exp):
                # Değişiklik zaten commit edilmiş (deploy bekleniyor olabilir): ters uygulamak canlıya giden
                # değişikliği yerelde geri alır ve push edilmemiş ters değişiklik bırakır. Deney canlı sayılacak.
                continue
            try:
                self.reject(int(exp["id"]), note_tr=f"Koruma: {reason}", actor=SYSTEM_ACTOR)
                n += 1
            except GrowthError as exc:
                self._set(exp, "guard_failed", f"Koruma nedeniyle geri alınmak istendi ama yapılamadı: {exc}",
                          warning_tr=f"Push etmeyin: {reason}. Otomatik geri alınamadı: {exc}")
        return {"guarded": n}

    def _approve_waiting(self, project_id: int) -> dict[str, int]:
        """İncelemede bekleyen (otomatik onaydan önce açılmış) deneyler onaylanır; yazının dosyasında önceden
        değişiklik uyarısı olan beklemeye devam eder."""
        n = 0
        for exp in self.db.query("SELECT * FROM growth_experiments WHERE project_id=? AND state=?",
                                 (project_id, model.REVIEW)):
            if model.DIRTY_WARNING in (exp["warning_tr"] or ""):
                continue
            self._auto_approve(exp)
            n += 1
        return {"auto_approved": n}

    # ==== kullanıcı kararları ========================================================================================
    def approve(self, experiment_id: int, *, actor: str = "kullanici") -> dict[str, Any]:
        exp = self._load(experiment_id)
        if exp["state"] != model.REVIEW:
            raise GrowthError("Bu deney inceleme aşamasında değil")
        run = self.db.one("SELECT review_state FROM claude_fix_runs WHERE id=?", (exp["claude_run_id"],))
        if run is not None and run["review_state"] == "bekliyor":
            self.svc.claude_fix.review(int(exp["claude_run_id"]), True, actor=actor)
        self._set(exp, "approved", "Onaylandı; commit + push bekleniyor", actor=actor, state=model.PUSH_WAIT,
                  approved_at=now_iso())
        return self.get(experiment_id)

    def reject(self, experiment_id: int, *, note_tr: str | None = None, actor: str = "kullanici") -> dict[str, Any]:
        exp = self._load(experiment_id)
        if exp["state"] not in (model.REVIEW, model.PUSH_WAIT):
            raise GrowthError("Bu deney artık reddedilemez (canlıya çıktıysa 'Geri al' kullanın)")
        if self._pushed(exp):
            raise GrowthError("Değişiklik commit edilmiş (canlıya çıkması bekleniyor); reddetmek yerine canlıya"
                              " çıkınca 'Geri al' kullanın")
        run = self.db.one("SELECT status, review_state, diff_text, agent_id FROM claude_fix_runs WHERE id=?",
                          (exp["claude_run_id"],))
        reverted = None
        if run is not None and run["status"] == "tamam" and run["review_state"] != "geri_alindi":
            # Yalnız yazının dosyası geri alınır: aynı klasörde başka oturumların değiştirdiği dosyalara dokunulmaz.
            try:
                self._revert_source(exp, run["diff_text"] or "", run["agent_id"])
            except AgentUnavailable as exc:
                raise GrowthError("Geri alma için proje klasörü tanıtılmış ajan bağlı değil") from exc
            except (RevertConflict, AgentCallError, OSError, UnicodeDecodeError) as exc:
                raise GrowthError(f"Değişiklik geri alınamadı: {exc}") from exc
            reverted = [exp["source_file"]]
            # Otomatik onaylanmış ("onaylandi") çalışma da: değişiklik geri alındı, Claude sayfasında da öyle görünür.
            with self.db.tx() as c:
                c.execute("UPDATE claude_fix_runs SET review_state='geri_alindi', reviewed_by=?, reviewed_at=?,"
                          " note_tr=? WHERE id=?", (resolve_actor(actor), now_iso(),
                                                   note_tr or "Büyüme deneyi reddedildi", exp["claude_run_id"]))
        self._set(exp, "rejected", note_tr or "Reddedildi; yazının dosyasındaki değişiklik geri alındı",
                  actor=actor, state=model.REJECTED, closed_at=now_iso(), note_tr=note_tr,
                  data={"reverted": reverted})
        return self.get(experiment_id)

    def cancel(self, experiment_id: int, *, actor: str = "kullanici") -> dict[str, Any]:
        exp = self._load(experiment_id)
        if exp["state"] == model.REVIEW:
            run = self.db.one("SELECT changed_files_json FROM claude_fix_runs WHERE id=?", (exp["claude_run_id"],))
            changed = {_norm_path(f["path"]) for f in _loads((run or {}).get("changed_files_json"), [])}
            if _norm_path(exp["source_file"]) in changed:
                raise GrowthError("Yazının dosyası değişmiş; iptal yerine 'Reddet' kullanın (değişiklik geri alınır)")
        elif exp["state"] != model.PREPARING:
            raise GrowthError("Yalnız hazırlanan deney iptal edilebilir (hazır olanı reddedin)")
        preparing = exp["state"] == model.PREPARING
        self._set(exp, "cancelled", "Kullanıcı iptal etti", actor=actor, state=model.CANCELLED, closed_at=now_iso())
        if preparing and exp.get("claude_run_id"):
            # Hazırlanan deneyin Claude oturumu da durdurulur (kuyruktaysa kalkar, çalışıyorsa iptal istenir).
            job_id = self.db.scalar("SELECT job_id FROM claude_fix_runs WHERE id=? AND status IN"
                                    " ('kuyrukta', 'calisiyor')", (exp["claude_run_id"],))
            if job_id:
                try:
                    self.svc.queue.request_cancel(int(job_id))
                except Exception:
                    log.warning("Büyüme deneyinin Claude işi iptal edilemedi: iş #%s", job_id, exc_info=True)
        return self.get(experiment_id)

    def mark_live(self, experiment_id: int, *, live_date: str | None = None,
                  actor: str = "kullanici") -> dict[str, Any]:
        """Commit/deploy kaydı görülemeyen sitede (git izleme kapalı) kullanıcı "canlıya çıktı" der."""
        exp = self._load(experiment_id)
        if exp["state"] not in (model.PUSH_WAIT, model.REVERT_READY):
            raise GrowthError("Bu deney push beklemiyor")
        anchor = live_date or pacific_date()
        if exp["state"] == model.PUSH_WAIT:
            self._set(exp, "live", f"Canlıya çıktı (elle işaretlendi, çapa {anchor})", actor=actor,
                      state=model.MEASURING, live_at=now_iso(), anchor_date=anchor)
        else:
            self._set(exp, "revert_live", f"Geri alma canlıya çıktı (elle işaretlendi, çapa {anchor})", actor=actor,
                      state=model.RECOVERY, revert_live_at=now_iso(), revert_anchor=anchor)
        return self.get(experiment_id)

    def close(self, experiment_id: int, *, actor: str = "kullanici") -> dict[str, Any]:
        exp = self._load(experiment_id)
        if exp["state"] != model.WATCHING:
            raise GrowthError("Yalnız izlenen (kazanmış) deney erken kapatılabilir")
        self._set(exp, "closed", "İzleme kullanıcı tarafından kapatıldı", actor=actor, state=model.CLOSED,
                  closed_at=now_iso())
        return self.get(experiment_id)

    def request_revert(self, experiment_id: int, *, use_claude: bool = False,
                       actor: str = "kullanici") -> dict[str, Any]:
        exp = self._load(experiment_id)
        if exp["state"] not in (model.MEASURING, model.WATCHING):
            raise GrowthError("Bu deney canlıda değil; geri alınacak yayın yok")
        if use_claude:
            return self._revert_with_claude(exp, actor=actor)
        self._prepare_revert(exp, "Kullanıcı geri alma istedi", actor=actor)
        return self.get(experiment_id)

    # ==== geri alma ==================================================================================================
    def _prepare_revert(self, exp: dict[str, Any], reason_tr: str, *, actor: str | None = None) -> bool:
        run = self.db.one("SELECT diff_text, agent_id FROM claude_fix_runs WHERE id=?", (exp["claude_run_id"],))
        diff = (run or {}).get("diff_text") or ""
        if not diff:
            self._set(exp, "revert_failed", "Kayıtlı değişiklik (diff) yok; elle geri alın", actor=actor,
                      revert_reason_tr=reason_tr, warning_tr="Otomatik geri alınamadı: kayıtlı değişiklik yok")
            return False
        try:
            self._revert_source(exp, diff, (run or {}).get("agent_id"))
        except AgentUnavailable:
            # Ajan yok: karar kayıtlı kalır, bir sonraki turda yeniden denenir (`_retry_revert`).
            warning = "Geri alma bekliyor: proje klasörü tanıtılmış ajan yok"
            if exp.get("warning_tr") != warning:  # günlük yeniden denemede aynı olay tekrar yazılmaz
                self._set(exp, "revert_waiting", "Geri alma için ajan bekleniyor", actor=actor,
                          revert_reason_tr=reason_tr, warning_tr=warning)
            return False
        except (RevertConflict, AgentCallError, OSError, UnicodeDecodeError) as exc:
            if exp.get("warning_tr") == f"Otomatik geri alınamadı: {exc}":
                return False  # günlük yeniden deneme, aynı engel: yeni olay/bildirim yok
            self._set(exp, "revert_failed", f"Otomatik geri alınamadı: {exc}", actor=actor,
                      revert_reason_tr=reason_tr, warning_tr=f"Otomatik geri alınamadı: {exc}")
            self._notify("growth.revert_failed", exp, "zararlı deney otomatik geri alınamadı", severity="error",
                         body_tr=str(exc)[:300])
            return False
        self._set(exp, "revert_ready", f"Geri alma hazırlandı ({reason_tr}); commit + push bekleniyor", actor=actor,
                  state=model.REVERT_READY, revert_reason_tr=reason_tr, revert_at=now_iso(), warning_tr=None)
        self._notify("growth.harm", exp, "zararlı deney geri alındı, push bekliyor", severity="warning",
                     body_tr=f"{exp['post_slug']}: {reason_tr}")
        return True

    def _revert_source(self, exp: dict[str, Any], diff: str, agent_id: int | None) -> None:
        """Kayıtlı diff'in yalnız yazının dosyasına ait parçalarını ters uygular (masaüstünde ya da ajanda)."""
        if self.svc.cfg.server:
            self._revert_on_agent(exp, diff, agent_id)
            return
        repo = self.svc.localrepo.repo_path(int(exp["project_id"]))
        if repo is None:
            raise RevertConflict("Projenin bilgisayardaki klasörü tanımlı değil")
        revert_file(repo, exp["source_file"], diff,
                    backup=self.svc.paths.data / "growth" / f"{exp['id']}-geri-alma-oncesi.bak")

    def _revert_on_agent(self, exp: dict[str, Any], diff: str, agent_id: int | None) -> None:
        slug = self.svc.projects.get(exp["project_id"])["slug"]
        settings = self.settings(int(exp["project_id"]))
        user_id = settings["enabled_by_user_id"] or user_id_of(self.svc, actor_name())
        out = self.svc.hub.call("growth.revert_patch",
                                {"slug": slug, "path": exp["source_file"], "diff": diff, "experiment_id": exp["id"]},
                                needs=(caps.repo_cap(slug),), user_id=None if agent_id else user_id,
                                agent_id=agent_id, title_tr="Büyüme deneyini geri al", timeout=180, claim_wait=20)
        if not (out or {}).get("ok"):
            raise RevertConflict(str((out or {}).get("error") or "Ajan geri alamadı"))

    def _revert_with_claude(self, exp: dict[str, Any], *, actor: str) -> dict[str, Any]:
        run = self.db.one("SELECT diff_text FROM claude_fix_runs WHERE id=?", (exp["claude_run_id"],))
        project = self.svc.projects.get(exp["project_id"])
        info = {**_loads(exp["evidence_json"], {}), "page_url": exp["page_url"], "source_file": exp["source_file"]}
        prompt = build_growth_prompt(project["name"], info, action=exp["action"], site=project.get("primary_domain"),
                                     revert_diff=(run or {}).get("diff_text") or "")
        res = self.svc.claude_fix.start_growth(int(exp["project_id"]), prompt, actor=actor, agent_id=None,
                                               user_id=None, title_tr=f"{project['name']}: deneyi geri al")
        if res.get("run_id") is None or res.get("skipped_tr"):
            # skipped_tr ile dönen run_id projede zaten süren BAŞKA bir çalışmadır; geri alma ona bağlanmaz.
            raise GrowthError(res.get("skipped_tr") or "Claude başlatılamadı")
        self._set(exp, "revert_claude", "Geri alma Claude'a verildi", actor=actor, revert_run_id=res["run_id"],
                  revert_reason_tr=exp.get("revert_reason_tr") or "Kullanıcı Claude ile geri alma istedi")
        return self.get(int(exp["id"]))

    def _revert_run_finished(self, exp: dict[str, Any], run: dict[str, Any] | None) -> None:
        changed = _loads((run or {}).get("changed_files_json"), [])
        if run is None or run["status"] != "tamam" or not changed:
            self._set(exp, "revert_failed", "Claude geri almayı yapamadı; elle geri alın",
                      warning_tr="Claude geri almayı yapamadı")
            return
        if exp["state"] in (model.MEASURING, model.WATCHING):
            self._set(exp, "revert_ready", "Claude geri almayı hazırladı; commit + push bekleniyor",
                      state=model.REVERT_READY, revert_at=now_iso(), warning_tr=None)

    # ==== günlük tur =================================================================================================
    def cycle(self, project_id: int | None = None) -> dict[str, Any]:
        """Yarım kalan hazırlık → canlı tespiti → koruma → bekleyen onay → ölçüm/karar/geri alma → otomatik pilot. Her
        adım ayrı korunur: bir projenin hatası diğerlerini durdurmaz. Canlı tespiti korumadan önce gelir: push edilmiş
        değişiklik koruma nedeniyle yerelde ters uygulanmaz."""
        marks = ",".join("?" * len(model.ACTIVE_STATES))
        ids = [project_id] if project_id is not None else [r["id"] for r in self.db.query(
            f"SELECT DISTINCT project_id AS id FROM growth_experiments WHERE state IN ({marks})"  # noqa: S608
            " UNION SELECT project_id FROM growth_settings WHERE autopilot=1", model.ACTIVE_STATES)]
        out: dict[str, Any] = {"projects": 0, "live": 0, "decided": 0, "reverted": 0, "started": 0, "errors": []}
        for pid in ids:
            out["projects"] += 1
            for step in (self._heal_preparing, self._detect_live, self._guard_pending, self._approve_waiting,
                         self._measure_all, self._autopilot):
                try:
                    res = step(int(pid))
                    for k, v in res.items():
                        out[k] = out.get(k, 0) + v
                except Exception as exc:
                    log.warning("Büyüme turu adımı başarısız: proje #%s %s", pid, step.__name__, exc_info=True)
                    out["errors"].append(f"#{pid} {step.__name__}: {type(exc).__name__}")
        return out

    # --- yarım kalan hazırlık ---
    HEAL_GRACE_MINUTES = 30  # çalışma kaydı ile işi arasındaki kısa yarışta (kuyruğa alınıyor) dokunulmaz

    def _heal_preparing(self, project_id: int) -> dict[str, int]:
        """Claude oturumu öldüyse (iş iptal edildi, çekirdek yeniden başladı, kayıt başka yoldan "iptal"e çekildi)
        "hazırlanıyor"da kalan deney kapatılır ya da sonucu işlenir (`run_finished`). Kural 6: görünüşe değil
        çalışmanın gerçek durumuna bakılır."""
        n = 0
        grace = timedelta(minutes=self.HEAL_GRACE_MINUTES)
        now = datetime.now(UTC)
        for exp in self.db.query("SELECT * FROM growth_experiments WHERE project_id=? AND state=?",
                                 (project_id, model.PREPARING)):
            created = _ts(exp["created_at"])
            if created is not None and now - created < grace:
                continue
            run_id = exp["claude_run_id"]
            if not run_id:
                self._set(exp, "cancelled", "Claude oturumu hiç bağlanmadı (başlatma yarıda kaldı)",
                          state=model.CANCELLED, closed_at=now_iso())
                n += 1
                continue
            status = self.db.scalar("SELECT status FROM claude_fix_runs WHERE id=?", (run_id,))
            if status in ("kuyrukta", "calisiyor") and self.svc.claude_fix._run_alive(int(run_id)):
                continue
            self.run_finished(int(run_id))
            n += int(self.db.scalar("SELECT state FROM growth_experiments WHERE id=?", (exp["id"],))
                     != model.PREPARING)
        return {"healed": n} if n else {}

    # --- canlı tespiti ---
    def _commit_after(self, project_id: int, source_file: str, after: str | None, *,
                      exclude_sha: str | None = None) -> dict[str, Any] | None:
        """`after`'dan sonra yazının dosyasını değiştiren ilk commit. Zamanlar metin değil zaman olarak
        karşılaştırılır (git `+03:00`, DevKubbe `Z` yazar)."""
        src = _norm_path(source_file)
        since = _ts(after)
        found: list[tuple[datetime, dict[str, Any]]] = []
        for r in self.db.query("SELECT sha, committed_at, detected_at, files_json FROM repo_commits"
                               " WHERE project_id=?", (project_id,)):
            when = _commit_time(r)
            if when is None or (since is not None and when < since) or (exclude_sha and r["sha"] == exclude_sha):
                continue
            if src in {_norm_path(f) for f in _loads(r["files_json"], [])}:
                found.append((when, r))
        return min(found, key=lambda x: x[0])[1] if found else None

    def _pushed(self, exp: dict[str, Any]) -> bool:
        """Deneyin değişikliği commit edilmiş mi (deploy bitmemiş olsa da)? Deney açıldıktan sonra yazının dosyasına
        commit görüldüyse evet."""
        return self._commit_after(int(exp["project_id"]), exp["source_file"], exp["created_at"]) is not None

    def _live_time(self, project_id: int, commit: dict[str, Any]) -> str | None:
        """Commit'in canlıya çıktığı an: Coolify'da o commit'i (ya da sonrasını) içeren başarılı deploy; projede
        Coolify uygulaması yoksa commit zamanı."""
        apps = [r["id"] for r in self.db.query("SELECT id FROM coolify_apps WHERE project_id=?", (project_id,))]
        committed = commit["committed_at"] or commit["detected_at"]
        if not apps:
            return committed
        committed_dt = _commit_time(commit)
        marks = ",".join("?" * len(apps))
        best: tuple[datetime, str] | None = None
        for row in self.db.query(
                f"SELECT commit_sha, created_at, finished_at FROM coolify_deployments WHERE app_id IN ({marks})"  # noqa: S608
                " AND status='finished' AND finished_at IS NOT NULL", tuple(apps)):
            finished = _ts(row["finished_at"])
            created = _ts(row["created_at"])
            if finished is None:
                continue
            if row["commit_sha"] != commit["sha"] and not (
                    created is not None and committed_dt is not None and created >= committed_dt):
                continue
            if best is None or finished < best[0]:
                best = (finished, row["finished_at"])
        return best[1] if best else None

    def _detect_live(self, project_id: int) -> dict[str, int]:
        n = 0
        for exp in self.db.query("SELECT * FROM growth_experiments WHERE project_id=? AND state IN (?, ?)",
                                 (project_id, model.PUSH_WAIT, model.REVERT_READY)):
            # Push bekleyen deneyde alt sınır deneyin açılışıdır (onay anı değil): kullanıcı otomatik onaydan önce
            # commit etmiş olabilir. Geri almada alt sınır geri almanın hazırlandığı an; deneyin kendi commit'i hariç.
            if exp["state"] == model.PUSH_WAIT:
                commit = self._commit_after(project_id, exp["source_file"], exp["created_at"])
            else:
                commit = self._commit_after(project_id, exp["source_file"], exp["revert_at"] or exp["created_at"],
                                            exclude_sha=exp["commit_sha"])
            if commit is None:
                continue
            live = self._live_time(project_id, commit)
            if live is None:
                continue
            anchor = pacific_date(parse_iso(live))
            if exp["state"] == model.PUSH_WAIT:
                self._set(exp, "live", f"Canlıya çıktı ({commit['sha'][:7]}, çapa {anchor})", state=model.MEASURING,
                          commit_sha=commit["sha"], live_at=live, anchor_date=anchor)
            else:
                self._set(exp, "revert_live", f"Geri alma canlıya çıktı ({commit['sha'][:7]}, çapa {anchor})",
                          state=model.RECOVERY, revert_commit_sha=commit["sha"], revert_live_at=live,
                          revert_anchor=anchor)
            n += 1
        return {"live": n}

    # --- ölçüm ---
    def _confounders(self, exp: dict[str, Any], start: str, end: str) -> list[dict[str, Any]]:
        out = []
        src = _norm_path(exp["source_file"])
        shared = _loads(exp["evidence_json"], {}).get("shared_file")
        if shared or src in cand.shared_files(self.db, int(exp["project_id"])):
            # Birçok yazının ortak dosyası: dosya commit'i bu yazıyı göstermez. Taramanın bu sayfada gördüğü anlamlı
            # değişiklik sayılır; deneyin kendi değişikliği gece taramasında görüleceği için ilk günler hariç.
            live_dt = _ts(exp["live_at"])
            since = iso(live_dt + timedelta(days=model.OWN_CHANGE_GRACE_DAYS)) if live_dt else start
            changes = cand.recent_page_changes(self.db, int(exp["project_id"]), since)
            for detected in changes.get(measure.page_key(exp["page_url"]), []):
                day = pacific_date(parse_iso(detected))
                if day < end:
                    out.append({"kind": "page_change", "date": day,
                                "title_tr": "Yazının başlığı/açıklaması canlıda yeniden değişti"})
            return out + self._calendar_confounders(exp, start, end)
        since = _ts(exp["live_at"] or start)
        for r in self.db.query("SELECT sha, committed_at, detected_at, files_json FROM repo_commits WHERE project_id=?"
                               " AND sha IS NOT ?", (exp["project_id"], exp["commit_sha"])):
            when = _commit_time(r)
            if when is None or (since is not None and when <= since):
                continue
            day = pacific_date(when)
            if day < end and src in {_norm_path(f) for f in _loads(r["files_json"], [])}:
                out.append({"kind": "commit", "date": day, "title_tr": f"Yazının dosyası yeniden değişti"
                                                                      f" ({r['sha'][:7]})"})
        return out + self._calendar_confounders(exp, start, end)

    def _calendar_confounders(self, exp: dict[str, Any], start: str, end: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        try:
            notes = self.svc.impact.calendar_notes(int(exp["project_id"]))
        except Exception:
            notes = []
        for nrow in notes:
            if nrow["kind"] not in CONFOUNDER_KINDS:
                continue
            ns, ne = nrow["date_start"], nrow.get("date_end") or nrow["date_start"]
            if ns < end and ne >= start:
                out.append({"kind": nrow["kind"], "date": ns, "title_tr": nrow["title_tr"]})
        return out

    def _measure_all(self, project_id: int) -> dict[str, int]:
        prop = self._property(project_id)
        if not prop:
            return {}
        res = {"decided": 0, "reverted": 0}
        for exp in self.db.query("SELECT * FROM growth_experiments WHERE project_id=? AND state IN (?, ?, ?)",
                                 (project_id, model.MEASURING, model.WATCHING, model.RECOVERY)):
            if exp["state"] == model.MEASURING and exp["verdict"] == "zararli":
                # Zararlı kararı verilmiş ama geri alma yapılamamış (ajan yoktu, dosya değişmişti): ölçüm sürmez,
                # geri alma her turda yeniden denenir.
                res["reverted"] += int(self._retry_revert(exp))
                continue
            pages = measure.page_variants(self.db, project_id, prop, measure.page_key(exp["page_url"]))
            if exp["state"] == model.RECOVERY:
                self._measure_recovery(exp, prop, pages)
                continue
            out = self._measure_one(exp, prop, pages)
            res["decided"] += int(out == "decided")
            res["reverted"] += int(out == "reverted")
        return res

    def _retry_revert(self, exp: dict[str, Any]) -> bool:
        if exp["revert_run_id"]:
            status = self.db.scalar("SELECT status FROM claude_fix_runs WHERE id=?", (exp["revert_run_id"],))
            if status in ("kuyrukta", "calisiyor") and self.svc.claude_fix._run_alive(
                    int(exp["revert_run_id"])):
                return False  # geri alma Claude'da sürüyor
        return self._prepare_revert(exp, exp["revert_reason_tr"] or exp["verdict_tr"] or "Zararlı deney")

    @staticmethod
    def _main_queries(exp: dict[str, Any]) -> dict[str, float]:
        """Deney öncesi yazının en çok gösterim alan sorguları (ağırlık = gösterim)."""
        qs = _loads(exp.get("evidence_json"), {}).get("queries") or []
        return {q["query"]: float(q["impressions"]) for q in qs if q.get("query") and q.get("impressions")}

    def _due_points(self, exp: dict[str, Any]) -> list[tuple[int, bool]]:
        done = {int(m["day"]) for m in _loads(exp["measure_json"], [])}
        if exp["state"] == model.WATCHING:
            plan = [(model.EXTENDED_DAYS, True), (model.WATCH_DAYS, True)]
        else:
            extended = any(m.get("verdict") == "yetersiz" for m in _loads(exp["measure_json"], []))
            plan = [(model.EARLY_DAYS, False), (model.WINDOW_DAYS, True)]
            if extended:
                plan.append((model.EXTENDED_DAYS, True))
        return [(d, f) for d, f in plan if d not in done]

    def _measure_one(self, exp: dict[str, Any], prop: str, pages: list[str]) -> str | None:
        if not exp["anchor_date"]:
            return None
        result = None
        for days, final in self._due_points(exp):
            if not measure.window_complete(self.db, exp["project_id"], prop, exp["anchor_date"], days):
                break
            w = measure.windows(exp["anchor_date"], days)
            conf = self._confounders(exp, w["after_start"], w["after_end"])
            point = measure.checkpoint(self.db, exp["project_id"], prop, pages, anchor=exp["anchor_date"],
                                       after_days=days, action=exp["action"], final=final, confounded=bool(conf),
                                       main_queries=self._main_queries(exp))
            points = [*_loads(exp["measure_json"], []), point]
            self._set(exp, "measured", f"{days}. gün ölçümü: {point['reason_tr']}", measure_json=json.dumps(
                points, ensure_ascii=False), confounders_json=json.dumps(conf, ensure_ascii=False))
            result = self._apply_point(exp, point, days, confounded=bool(conf)) or result
            if exp["state"] not in (model.MEASURING, model.WATCHING):
                break
        return result

    def _decisive_json(self, exp: dict[str, Any], days: int) -> str:
        """Kararı veren ölçüm noktasını işaretler (liste/özet/öğrenme ek tıkı bu noktadan okur)."""
        points = _loads(exp["measure_json"], [])
        for m in points:
            if int(m.get("day") or 0) == days:
                m["decisive"] = True
        return json.dumps(points, ensure_ascii=False)

    def _apply_point(self, exp: dict[str, Any], point: dict[str, Any], days: int, *, confounded: bool) -> str | None:
        verdict = point["verdict"]
        now = now_iso()
        if exp["state"] == model.WATCHING:
            rel = point.get("relative_pct")
            lost = (rel is not None and rel < model.LOST_GAIN_REL_PCT) or point["verdict"] == "zararli"
            if lost:
                self._set(exp, "gain_lost", f"{days}. günde kazanç kayboldu: {point['reason_tr']}",
                          warning_tr=f"{days}. günde kazanç kayboldu; geri almayı düşünün")
                self._notify("growth.lost", exp, "kazanan deneyin etkisi kayboldu", severity="warning",
                             body_tr=point["reason_tr"])
            if days >= model.WATCH_DAYS:
                self._set(exp, "closed", "90 günlük izleme bitti", state=model.CLOSED, closed_at=now)
            return None
        if verdict is None:
            return None
        weight = model.CONFOUNDED_WEIGHT if confounded else 1.0
        if verdict == "yetersiz":
            if days < model.EXTENDED_DAYS:
                self._set(exp, "extended", f"Veri yetersiz; ölçüm {model.EXTENDED_DAYS}. güne uzatıldı")
                return None
            self._set(exp, "decided", "Yetersiz veri; deney öğrenmeye girmeden kapandı", state=model.CLOSED,
                      verdict="yetersiz", verdict_tr=point["reason_tr"], verdict_at=now, learning_weight=0.0,
                      closed_at=now, measure_json=self._decisive_json(exp, days))
            return "decided"
        if verdict == "zararli":
            self._set(exp, "decided", f"Zararlı: {point['reason_tr']}", verdict="zararli",
                      verdict_tr=point["reason_tr"], verdict_at=now, learning_weight=weight,
                      measure_json=self._decisive_json(exp, days))
            ok = self._prepare_revert(exp, point["reason_tr"])
            return "reverted" if ok else "decided"
        if verdict == "kazandi":
            self._set(exp, "decided", f"Kazandı: {point['reason_tr']}", state=model.WATCHING, verdict="kazandi",
                      verdict_tr=point["reason_tr"], verdict_at=now, learning_weight=weight,
                      measure_json=self._decisive_json(exp, days))
            self._notify("growth.win", exp, "büyüme deneyi kazandı", severity="success", body_tr=point["reason_tr"])
            return "decided"
        # nötr ya da karışık
        self._set(exp, "decided", f"{model.VERDICT_TR[verdict]}: {point['reason_tr']}", state=model.CLOSED,
                  verdict=verdict, verdict_tr=point["reason_tr"], verdict_at=now,
                  learning_weight=model.CONFOUNDED_WEIGHT if verdict == "karisik" else weight, closed_at=now,
                  measure_json=self._decisive_json(exp, days))
        return "decided"

    def _measure_recovery(self, exp: dict[str, Any], prop: str, pages: list[str]) -> None:
        if not exp["revert_anchor"] or _loads(exp["recovery_json"], []):
            return
        if not measure.window_complete(self.db, exp["project_id"], prop, exp["revert_anchor"], model.RECOVERY_DAYS):
            return
        first = next((m for m in _loads(exp["measure_json"], []) if m.get("page_before")), None)
        w = measure.windows(exp["revert_anchor"], model.RECOVERY_DAYS)
        after = measure.page_totals(self.db, exp["project_id"], prop, pages, w["after_start"], w["after_end"])
        site_after = measure.site_totals(self.db, exp["project_id"], prop, w["after_start"], w["after_end"])
        point: dict[str, Any] = {"day": model.RECOVERY_DAYS, "window": w, "page_after": after.as_dict(),
                                 "site_after": site_after.as_dict()}
        recovered = None
        if first:
            base, site_base = first["page_before"], first["site_before"]
            page_pct = model.pct(base["clicks"], after.clicks)
            site_pct = model.pct(site_base["clicks"] or 0, site_after.clicks)
            if page_pct is not None:
                rel = round(page_pct - (site_pct or 0.0), 1)
                point["relative_pct"] = rel
                recovered = rel > model.HARM_REL_PCT
        point["recovered"] = recovered
        text = {True: "Sayfa deney öncesi seviyesine döndü", False: "Sayfa deney öncesi seviyesine dönmedi",
                None: "Toparlanma ölçülemedi (deney öncesi veri yok)"}[recovered]
        self._set(exp, "recovered", text, state=model.CLOSED, closed_at=now_iso(),
                  recovery_json=json.dumps([point], ensure_ascii=False))
        if recovered is False:
            self._notify("growth.lost", exp, "geri alınan sayfa toparlanmadı", severity="warning", body_tr=text)

    # --- otomatik pilot ---
    def _autopilot(self, project_id: int) -> dict[str, int]:
        st = self.settings(project_id)
        if not st["autopilot"] or not self.svc.claude.automation_enabled():
            return {}
        rows = self.db.query("SELECT state, origin, created_at FROM growth_experiments WHERE project_id=?",
                             (project_id,))
        waiting = sum(1 for r in rows if r["state"] in (model.PREPARING, model.REVIEW, model.PUSH_WAIT,
                                                          model.REVERT_READY))
        # Sınır sürmekte olan deneyleri sayar; kazanıp izlenen ve geri alınıp toparlanması izlenen deney yeni deneyi
        # bekletmez (yalnız takip ediliyor, sayfa başına tek deney kuralı ayrıca geçerli).
        active = sum(1 for r in rows if r["state"] in model.LIMITED_STATES)
        today = tr_now().date().isoformat()
        started_today = any(r["origin"] == "otomatik" and self._tr_day(r["created_at"]) == today for r in rows)
        if waiting >= model.AUTOPILOT_MAX_WAITING or active >= st["max_active"] or started_today:
            return {}
        pick = next((c for c in self.candidates(project_id)["candidates"]
                     if c["action"] in st["actions"] and not c["autopilot_blocked"]), None)
        if pick is None:
            return {}
        res = self.start(project_id, pick["page_key"], pick["action"], actor=SYSTEM_ACTOR, origin="otomatik",
                         user_id=st["enabled_by_user_id"])
        return {"started": int(bool(res.get("run_id")))}

    @staticmethod
    def _tr_day(iso_value: str) -> str:
        return parse_iso(iso_value).astimezone(TR_TZ).date().isoformat()


def cycle_job(ctx: Any) -> dict[str, Any]:
    return ctx.svc.growth.cycle(ctx.payload.get("project_id") if ctx.payload else None)


def revert_patch_local(repo: Path, rel: str, diff: str, backup: Path) -> dict[str, Any]:
    """Ajan yöntemi `growth.revert_patch` ve masaüstü ortak gövdesi."""
    try:
        out = revert_file(repo, rel, diff, backup=backup)
    except (RevertConflict, OSError, UnicodeDecodeError) as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, **out}
