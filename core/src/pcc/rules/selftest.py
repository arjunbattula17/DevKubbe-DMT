# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Öz-testler.

1) Kural testleri: strateji belgesindeki GOOD/BAD/EDGE örnekleri çalıştırılır ve kuralın güvenilirliği belirlenir.
   reliable   (güvenilir)   : çalıştırılan tüm testler geçti; en az bir GOOD ve bir BAD örneği var
   unreliable (güvenilmez)  : test yok, eksik tür ya da başarısız test (başarısız test etkinleştirmeyi engeller)
   untested   (doğrulanamadı): dedektör henüz çalışmıyor (sonraki faz), AI/insan kontrolü ya da yalnız canlı test
2) Motor paketi (suite): her dedektör için PCC ile gelen örnekler. Açılışta motorun sağlam paketlendiğini doğrular.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from pcc.rules import fixtures, sitedata
from pcc.rules.engine import evaluate_rule, run_spec, spec_executable
from pcc.rules.fetch import StubFetcher
from pcc.rules.model import DEFAULT_PAGE_URL, ENGINE_VERSION, TEST_NOW, Context, HttpInfo, Outcome
from pcc.rules.page import Page
from pcc.strategy.pagetypes import DEFAULT_SLOTS

SUITE_DIR = Path(__file__).parent / "suite"
_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _contains_type(spec: dict[str, Any], dtype: str) -> bool:
    if spec.get("type") == dtype:
        return True
    params = spec.get("params") or {}
    return any(_contains_type(c, dtype) for c in (params.get("all") or []) + (params.get("any") or [])
               if isinstance(c, dict))


def _now(value: str | None) -> datetime:
    if not value:
        return TEST_NOW
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def case_context(case: dict[str, Any], *, ai: Any = None, network: bool = True) -> tuple[Page, Context]:
    """Test/suite örneği için sayfa ve bağlam (ağ yalnızca taklit; saat sabit)."""
    page_url = case.get("page_url") or DEFAULT_PAGE_URL
    html = case.get("html") if case.get("html") is not None else fixtures.load(case["fixture"])
    if case.get("bom"):
        html = chr(0xFEFF) + html  # BOM'lu dosya (ör. bir sitenin 177 BOM'lu markdown'ından üretilen sayfa)
    overrides = case.get("slots") or {}
    http = case.get("http")
    ctx = Context(
        page_url=page_url,
        project_hosts=frozenset(case.get("project_hosts") or []),
        slots={**DEFAULT_SLOTS, **overrides},
        slot_overrides=frozenset(overrides),
        now=_now(case.get("now")),
        fetcher=StubFetcher(case.get("mocks")) if network else None,
        http=_http_info(http, page_url) if http else None,
        manual_verdicts=case.get("manual") or {},
        ai=ai,
    )
    sitedata.from_case(case.get("site")).apply(ctx)
    return Page(html, page_url), ctx


def _http_info(http: dict[str, Any], page_url: str) -> HttpInfo:
    """Örnekteki 'http': {status, final_url, headers, redirects: [[301, adres]], header_scope: [ad, …]}.
    header_scope verilirse yalnız o başlıklar biliniyor sayılır (tarayıcı kaydı gibi)."""
    scope = http.get("header_scope")
    return HttpInfo(int(http.get("status", 200)), http.get("final_url") or page_url,
                    {str(k).lower(): str(v) for k, v in (http.get("headers") or {}).items()},
                    tuple((int(c), str(u)) for c, u in (http.get("redirects") or [])),
                    frozenset(str(h).lower() for h in scope) if scope is not None else None)


def _evidence_mismatch(outcome: Outcome, expected: dict[str, Any]) -> list[str]:
    return [f"{k}: beklenen {v!r}, ölçülen {outcome.measured.get(k)!r}" for k, v in (expected or {}).items()
            if outcome.measured.get(k) != v]


@dataclass(slots=True)
class TestResult:
    index: int
    kind: str
    expect: str
    got: str | None
    ok: bool | None          # None → çalıştırılmadı
    message: str
    note: str | None = None
    mismatch: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"index": self.index, "kind": self.kind, "expect": self.expect, "got": self.got, "ok": self.ok,
                "message": self.message, "note": self.note, "mismatch": self.mismatch}


@dataclass(slots=True)
class RuleTestReport:
    rule_key: str
    verdict: str             # reliable | unreliable | untested
    reason: str
    reason_tr: str
    results: list[TestResult]
    duration_ms: int
    engine_version: str = ENGINE_VERSION

    @property
    def blocking(self) -> bool:
        return any(r.ok is False for r in self.results)

    def counts(self) -> dict[str, int]:
        return {"total": len(self.results), "passed": sum(1 for r in self.results if r.ok is True),
                "failed": sum(1 for r in self.results if r.ok is False),
                "skipped": sum(1 for r in self.results if r.ok is None)}

    def to_dict(self) -> dict[str, Any]:
        return {"rule_key": self.rule_key, "verdict": self.verdict, "reason": self.reason, "reason_tr": self.reason_tr,
                "blocking": self.blocking, **self.counts(), "duration_ms": self.duration_ms,
                "engine_version": self.engine_version, "results": [r.to_dict() for r in self.results]}


def run_rule_tests(rule: dict[str, Any]) -> RuleTestReport:
    start = time.perf_counter()
    key = rule.get("id", "?")
    tests = rule.get("tests") or []
    spec = rule["detector"]

    def report(verdict: str, reason: str, reason_tr: str, results: list[TestResult]) -> RuleTestReport:
        return RuleTestReport(key, verdict, reason, reason_tr, results, int((time.perf_counter() - start) * 1000))

    def not_run(note: str) -> list[TestResult]:
        return [TestResult(i, t["kind"], t["expect"], None, None, note) for i, t in enumerate(tests)]

    if _contains_type(spec, "ai_judgement"):
        return report("untested", "ai_calibration", "AI değerlendirmesi deterministik değildir; kalibrasyonla "
                      "doğrulanır, otomatik testle değil", not_run("AI değerlendirmesi testte çalıştırılmaz"))
    if _contains_type(spec, "manual"):
        return report("untested", "manual", "İnsan kontrolü gerektiren kural", not_run("İnsan kontrolü"))
    executable, _phase = spec_executable(spec)
    if not executable:
        return report("untested", "phase_pending", "Dedektör bu sürümde çalışmıyor; testleri çalıştırılamaz",
                      not_run("Dedektör bu sürümde kapalı"))

    results: list[TestResult] = []
    for i, t in enumerate(tests):
        if t.get("url") and t.get("html") is None and not t.get("fixture"):
            results.append(TestResult(i, t["kind"], t["expect"], None, None,
                                      "Canlı test; otomatik testte çalıştırılmaz",
                                      t.get("note")))
            continue
        page, ctx = case_context(t)
        r = evaluate_rule(rule, page, ctx)
        mismatch = _evidence_mismatch(r.outcome, t.get("evidence") or {})
        ok = r.status == t["expect"] and not mismatch
        results.append(TestResult(i, t["kind"], t["expect"], r.status, ok, r.outcome.message, t.get("note"), mismatch))

    failed = [r for r in results if r.ok is False]
    ran = [r for r in results if r.ok is not None]
    kinds = {r.kind for r in ran}
    if failed:
        return report("unreliable", "tests_failed", f"{len(failed)}/{len(results)} test başarısız", results)
    if not tests:
        return report("unreliable", "no_tests", "Test örneği yok (en az bir GOOD ve bir BAD örneği gerekli)", results)
    if not ran:
        return report("untested", "live_only", "Yalnızca canlı test var; otomatik doğrulama yapılamadı", results)
    if not {"GOOD", "BAD"} <= kinds:
        need = " ve ".join(k for k in ("GOOD", "BAD") if k not in kinds)
        return report("unreliable", "missing_kinds", f"{need} örneği eksik (en az bir GOOD ve bir BAD gerekli)",
                      results)
    return report("reliable", "ok", f"{len(ran)} testin tümü geçti", results)


# --- motor paketi (suite) ---------------------------------------------------------------------------
class _FakeAi:
    """Paket örneklerinde ağsız AI taklidi."""

    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec

    def judge(self, page: Page, params: Any, ctx: Context) -> Outcome:
        return Outcome(self.spec.get("verdict", "PASS"), f"AI (taklit): {self.spec.get('reason', '')}",
                       {"verdict": self.spec.get("verdict", "PASS")}, reason="ai")


def load_suite() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for f in sorted(SUITE_DIR.glob("*.yaml")):
        data = yaml.load(f.read_text(encoding="utf-8"), Loader=_SAFE_LOADER)  # noqa: S506 — güvenli yükleyici
        for i, case in enumerate(data.get("cases") or []):
            cases.append({**case, "detector": data["detector"], "file": f.name, "index": i})
    return cases


def run_case(case: dict[str, Any]) -> tuple[bool, Outcome, list[str]]:
    ai = _FakeAi(case["ai"]) if case.get("ai") else None
    page, ctx = case_context(case, ai=ai, network=case.get("network", True))
    ctx.rule_key = case.get("rule_key", "TEST-001")
    spec = {"type": case["detector"], "params": case.get("params") or {}}
    if case.get("on_fail"):
        spec["on_fail"] = case["on_fail"]
    out = run_spec(spec, page, ctx)
    problems = []
    if out.status != case["expect"]:
        problems.append(f"durum: beklenen {case['expect']}, sonuç {out.status} ({out.message})")
    if case.get("reason") and out.reason != case["reason"]:
        problems.append(f"neden: beklenen {case['reason']}, sonuç {out.reason}")
    if "severity" in case and out.severity != case["severity"]:
        problems.append(f"önem: beklenen {case['severity']}, sonuç {out.severity}")
    problems +=_evidence_mismatch(out, case.get("measured") or {})
    return not problems, out, problems


def run_suite() -> dict[str, Any]:
    start = time.perf_counter()
    cases = load_suite()
    failures = []
    per_detector: dict[str, dict[str, Any]] = {}
    for case in cases:
        ok, _, problems = run_case(case)
        d = per_detector.setdefault(case["detector"], {"cases": 0, "passed": 0, "tags": set()})
        d["cases"] += 1
        d["passed"] += int(ok)
        d["tags"].update(case.get("tags") or [])
        if not ok:
            failures.append({"detector": case["detector"], "name": case.get("name"), "problems": problems})
    return {
        "engine_version": ENGINE_VERSION, "total": len(cases), "passed": len(cases) - len(failures),
        "failed": len(failures), "failures": failures, "duration_ms": int((time.perf_counter() - start) * 1000),
        "detectors": {k: {**v, "tags": sorted(v["tags"])} for k, v in sorted(per_detector.items())},
    }


_SUITE_RESULT: dict[str, Any] | None = None


def suite_result(refresh: bool = False) -> dict[str, Any]:
    """Motor paketinin sonucu (süreç başına bir kez çalışır; ~0,5 sn)."""
    global _SUITE_RESULT
    if _SUITE_RESULT is None or refresh:
        _SUITE_RESULT = run_suite()
    return _SUITE_RESULT
