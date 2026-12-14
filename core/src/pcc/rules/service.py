# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kural servisi: kural kütüphanesi, öz-test kayıtları ve güvenilirlik, etkinleştirme kapısı, motor durumu.

Etkinleştirme kapısı: stratejideki etkin kuralların testleri çalışır; BAŞARISIZ test varsa sürüm etkinleşemez.
Testi olmayan/eksik kural etkinleşebilir ama GÜVENİLMEZ işaretlenir (otomasyonda kullanılamaz, Faz 5+).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from pcc.rules import fixtures
from pcc.rules.detectors import REGISTRY
from pcc.rules.engine import spec_executable
from pcc.rules.model import ENGINE_VERSION, STATUS_TR
from pcc.rules.params import PARAM_MODELS
from pcc.rules.selftest import RuleTestReport, load_suite, run_rule_tests, suite_result
from pcc.strategy.schema import DETECTORS, rule_hashes
from pcc.strategy.service import StrategyError, StrategyNotFound
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

VERDICT_TR = {"reliable": "Güvenilir", "unreliable": "Güvenilmez", "untested": "Doğrulanamadı"}


class SelfTestGateError(StrategyError):
    """Kural testleri başarısız: sürüm etkinleştirilemez."""

    def __init__(self, message: str, problems: list[str]) -> None:
        super().__init__(message)
        self.problems = problems


def _problems(rule: dict[str, Any], report: RuleTestReport) -> list[str]:
    out = []
    for r in report.results:
        if r.ok is False:
            got = STATUS_TR.get(r.got or "", r.got or "?")
            detail = "; ".join(r.mismatch) if r.mismatch else r.message
            out.append(f"{rule['id']} · {r.kind} örneği #{r.index + 1}: beklenen {STATUS_TR.get(r.expect, r.expect)}, "
                       f"sonuç {got} — {detail}")
    return out


class Rules:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- öz-test kayıtları --------------------------------------------------------------------------
    def _store(self, rule: dict[str, Any], report: RuleTestReport, trigger: str) -> None:
        def_hash = rule_hashes(rule)[0]
        c = report.counts()
        with self.db.tx() as tx:
            tx.execute(
                "INSERT INTO rule_test_runs(rule_key, definition_hash, engine_version, verdict, reason, reason_tr,"
                " total, passed, failed, skipped, results_json, trigger, duration_ms, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (report.rule_key, def_hash, report.engine_version, report.verdict, report.reason, report.reason_tr,
                 c["total"], c["passed"], c["failed"], c["skipped"],
                 json.dumps([r.to_dict() for r in report.results], ensure_ascii=False), trigger, report.duration_ms,
                 now_iso()))
            tx.execute("UPDATE rule_versions SET reliability=? WHERE definition_hash=?"
                       " AND rule_id=(SELECT id FROM rules WHERE rule_key=?)",
                       (report.verdict, def_hash, report.rule_key))

    def _last_run(self, rule_key: str, definition_hash: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM rule_test_runs WHERE rule_key=? AND definition_hash=?"
                          " ORDER BY id DESC LIMIT 1",
                          (rule_key, definition_hash))
        if row:
            row["results"] = json.loads(row.pop("results_json"))
            row["current_engine"] = row["engine_version"] == ENGINE_VERSION
        return row

    # --- kapı ve önizleme ---------------------------------------------------------------------------
    def preview(self, doc: dict[str, Any]) -> dict[str, Any]:
        """Stratejideki etkin kuralların testleri (kaydedilmez). Etkinleştirmeden önce arayüzde gösterilir."""
        reports: list[dict[str, Any]] = []
        problems: list[str] = []
        counts = {"reliable": 0, "unreliable": 0, "untested": 0}
        for rule in doc["rules"]:
            if rule.get("enabled", True) is False:
                continue
            report = run_rule_tests(rule)
            counts[report.verdict] += 1
            problems += _problems(rule, report)
            reports.append({**report.to_dict(), "name": rule["name"], "verdict_tr": VERDICT_TR[report.verdict]})
        return {"engine_version": ENGINE_VERSION, "can_activate": not problems, "counts": counts,
                "problems": problems, "rules": reports}

    def gate(self, doc: dict[str, Any]) -> dict[str, Any]:
        result = self.preview(doc)
        if result["problems"]:
            raise SelfTestGateError(
                f"Kural testleri başarısız ({len(result['problems'])} örnek); sürüm etkinleştirilemez. "
                "Kuralı ya da testini yeni taslakta düzeltin.", result["problems"])
        return result

    def record_activation(self, doc: dict[str, Any]) -> None:
        for rule in doc["rules"]:
            if rule.get("enabled", True) is not False:
                self._store(rule, run_rule_tests(rule), "activation")

    def engine_upgrade(self) -> dict[str, Any]:
        """Aktif sürümlerdeki kuralların bu motor sürümüyle testi yoksa çalıştırır (motor değişince güvenilirlik
        yeniden belirlenir)."""
        rows = self.db.query(
            "SELECT DISTINCT r.rule_key, rv.definition_hash, rv.definition_json FROM strategy_versions sv"
            " JOIN strategy_rules sr ON sr.strategy_version_id = sv.id"
            " JOIN rule_versions rv ON rv.id = sr.rule_version_id"
            " JOIN rules r ON r.id = rv.rule_id WHERE sv.status = 'active'")
        ran = 0
        for row in rows:
            if self.db.one("SELECT 1 FROM rule_test_runs WHERE rule_key=? AND definition_hash=? AND engine_version=?",
                           (row["rule_key"], row["definition_hash"], ENGINE_VERSION)):
                continue
            rule = json.loads(row["definition_json"])
            self._store(rule, run_rule_tests(rule), "engine_upgrade")
            ran += 1
        if ran:
            self.svc.audit.record("rules.engine_upgrade",
                                  f"Kural motoru {ENGINE_VERSION}: {ran} kuralın testleri yeniden çalıştırıldı",
                                  actor_type="system", actor="sistem", entity_type="rules",
                                  entity_id=ENGINE_VERSION, details={"rules": ran})
            self.svc.bus.publish("rules.updated", {"engine_version": ENGINE_VERSION})
        return {"engine_version": ENGINE_VERSION, "rules_tested": ran}

    # --- kütüphane ----------------------------------------------------------------------------------
    def library(self) -> list[dict[str, Any]]:
        rows = self.svc.strategies.rules_library()
        for r in rows:
            definition = json.loads(r.pop("definition_json"))
            executable, phase = spec_executable(definition["detector"])
            r["executable"] = executable
            r["required_phase"] = phase
            r["automation"] = definition.get("automation", "allowed")
            run = self._last_run(r["rule_key"], r["definition_hash"])
            r["last_test"] = ({k: run[k] for k in ("verdict", "reason_tr", "total", "passed", "failed", "skipped",
                                                   "engine_version", "current_engine", "created_at")} if run else None)
            r["reliability_tr"] = VERDICT_TR.get(r["reliability"], r["reliability"])
        return rows

    def detail(self, rule_key: str) -> dict[str, Any]:
        rule = self.db.one("SELECT * FROM rules WHERE rule_key=?", (rule_key,))
        if rule is None:
            raise StrategyNotFound(f"Kural bulunamadı: {rule_key} "
                                   "(kurallar strateji etkinleştirilince kütüphaneye girer)")
        versions = self.db.query("SELECT * FROM rule_versions WHERE rule_id=? ORDER BY id DESC", (rule["id"],))
        for v in versions:
            v["definition"] = json.loads(v.pop("definition_json"))
            v["executable"], v["required_phase"] = spec_executable(v["definition"]["detector"])
            v["last_test"] = self._last_run(rule_key, v["definition_hash"])
            v["reliability_tr"] = VERDICT_TR.get(v["reliability"], v["reliability"])
            v["used_in"] = self.db.query(
                "SELECT s.key, s.name, sv.version, sv.status FROM strategy_rules sr"
                " JOIN strategy_versions sv ON sv.id = sr.strategy_version_id"
                " JOIN strategies s ON s.id = sv.strategy_id"
                " WHERE sr.rule_version_id=? ORDER BY s.name, sv.id", (v["id"],))
        return {"rule_key": rule_key, "created_at": rule["created_at"], "versions": versions}

    def drafts(self, rule_key: str) -> list[dict[str, Any]]:
        """Kuralı içeren taslak strateji sürümleri: kural kütüphanede yoksa (henüz etkinleştirilmemiş) arayüz
        kullanıcıyı bu stratejilere yönlendirir."""
        return self.db.query(
            "SELECT DISTINCT s.key, s.name, sv.version FROM strategy_versions sv"
            " JOIN strategies s ON s.id = sv.strategy_id, json_each(sv.document_json, '$.rules') r"
            " WHERE sv.status = 'draft' AND s.archived_at IS NULL AND json_extract(r.value, '$.id') = ?"
            " ORDER BY s.name COLLATE TR, sv.version", (rule_key,))

    def selftest_version(self, rule_key: str, rule_version_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT rv.definition_json FROM rule_versions rv JOIN rules r ON r.id = rv.rule_id"
                          " WHERE r.rule_key=? AND rv.id=?", (rule_key, rule_version_id))
        if row is None:
            raise StrategyNotFound("Kural sürümü bulunamadı")
        rule = json.loads(row["definition_json"])
        report = run_rule_tests(rule)
        self._store(rule, report, "manual")
        c = report.counts()
        self.svc.audit.record("rule.selftest",
                              f"Kural testleri çalıştırıldı: {rule_key} → {VERDICT_TR[report.verdict]}",
                              actor_type="user", actor="kullanici", entity_type="rule", entity_id=rule_key,
                              details={"rule_version_id": rule_version_id, "verdict": report.verdict, **c})
        self.svc.bus.publish("rules.updated", {"rule_key": rule_key})
        return {**report.to_dict(), "verdict_tr": VERDICT_TR[report.verdict]}

    # --- motor --------------------------------------------------------------------------------------
    def catalog(self) -> list[dict[str, Any]]:
        cases: dict[str, int] = {}
        for case in load_suite():
            cases[case["detector"]] = cases.get(case["detector"], 0) + 1
        ai_on = bool(self.svc.settings.get("rules.ai.enabled"))
        out = []
        for dtype, (desc, phase) in DETECTORS.items():
            impl = REGISTRY.get(dtype)
            model = PARAM_MODELS.get(dtype)
            out.append({
                "type": dtype, "description_tr": desc, "phase": phase,
                "executable": dtype == "composite" or (impl is not None and phase <= 3),
                "network": bool(impl and impl.network),
                "params_schema": model.model_json_schema(by_alias=True) if model else None,
                "suite_cases": cases.get(dtype, 0),
                # Kod hazır ama ayardan kapalı: bu kurallar Atlandı döner; arayüz "çalışıyor" göstermez.
                "disabled_tr": ("AI değerlendirmesi Ayarlar'da kapalı; bu dedektörü kullanan kurallar ATLANDI döner."
                                if dtype == "ai_judgement" and not ai_on else None),
            })
        return out

    def engine(self, *, refresh: bool = False) -> dict[str, Any]:
        suite = suite_result(refresh=refresh)
        return {"engine_version": ENGINE_VERSION, "suite": suite, "detectors": self.catalog(),
                "fixtures": fixtures.catalog()}
