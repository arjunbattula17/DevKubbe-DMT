# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bulgu servisi: Bugün, Genel Bakış, Kontrol Kuyruğu, bulgu listesi/durum geçişleri, Sayfa Zekâsı v1."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from pcc.context import resolve_actor
from pcc.findings import coverage, duplicates, model
from pcc.findings.engine import FindingEngine
from pcc.rules.model import STATUS_TR as RULE_STATUS_TR
from pcc.tasks import model as task_model
from pcc.team.access import can_see, project_filter, visible_projects
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services


class FindingsError(ValueError):
    pass


class FindingNotFound(FindingsError):
    pass


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    row["status_tr"] = model.STATUS_TR.get(row["status"], row["status"])
    row["measured"] = json.loads(row.pop("measured_json"))
    row["evidence"] = json.loads(row.pop("evidence_json"))
    row["priority"] = json.loads(row.pop("priority_json"))
    return row


class Findings:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self.engine = FindingEngine(svc)

    # --- çalıştırma -----------------------------------------------------------------------------
    def run_project(self, project_id: int, *, page_ids: list[int] | None = None,
                    trigger: str = "manual") -> dict[str, Any]:
        return self.engine.run_project(project_id, page_ids=page_ids, trigger=trigger)

    # --- liste / filtre ---------------------------------------------------------------------------
    def _scope(self, where: list[str], params: list[Any], *, project_id: int | None, page_type: str | None,
               exclude_page_type: str | None, include_duplicates: bool) -> None:
        """Ortak süzgeçler: proje, üyelik (Faz 42), sayfa tipi kapsamı, yinelenen SEO bulgusunu gizleme.

        Sayfa tipi taramanın sayfaya verdiği tiptir (stratejiler buna göre atanır); sayfasız bulguda bulgunun kendi
        tipi kullanılır. Tipi olmayan bulgu `exclude_page_type` ile dışlanmaz. Sorgu `pg` (pages) bağlar."""
        if project_id:
            where.append("f.project_id=?")
            params.append(project_id)
        member, ids = project_filter("f.project_id", visible_projects(self.db), allow_null=False)
        if member:
            where.append(member)
            params += ids
        if page_type:
            where.append("coalesce(pg.page_type, f.page_type)=?")
            params.append(page_type)
        if exclude_page_type:
            where.append("coalesce(pg.page_type, f.page_type, '')<>?")
            params.append(exclude_page_type)
        if not include_duplicates:
            clause, extra = duplicates.hidden_sql("f")
            where.append(clause)
            params += extra

    def list(self, *, project_id: int | None = None, status: str | None = None, severity: str | None = None,
             severities: tuple[str, ...] | None = None, rule_key: str | None = None, cluster_key: str | None = None,
             page_id: int | None = None, page_type: str | None = None, exclude_page_type: str | None = None,
             include_duplicates: bool = True, limit: int = 200) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        self._scope(where, params, project_id=project_id, page_type=page_type,
                    exclude_page_type=exclude_page_type, include_duplicates=include_duplicates)
        if page_id:
            where.append("f.page_id=?")
            params.append(page_id)
        if status:
            where.append("f.status=?")
            params.append(status)
        else:
            where.append(f"f.status IN ({','.join('?' * len(model.OPEN_STATUSES))})")
            params += list(model.OPEN_STATUSES)
        if severity:
            where.append("f.severity=?")
            params.append(severity)
        if severities:
            where.append(f"f.severity IN ({','.join('?' * len(severities))})")
            params += list(severities)
        if rule_key:
            where.append("f.rule_key=?")
            params.append(rule_key)
        if cluster_key:
            where.append("f.cluster_key=?")
            params.append(cluster_key)
        sql = ("SELECT f.*, p.name AS project_name, pg.url AS page_url FROM findings f"
              " JOIN projects p ON p.id=f.project_id LEFT JOIN pages pg ON pg.id=f.page_id")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY f.priority_score DESC, f.opened_at DESC LIMIT ?"
        params.append(limit)
        return [_decorate(r) for r in self.db.query(sql, params)]

    def clusters(self, *, project_id: int | None = None, page_type: str | None = None,
                 exclude_page_type: str | None = None, include_duplicates: bool = True) -> list[dict[str, Any]]:
        """Kök neden kümeleri: aynı proje+kural+sayfa tipinden gelen açık bulgular bir kümeye düşer."""
        where: list[str] = ["f.status IN (" + ",".join("?" * len(model.OPEN_STATUSES)) + ")"]
        params: list[Any] = list(model.OPEN_STATUSES)
        self._scope(where, params, project_id=project_id, page_type=page_type,
                    exclude_page_type=exclude_page_type, include_duplicates=include_duplicates)
        sql = ("SELECT f.cluster_key, f.project_id, p.name AS project_name, f.rule_key, f.page_type, f.category,"  # noqa: S608
              f" {model.SEVERITY_FROM_RANK_SQL} AS severity,"  # karışık önemli kümede en ağırı (Faz 53)
              " f.risk, count(*) AS count, count(DISTINCT f.page_id) AS page_count,"
              " max(f.priority_score) AS max_priority,"
              " max(f.message_tr) AS sample_message, min(f.opened_at) AS opened_at"
              " FROM findings f JOIN projects p ON p.id=f.project_id LEFT JOIN pages pg ON pg.id=f.page_id"
              " WHERE " + " AND ".join(where) +
              " GROUP BY f.cluster_key ORDER BY count DESC, max_priority DESC")
        return self.db.query(sql, params)

    def summary(self, *, project_id: int | None = None, page_type: str | None = None,
                exclude_page_type: str | None = None, include_duplicates: bool = False) -> dict[str, Any]:
        """Bulgular ve Görevler özet şeridi: açık bulgu sayıları (listeyle aynı süzgeçlerle), gizlenen yinelenen
        sayısı, açık ve onay bekleyen görev. Hiç kural çalışmadıysa `rules_ran` false: arayüz "—" gösterir."""
        where: list[str] = ["f.status IN (" + ",".join("?" * len(model.OPEN_STATUSES)) + ")"]
        params: list[Any] = list(model.OPEN_STATUSES)
        self._scope(where, params, project_id=project_id, page_type=page_type,
                    exclude_page_type=exclude_page_type, include_duplicates=True)
        twin, twin_params = duplicates.twin_exists_sql("f")
        shown = "1" if include_duplicates else f"NOT {twin}"
        counts = self.db.one(
            f"SELECT coalesce(sum({shown}), 0) AS open_total,"  # noqa: S608
            f" coalesce(sum(f.severity='critical' AND {shown}), 0) AS critical,"
            f" coalesce(sum(f.severity='high' AND {shown}), 0) AS high,"
            f" coalesce(sum({twin}), 0) AS duplicates"
            " FROM findings f LEFT JOIN pages pg ON pg.id=f.page_id WHERE " + " AND ".join(where),
            [*([] if include_duplicates else twin_params * 3), *twin_params, *params]) or {}
        task_where: list[str] = []
        task_params: list[Any] = []
        if project_id:
            task_where.append("project_id=?")
            task_params.append(project_id)
        member, ids = project_filter("project_id", visible_projects(self.db), allow_null=False)
        if member:
            task_where.append(member)
            task_params += ids
        open_statuses = sorted(task_model.OPEN_STATUSES)
        task_where.append(f"status IN ({','.join('?' * len(open_statuses))})")
        task_params += open_statuses
        tasks = self.db.one(
            "SELECT count(*) AS open_total, coalesce(sum(status='waiting_approval'), 0) AS waiting"  # noqa: S608
            " FROM tasks WHERE " + " AND ".join(task_where), task_params) or {}
        ran = ("SELECT EXISTS(SELECT 1 FROM page_rule_status WHERE project_id=?)", [project_id]) if project_id \
            else ("SELECT EXISTS(SELECT 1 FROM page_rule_status)", [])
        return {
            "rules_ran": bool(self.db.scalar(*ran)),
            "open_total": int(counts.get("open_total") or 0),
            "critical": int(counts.get("critical") or 0),
            "high": int(counts.get("high") or 0),
            "duplicates_hidden": 0 if include_duplicates else int(counts.get("duplicates") or 0),
            "tasks_open": int(tasks.get("open_total") or 0),
            "tasks_waiting_approval": int(tasks.get("waiting") or 0),
        }

    def detail(self, finding_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT f.*, p.name AS project_name, pg.url AS page_url FROM findings f"
                          " JOIN projects p ON p.id=f.project_id LEFT JOIN pages pg ON pg.id=f.page_id"
                          " WHERE f.id=?", (finding_id,))
        if row is None or not can_see(self.db, row["project_id"]):
            raise FindingNotFound(f"Bulgu bulunamadı: {finding_id}")
        row = _decorate(row)
        row["history"] = self.db.query(
            "SELECT from_status, to_status, note_tr, actor_type, actor, created_at FROM finding_history"
            " WHERE finding_id=? ORDER BY id", (finding_id,))
        for h in row["history"]:
            h["from_status_tr"] = model.STATUS_TR.get(h["from_status"], h["from_status"])
            h["to_status_tr"] = model.STATUS_TR.get(h["to_status"], h["to_status"])
        return row

    # --- durum geçişleri (elle) --------------------------------------------------------------------
    def transition(self, finding_id: int, to_status: str, *, note_tr: str | None = None,
                   actor: str = "kullanici") -> dict[str, Any]:
        row = self.db.one("SELECT * FROM findings WHERE id=?", (finding_id,))
        if row is None or not can_see(self.db, row["project_id"]):
            raise FindingNotFound(f"Bulgu bulunamadı: {finding_id}")
        model.validate_manual_transition(row["status"], to_status)
        if to_status in (model.IGNORED, model.SNOOZED) and not note_tr:
            raise FindingsError(f"{model.STATUS_TR.get(to_status, to_status)} için gerekçe gerekli")
        now = now_iso()
        with self.db.tx() as c:
            c.execute("UPDATE findings SET status=?, note_tr=coalesce(?, note_tr), updated_at=?,"
                      " resolved_at=CASE WHEN ? IN ('resolved') THEN ? ELSE resolved_at END WHERE id=?",
                      (to_status, note_tr, now, to_status, now, finding_id))
            c.execute("INSERT INTO finding_history(finding_id, from_status, to_status, note_tr, actor_type, actor,"
                      " created_at) VALUES (?, ?, ?, ?, 'user', ?, ?)",
                      (finding_id, row["status"], to_status, note_tr, resolve_actor(actor), now))
        self.svc.audit.record("finding.transition",
                              f"Bulgu durumu: {model.STATUS_TR.get(row['status'], row['status'])} → "
                              f"{model.STATUS_TR.get(to_status, to_status)}", actor_type="user", actor=actor,
                              entity_type="finding", entity_id=finding_id, project_id=row["project_id"],
                              details={"from": row["status"], "to": to_status, "note": note_tr})
        self.svc.bus.publish("findings.updated", {"project_id": row["project_id"]})
        return self.detail(finding_id)

    # --- Bugün / Genel Bakış / Kontrol Kuyruğu -----------------------------------------------------
    def overview(self) -> dict[str, Any]:
        counts = self.db.one(
            "SELECT count(*) AS open_total,"  # noqa: S608
            " sum(CASE WHEN severity='critical' THEN 1 ELSE 0 END) AS critical,"
            " sum(CASE WHEN severity='high' THEN 1 ELSE 0 END) AS high"
            f" FROM findings WHERE status IN ({','.join('?' * len(model.OPEN_STATUSES))})",
            list(model.OPEN_STATUSES))
        q = coverage.queue_summary(self.svc)
        projects = int(self.db.scalar("SELECT count(*) FROM projects WHERE status='active'") or 0)
        pages = int(self.db.scalar("SELECT count(*) FROM pages WHERE state='ok'") or 0)
        blogs = int(self.db.scalar("SELECT count(*) FROM pages WHERE state='ok' AND page_type='blog_article'") or 0)
        open_tasks = int(self.db.scalar(
            f"SELECT count(*) FROM tasks WHERE status IN ({','.join('?' * len(task_model.OPEN_STATUSES))})",  # noqa: S608
            sorted(task_model.OPEN_STATUSES)) or 0)
        # Hiç kural sonucu yoksa bulgu sayıları "0" değil "ölçülmedi"dir (kural 6); arayüz buna göre "—" gösterir.
        rules_ran = bool(self.db.scalar("SELECT EXISTS(SELECT 1 FROM page_rule_status)"))
        return {
            "rules_ran": rules_ran,
            "open_tasks": open_tasks, "strategy_setup": self.svc.strategies.setup_status(),
            "projects_total": projects, "pages_total": pages, "blogs_total": blogs,
            "open_findings": int(counts["open_total"] or 0), "critical_findings": int(counts["critical"] or 0),
            "high_findings": int(counts["high"] or 0), "pending_checks": q["pending_total"],
        }

    def readiness(self, project_id: int | None = None) -> dict[str, Any]:
        """Proje × kural kategorisi başına geçti/kaldı/uyarı/ölçülemedi sayıları (son kural sonuçlarından).

        Hiç kural çalışmamış proje listede kategorisiz görünür: arayüz "—" gösterir, "uygun" demez (kural 6)."""
        where, params = "", ()
        if project_id is not None:
            where, params = " WHERE prs.project_id=?", (project_id,)
        rows = self.db.query(
            "SELECT prs.project_id, rv.category, prs.status, count(*) AS n FROM page_rule_status prs"  # noqa: S608
            f" JOIN rule_versions rv ON rv.id=prs.rule_version_id{where} GROUP BY 1, 2, 3", params)
        projects: dict[int, dict[str, dict[str, int]]] = {}
        for r in rows:
            cat = projects.setdefault(r["project_id"], {}).setdefault(
                r["category"], {"pass": 0, "fail": 0, "warn": 0, "other": 0})
            key = {"PASS": "pass", "FAIL": "fail", "WARN": "warn"}.get(r["status"], "other")
            cat[key] += int(r["n"])
        return {"projects": [{"project_id": pid, "categories": cats} for pid, cats in sorted(projects.items())],
                "note_tr": "Sayılar kural kategorilerine göre sayfa×kural sonuçlarıdır; "
                           "Google sıralama puanı değildir."}

    def queue(self) -> dict[str, Any]:
        return coverage.queue_summary(self.svc)

    def today(self, *, limit: int = 50) -> dict[str, Any]:
        """Tüm projelerden kritik/yüksek bulgular + kontrol bekleyenler, önceliğe göre sıralı — tek ekranda.

        Sayılar listeyle sınırlı değildir (liste `limit` kadar gösterir, sayı tüm açık bulguları sayar)."""
        findings = self.list(severities=("critical", "high"), limit=limit)
        counts = self.db.one(
            "SELECT sum(severity='critical') AS critical, sum(severity='high') AS high"  # noqa: S608
            f" FROM findings WHERE status IN ({','.join('?' * len(model.OPEN_STATUSES))})",
            list(model.OPEN_STATUSES)) or {}
        q = coverage.queue_summary(self.svc)
        return {
            "findings": findings,
            # Hiç kural çalışmadıysa "bulgu yok" değil "ölçülmedi" gösterilir (kural 6).
            "rules_ran": bool(self.db.scalar("SELECT EXISTS(SELECT 1 FROM page_rule_status)")),
            "critical_count": int(counts.get("critical") or 0),
            "high_count": int(counts.get("high") or 0),
            "pending_checks": q["pending_total"],
            "pending_projects": [{"project_id": p["project_id"], "project_name": p["project_name"],
                                  "pending_total": p["pending_total"]} for p in q["projects"]],
        }

    # --- Sayfa Zekâsı v1 ----------------------------------------------------------------------------
    def page_intelligence(self, page_id: int) -> dict[str, Any]:
        page = self.db.one("SELECT * FROM pages WHERE id=?", (page_id,))
        if page is None:
            raise FindingNotFound(f"Sayfa bulunamadı: {page_id}")
        statuses = self.db.query(
            "SELECT prs.rule_key, prs.status, prs.strategy_id, prs.strategy_version_id, prs.run_at,"
            " rv.name_tr, rv.category, rv.severity, rv.risk, s.key AS strategy_key, s.name AS strategy_name"
            " FROM page_rule_status prs JOIN rule_versions rv ON rv.id=prs.rule_version_id"
            " JOIN strategies s ON s.id=prs.strategy_id WHERE prs.page_id=? ORDER BY rv.category, prs.rule_key",
            (page_id,))
        by_category: dict[str, dict[str, int]] = {}
        reasons: list[dict[str, Any]] = []
        for row in statuses:
            row["status_tr"] = RULE_STATUS_TR.get(row["status"], row["status"])
            cat = by_category.setdefault(row["category"], {"pass": 0, "fail": 0, "warn": 0, "other": 0})
            if row["status"] == "PASS":
                cat["pass"] += 1
            elif row["status"] == "FAIL":
                cat["fail"] += 1
            elif row["status"] == "WARN":
                cat["warn"] += 1
            else:
                cat["other"] += 1
            if row["status"] in ("FAIL", "WARN"):
                reasons.append({"rule_key": row["rule_key"], "name_tr": row["name_tr"], "category": row["category"],
                                "severity": row["severity"], "status_tr": row["status_tr"]})
        # Yalnız bu sayfanın açık bulguları (eskiden tüm projelerden ilk 200 bulgu süzülüyordu; büyük sitede
        # düşük öncelikli sayfanın bulguları hiç görünmüyordu).
        page_findings = self.list(page_id=page_id, limit=500)
        cov = coverage.project_coverage(self.svc, page["project_id"])
        not_checked_here = any(page_id in s.get("not_checked_page_ids", []) for s in cov["strategies"])
        outdated_here = any(page_id in s.get("outdated_page_ids", []) for s in cov["strategies"])
        return {
            "page": {"id": page["id"], "url": page["url"], "page_type": page["page_type"], "state": page["state"]},
            "categories": by_category, "reasons": reasons, "findings": page_findings,
            "not_checked": not_checked_here, "outdated": outdated_here,
            "note_tr": "Bu puanlar kural kategorilerine göre geçti/kaldı sayısıdır; Google sıralama puanı değildir.",
        }
