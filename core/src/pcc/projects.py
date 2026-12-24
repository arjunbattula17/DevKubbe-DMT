# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Proje Yöneticisi: projeler, alan adları (host), bağlantılar ve etiketler.

Projeler kalıcı olarak silinmez; 'archived' durumuna alınır (geçmiş ve bulgular korunur).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.search import fold
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,59}$")
_HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
CONNECTION_KINDS = ("gsc", "repo", "coolify", "cloudflare", "bing", "indexnow", "psi", "ai", "server", "logs")
HOST_ROLES = ("primary", "alias", "api", "cdn", "other")


class ProjectError(ValueError):
    pass


class ProjectNotFound(ProjectError):
    pass


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", fold(text)).strip("-")
    return s[:60] or "proje"


def normalize_host(value: str) -> str:
    v = value.strip().lower()
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0].split(":")[0]
    if not _HOST.match(v):
        raise ProjectError(f"Geçersiz alan adı: {value}")
    return v


def _validate_connection(kind: str, config: dict[str, Any]) -> dict[str, Any]:
    if kind not in CONNECTION_KINDS:
        raise ProjectError(f"Geçersiz bağlantı türü: {kind}")
    if kind == "gsc":
        prop = str(config.get("property", "")).strip()
        if not (prop.startswith("sc-domain:") or re.match(r"^https?://[^/]+/$", prop)):
            raise ProjectError("GSC mülkü 'sc-domain:ornek.com' ya da 'https://www.ornek.com/' biçiminde olmalı")
        return {"property": prop}
    if kind == "repo":
        path = str(config.get("path") or "").strip()
        remote = str(config.get("remote_url") or "").strip()
        # Sunucuda klasör yoktur (Faz 43): uzak depo adresi tek başına yeterlidir (git izleme onu okur).
        if not path and not remote.startswith("https://"):
            raise ProjectError("Repo bağlantısı için klasör yolu ya da https ile başlayan uzak depo adresi gerekli")
        return {
            "path": path or None,
            "remote_name": config.get("remote_name") or None,
            "remote_url": config.get("remote_url") or None,
            "default_branch": config.get("default_branch") or None,
        }
    return dict(config)


class Projects:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- okuma -------------------------------------------------------------------------------
    def list(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        sql = (
            "SELECT p.*, "
            " (SELECT count(*) FROM project_hosts h WHERE h.project_id=p.id) AS host_count,"
            " (SELECT count(*) FROM project_connections c WHERE c.project_id=p.id) AS connection_count,"
            " (SELECT json_extract(c.config_json, '$.property') FROM project_connections c"
            "   WHERE c.project_id=p.id AND c.kind='gsc' LIMIT 1) AS gsc_property,"
            " (SELECT json_extract(c.config_json, '$.path') FROM project_connections c"
            "   WHERE c.project_id=p.id AND c.kind='repo' LIMIT 1) AS repo_path,"
            # Elle bağlı mülk yoksa İndeksleme eşitlemesinde alan adıyla eşleşen Google mülkü (bilgi amaçlı).
            " (SELECT e.site FROM engine_sites e WHERE e.engine='google' AND e.project_id=p.id"
            "   ORDER BY e.site LIKE 'sc-domain:%' DESC, e.site LIMIT 1) AS gsc_matched"
            " FROM projects p"
        )
        from pcc.team.access import project_filter, visible_projects

        where, params = [], []
        if not include_archived:
            where.append("p.status <> 'archived'")
        member, ids = project_filter("p.id", visible_projects(self.db), allow_null=False)  # Faz 42: proje üyeliği
        if member:
            where.append(member)
            params += ids
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY p.name COLLATE TR"
        rows = self.db.query(sql, params)
        tags = self._tags_for("project", [r["id"] for r in rows])
        for r in rows:
            r["tags"] = tags.get(r["id"], [])
        return rows

    def get(self, project_id: int) -> dict[str, Any]:
        p = self.db.one("SELECT * FROM projects WHERE id=?", (project_id,))
        if p is None:
            raise ProjectNotFound("Proje bulunamadı")
        p["hosts"] = self.db.query(
            "SELECT id, host, role, created_at FROM project_hosts WHERE project_id=? ORDER BY role, host", (project_id,)
        )
        conns = self.db.query(
            "SELECT id, kind, name, config_json, credential_id, status, last_ok_at, last_error, created_at, updated_at"
            " FROM project_connections WHERE project_id=? ORDER BY kind, name",
            (project_id,),
        )
        for c in conns:
            c["config"] = json.loads(c.pop("config_json"))
        p["connections"] = conns
        p["tags"] = self._tags_for("project", [project_id]).get(project_id, [])
        return p

    # --- yazma -------------------------------------------------------------------------------
    def create(self, data: dict[str, Any], *, actor: str = "kullanici", actor_type: str = "user") -> dict[str, Any]:
        name = str(data.get("name", "")).strip()
        if not name:
            raise ProjectError("Proje adı boş olamaz")
        slug = (data.get("slug") or slugify(name)).strip().lower()
        if not _SLUG.match(slug):
            raise ProjectError("Kısa ad yalnızca küçük harf, rakam ve '-' içerebilir (2–60 karakter)")
        primary = normalize_host(data["primary_domain"]) if data.get("primary_domain") else None
        now = now_iso()
        with self.db.tx() as c:
            # Alan adı önce denetlenir: aynı site ikinci kez eklenince "kısa ad" değil alan adı hatası görünsün.
            if primary and c.execute("SELECT 1 FROM project_hosts WHERE host=?", (primary,)).fetchone():
                raise ProjectError(f"'{primary}' alan adı başka bir projeye ait")
            if c.execute("SELECT 1 FROM projects WHERE slug=?", (slug,)).fetchone():
                raise ProjectError(f"'{slug}' kısa adıyla bir proje zaten var")
            cur = c.execute(
                "INSERT INTO projects(slug, name, status, primary_domain, description, server_ref, notes, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (slug, name, data.get("status") or "active", primary, data.get("description"),
                 data.get("server_ref"), data.get("notes"), now, now),
            )
            pid = int(cur.lastrowid)
            hosts = [(primary, "primary")] if primary else []
            hosts += [(normalize_host(h), "alias") for h in data.get("aliases", []) if h]
            for host, role in hosts:
                self._insert_host(c, pid, host, role)
            for conn in data.get("connections", []):
                cfg = _validate_connection(conn["kind"], conn.get("config", {}))
                c.execute(
                    "INSERT INTO project_connections(project_id, kind, name, config_json, status, created_at,"
                    " updated_at) VALUES (?, ?, ?, ?, 'unknown', ?, ?)",
                    (pid, conn["kind"], conn.get("name") or "varsayilan",
                     json.dumps(cfg, ensure_ascii=False), now, now),
                )
        if data.get("tags"):
            self.set_tags(pid, data["tags"])
        self.svc.page_types.ensure_defaults(pid)
        self.svc.audit.record(
            "project.create", f"Proje oluşturuldu: {name}", actor_type=actor_type, actor=actor,
            entity_type="project", entity_id=pid, project_id=pid,
            details={"slug": slug, "primary_domain": primary,
                     "connections": [c["kind"] for c in data.get("connections", [])]},
        )
        self._reindex(pid)
        self.svc.bus.publish("project.created", {"id": pid, "slug": slug, "name": name})
        return self.get(pid)

    def update(self, project_id: int, patch: dict[str, Any], *, actor: str = "kullanici") -> dict[str, Any]:
        before = self.get(project_id)
        allowed = {"name", "status", "primary_domain", "description", "server_ref", "notes", "local_repo_path"}
        changes = {k: v for k, v in patch.items() if k in allowed}
        if "name" in changes and not str(changes["name"]).strip():
            raise ProjectError("Proje adı boş olamaz")
        if "status" in changes and changes["status"] not in ("active", "paused", "archived"):
            raise ProjectError("Geçersiz durum")
        if changes.get("primary_domain"):
            changes["primary_domain"] = normalize_host(changes["primary_domain"])
        if changes.get("local_repo_path"):
            if self.svc.cfg.server:
                # Sunucuda kullanıcı bilgisayarının yolu yoktur; denetim sunucu dosya sistemini yoklamaya dönerdi
                raise ProjectError("Yerel repo yolu yalnızca masaüstü uygulamasında tanımlanır")
            path = Path(changes["local_repo_path"])
            if not path.is_absolute() or not (path / ".git").exists():
                raise ProjectError(f"Yerel yol bir git deposu değil: {path}")
            changes["local_repo_path"] = str(path)
        if changes:
            sets = ", ".join(f"{k}=?" for k in changes)
            with self.db.tx() as c:
                c.execute(f"UPDATE projects SET {sets}, updated_at=? WHERE id=?",  # noqa: S608 — beyaz liste
                          (*changes.values(), now_iso(), project_id))
                if changes.get("primary_domain") and changes["primary_domain"] != before["primary_domain"]:
                    c.execute("UPDATE project_hosts SET role='alias' WHERE project_id=? AND role='primary'",
                              (project_id,))
                    existing = c.execute("SELECT id FROM project_hosts WHERE host=?",
                                         (changes["primary_domain"],)).fetchone()
                    if existing:
                        c.execute("UPDATE project_hosts SET role='primary', project_id=? WHERE id=?",
                                  (project_id, existing[0]))
                    else:
                        self._insert_host(c, project_id, changes["primary_domain"], "primary")
        if "tags" in patch:
            self.set_tags(project_id, patch["tags"] or [])
        diff = {k: {"once": before.get(k), "sonra": v} for k, v in changes.items() if before.get(k) != v}
        if diff or "tags" in patch:
            action = "project.archive" if changes.get("status") == "archived" else "project.update"
            self.svc.audit.record(
                action, f"Proje güncellendi: {before['name']}", actor_type="user", actor=actor,
                entity_type="project", entity_id=project_id, project_id=project_id,
                details={"degisiklik": diff, "etiketler": patch.get("tags")},
            )
        self._reindex(project_id)
        self.svc.bus.publish("project.updated", {"id": project_id})
        return self.get(project_id)

    def add_host(self, project_id: int, host: str, role: str = "alias") -> dict[str, Any]:
        if role not in HOST_ROLES:
            raise ProjectError("Geçersiz alan adı rolü")
        h = normalize_host(host)
        with self.db.tx() as c:
            self._insert_host(c, project_id, h, role)
        self.svc.audit.record("project.host.add", f"Alan adı eklendi: {h}", actor_type="user", actor="kullanici",
                              entity_type="project", entity_id=project_id, project_id=project_id,
                              details={"host": h, "role": role})
        self._reindex(project_id)
        return self.get(project_id)

    def remove_host(self, project_id: int, host_id: int) -> dict[str, Any]:
        with self.db.tx() as c:
            row = c.execute("SELECT host FROM project_hosts WHERE id=? AND project_id=?",
                            (host_id, project_id)).fetchone()
            if row is None:
                raise ProjectError("Alan adı bulunamadı")
            c.execute("DELETE FROM project_hosts WHERE id=?", (host_id,))
        self.svc.audit.record("project.host.remove", f"Alan adı kaldırıldı: {row['host']}", actor_type="user",
                              actor="kullanici", entity_type="project", entity_id=project_id, project_id=project_id)
        self._reindex(project_id)
        return self.get(project_id)

    def upsert_connection(self, project_id: int, kind: str, config: dict[str, Any], name: str = "varsayilan",
                          credential_id: int | None = None) -> dict[str, Any]:
        cfg = _validate_connection(kind, config)
        now = now_iso()
        with self.db.tx() as c:
            if c.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise ProjectNotFound("Proje bulunamadı")
            c.execute(
                "INSERT INTO project_connections(project_id, kind, name, config_json, credential_id, status,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'unknown', ?, ?)"
                " ON CONFLICT(project_id, kind, name) DO UPDATE SET config_json=excluded.config_json,"
                " credential_id=excluded.credential_id, updated_at=excluded.updated_at",
                (project_id, kind, name, json.dumps(cfg, ensure_ascii=False), credential_id, now, now),
            )
        self.svc.audit.record("project.connection.upsert", f"Bağlantı kaydedildi: {kind}", actor_type="user",
                              actor="kullanici", entity_type="project", entity_id=project_id, project_id=project_id,
                              details={"kind": kind, "name": name, "config": cfg})
        self._reindex(project_id)
        return self.get(project_id)

    def remove_connection(self, project_id: int, connection_id: int) -> dict[str, Any]:
        with self.db.tx() as c:
            row = c.execute("SELECT kind, name FROM project_connections WHERE id=? AND project_id=?",
                            (connection_id, project_id)).fetchone()
            if row is None:
                raise ProjectError("Bağlantı bulunamadı")
            c.execute("DELETE FROM project_connections WHERE id=?", (connection_id,))
        self.svc.audit.record("project.connection.remove", f"Bağlantı kaldırıldı: {row['kind']}", actor_type="user",
                              actor="kullanici", entity_type="project", entity_id=project_id, project_id=project_id,
                              details={"kind": row["kind"], "name": row["name"]})
        self._reindex(project_id)
        return self.get(project_id)

    # --- etiketler -----------------------------------------------------------------------------
    def set_tags(self, project_id: int, names: list[str]) -> None:
        clean = sorted({n.strip().lower() for n in names if n and n.strip()})
        with self.db.tx() as c:
            c.execute("DELETE FROM entity_tags WHERE entity_type='project' AND entity_id=?", (project_id,))
            for n in clean:
                c.execute("INSERT INTO tags(name) VALUES (?) ON CONFLICT(name) DO NOTHING", (n,))
                tag_id = c.execute("SELECT id FROM tags WHERE name=?", (n,)).fetchone()[0]
                c.execute("INSERT INTO entity_tags(tag_id, entity_type, entity_id) VALUES (?, 'project', ?)",
                          (tag_id, project_id))

    def all_tags(self) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT t.id, t.name, t.color, count(et.entity_id) AS usage FROM tags t"
            " LEFT JOIN entity_tags et ON et.tag_id=t.id GROUP BY t.id ORDER BY t.name COLLATE TR"
        )

    def _tags_for(self, entity_type: str, ids: list[int]) -> dict[int, list[str]]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        out: dict[int, list[str]] = {}
        for r in self.db.query(
            f"SELECT et.entity_id, t.name FROM entity_tags et JOIN tags t ON t.id=et.tag_id"  # noqa: S608
            f" WHERE et.entity_type=? AND et.entity_id IN ({marks}) ORDER BY t.name COLLATE TR",
            (entity_type, *ids),
        ):
            out.setdefault(r["entity_id"], []).append(r["name"])
        return out

    # --- yardımcılar ---------------------------------------------------------------------------
    @staticmethod
    def _insert_host(c, project_id: int, host: str, role: str) -> None:
        owner = c.execute("SELECT project_id FROM project_hosts WHERE host=?", (host,)).fetchone()
        if owner and owner[0] != project_id:
            raise ProjectError(f"'{host}' alan adı başka bir projeye ait")
        if owner is None:
            c.execute("INSERT INTO project_hosts(project_id, host, role, created_at) VALUES (?, ?, ?, ?)",
                      (project_id, host, role, now_iso()))

    def _reindex(self, project_id: int) -> None:
        p = self.get(project_id)
        if p["status"] == "archived":
            self.svc.search.remove("project", project_id)
            return
        hosts = " ".join(h["host"] for h in p["hosts"])
        conns = " ".join(
            str(c["config"].get("property") or c["config"].get("path") or "") for c in p["connections"]
        )
        body = " ".join(filter(None, [p["slug"], hosts, conns, p.get("description"), " ".join(p["tags"])]))
        self.svc.search.upsert("project", project_id, title=p["name"], body=body, project_id=project_id)
