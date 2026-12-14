# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Denetim kaydı (audit log) — hash zinciriyle kurcalamaya karşı korunur.

Her kayıt, bir önceki kaydın özetini (prev_hash) içerir ve kendi özeti bu alanlarla hesaplanır.
Geriye dönük bir değişiklik zinciri kırar; verify_chain() bunu tespit eder.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pcc.db.database import Database
from pcc.logsetup import redact
from pcc.timeutil import now_iso


def _redact_values(value: Any) -> Any:
    """Yalnız metin değerleri maskelenir (JSON geçerli kalır)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _redact_values(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_redact_values(v) for v in value]
    return value

GENESIS = "0" * 64


def _digest(prev_hash: str, fields: dict[str, Any]) -> str:
    canonical = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, db: Database) -> None:
        self.db = db

    def record(
        self,
        action: str,
        summary_tr: str,
        *,
        actor_type: str = "system",
        actor: str = "pcc",
        entity_type: str | None = None,
        entity_id: str | int | None = None,
        project_id: int | None = None,
        details: dict[str, Any] | None = None,
        risk: str | None = None,
        result: str = "ok",
    ) -> int:
        from pcc.context import actor_name, resolve_actor

        if actor_type == "user":
            # Sunucu kipinde isteği yapan (ya da işi başlatan) gerçek kullanıcı adı yazılır; masaüstünde
            # 'kullanici' kalır.
            actor = resolve_actor(actor) or actor
        elif (starter := actor_name()) is not None:
            # Sistem işlemi bir kullanıcının başlattığı işin içinde yapıldıysa başlatan da kayda girer.
            details = {**(details or {}), "baslatan": starter}
        fields = {
            "ts": now_iso(),
            "actor_type": actor_type,
            "actor": actor,
            "action": action,
            "entity_type": entity_type,
            "entity_id": None if entity_id is None else str(entity_id),
            "project_id": project_id,
            # Denetim kaydı API'den okunur: git hata metni, uzak adres vb. içindeki belirteç maskelenir (kural 4).
            "summary_tr": redact(summary_tr),
            "details_json": json.dumps(_redact_values(details or {}), ensure_ascii=False, sort_keys=True),
            "risk": risk,
            "result": result,
        }
        with self.db.tx() as c:
            row = c.execute("SELECT hash FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()
            prev = row[0] if row else GENESIS
            h = _digest(prev, fields)
            cur = c.execute(
                "INSERT INTO audit_logs(ts, actor_type, actor, action, entity_type, entity_id, project_id,"
                " summary_tr, details_json, risk, result, prev_hash, hash)"
                " VALUES (:ts, :actor_type, :actor, :action, :entity_type, :entity_id, :project_id,"
                " :summary_tr, :details_json, :risk, :result, :prev, :hash)",
                {**fields, "prev": prev, "hash": h},
            )
            return int(cur.lastrowid)

    def list(self, *, limit: int = 100, before_id: int | None = None, project_id: int | None = None,
             action_prefix: str | None = None, actor: str | None = None, actor_type: str | None = None,
             result: str | None = None, risk: str | None = None, since: str | None = None,
             until: str | None = None, text: str | None = None) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        for column, value in (("actor", actor), ("actor_type", actor_type), ("result", result), ("risk", risk)):
            if value:
                where.append(f"{column} = ?")
                params.append(value)
        if since:
            where.append("ts >= ?")
            params.append(since)
        if until:
            where.append("ts < ?")
            params.append(until)
        if text and text.strip():
            # Aranan metindeki % ve _ joker sayılmaz ('!' kaçış karakteri).
            needle = "%" + text.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
            where.append("(summary_tr LIKE ? ESCAPE '!' OR action LIKE ? ESCAPE '!')")
            params += [needle, needle]
        if before_id:
            where.append("id < ?")
            params.append(before_id)
        if project_id:
            where.append("project_id = ?")
            params.append(project_id)
        if action_prefix:
            where.append("action LIKE ?")
            params.append(action_prefix + "%")
        sql = "SELECT * FROM audit_logs"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, min(limit, 500)))
        rows = self.db.query(sql, params)
        for r in rows:
            r["details"] = json.loads(r.pop("details_json") or "{}")
        return rows

    def actors(self) -> list[dict[str, Any]]:
        return self.db.query("SELECT actor_type, actor, count(*) AS n FROM audit_logs GROUP BY actor_type, actor"
                             " ORDER BY n DESC LIMIT 200")

    def verify_chain(self) -> dict[str, Any]:
        prev = GENESIS
        checked = 0
        for r in self.db.query("SELECT * FROM audit_logs ORDER BY id"):
            fields = {k: r[k] for k in ("ts", "actor_type", "actor", "action", "entity_type", "entity_id",
                                        "project_id", "summary_tr", "details_json", "risk", "result")}
            if r["prev_hash"] != prev or _digest(prev, fields) != r["hash"]:
                return {"ok": False, "checked": checked, "broken_at": r["id"]}
            prev = r["hash"]
            checked += 1
        return {"ok": True, "checked": checked, "broken_at": None}
