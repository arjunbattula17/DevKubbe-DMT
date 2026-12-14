# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ekip iş akışı (Faz 42): görev atama, süreli üstlenme, yorumlar ve @bahsetme, proje üyeliği, etkinlik akışı.

- Atanan kişi kullanıcıya bağlıdır (`tasks.assignee_user_id`); `assignee` metni görünen ad olarak kalır.
- Üstlenme süreli bir kilittir (`CLAIM_HOURS`): başkası üstlenmek isterse uyarı alır, açıkça onaylarsa devralır ve
  önceki kişiye bildirim gider. Görevde ilerledikçe (durum geçişi) kilit uzar.
- Yorum silinmez, gizlenir (kural 2). @bahsetme yalnız gerçek kullanıcı adlarıyla eşleşir.
- Bildirimler yalnız ilgili kişiye gider (`notifications.target_user_id`); kişi kendi işleminden bildirim almaz.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from pcc.auth import ROLE_TR
from pcc.context import current_user, resolve_actor
from pcc.tasks.model import CLOSED_STATUSES
from pcc.team.access import can_see, project_filter, visible_projects
from pcc.timeutil import in_seconds, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.services import Services

CLAIM_HOURS = 8
COMMENT_MAX = 5000
_MENTION = re.compile(r"(?<![\w@.])@([A-Za-z0-9][A-Za-z0-9._-]{2,39})")
_CLOSED = tuple(sorted(CLOSED_STATUSES))


class TeamError(ValueError):
    status = 400


class TeamConflict(TeamError):
    status = 409


class TeamForbidden(TeamError):
    status = 403


class TeamNotFound(TeamError):
    status = 404


def _name(user: dict[str, Any]) -> str:
    return user.get("display_name") or user["username"]


class Team:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # ---- ortak -----------------------------------------------------------------------------------------------
    @staticmethod
    def _me() -> Any:
        return current_user.get()

    def _require_me(self) -> Any:
        me = self._me()
        if me is None:
            raise TeamError("Bu işlem yalnız ekip sunucusuna bağlıyken kullanılır")
        return me

    def _task(self, task_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM tasks WHERE id=?", (task_id,))
        if row is None or not can_see(self.db, row["project_id"]):
            raise TeamNotFound(f"Görev bulunamadı: {task_id}")
        return row

    def _user(self, user_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT id, username, display_name, role, all_projects FROM users"
                          " WHERE id=? AND disabled_at IS NULL", (user_id,))
        if row is None:
            raise TeamError("Kullanıcı bulunamadı ya da devre dışı")
        return row

    def user_sees_project(self, user: dict[str, Any], project_id: int) -> bool:
        if user["role"] == "admin" or user["all_projects"]:
            return True
        return self.db.one("SELECT 1 FROM project_members WHERE project_id=? AND user_id=?",
                           (project_id, user["id"])) is not None

    def _notify(self, user_id: int | None, kind: str, title_tr: str, task: dict[str, Any], *,
                body_tr: str | None = None, severity: str = "info") -> None:
        me = self._me()
        if user_id is None or (me is not None and me.user_id == user_id):
            return  # kendi işleminden bildirim almaz
        self.svc.notifications.create(kind, title_tr, severity=severity, body_tr=body_tr,
                                      project_id=task["project_id"], entity_type="task", entity_id=task["id"],
                                      target_user_id=user_id)

    def _audit(self, action: str, summary: str, task: dict[str, Any], details: dict[str, Any] | None = None) -> None:
        self.svc.audit.record(action, summary, actor_type="user", actor="kullanici", entity_type="task",
                              entity_id=task["id"], project_id=task["project_id"], details=details)

    def _publish(self, task: dict[str, Any]) -> None:
        self.svc.bus.publish("tasks.updated", {"project_id": task["project_id"], "task_id": task["id"]})

    # ---- ekip üyeleri ---------------------------------------------------------------------------------------
    def members(self, project_id: int | None = None) -> list[dict[str, Any]]:
        """Atama/bahsetme için etkin kullanıcılar; proje verilirse yalnız o projeyi görebilenler."""
        rows = self.db.query(
            "SELECT u.id, u.username, u.display_name, u.role, u.all_projects, u.github_login, u.last_login_at,"  # noqa: S608
            " (SELECT count(*) FROM tasks t WHERE t.assignee_user_id=u.id"
            f"   AND t.status NOT IN ({','.join('?' * len(_CLOSED))})) AS open_tasks,"
            " (SELECT max(a.ts) FROM audit_logs a WHERE a.actor=u.username AND a.actor_type='user') AS last_activity_at"
            " FROM users u WHERE u.disabled_at IS NULL ORDER BY coalesce(u.display_name, u.username) COLLATE NOCASE",
            _CLOSED)
        out = []
        for r in rows:
            if project_id is not None and not self.user_sees_project(r, project_id):
                continue
            r["role_tr"] = ROLE_TR[r["role"]]
            r["all_projects"] = bool(r["all_projects"])
            out.append(r)
        return out

    # ---- atama / üstlenme ------------------------------------------------------------------------------------
    def assign(self, task_id: int, user_id: int | None) -> dict[str, Any]:
        task = self._task(task_id)
        if user_id is None:
            with self.db.tx() as c:
                c.execute("UPDATE tasks SET assignee=NULL, assignee_user_id=NULL, claimed_at=NULL,"
                          " claim_expires_at=NULL, updated_at=? WHERE id=?", (now_iso(), task_id))
            self._audit("task.unassign", f"Görev ataması kaldırıldı: {task['title_tr']}", task,
                        {"onceki": task["assignee"]})
            self._publish(task)
            return self.svc.tasks.detail(task_id)
        user = self._user(user_id)
        if not self.user_sees_project(user, task["project_id"]):
            raise TeamError(f"{_name(user)} bu projenin üyesi değil; önce Kullanıcılar sayfasından projeyi verin")
        with self.db.tx() as c:
            c.execute("UPDATE tasks SET assignee=?, assignee_user_id=?, claimed_at=NULL, claim_expires_at=NULL,"
                      " updated_at=? WHERE id=?", (_name(user), user_id, now_iso(), task_id))
        self._audit("task.assign", f"Görev atandı: {task['title_tr']} → {_name(user)}", task,
                    {"atanan": user["username"], "onceki": task["assignee"]})
        actor = resolve_actor("kullanici")
        self._notify(user_id, "task.assigned", f"{actor} size bir görev atadı: {task['title_tr'][:120]}", task)
        self._publish(task)
        return self.svc.tasks.detail(task_id)

    def claim(self, task_id: int, *, force: bool = False) -> dict[str, Any]:
        me = self._require_me()
        task = self._task(task_id)
        if task["status"] in _CLOSED:
            raise TeamError("Kapanmış görev üstlenilemez")
        previous = task["assignee_user_id"]
        if previous is not None and previous != me.user_id and not force:
            who = task["assignee"] or "Başka bir kişi"
            if task["claim_expires_at"] and task["claim_expires_at"] > now_iso():
                minutes = max(1, int((parse_iso(task["claim_expires_at"]) - utcnow()).total_seconds() // 60))
                raise TeamConflict(f"{who} bu görev üzerinde çalışıyor (kilit {minutes} dakika daha geçerli). "
                                   "Yine de devralmak için onaylayın.")
            raise TeamConflict(f"Görev {who} kişisine atanmış. Yine de üstlenmek için onaylayın.")
        name = me.display_name or me.username
        with self.db.tx() as c:
            c.execute("UPDATE tasks SET assignee=?, assignee_user_id=?, claimed_at=?, claim_expires_at=?,"
                      " updated_at=? WHERE id=?",
                      (name, me.user_id, now_iso(), in_seconds(CLAIM_HOURS * 3600), now_iso(), task_id))
        taken = previous is not None and previous != me.user_id
        self._audit("task.claim", f"Görev üstlenildi: {task['title_tr']}", task,
                    {"devralinan": task["assignee"]} if taken else None)
        if taken:
            self._notify(previous, "task.claim_taken", f"{name} üzerinde olduğunuz görevi devraldı: "
                         f"{task['title_tr'][:120]}", task, severity="warning")
        self._publish(task)
        return self.svc.tasks.detail(task_id)

    def release(self, task_id: int) -> dict[str, Any]:
        me = self._require_me()
        task = self._task(task_id)
        if task["assignee_user_id"] != me.user_id and me.role != "admin":
            raise TeamForbidden("Yalnız görevi üstlenen kişi (ya da yönetici) bırakabilir")
        with self.db.tx() as c:
            c.execute("UPDATE tasks SET assignee=NULL, assignee_user_id=NULL, claimed_at=NULL, claim_expires_at=NULL,"
                      " updated_at=? WHERE id=?", (now_iso(), task_id))
        self._audit("task.release", f"Görev bırakıldı: {task['title_tr']}", task, {"birakan_icin": task["assignee"]})
        if task["assignee_user_id"] != me.user_id:
            self._notify(task["assignee_user_id"], "task.claim_taken",
                         f"Üstlendiğiniz görev yönetici tarafından bırakıldı: {task['title_tr'][:120]}", task)
        self._publish(task)
        return self.svc.tasks.detail(task_id)

    def on_task_changed(self, task_id: int, from_status: str, to_status: str) -> None:
        """Görev durumu değişince: üstlenenin kilidi uzar; başkası değiştirdiyse atanan kişiye bildirim gider."""
        task = self.db.one("SELECT * FROM tasks WHERE id=?", (task_id,))
        if task is None or task["assignee_user_id"] is None:
            return
        me = self._me()
        if me is not None and me.user_id == task["assignee_user_id"]:
            if task["claimed_at"] and to_status not in _CLOSED:
                with self.db.tx() as c:
                    c.execute("UPDATE tasks SET claim_expires_at=? WHERE id=?",
                              (in_seconds(CLAIM_HOURS * 3600), task_id))
            return
        from pcc.tasks.model import STATUS_TR

        self._notify(task["assignee_user_id"], "task.changed",
                     f"Görevinizin durumu: {STATUS_TR.get(from_status, from_status)} → "
                     f"{STATUS_TR.get(to_status, to_status)}", task, body_tr=task["title_tr"][:300])

    # ---- yorumlar -------------------------------------------------------------------------------------------
    def _mentions(self, body: str) -> list[dict[str, Any]]:
        names = {m.group(1).rstrip(".").lower() for m in _MENTION.finditer(body)}
        if not names:
            return []
        marks = ",".join("?" * len(names))
        return self.db.query(f"SELECT id, username, display_name, role, all_projects FROM users"  # noqa: S608
                             f" WHERE disabled_at IS NULL AND lower(username) IN ({marks})", sorted(names))

    def comments(self, task_id: int) -> list[dict[str, Any]]:
        self._task(task_id)
        me = self._me()
        rows = self.db.query("SELECT c.*, u.display_name AS author_display FROM task_comments c"
                             " LEFT JOIN users u ON u.id=c.author_user_id WHERE c.task_id=? ORDER BY c.id", (task_id,))
        for r in rows:
            r["mentions"] = json.loads(r.pop("mentions_json") or "[]")
            r["deleted"] = r["deleted_at"] is not None
            if r["deleted"]:
                r["body"] = None  # silinen yorumun metni gösterilmez (satır silinmez)
            r["mine"] = (me.user_id == r["author_user_id"]) if me is not None else r["author_user_id"] is None
        return rows

    def _clean(self, body: str) -> str:
        text = (body or "").strip()
        if not text:
            raise TeamError("Yorum boş olamaz")
        if len(text) > COMMENT_MAX:
            raise TeamError(f"Yorum en çok {COMMENT_MAX} karakter olabilir")
        return text

    def add_comment(self, task_id: int, body: str) -> dict[str, Any]:
        task = self._task(task_id)
        text = self._clean(body)
        me = self._me()
        author = resolve_actor("kullanici") or "kullanici"
        mentioned = [u for u in self._mentions(text) if self.user_sees_project(u, task["project_id"])]
        with self.db.tx() as c:
            cid = int(c.execute(
                "INSERT INTO task_comments(task_id, author_user_id, author, body, mentions_json, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, me.user_id if me else None, author, text,
                 json.dumps([u["username"] for u in mentioned]), now_iso())).lastrowid or 0)
        self._audit("task.comment", f"Göreve yorum yazıldı: {task['title_tr']}", task,
                    {"yorum": cid, "bahsedilen": [u["username"] for u in mentioned]})
        preview = text if len(text) <= 300 else text[:297] + "…"
        notified = set()
        for u in mentioned:
            self._notify(u["id"], "task.mention", f"{author} bir yorumda sizden bahsetti: {task['title_tr'][:100]}",
                         task, body_tr=preview)
            notified.add(u["id"])
        if task["assignee_user_id"] not in notified:
            self._notify(task["assignee_user_id"], "task.comment",
                         f"{author} görevinize yorum yazdı: {task['title_tr'][:100]}", task, body_tr=preview)
        self.svc.bus.publish("task.comments", {"task_id": task_id, "project_id": task["project_id"]})
        return next(r for r in self.comments(task_id) if r["id"] == cid)

    def _comment(self, comment_id: int) -> tuple[dict[str, Any], dict[str, Any]]:
        row = self.db.one("SELECT * FROM task_comments WHERE id=?", (comment_id,))
        if row is None:
            raise TeamNotFound("Yorum bulunamadı")
        return row, self._task(row["task_id"])

    def _is_author(self, row: dict[str, Any]) -> bool:
        me = self._me()
        return row["author_user_id"] is None if me is None else row["author_user_id"] == me.user_id

    def edit_comment(self, comment_id: int, body: str) -> dict[str, Any]:
        row, task = self._comment(comment_id)
        if row["deleted_at"]:
            raise TeamError("Silinmiş yorum düzenlenemez")
        if not self._is_author(row):
            raise TeamForbidden("Yalnız kendi yorumunuzu düzenleyebilirsiniz")
        text = self._clean(body)
        before = set(json.loads(row["mentions_json"] or "[]"))
        mentioned = [u for u in self._mentions(text) if self.user_sees_project(u, task["project_id"])]
        with self.db.tx() as c:
            c.execute("UPDATE task_comments SET body=?, mentions_json=?, edited_at=? WHERE id=?",
                      (text, json.dumps([u["username"] for u in mentioned]), now_iso(), comment_id))
        self._audit("task.comment_edit", f"Görev yorumu düzenlendi: {task['title_tr']}", task, {"yorum": comment_id})
        for u in mentioned:
            if u["username"] not in before:
                self._notify(u["id"], "task.mention", f"{row['author']} bir yorumda sizden bahsetti: "
                             f"{task['title_tr'][:100]}", task, body_tr=text[:300])
        self.svc.bus.publish("task.comments", {"task_id": task["id"], "project_id": task["project_id"]})
        return next(r for r in self.comments(task["id"]) if r["id"] == comment_id)

    def delete_comment(self, comment_id: int) -> dict[str, Any]:
        row, task = self._comment(comment_id)
        me = self._me()
        if not self._is_author(row) and not (me is not None and me.role == "admin"):
            raise TeamForbidden("Yalnız kendi yorumunuzu (ya da yönetici her yorumu) silebilir")
        if not row["deleted_at"]:
            with self.db.tx() as c:
                c.execute("UPDATE task_comments SET deleted_at=?, deleted_by=? WHERE id=?",
                          (now_iso(), resolve_actor("kullanici"), comment_id))
            self._audit("task.comment_delete", f"Görev yorumu gizlendi: {task['title_tr']}", task,
                        {"yorum": comment_id, "yazan": row["author"]})
            self.svc.bus.publish("task.comments", {"task_id": task["id"], "project_id": task["project_id"]})
        return {"deleted": True}

    # ---- proje üyeliği -------------------------------------------------------------------------------------
    def project_access(self, user_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT id, role, all_projects FROM users WHERE id=?", (user_id,))
        if row is None:
            raise TeamNotFound("Kullanıcı bulunamadı")
        ids = [r["project_id"] for r in self.db.query(
            "SELECT project_id FROM project_members WHERE user_id=? ORDER BY project_id", (user_id,))]
        return {"user_id": user_id, "all_projects": bool(row["all_projects"]) or row["role"] == "admin",
                "admin": row["role"] == "admin", "project_ids": ids}

    def set_project_access(self, user_id: int, *, all_projects: bool, project_ids: list[int]) -> dict[str, Any]:
        user = self.db.one("SELECT id, username, role FROM users WHERE id=?", (user_id,))
        if user is None:
            raise TeamNotFound("Kullanıcı bulunamadı")
        ids = sorted(set(project_ids))
        if ids:
            marks = ",".join("?" * len(ids))
            found = {r["id"] for r in self.db.query(f"SELECT id FROM projects WHERE id IN ({marks})", ids)}  # noqa: S608
            if missing := [i for i in ids if i not in found]:
                raise TeamError(f"Proje bulunamadı: {', '.join(map(str, missing))}")
        if not all_projects and not ids and user["role"] != "admin":
            raise TeamError("En az bir proje seçin ya da 'tüm projeler'i açık bırakın")
        now, actor = now_iso(), resolve_actor("kullanici")
        with self.db.tx() as c:
            c.execute("UPDATE users SET all_projects=?, updated_at=? WHERE id=?", (1 if all_projects else 0, now,
                                                                                  user_id))
            c.execute("DELETE FROM project_members WHERE user_id=?", (user_id,))
            c.executemany("INSERT INTO project_members(project_id, user_id, added_at, added_by) VALUES (?, ?, ?, ?)",
                          [(pid, user_id, now, actor) for pid in ids])
        self.svc.audit.record("user.projects", f"Proje erişimi güncellendi: {user['username']}", actor_type="user",
                              actor="kullanici", entity_type="user", entity_id=user_id,
                              details={"tum_projeler": all_projects, "projeler": ids})
        return self.project_access(user_id)

    # ---- etkinlik akışı -------------------------------------------------------------------------------------
    def activity(self, *, project_id: int | None = None, actor: str | None = None, include_system: bool = False,
                 before_id: int | None = None, limit: int = 100) -> dict[str, Any]:
        """Ekip akışı: kişi adıyla yapılan işlemler (denetim kaydından); sistem işlemleri isteğe bağlı."""
        where, params = [], []
        if not include_system:
            where.append("a.actor_type='user'")
        if project_id is not None:
            where.append("a.project_id=?")
            params.append(project_id)
        if actor:
            where.append("a.actor=?")
            params.append(actor)
        if before_id:
            where.append("a.id<?")
            params.append(before_id)
        member, ids = project_filter("a.project_id", visible_projects(self.db))
        if member:
            where.append(member)
            params += ids
        sql = ("SELECT a.id, a.ts, a.actor_type, a.actor, a.action, a.entity_type, a.entity_id, a.project_id,"
               " a.summary_tr, a.details_json, a.result, p.name AS project_name, u.display_name AS actor_display"
               " FROM audit_logs a LEFT JOIN projects p ON p.id=a.project_id"
               " LEFT JOIN users u ON u.username=a.actor AND a.actor_type='user'")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY a.id DESC LIMIT ?"
        params.append(max(1, min(limit, 300)))
        rows = self.db.query(sql, params)
        for r in rows:
            r["details"] = json.loads(r.pop("details_json") or "{}")
        return {"items": rows, "next_before_id": rows[-1]["id"] if len(rows) == params[-1] else None}
