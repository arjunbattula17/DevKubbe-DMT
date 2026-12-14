# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Strateji Motoru: içe/dışa aktarma, sürümleme (taslak → aktif → emekli), kural kütüphanesi, fark, atamalar.

Değişmezler:
- Aktif ya da emekli sürümün içeriği değiştirilemez (hem burada hem veritabanı tetikleyicisinde).
- Her stratejide en fazla bir aktif sürüm vardır; yeni sürüm etkinleşince önceki emekliye ayrılır.
- İçe/dışa aktarma kayıpsızdır: özgün metin aynen saklanır, özet kanonik JSON'dan hesaplanır.
- Kural kimliği (BLOG-006) kalıcıdır; tanımı değişen kural yeni bir kural SÜRÜMÜ olarak kütüphaneye girer.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.context import resolve_actor
from pcc.strategy.schema import (
    DETECTORS,
    StrategyValidationError,
    digest,
    dump_yaml,
    load_text,
    parse,
    rule_hashes,
    semver_tuple,
    to_document,
)
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

BUILTIN_DIR = Path(__file__).parent / "builtin"
# Önceki PCC sürümlerinin gönderdiği hazır strateji içerikleri (kanonik özet). Kullanıcı bu taslakları hiç
# değiştirmediyse yeni içerikle yerinde güncellenir; değiştirdiyse dokunulmaz.
_SUPERSEDED_BUILTINS: dict[tuple[str, str], set[str]] = {
    ("blog-makale", "1.0.0"): {"f506956e2aa15b2bcc6e948dddcf70a5b6c4e468aa67f3707555e994d23f287f",   # 0.2.0
                               "e12cf9cd6c7c7ccec68378289dba7b58e89c3e6b56801808ae7d38db73ce168f"},  # 0.5.0
    ("genel-seo", "1.0.0"): {"58a18692e43421062659aa048cf521fed838a5fbc3b46aab08f26c4f426dcd20",     # 0.2.0
                             "fa0bb3ebad3c121a68a540672dae91db2c5e38eaf487e7b5786bbcb3cde614b6"},    # 0.5.0
}
_RULE_DIFF_FIELDS = ("name", "description", "category", "severity", "risk", "enabled", "required", "fix_scope",
                     "detector", "recommendation", "verification", "max_age", "automation", "depends_on", "tests")
_STRATEGY_DIFF_FIELDS = ("name", "description", "category", "applies_to", "requires_slots", "defaults")


class StrategyError(ValueError):
    pass


class StrategyNotFound(StrategyError):
    pass


# Hızlı kurulum: hazır strateji → atandığı sayfa tipi (None = tüm sayfalar). Atama tüm projelere geçerlidir.
QUICK_SETUP: tuple[tuple[str, str | None], ...] = (("genel-seo", None), ("blog-makale", "blog_article"))


def _rule_summary(rule: dict[str, Any]) -> dict[str, Any]:
    from pcc.rules.engine import spec_executable

    det = rule["detector"]["type"]
    executable, phase = spec_executable(rule["detector"])
    return {
        "id": rule["id"], "name": rule["name"], "category": rule.get("category"), "severity": rule.get("severity"),
        "risk": rule.get("risk"), "enabled": rule.get("enabled", True), "required": rule.get("required", True),
        "fix_scope": rule.get("fix_scope"), "detector": det, "detector_phase": phase, "executable": executable,
        "detector_tr": DETECTORS[det][0], "tests": len(rule.get("tests", [])),
        "automation": rule.get("automation", "allowed"), "recommendation": rule.get("recommendation"),
    }


class Strategies:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- okuma ---------------------------------------------------------------------------------
    def _strategy(self, key: str) -> dict[str, Any]:
        s = self.db.one("SELECT * FROM strategies WHERE key=?", (key,))
        if s is None:
            raise StrategyNotFound(f"Strateji bulunamadı: {key}")
        return s

    def _version_row(self, key: str, version: str) -> dict[str, Any]:
        s = self._strategy(key)
        v = self.db.one("SELECT * FROM strategy_versions WHERE strategy_id=? AND version=?", (s["id"], version))
        if v is None:
            raise StrategyNotFound(f"Sürüm bulunamadı: {key} {version}")
        return v

    def list(self) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM strategies WHERE archived_at IS NULL ORDER BY name COLLATE TR")
        for s in rows:
            versions = self.db.query(
                "SELECT version, status, rule_count, updated_at FROM strategy_versions WHERE strategy_id=?",
                (s["id"],))
            versions.sort(key=lambda v: semver_tuple(v["version"]), reverse=True)
            s["versions"] = versions
            s["active_version"] = next((v["version"] for v in versions if v["status"] == "active"), None)
            s["draft_version"] = next((v["version"] for v in versions if v["status"] == "draft"), None)
            s["latest_version"] = versions[0]["version"] if versions else None
            ref = next((v for v in versions if v["status"] == "active"), versions[0] if versions else None)
            s["rule_count"] = ref["rule_count"] if ref else 0
            s["assignment_count"] = int(self.db.scalar(
                "SELECT count(*) FROM strategy_assignments WHERE strategy_id=? AND enabled=1", (s["id"],)) or 0)
        return rows

    def get(self, key: str) -> dict[str, Any]:
        s = self._strategy(key)
        versions = self.db.query(
            "SELECT id, version, status, rule_count, content_hash, changelog, created_by, created_at, updated_at,"
            " activated_at, retired_at FROM strategy_versions WHERE strategy_id=?", (s["id"],))
        versions.sort(key=lambda v: semver_tuple(v["version"]), reverse=True)
        s["versions"] = versions
        s["assignments"] = self.assignments(strategy_key=key)
        return s

    def version(self, key: str, version: str) -> dict[str, Any]:
        v = self._version_row(key, version)
        doc = json.loads(v.pop("document_json"))
        rules = [_rule_summary(r) for r in doc["rules"]]
        by_cat: dict[str, int] = {}
        for r in rules:
            by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
        reliability: dict[str, str] = {}
        if v["status"] != "draft":
            for row in self.db.query(
                    "SELECT r.rule_key, rv.reliability FROM strategy_rules sr"
                    " JOIN rule_versions rv ON rv.id = sr.rule_version_id"
                    " JOIN rules r ON r.id = rv.rule_id WHERE sr.strategy_version_id=?", (v["id"],)):
                reliability[row["rule_key"]] = row["reliability"]
        for r in rules:
            r["reliability"] = reliability.get(r["id"])
        return {**v, "key": key, "document": doc, "rules": rules, "by_category": by_cat,
                "executable_now": sum(1 for r in rules if r["executable"])}

    # --- içe aktarma / doğrulama -------------------------------------------------------------------
    def validate_text(self, text: str, fmt: str) -> dict[str, Any]:
        try:
            model = parse(text, fmt)
        except StrategyValidationError as exc:
            return {"ok": False, "errors": exc.errors}
        doc = to_document(model)
        return {"ok": True, "errors": [], "key": doc["key"], "name": doc["name"], "version": doc["version"],
                "rule_count": len(doc["rules"]), "content_hash": digest(doc),
                "rules": [_rule_summary(r) for r in doc["rules"]]}

    def import_text(self, text: str, fmt: str, *, actor: str = "kullanici", actor_type: str = "user",
                    builtin: bool = False, changelog: str | None = None) -> dict[str, Any]:
        doc = to_document(parse(text, fmt))
        key, version = doc["key"], doc["version"]
        now = now_iso()
        with self.db.tx() as c:
            s = c.execute("SELECT id FROM strategies WHERE key=?", (key,)).fetchone()
            if s is None:
                cur = c.execute(
                    "INSERT INTO strategies(key, name, description, category, builtin, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (key, doc["name"], doc.get("description"), doc.get("category", "general"), 1 if builtin else 0,
                     now, now))
                sid = int(cur.lastrowid)
            else:
                sid = int(s[0])
                c.execute("UPDATE strategies SET archived_at=NULL, updated_at=? WHERE id=?", (now, sid))
                existing = [r[0] for r in c.execute(
                    "SELECT version FROM strategy_versions WHERE strategy_id=?", (sid,))]
                if version in existing:
                    raise StrategyError(f"{key} {version} sürümü zaten var; sürüm numarasını yükseltin")
                if existing and semver_tuple(version) <= max(semver_tuple(v) for v in existing):
                    raise StrategyError(f"Yeni sürüm ({version}) mevcut en yüksek sürümden büyük olmalı")
                if c.execute("SELECT 1 FROM strategy_versions WHERE strategy_id=? AND status='draft'",
                             (sid,)).fetchone():
                    raise StrategyError("Bu stratejinin zaten bir taslağı var; önce onu etkinleştirin ya da silin")
            c.execute(
                "INSERT INTO strategy_versions(strategy_id, version, status, document_json, source_text, source_format,"
                " content_hash, rule_count, changelog, created_by, created_at, updated_at)"
                " VALUES (?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (sid, version, json.dumps(doc, ensure_ascii=False), text, fmt, digest(doc), len(doc["rules"]),
                 changelog or doc.get("changelog"), resolve_actor(actor), now, now))
        self.svc.audit.record("strategy.import", f"Strateji içe aktarıldı (taslak): {doc['name']} {version}",
                              actor_type=actor_type, actor=actor, entity_type="strategy", entity_id=key,
                              details={"version": version, "rules": len(doc["rules"]), "format": fmt,
                                       "content_hash": digest(doc), "builtin": builtin})
        self._reindex(key)
        self.svc.bus.publish("strategy.updated", {"key": key})
        return self.version(key, version)

    def update_draft(self, key: str, version: str, text: str, fmt: str) -> dict[str, Any]:
        row = self._version_row(key, version)
        if row["status"] != "draft":
            raise StrategyError("Yalnızca taslak sürüm düzenlenebilir; aktif/emekli sürüm değiştirilemez")
        doc = to_document(parse(text, fmt))
        if doc["key"] != key or doc["version"] != version:
            raise StrategyError("Belgedeki 'key' ve 'version' düzenlenen taslakla aynı kalmalı "
                                "(farklı sürüm için yeni taslak oluşturun)")
        with self.db.tx() as c:
            c.execute(
                "UPDATE strategy_versions SET document_json=?, source_text=?, source_format=?, content_hash=?,"
                " rule_count=?, changelog=?, updated_at=? WHERE id=?",
                (json.dumps(doc, ensure_ascii=False), text, fmt, digest(doc), len(doc["rules"]), doc.get("changelog"),
                 now_iso(), row["id"]))
            c.execute("UPDATE strategies SET name=?, description=?, category=?, updated_at=? WHERE key=?",
                      (doc["name"], doc.get("description"), doc.get("category", "general"), now_iso(), key))
        self.svc.audit.record("strategy.draft.update", f"Strateji taslağı güncellendi: {doc['name']} {version}",
                              actor_type="user", actor="kullanici", entity_type="strategy", entity_id=key,
                              details={"version": version, "content_hash": digest(doc),
                                       "previous_hash": row["content_hash"]})
        self._reindex(key)
        self.svc.bus.publish("strategy.updated", {"key": key})
        return self.version(key, version)

    def new_version(self, key: str, from_version: str, new_version: str) -> dict[str, Any]:
        src = self._version_row(key, from_version)
        semver_tuple(new_version)
        if src["source_format"] == "yaml":
            text, n = re.subn(r"(?m)^version:\s*['\"]?[0-9.]+['\"]?\s*$", f"version: {new_version}",
                              src["source_text"], count=1)
            if n == 0:
                doc = json.loads(src["document_json"])
                doc["version"] = new_version
                text = dump_yaml(doc)
            fmt = "yaml"
        else:
            data = load_text(src["source_text"], "json")
            data["version"] = new_version
            text, fmt = json.dumps(data, ensure_ascii=False, indent=2), "json"
        return self.import_text(text, fmt, changelog=f"{from_version} sürümünden türetildi")

    # --- yaşam döngüsü ---------------------------------------------------------------------------
    def activate(self, key: str, version: str, *, actor: str = "kullanici") -> dict[str, Any]:
        row = self._version_row(key, version)
        if row["status"] != "draft":
            raise StrategyError("Yalnızca taslak sürüm etkinleştirilebilir")
        doc = json.loads(row["document_json"])
        to_document(parse(json.dumps(doc, ensure_ascii=False), "json"))  # son doğrulama
        gate = self.svc.rules.gate(doc)  # başarısız kural testi varsa SelfTestGateError (etkinleşmez)
        now = now_iso()
        with self.db.tx() as c:
            prev = c.execute("SELECT id, version FROM strategy_versions WHERE strategy_id=? AND status='active'",
                             (row["strategy_id"],)).fetchone()
            if prev:
                c.execute("UPDATE strategy_versions SET status='retired', retired_at=? WHERE id=?", (now, prev["id"]))
            c.execute("UPDATE strategy_versions SET status='active', activated_at=? WHERE id=?", (now, row["id"]))
            self._materialize(c, row["id"], doc)
            c.execute("UPDATE strategies SET updated_at=? WHERE id=?", (now, row["strategy_id"]))
        self.svc.rules.record_activation(doc)
        self.svc.audit.record(
            "strategy.activate", f"Strateji sürümü etkinleştirildi: {doc['name']} {version}", actor_type="user",
            actor=actor, entity_type="strategy", entity_id=key,
            details={"version": version, "retired": prev["version"] if prev else None, "rules": len(doc["rules"]),
                     "content_hash": row["content_hash"], "rule_tests": gate["counts"],
                     "engine_version": gate["engine_version"]})
        self._reindex(key)
        self.svc.bus.publish("strategy.updated", {"key": key})
        return self.version(key, version)

    def retire(self, key: str, version: str) -> dict[str, Any]:
        row = self._version_row(key, version)
        if row["status"] != "active":
            raise StrategyError("Yalnızca aktif sürüm emekliye ayrılabilir")
        with self.db.tx() as c:
            c.execute("UPDATE strategy_versions SET status='retired', retired_at=? WHERE id=?", (now_iso(), row["id"]))
        self.svc.audit.record("strategy.retire", f"Strateji sürümü emekliye ayrıldı: {key} {version}",
                              actor_type="user", actor="kullanici", entity_type="strategy", entity_id=key,
                              details={"version": version})
        self._reindex(key)
        self.svc.bus.publish("strategy.updated", {"key": key})
        return self.version(key, version)

    def delete_draft(self, key: str, version: str) -> dict[str, Any]:
        row = self._version_row(key, version)
        if row["status"] != "draft":
            raise StrategyError("Yalnızca taslak sürüm silinebilir; aktif/emekli sürümler geçmiş için korunur")
        with self.db.tx() as c:
            c.execute("DELETE FROM strategy_versions WHERE id=?", (row["id"],))
            left = c.execute("SELECT count(*) FROM strategy_versions WHERE strategy_id=?",
                             (row["strategy_id"],)).fetchone()[0]
            if left == 0:
                c.execute("UPDATE strategies SET archived_at=? WHERE id=?", (now_iso(), row["strategy_id"]))
        self.svc.audit.record("strategy.draft.delete", f"Strateji taslağı silindi: {key} {version}",
                              actor_type="user", actor="kullanici", entity_type="strategy", entity_id=key,
                              details={"version": version, "content_hash": row["content_hash"]})
        self._reindex(key)
        self.svc.bus.publish("strategy.updated", {"key": key})
        return {"deleted": True, "strategy_archived": left == 0}

    def _materialize(self, c, version_id: int, doc: dict[str, Any]) -> None:
        now = now_iso()
        for pos, rule in enumerate(doc["rules"]):
            c.execute("INSERT INTO rules(rule_key, created_at) VALUES (?, ?) ON CONFLICT(rule_key) DO NOTHING",
                      (rule["id"], now))
            rule_id = c.execute("SELECT id FROM rules WHERE rule_key=?", (rule["id"],)).fetchone()[0]
            def_hash, logic_hash = rule_hashes(rule)
            c.execute(
                "INSERT INTO rule_versions(rule_id, definition_hash, logic_hash, definition_json, name_tr, category,"
                " severity, risk, fix_scope, detector_type, test_count, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(rule_id, definition_hash) DO NOTHING",
                (rule_id, def_hash, logic_hash, json.dumps(rule, ensure_ascii=False), rule["name"], rule["category"],
                 rule["severity"], rule["risk"], rule["fix_scope"], rule["detector"]["type"],
                 len(rule.get("tests", [])), now))
            rv_id = c.execute("SELECT id FROM rule_versions WHERE rule_id=? AND definition_hash=?",
                              (rule_id, def_hash)).fetchone()[0]
            c.execute(
                "INSERT INTO strategy_rules(strategy_version_id, rule_version_id, position, enabled, required)"
                " VALUES (?, ?, ?, ?, ?)",
                (version_id, rv_id, pos, 1 if rule.get("enabled", True) else 0, 1 if rule.get("required", True) else 0))

    # --- dışa aktarma ve fark ----------------------------------------------------------------------
    def export(self, key: str, version: str, fmt: str) -> dict[str, Any]:
        row = self._version_row(key, version)
        if fmt not in ("yaml", "json"):
            raise StrategyError("Biçim 'yaml' ya da 'json' olmalı")
        doc = json.loads(row["document_json"])
        if fmt == row["source_format"]:
            text = row["source_text"]
        elif fmt == "json":
            text = json.dumps(doc, ensure_ascii=False, indent=2)
        else:
            text = dump_yaml(doc)
        ext = "yaml" if fmt == "yaml" else "json"
        return {"filename": f"{key}-{version}.{ext}", "format": fmt, "text": text, "content_hash": row["content_hash"]}

    def diff(self, key: str, from_version: str, to_version: str) -> dict[str, Any]:
        a = json.loads(self._version_row(key, from_version)["document_json"])
        b = json.loads(self._version_row(key, to_version)["document_json"])
        ra = {r["id"]: r for r in a["rules"]}
        rb = {r["id"]: r for r in b["rules"]}
        changed = []
        for rid in sorted(ra.keys() & rb.keys()):
            fields = [f for f in _RULE_DIFF_FIELDS if ra[rid].get(f) != rb[rid].get(f)]
            if fields:
                changed.append({"id": rid, "name": rb[rid]["name"], "fields": fields,
                                "logic_changed": rule_hashes(ra[rid])[1] != rule_hashes(rb[rid])[1],
                                "before": {f: ra[rid].get(f) for f in fields},
                                "after": {f: rb[rid].get(f) for f in fields}})
        return {
            "from": from_version, "to": to_version,
            "strategy_fields": [f for f in _STRATEGY_DIFF_FIELDS if a.get(f) != b.get(f)],
            "added": [_rule_summary(rb[r]) for r in sorted(rb.keys() - ra.keys())],
            "removed": [_rule_summary(ra[r]) for r in sorted(ra.keys() - rb.keys())],
            "changed": changed,
            "unchanged": len([r for r in ra.keys() & rb.keys() if r not in {c["id"] for c in changed}]),
        }

    # --- kural kütüphanesi -------------------------------------------------------------------------
    def rules_library(self) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT r.rule_key, rv.id AS rule_version_id, rv.name_tr, rv.category, rv.severity, rv.risk, rv.fix_scope,"
            " rv.detector_type, rv.test_count, rv.reliability, rv.definition_hash, rv.logic_hash, rv.definition_json,"
            " rv.created_at,"
            " group_concat(s.key || '@' || sv.version || ':' || sv.status, ',') AS used_in"
            " FROM rule_versions rv JOIN rules r ON r.id = rv.rule_id"
            " LEFT JOIN strategy_rules sr ON sr.rule_version_id = rv.id"
            " LEFT JOIN strategy_versions sv ON sv.id = sr.strategy_version_id"
            " LEFT JOIN strategies s ON s.id = sv.strategy_id"
            " GROUP BY rv.id ORDER BY r.rule_key, rv.id")
        for r in rows:
            r["used_in"] = sorted(set((r["used_in"] or "").split(","))) if r["used_in"] else []
            r["detector_phase"] = DETECTORS.get(r["detector_type"], ("", 99))[1]
        return rows

    # --- atamalar --------------------------------------------------------------------------------
    def assignments(self, *, strategy_key: str | None = None, project_id: int | None = None) -> list[dict[str, Any]]:
        where, params = [], []
        if strategy_key:
            where.append("s.key = ?")
            params.append(strategy_key)
        if project_id:
            where.append("(a.project_id = ? OR a.project_id IS NULL)")
            params.append(project_id)
        sql = ("SELECT a.*, s.key AS strategy_key, s.name AS strategy_name, p.name AS project_name,"
               " sv.version AS pinned_version FROM strategy_assignments a JOIN strategies s ON s.id = a.strategy_id"
               " LEFT JOIN projects p ON p.id = a.project_id"
               " LEFT JOIN strategy_versions sv ON sv.id = a.pinned_version_id")
        if where:
            sql += " WHERE " + " AND ".join(where)
        return self.db.query(sql + " ORDER BY s.name COLLATE TR, p.name COLLATE TR", params)

    def add_assignment(self, strategy_key: str, *, project_id: int | None, page_type_key: str | None = None,
                       url_pattern: str | None = None, pinned_version: str | None = None,
                       schedule: str = "manual", enabled: bool = True) -> dict[str, Any]:
        s = self._strategy(strategy_key)
        pinned_id = None
        if pinned_version:
            v = self._version_row(strategy_key, pinned_version)
            if v["status"] == "draft":
                raise StrategyError("Taslak sürüme sabitlenemez; önce etkinleştirin")
            pinned_id = v["id"]
        if project_id is not None and self.db.one("SELECT 1 FROM projects WHERE id=?", (project_id,)) is None:
            raise StrategyError("Proje bulunamadı")
        if page_type_key and not re.match(r"^[a-z][a-z_]*$", page_type_key):
            raise StrategyError("Sayfa tipi anahtarı geçersiz")
        if url_pattern and not url_pattern.startswith("/"):
            raise StrategyError("URL deseni '/' ile başlamalı")
        if schedule not in ("manual", "daily", "weekly"):
            raise StrategyError("Plan 'manual', 'daily' ya da 'weekly' olmalı")
        now = now_iso()
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO strategy_assignments(strategy_id, pinned_version_id, project_id, page_type_key,"
                " url_pattern, schedule, enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (s["id"], pinned_id, project_id, page_type_key or None, url_pattern or None, schedule,
                 1 if enabled else 0, now, now))
            aid = int(cur.lastrowid)
        self.svc.audit.record("strategy.assign", f"Strateji atandı: {s['name']}", actor_type="user", actor="kullanici",
                              entity_type="strategy", entity_id=strategy_key, project_id=project_id,
                              details={"assignment_id": aid, "page_type": page_type_key, "url_pattern": url_pattern,
                                       "pinned_version": pinned_version, "schedule": schedule})
        self.svc.bus.publish("strategy.updated", {"key": strategy_key})
        return next(a for a in self.assignments(strategy_key=strategy_key) if a["id"] == aid)

    def update_assignment(self, assignment_id: int, *, enabled: bool | None = None,
                          schedule: str | None = None) -> dict[str, Any]:
        a = self.db.one("SELECT a.*, s.key FROM strategy_assignments a JOIN strategies s ON s.id=a.strategy_id"
                        " WHERE a.id=?", (assignment_id,))
        if a is None:
            raise StrategyNotFound("Atama bulunamadı")
        if schedule is not None and schedule not in ("manual", "daily", "weekly"):
            raise StrategyError("Plan 'manual', 'daily' ya da 'weekly' olmalı")
        with self.db.tx() as c:
            c.execute("UPDATE strategy_assignments SET enabled=coalesce(?, enabled), schedule=coalesce(?, schedule),"
                      " updated_at=? WHERE id=?",
                      (None if enabled is None else (1 if enabled else 0), schedule, now_iso(), assignment_id))
        self.svc.audit.record("strategy.assign.update", "Strateji ataması güncellendi", actor_type="user",
                              actor="kullanici", entity_type="strategy", entity_id=a["key"], project_id=a["project_id"],
                              details={"assignment_id": assignment_id, "enabled": enabled, "schedule": schedule})
        return next(x for x in self.assignments(strategy_key=a["key"]) if x["id"] == assignment_id)

    def remove_assignment(self, assignment_id: int) -> dict[str, Any]:
        a = self.db.one("SELECT a.*, s.key FROM strategy_assignments a JOIN strategies s ON s.id=a.strategy_id"
                        " WHERE a.id=?", (assignment_id,))
        if a is None:
            raise StrategyNotFound("Atama bulunamadı")
        with self.db.tx() as c:
            c.execute("DELETE FROM strategy_assignments WHERE id=?", (assignment_id,))
        self.svc.audit.record("strategy.assign.remove", "Strateji ataması kaldırıldı", actor_type="user",
                              actor="kullanici", entity_type="strategy", entity_id=a["key"], project_id=a["project_id"],
                              details={"assignment_id": assignment_id})
        return {"removed": True}

    def applicable(self, project_id: int) -> list[dict[str, Any]]:
        """Projeye uygulanan stratejiler ve çözümlenmiş sürümleri (sabitlenmiş ya da en son aktif)."""
        out = []
        for a in self.assignments(project_id=project_id):
            if not a["enabled"]:
                continue
            if a["pinned_version_id"]:
                v = self.db.one("SELECT version, status FROM strategy_versions WHERE id=?", (a["pinned_version_id"],))
            else:
                v = self.db.one("SELECT version, status FROM strategy_versions WHERE strategy_id=? AND status='active'",
                                (a["strategy_id"],))
            out.append({**a, "resolved_version": v["version"] if v else None,
                        "resolved_status": v["status"] if v else None})
        return out

    def _reindex(self, key: str) -> None:
        s = self.db.one("SELECT * FROM strategies WHERE key=?", (key,))
        if s is None or s["archived_at"]:
            self.svc.search.remove("strategy", key)
            return
        latest = self.db.query("SELECT version, document_json FROM strategy_versions WHERE strategy_id=?", (s["id"],))
        if not latest:
            return
        doc = json.loads(max(latest, key=lambda v: semver_tuple(v["version"]))["document_json"])
        body = " ".join([key, doc.get("description") or "", *(f"{r['id']} {r['name']}" for r in doc["rules"])])
        self.svc.search.upsert("strategy", key, title=s["name"], body=body)

    # --- hızlı kurulum -------------------------------------------------------------------------------
    def setup_status(self) -> dict[str, Any]:
        """Kuralların çalışması için en az bir etkin atama + aktif sürüm gerekir; yoksa kullanıcı yönlendirilir."""
        assigned = int(self.db.scalar(
            "SELECT count(*) FROM strategy_assignments a WHERE a.enabled=1 AND (a.pinned_version_id IS NOT NULL"
            " OR EXISTS (SELECT 1 FROM strategy_versions v WHERE v.strategy_id=a.strategy_id AND v.status='active'))")
            or 0)
        pending = [key for key, _ in QUICK_SETUP if self.db.one(
            "SELECT 1 FROM strategies s WHERE s.key=? AND s.archived_at IS NULL AND NOT EXISTS"
            " (SELECT 1 FROM strategy_assignments a WHERE a.strategy_id=s.id)", (key,))]
        return {"active_assignments": assigned, "quick_setup_available": bool(pending), "pending": pending}

    def quick_setup(self) -> dict[str, Any]:
        """Hazır stratejileri etkinleştirir ve tüm projelere atar (Genel SEO: tüm sayfalar; Blog Makale: blog yazıları).

        Kullanıcının kendi atamasını yaptığı stratejiye dokunulmaz. Etkinleştirme kapısı (kural testleri) aynen
        uygulanır; geçmeyen strateji atlanır ve nedeni döner. Sitelere istek gönderilmez: kurallar mevcut tarama
        verisiyle bulgu taramasında çalışır."""
        activated: list[str] = []
        assigned: list[str] = []
        problems: list[str] = []
        for key, page_type in QUICK_SETUP:
            s = self.db.one("SELECT id, name FROM strategies WHERE key=? AND archived_at IS NULL", (key,))
            if s is None:
                problems.append(f"Hazır strateji bulunamadı: {key}")
                continue
            if self.db.scalar("SELECT 1 FROM strategy_assignments WHERE strategy_id=? LIMIT 1", (s["id"],)):
                continue  # kullanıcı zaten atama yapmış
            has_active = self.db.scalar(
                "SELECT 1 FROM strategy_versions WHERE strategy_id=? AND status='active'", (s["id"],))
            if not has_active:
                draft = self.db.scalar("SELECT version FROM strategy_versions WHERE strategy_id=? AND status='draft'"
                                       " ORDER BY id DESC LIMIT 1", (s["id"],))
                if draft is None:
                    problems.append(f"{s['name']}: etkinleştirilecek taslak sürüm yok")
                    continue
                try:
                    self.activate(key, draft)
                except StrategyError as exc:
                    problems.append(f"{s['name']}: {exc}")
                    continue
                activated.append(s["name"])
            self.add_assignment(key, project_id=None, page_type_key=page_type)
            assigned.append(s["name"])
        queued = 0
        if assigned:
            for p in self.db.query("SELECT id FROM projects WHERE status='active' ORDER BY id"):
                _, created = self.svc.queue.enqueue(
                    "findings.scan", payload={"project_id": p["id"], "trigger": "strategy"}, project_id=p["id"],
                    dedupe_key=f"findings.scan:{p['id']}", title_tr="Bulgu taraması (strateji ataması sonrası)")
                queued += int(created)
        self.svc.audit.record("strategy.quick_setup", "Hazır stratejiler etkinleştirildi ve atandı",
                              actor_type="user", actor="kullanici",
                              details={"activated": activated, "assigned": assigned, "problems": problems,
                                       "findings_scans": queued})
        return {"activated": activated, "assigned": assigned, "problems": problems, "findings_scans": queued}

    # --- hazır stratejiler ---------------------------------------------------------------------------
    def _refresh_builtin_draft(self, text: str, doc: dict[str, Any]) -> bool:
        """Kullanıcının hiç değiştirmediği eski hazır taslağı yeni hazır içerikle günceller (taslaklar değiştirilebilir;
        aktif/emekli sürümlere ve kullanıcının düzenlediği taslağa dokunulmaz)."""
        key, version, new_hash = doc["key"], doc["version"], digest(doc)
        row = self.db.one("SELECT v.* FROM strategy_versions v JOIN strategies s ON s.id = v.strategy_id"
                          " WHERE s.key=? AND v.version=?", (key, version))
        if (row is None or row["status"] != "draft" or row["content_hash"] == new_hash
                or row["content_hash"] not in _SUPERSEDED_BUILTINS.get((key, version), set())):
            return False
        with self.db.tx() as c:
            c.execute("UPDATE strategy_versions SET document_json=?, source_text=?, source_format='yaml',"
                      " content_hash=?, rule_count=?, updated_at=? WHERE id=?",
                      (json.dumps(doc, ensure_ascii=False), text, new_hash, len(doc["rules"]), now_iso(), row["id"]))
        self.svc.audit.record("strategy.builtin.refresh",
                              f"Hazır strateji taslağı güncellendi (değiştirilmemişti): {doc['name']} {version}",
                              actor_type="system", actor="sistem", entity_type="strategy", entity_id=key,
                              details={"version": version, "previous_hash": row["content_hash"],
                                       "content_hash": new_hash})
        self._reindex(key)
        self.svc.bus.publish("strategy.updated", {"key": key})
        return True

    def ensure_builtins(self) -> list[str]:
        """Hazır stratejileri taslak olarak yükler (Faz 53'ten beri sürümlü).

        - Strateji hiç yoksa yalnız en yüksek hazır sürüm içe alınır (eski sürümler atlanmış sayılır).
        - Hazır strateji varsa ve yeni bir hazır sürüm geldiyse taslak olarak eklenir; etkinleştirmek kullanıcının
          kararıdır (aktif sürüm değişmez). Kullanıcının hiç değiştirmediği eski hazır taslak yeni sürüme yükseltilir;
          kullanıcının düzenlediği taslak varsa dokunulmaz, ekleme sonraki açılışa kalır.
        - Kullanıcının sildiği/arşivlediği ya da kendi oluşturduğu (aynı anahtarlı) stratejiye dokunulmaz."""
        seeded_raw = self.db.scalar("SELECT value FROM app_meta WHERE key='builtin_strategies_seeded'")
        seeded = set(json.loads(seeded_raw)) if seeded_raw else set()
        added: list[str] = []
        by_key: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for f in sorted(BUILTIN_DIR.glob("*.yaml")):
            text = f.read_text(encoding="utf-8")
            doc = to_document(parse(text, "yaml"))
            self._refresh_builtin_draft(text, doc)
            by_key.setdefault(doc["key"], []).append((text, doc))
        for key, docs in by_key.items():
            docs.sort(key=lambda td: semver_tuple(td[1]["version"]))
            latest = docs[-1][1]["version"]
            for text, doc in docs:
                tag = f"{key}@{doc['version']}"
                if tag in seeded:
                    continue
                s = self.db.one("SELECT id, builtin, archived_at FROM strategies WHERE key=?", (key,))
                if s is None:
                    if doc["version"] == latest:
                        self.import_text(text, "yaml", actor="sistem", actor_type="system", builtin=True,
                                         changelog="Hazır strateji (DevKubbe ile birlikte gelir)")
                        added.append(tag)
                    seeded.add(tag)
                    continue
                if not s["builtin"] or s["archived_at"]:
                    seeded.add(tag)
                    continue
                outcome = self._add_builtin_version(s["id"], text, doc, docs)
                if outcome in ("imported", "upgraded"):
                    added.append(tag)
                if outcome != "blocked":
                    seeded.add(tag)
        with self.db.tx() as c:
            c.execute("INSERT INTO app_meta(key, value) VALUES ('builtin_strategies_seeded', ?)"
                      " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(sorted(seeded)),))
        return added

    def _add_builtin_version(self, strategy_id: int, text: str, doc: dict[str, Any],
                             builtin_docs: list[tuple[str, dict[str, Any]]]) -> str:
        """Var olan hazır stratejiye yeni hazır sürümü ekler. Sonuç: imported | upgraded | skipped | blocked."""
        key, version = doc["key"], doc["version"]
        rows = self.db.query("SELECT id, version, status, content_hash FROM strategy_versions WHERE strategy_id=?",
                             (strategy_id,))
        if rows and semver_tuple(version) <= max(semver_tuple(r["version"]) for r in rows):
            return "skipped"  # aynı ya da daha yeni sürüm zaten var
        draft = next((r for r in rows if r["status"] == "draft"), None)
        changelog = f"Hazır strateji yeni sürümü (DevKubbe ile birlikte gelir): {doc.get('changelog') or ''}".strip()
        if draft is None:
            self.import_text(text, "yaml", actor="sistem", actor_type="system", builtin=True, changelog=changelog)
            return "imported"
        new_v = semver_tuple(version)
        untouched = {digest(d) for _, d in builtin_docs if semver_tuple(d["version"]) < new_v}
        for (k, v), hashes in _SUPERSEDED_BUILTINS.items():
            if k == key and semver_tuple(v) < new_v:
                untouched |= hashes
        if draft["content_hash"] not in untouched:
            return "blocked"  # kullanıcının düzenlediği taslak: dokunulmaz, sonraki açılışta yeniden denenir
        new_hash = digest(doc)
        with self.db.tx() as c:
            c.execute("UPDATE strategy_versions SET version=?, document_json=?, source_text=?, source_format='yaml',"
                      " content_hash=?, rule_count=?, changelog=?, updated_at=? WHERE id=? AND status='draft'",
                      (version, json.dumps(doc, ensure_ascii=False), text, new_hash, len(doc["rules"]), changelog,
                       now_iso(), draft["id"]))
        self.svc.audit.record("strategy.builtin.refresh",
                              f"Hazır strateji taslağı yeni sürüme yükseltildi (değiştirilmemişti): "
                              f"{doc['name']} {draft['version']} → {version}",
                              actor_type="system", actor="sistem", entity_type="strategy", entity_id=key,
                              details={"from_version": draft["version"], "version": version,
                                       "previous_hash": draft["content_hash"], "content_hash": new_hash})
        self._reindex(key)
        self.svc.bus.publish("strategy.updated", {"key": key})
        return "upgraded"
