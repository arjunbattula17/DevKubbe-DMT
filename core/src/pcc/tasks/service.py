# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görev servisi: bulgu→görev/küme→görev, geçişler, toplu önizleme/onay, Task Center listesi/panosu."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pcc.context import actor_name, resolve_actor
from pcc.findings.model import SEVERITY_RANK_SQL
from pcc.tasks import model
from pcc.team.access import can_see, project_filter, visible_projects
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services


class TasksError(ValueError):
    pass


class TaskNotFound(TasksError):
    pass


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    row["status_tr"] = model.STATUS_TR.get(row["status"], row["status"])
    row["action_channel_tr"] = model.ACTION_CHANNEL_TR.get(row["action_channel"], row["action_channel"])
    row["source"] = model.task_source(row.get("cluster_key"))
    return row


class Tasks:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- önizleme / oluşturma -----------------------------------------------------------------------
    def preview_cluster(self, cluster_key: str, project_id: int) -> dict[str, Any]:
        """Toplu görev önizlemesi: kaç bulgu, kaç sayfa, hangi risk — onaydan önce gösterilir."""
        open_statuses = ("open", "reviewed", "reopened")
        findings = self.db.query(
            "SELECT f.id, f.page_id, f.risk, f.severity, f.category, f.rule_key, f.message_tr, f.task_id"  # noqa: S608
            f" FROM findings f WHERE f.cluster_key=? AND f.project_id=?"
            f" AND f.status IN ({','.join('?' * len(open_statuses))}) AND f.task_id IS NULL"
            f" ORDER BY {SEVERITY_RANK_SQL} DESC, f.id",  # örnek bulgu (görevin önemi) en ağır olandır
            [cluster_key, project_id, *open_statuses])
        pages = {f["page_id"] for f in findings if f["page_id"] is not None}
        risks = sorted({f["risk"] for f in findings})
        highest_risk = "C" if "C" in risks else ("B" if "B" in risks else "A")
        return {
            "cluster_key": cluster_key, "project_id": project_id,
            "finding_count": len(findings), "page_count": len(pages),
            "risks": risks, "highest_risk": highest_risk,
            "sample_message_tr": findings[0]["message_tr"] if findings else None,
            "finding_ids": [f["id"] for f in findings],
        }

    def create_from_cluster(self, cluster_key: str, project_id: int, *, action_channel: str,
                            title_tr: str | None = None, assignee: str | None = None,
                            actor: str = "kullanici") -> dict[str, Any]:
        if not can_see(self.db, project_id):
            raise TasksError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        preview = self.preview_cluster(cluster_key, project_id)
        if preview["finding_count"] == 0:
            raise TasksError("Bu kümede göreve bağlanacak açık bulgu yok")
        if action_channel not in model.ACTION_CHANNELS:
            raise TasksError(f"Geçersiz aksiyon kanalı: {action_channel}")
        sample = self.db.one("SELECT category, severity FROM findings WHERE id=?", (preview["finding_ids"][0],))
        now = now_iso()
        title = title_tr or f"{preview['finding_count']} bulgu — {preview['sample_message_tr']}"
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO tasks(project_id, cluster_key, title_tr, category, severity, risk, action_channel,"
                " status, assignee, finding_count, created_at, updated_at, created_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?, ?, ?)",
                (project_id, cluster_key, title, sample["category"], sample["severity"], preview["highest_risk"],
                 action_channel, assignee, preview["finding_count"], now, now, resolve_actor(actor)))
            task_id = int(cur.lastrowid)
            c.execute("INSERT INTO task_history(task_id, from_status, to_status, note_tr, actor_type, actor,"
                      " created_at) VALUES (?, NULL, 'new', ?, 'user', ?, ?)",
                      (task_id, f"{preview['finding_count']} bulgudan oluşturuldu", resolve_actor(actor), now))
            c.executemany("UPDATE findings SET task_id=?, status='in_task', updated_at=? WHERE id=?",
                          [(task_id, now, fid) for fid in preview["finding_ids"]])
            for fid in preview["finding_ids"]:
                c.execute("INSERT INTO finding_history(finding_id, from_status, to_status, note_tr, actor_type,"
                          " actor, created_at) VALUES (?, 'open', 'in_task', ?, 'user', ?, ?)",
                          (fid, f"Görev #{task_id}", resolve_actor(actor), now))
        self.svc.audit.record("task.create", f"Görev oluşturuldu: {title}", actor_type="user", actor=actor,
                              entity_type="task", entity_id=task_id, project_id=project_id,
                              risk=preview["highest_risk"],
                              details={"cluster_key": cluster_key, "finding_count": preview["finding_count"],
                                       "action_channel": action_channel})
        self.svc.bus.publish("tasks.updated", {"project_id": project_id})
        return self.detail(task_id)

    def create_from_finding(self, finding_id: int, *, action_channel: str, title_tr: str | None = None,
                            assignee: str | None = None, actor: str = "kullanici") -> dict[str, Any]:
        finding = self.db.one("SELECT * FROM findings WHERE id=?", (finding_id,))
        if finding is None or not can_see(self.db, finding["project_id"]):
            raise TasksError(f"Bulgu bulunamadı: {finding_id}")
        if finding["task_id"] is not None:
            raise TasksError("Bu bulgu zaten bir göreve bağlı")
        if action_channel not in model.ACTION_CHANNELS:
            raise TasksError(f"Geçersiz aksiyon kanalı: {action_channel}")
        now = now_iso()
        title = title_tr or finding["message_tr"]
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO tasks(project_id, cluster_key, title_tr, category, severity, risk, action_channel,"
                " status, assignee, finding_count, created_at, updated_at, created_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'new', ?, 1, ?, ?, ?)",
                (finding["project_id"], finding["cluster_key"], title, finding["category"], finding["severity"],
                 finding["risk"], action_channel, assignee, now, now, resolve_actor(actor)))
            task_id = int(cur.lastrowid)
            c.execute("INSERT INTO task_history(task_id, from_status, to_status, note_tr, actor_type, actor,"
                      " created_at) VALUES (?, NULL, 'new', ?, 'user', ?, ?)",
                      (task_id, "Tek bulgudan oluşturuldu", resolve_actor(actor), now))
            c.execute("UPDATE findings SET task_id=?, status='in_task', updated_at=? WHERE id=?",
                      (task_id, now, finding_id))
            c.execute("INSERT INTO finding_history(finding_id, from_status, to_status, note_tr, actor_type, actor,"
                      " created_at) VALUES (?, ?, 'in_task', ?, 'user', ?, ?)",
                      (finding_id, finding["status"], f"Görev #{task_id}", resolve_actor(actor), now))
        self.svc.audit.record("task.create", f"Görev oluşturuldu: {title}", actor_type="user", actor=actor,
                              entity_type="task", entity_id=task_id, project_id=finding["project_id"],
                              risk=finding["risk"],
                              details={"finding_id": finding_id, "action_channel": action_channel})
        self.svc.bus.publish("tasks.updated", {"project_id": finding["project_id"]})
        return self.detail(task_id)

    def create_direct(self, project_id: int, *, cluster_key: str, title_tr: str, description_tr: str,
                      category: str, risk: str, action_channel: str, severity: str | None = None,
                      actor: str = "pcc") -> dict[str, Any]:
        """Bulguya bağlı olmayan görev oluşturur (Faz 35: GSC neden görevleri). Aynı `cluster_key` için açık
        bir görev varsa yenisi açılmaz; açıklaması güncellenir ve mevcut görev döner."""
        if action_channel not in model.ACTION_CHANNELS:
            raise TasksError(f"Geçersiz aksiyon kanalı: {action_channel}")
        if risk not in ("A", "B", "C"):
            raise TasksError(f"Geçersiz risk: {risk}")
        now = now_iso()
        open_statuses = model.OPEN_STATUSES
        existing = self.db.one(
            "SELECT id FROM tasks WHERE project_id=? AND cluster_key=? AND status IN"  # noqa: S608
            f" ({','.join('?' * len(open_statuses))}) ORDER BY id DESC LIMIT 1",
            (project_id, cluster_key, *open_statuses))
        if existing:
            with self.db.tx() as c:
                c.execute("UPDATE tasks SET description_tr=?, updated_at=? WHERE id=?",
                          (description_tr, now, existing["id"]))
            return self.detail(int(existing["id"]))
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO tasks(project_id, cluster_key, title_tr, description_tr, category, severity, risk,"
                " action_channel, status, finding_count, created_at, updated_at, created_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'new', 0, ?, ?, ?)",
                (project_id, cluster_key, title_tr, description_tr, category, severity, risk, action_channel,
                 now, now, actor_name() or resolve_actor(actor)))
            task_id = int(cur.lastrowid)
            c.execute("INSERT INTO task_history(task_id, from_status, to_status, note_tr, actor_type, actor,"
                      " created_at) VALUES (?, NULL, 'new', ?, 'user', ?, ?)",
                      (task_id, "DevKubbe tarafından doğrudan oluşturuldu", actor_name() or resolve_actor(actor), now))
        self.svc.audit.record("task.create", f"Görev oluşturuldu: {title_tr}", actor_type="user", actor=actor,
                              entity_type="task", entity_id=task_id, project_id=project_id, risk=risk,
                              details={"cluster_key": cluster_key, "action_channel": action_channel})
        self.svc.bus.publish("tasks.updated", {"project_id": project_id})
        return self.detail(task_id)

    # --- liste / ayrıntı ------------------------------------------------------------------------------
    def list(self, *, project_id: int | None = None, status: str | None = None, category: str | None = None,
             severity: str | None = None, risk: str | None = None, action_channel: str | None = None,
             assignee: str | None = None, date_from: str | None = None, date_to: str | None = None,
             assignee_user_id: int | None = None, unassigned: bool = False,
             limit: int = 300) -> list[dict[str, Any]]:
        where, params = [], []
        for col, val in (("project_id", project_id), ("status", status), ("category", category),
                         ("severity", severity), ("risk", risk), ("action_channel", action_channel),
                         ("assignee", assignee), ("assignee_user_id", assignee_user_id)):
            if val is not None:
                where.append(f"t.{col}=?")
                params.append(val)
        if unassigned:
            where.append("t.assignee_user_id IS NULL AND t.assignee IS NULL")
        member, ids = project_filter("t.project_id", visible_projects(self.db), allow_null=False)
        if member:
            where.append(member)
            params += ids
        if date_from:
            where.append("t.created_at >= ?")
            params.append(date_from)
        if date_to:
            where.append("t.created_at <= ?")
            params.append(date_to)
        sql = "SELECT t.*, p.name AS project_name FROM tasks t JOIN projects p ON p.id=t.project_id"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY t.created_at DESC LIMIT ?"
        params.append(limit)
        return [_decorate(r) for r in self.db.query(sql, params)]

    def board(self, *, project_id: int | None = None, assignee_user_id: int | None = None,
              unassigned: bool = False) -> dict[str, Any]:
        tasks = self.list(project_id=project_id, assignee_user_id=assignee_user_id, unassigned=unassigned,
                          limit=1000)
        columns = []
        for label, statuses in model.BOARD_COLUMNS:
            items = [t for t in tasks if t["status"] in statuses]
            columns.append({"label": label, "statuses": list(statuses), "count": len(items), "tasks": items})
        return {"columns": columns}

    def detail(self, task_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT t.*, p.name AS project_name FROM tasks t JOIN projects p ON p.id=t.project_id"
                          " WHERE t.id=?", (task_id,))
        if row is None or not can_see(self.db, row["project_id"]):
            raise TaskNotFound(f"Görev bulunamadı: {task_id}")
        row = _decorate(row)
        row["claim_active"] = bool(row["claim_expires_at"] and row["claim_expires_at"] > now_iso())
        row["comment_count"] = int(self.db.scalar(
            "SELECT count(*) FROM task_comments WHERE task_id=? AND deleted_at IS NULL", (task_id,)) or 0)
        row["code"] = f"PCC-{task_id}"
        # Faz 43: commit iletisinde görev kodu geçen ve ana dala push edilen commit'ler (git izleme).
        row["commits"] = self.db.query(
            "SELECT sha, subject, author, user_id, committed_at, detected_at FROM task_commits WHERE task_id=?"
            " ORDER BY detected_at DESC, committed_at DESC LIMIT 50", (task_id,))
        row["findings"] = self.db.query(
            "SELECT id, rule_key, message_tr, severity, status FROM findings WHERE task_id=? ORDER BY id",
            (task_id,))
        row["history"] = self.db.query(
            "SELECT from_status, to_status, note_tr, actor_type, actor, created_at FROM task_history"
            " WHERE task_id=? ORDER BY id", (task_id,))
        for h in row["history"]:
            h["from_status_tr"] = model.STATUS_TR.get(h["from_status"], h["from_status"])
            h["to_status_tr"] = model.STATUS_TR.get(h["to_status"], h["to_status"])
        row["verifications"] = self.db.query(
            "SELECT attempt_no, scheduled_at, run_at, passed, pages_checked, pages_passed, http_status,"
            " cf_cache_status, note_tr, created_at FROM task_verifications WHERE task_id=? ORDER BY attempt_no",
            (task_id,))
        return row

    # --- onay (risk C) ---------------------------------------------------------------------------------
    def approve(self, task_id: int, *, note_tr: str, actor: str = "kullanici") -> dict[str, Any]:
        row = self.db.one("SELECT * FROM tasks WHERE id=?", (task_id,))
        if row is None:
            raise TaskNotFound(f"Görev bulunamadı: {task_id}")
        if not note_tr or not note_tr.strip():
            raise TasksError("Onay için gerekçe/not gerekli")
        now = now_iso()
        with self.db.tx() as c:
            c.execute("UPDATE tasks SET approved_at=?, approved_by=?, approval_note_tr=?, updated_at=? WHERE id=?",
                      (now, resolve_actor(actor), note_tr, now, task_id))
        self.svc.audit.record("task.approve", f"Görev onaylandı: {row['title_tr']}", actor_type="user", actor=actor,
                              entity_type="task", entity_id=task_id, project_id=row["project_id"], risk=row["risk"],
                              details={"note": note_tr})
        return self.detail(task_id)

    # --- durum geçişi ------------------------------------------------------------------------------------
    def transition(self, task_id: int, to_status: str, *, note_tr: str | None = None,
                   actor: str = "kullanici", actor_type: str = "user",
                   verify_after: str | None = None) -> dict[str, Any]:
        """`verify_after`: YAYINDA'ya geçişte ilk canlı doğrulamanın en erken zamanı (ör. deploy bitişi)."""
        row = self.db.one("SELECT * FROM tasks WHERE id=?", (task_id,))
        if row is None or not can_see(self.db, row["project_id"]):
            raise TaskNotFound(f"Görev bulunamadı: {task_id}")
        model.validate_transition(row["status"], to_status, risk=row["risk"], approved_at=row["approved_at"])
        now = now_iso()
        started_at = now if to_status == model.IN_PROGRESS and not row["started_at"] else row["started_at"]
        completed_at = now if to_status in model.CLOSED_STATUSES else row["completed_at"]
        with self.db.tx() as c:
            c.execute("UPDATE tasks SET status=?, note_tr=coalesce(?, note_tr), updated_at=?, started_at=?,"
                      " completed_at=? WHERE id=?", (to_status, note_tr, now, started_at, completed_at, task_id))
            c.execute("INSERT INTO task_history(task_id, from_status, to_status, note_tr, actor_type, actor,"
                      " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (task_id, row["status"], to_status, note_tr, actor_type, resolve_actor(actor), now))
            if to_status == model.FAILED:
                # Görev başarısız oldu (ya da doğrulama takvimi tükendi): bağlı bulgular yeniden açılır
                # (bağlantı kesilir, elle/tekrar görev oluşturulabilir). "Düzeltildi" hiçbir zaman otomatik
                # varsayılmaz — canlıda taze kontrol (Faz 7 doğrulama) olmadan bulgu kapanmaz.
                fids = [r["id"] for r in c.execute("SELECT id FROM findings WHERE task_id=?", (task_id,)).fetchall()]
                if fids:
                    c.executemany("UPDATE findings SET task_id=NULL, status='open', updated_at=? WHERE id=?",
                                  [(now, fid) for fid in fids])
                    c.executemany(
                        "INSERT INTO finding_history(finding_id, from_status, to_status, note_tr, actor_type,"
                        " actor, created_at) VALUES (?, 'in_task', 'open', ?, 'system', 'pcc', ?)",
                        [(fid, f"Görev #{task_id} başarısız oldu", now) for fid in fids])
            elif to_status == model.VERIFIED:
                # Doğrulama Motoru canlıda art arda 2 taze geçiş aldı: bağlı bulgular gerçekten çözüldü sayılır.
                fids = [r["id"] for r in c.execute("SELECT id FROM findings WHERE task_id=?", (task_id,)).fetchall()]
                if fids:
                    c.executemany(
                        "UPDATE findings SET status='resolved', resolved_at=?, updated_at=? WHERE id=?",
                        [(now, now, fid) for fid in fids])
                    c.executemany(
                        "INSERT INTO finding_history(finding_id, from_status, to_status, note_tr, actor_type,"
                        " actor, created_at) VALUES (?, 'in_task', 'resolved', ?, 'system', 'dogrulama-motoru', ?)",
                        [(fid, f"Görev #{task_id} canlıda doğrulandı", now) for fid in fids])
        self.svc.audit.record("task.transition",
                              f"Görev durumu: {model.STATUS_TR.get(row['status'], row['status'])} → "
                              f"{model.STATUS_TR.get(to_status, to_status)}", actor_type=actor_type, actor=actor,
                              entity_type="task", entity_id=task_id, project_id=row["project_id"], risk=row["risk"],
                              details={"from": row["status"], "to": to_status, "note": note_tr})
        self.svc.bus.publish("tasks.updated", {"project_id": row["project_id"]})
        self.svc.team.on_task_changed(task_id, row["status"], to_status)
        if to_status == model.DEPLOYED:
            self.svc.verification.start(task_id, run_after=verify_after)
        return self.detail(task_id)
