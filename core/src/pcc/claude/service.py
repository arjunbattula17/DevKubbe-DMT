# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Claude servisi: görev paketi üretimi + onay kuyruğu + kill switch — veritabanına bağlı katman.

Bu fazda gerçek klonlama/CLI çağrısı YAPILMAZ (bkz. clone.py, policy.py docstring'leri).
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from pcc.claude import clone, policy
from pcc.claude.package import build_task_package, read_project_guidance
from pcc.context import resolve_actor
from pcc.timeutil import iso, now_iso, utcnow

if TYPE_CHECKING:
    from datetime import datetime

    from pcc.services import Services


class ClaudeError(ValueError):
    pass


class AutomationDisabled(ClaudeError):
    pass


class Claude:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- kill switch -----------------------------------------------------------------------------
    def automation_enabled(self) -> bool:
        return not bool(self.svc.settings.get("claude.automation_kill_switch"))

    def set_kill_switch(self, enabled: bool, *, actor: str = "kullanici") -> dict[str, Any]:
        """enabled=True -> otomasyon DURDURULUR (kill switch devrede)."""
        self.svc.settings.update({"claude.automation_kill_switch": enabled})
        self.svc.audit.record(
            "claude.kill_switch", "Tüm Claude otomasyonu durduruldu" if enabled else "Claude otomasyonu açıldı",
            actor_type="user", actor=actor, entity_type="settings", details={"enabled": enabled})
        return {"automation_kill_switch": enabled}

    # --- görev paketi ------------------------------------------------------------------------------
    def create_package(self, task_id: int, *, repo_path: str | None = None,
                       actor: str = "kullanici") -> dict[str, Any]:
        if not self.automation_enabled():
            raise AutomationDisabled("Tüm Claude otomasyonu durduruldu (kill switch); paket üretilemez")
        task = self.svc.tasks.detail(task_id)
        guidance = read_project_guidance(repo_path) if repo_path else None
        package = build_task_package(task, repo_guidance=guidance)
        project_slug = self.db.scalar("SELECT slug FROM projects WHERE id=?", (task["project_id"],)) or "proje"
        plan = clone.clone_plan(project_slug, task_id, task["title_tr"])
        now = now_iso()
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO claude_task_packages(task_id, policy_version, package_json, clone_path, branch_name,"
                " created_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (task_id, package["policy_version"], json.dumps(package, ensure_ascii=False), plan["clone_path"],
                 plan["branch_name"], now, resolve_actor(actor)))
            package_id = int(cur.lastrowid)
        self.svc.audit.record("claude.package.create", f"Görev paketi üretildi: #{task_id}", actor_type="user",
                              actor=actor, entity_type="task", entity_id=task_id, project_id=task["project_id"],
                              details={"package_id": package_id, "clone_plan": plan})
        return {"id": package_id, "package": package, "clone_plan": plan}

    def get_package(self, package_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM claude_task_packages WHERE id=?", (package_id,))
        if row is None:
            raise ClaudeError(f"Paket bulunamadı: {package_id}")
        row["package"] = json.loads(row.pop("package_json"))
        return row

    # --- onay kuyruğu -------------------------------------------------------------------------------
    def request_approval(self, task_id: int, kind: str, summary_tr: str, *, detail: dict[str, Any] | None = None,
                         actor: str = "pcc", now: datetime | None = None) -> dict[str, Any]:
        if kind not in ("branch_push", "main_merge", "command"):
            raise ClaudeError(f"Geçersiz onay türü: {kind}")
        risk = policy.risk_for_action(kind)
        now_dt = now or utcnow()
        timeout_min = int(self.svc.settings.get("claude.approval_timeout_minutes"))
        expires_at = iso_plus_minutes(now_dt, timeout_min)
        now_s = iso(now_dt)
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO claude_approvals(task_id, kind, risk, summary_tr, detail_json, requested_at,"
                " expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (task_id, kind, risk, summary_tr, json.dumps(detail or {}, ensure_ascii=False), now_s, expires_at))
            approval_id = int(cur.lastrowid)
        self.svc.audit.record("claude.approval.request", f"Onay istendi: {summary_tr}", actor_type="system",
                              actor=actor, entity_type="claude_approval", entity_id=approval_id, risk=risk,
                              details={"task_id": task_id, "kind": kind})
        return self.get_approval(approval_id)

    def get_approval(self, approval_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM claude_approvals WHERE id=?", (approval_id,))
        if row is None:
            raise ClaudeError(f"Onay bulunamadı: {approval_id}")
        row["detail"] = json.loads(row.pop("detail_json"))
        return row

    def list_pending(self) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT a.*, t.title_tr AS task_title_tr FROM claude_approvals a JOIN tasks t ON t.id=a.task_id"
            " WHERE a.decision IS NULL ORDER BY a.requested_at")
        for r in rows:
            r["detail"] = json.loads(r.pop("detail_json"))
        return rows

    def decide(self, approval_id: int, decision: str, *, note_tr: str | None = None,
              actor: str = "kullanici", now: datetime | None = None) -> dict[str, Any]:
        if decision not in ("approved", "rejected"):
            raise ClaudeError(f"Geçersiz karar: {decision}")
        row = self.get_approval(approval_id)
        if row["decision"] is not None:
            raise ClaudeError(f"Bu onay zaten karara bağlanmış: {row['decision']}")
        now_dt = now or utcnow()
        if iso(now_dt) > row["expires_at"]:
            # Süresi geçmiş; kullanıcı yine de karar vermeye çalışıyor olabilir ama biz süreyi önceliklendiririz.
            return self.expire_overdue(now=now_dt, approval_ids=[approval_id])[0]
        if row["risk"] == "C" and decision == "approved" and not (note_tr and note_tr.strip()):
            raise ClaudeError("Risk C onayları için yazılı gerekçe/not zorunlu")
        with self.db.tx() as c:
            c.execute("UPDATE claude_approvals SET decided_at=?, decision=?, decided_by=?, note_tr=? WHERE id=?",
                      (iso(now_dt), decision, resolve_actor(actor), note_tr, approval_id))
        self.svc.audit.record(f"claude.approval.{decision}", f"Onay kararı: {decision}", actor_type="user",
                              actor=actor, entity_type="claude_approval", entity_id=approval_id, risk=row["risk"],
                              details={"note": note_tr})
        return self.get_approval(approval_id)

    def expire_overdue(self, *, now: datetime | None = None,
                      approval_ids: list[int] | None = None) -> list[dict[str, Any]]:
        """Süresi (varsayılan 10 dk) geçmiş, hâlâ kararsız onayları 'expired' (reddedilmiş) yapar."""
        now_dt = now or utcnow()
        now_s = iso(now_dt)
        where = "decision IS NULL AND expires_at <= ?"
        params: list[Any] = [now_s]
        if approval_ids:
            marks = ",".join("?" * len(approval_ids))
            where += f" AND id IN ({marks})"
            params.extend(approval_ids)
        rows = self.db.query(f"SELECT id, task_id FROM claude_approvals WHERE {where}", params)  # noqa: S608
        for r in rows:
            with self.db.tx() as c:
                c.execute("UPDATE claude_approvals SET decided_at=?, decision='expired', decided_by='pcc'"
                          " WHERE id=?", (now_s, r["id"]))
            self.svc.audit.record("claude.approval.expired", "Onay süresi doldu, reddedildi", actor_type="system",
                                  actor="pcc", entity_type="claude_approval", entity_id=r["id"],
                                  details={"task_id": r["task_id"]})
        return [self.get_approval(r["id"]) for r in rows]


def iso_plus_minutes(dt: datetime, minutes: int) -> str:
    return iso(dt + timedelta(minutes=minutes))


__all__ = ["AutomationDisabled", "Claude", "ClaudeError"]
