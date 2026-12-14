# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kural motoru: bir kuralın dedektörünü sayfa üzerinde çalıştırır.

- composite: 'all' (VE) ve 'any' (VEYA) iç içe çalışır; UYGULANAMAZ alt sonuçlar birleşime katılmaz.
    all  → KALDI > HATA > ATLANDI > UYARI > GEÇTİ   (bir koşul bile kaldıysa kural kalır; bilinmeyen varsa geçmez)
    any  → GEÇTİ > UYARI > HATA > ATLANDI > KALDI   (bir koşul geçtiyse kural geçer)
- on_fail: WARN → o dedektörün KALDI sonucu UYARI sayılır.
- Hiçbir hata motoru durdurmaz: parametre, seçici, zaman aşımı ve beklenmedik hatalar HATA sonucu olur.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, replace
from typing import Any

from pcc.i18n import error_message, error_path
from pcc.rules.detectors import REGISTRY
from pcc.rules.model import ERROR, FAIL, NOT_APPLICABLE, PASS, SKIPPED, WARN, Context, Outcome
from pcc.rules.page import DetectorError, Page
from pcc.rules.params import ParamsInvalid, params_for
from pcc.strategy.schema import DETECTORS

log = logging.getLogger("pcc.rules")

_ALL_ORDER = (FAIL, ERROR, SKIPPED, WARN, PASS)
_ANY_ORDER = (PASS, WARN, ERROR, SKIPPED, FAIL)
MAX_COMPOSITE_DEPTH = 6


def combine(statuses: list[str], mode: str) -> str:
    present = [s for s in statuses if s != NOT_APPLICABLE]
    if not present:
        return NOT_APPLICABLE
    for status in _ALL_ORDER if mode == "all" else _ANY_ORDER:
        if status in present:
            return status
    return present[0]


def spec_executable(spec: dict[str, Any]) -> tuple[bool, int]:
    """(tamamen çalışabilir mi, gereken en yüksek faz) — composite alt dedektörleri dahil."""
    dtype = spec.get("type", "")
    if dtype == "composite":
        params = spec.get("params") or {}
        children = (params.get("all") or []) + (params.get("any") or [])
        results = [spec_executable(c) for c in children]
        return all(r[0] for r in results), max((r[1] for r in results), default=3)
    phase = DETECTORS.get(dtype, ("", 99))[1]
    return dtype in REGISTRY and phase <= 3, phase


def _params_error(exc: ParamsInvalid) -> str:
    first = exc.errors[0] if exc.errors else {}
    return f"{error_path(tuple(first.get('loc', ())), root='params')}: {error_message(first)}"


def run_spec(spec: dict[str, Any], page: Page, ctx: Context, depth: int = 0) -> Outcome:
    dtype = spec.get("type", "")
    try:
        if dtype == "composite":
            out = _composite(spec, page, ctx, depth)
        else:
            impl = REGISTRY.get(dtype)
            if impl is None:
                return Outcome(SKIPPED, "Bu dedektör bu sürümde çalışmıyor", reason="phase_pending")
            out = impl.run(page, params_for(dtype, spec.get("params") or {}), ctx)
    except ParamsInvalid as exc:
        return Outcome(ERROR, f"Parametre hatası — {_params_error(exc)}", reason="bad_params")
    except DetectorError as exc:
        return Outcome(ERROR, str(exc), reason=exc.reason)
    except TimeoutError:
        return Outcome(ERROR, "Dedektör zaman aşımına uğradı", reason="timeout")
    except Exception as exc:
        log.exception("Dedektör beklenmedik hata verdi: %s", dtype)
        return Outcome(ERROR, f"Dedektör beklenmedik bir hata verdi ({type(exc).__name__})", reason="crash")
    if spec.get("on_fail") == WARN and out.status == FAIL:
        out = replace(out, status=WARN)
    return out


def _composite(spec: dict[str, Any], page: Page, ctx: Context, depth: int) -> Outcome:
    if depth >= MAX_COMPOSITE_DEPTH:
        raise DetectorError("composite dedektörü çok derin iç içe", "too_deep")
    p = params_for("composite", spec.get("params") or {})
    mode, children = ("all", p.all) if p.all else ("any", p.any or [])
    outs = tuple(run_spec(c, page, ctx, depth + 1) for c in children)
    status = combine([o.status for o in outs], mode)
    if status == NOT_APPLICABLE:
        message = "Koşullar bu sayfaya uygulanamaz"
    elif mode == "all" and status == PASS:
        message = "Tüm koşullar sağlandı: " + "; ".join(o.message for o in outs if o.status == PASS)
    elif mode == "any" and status == FAIL:
        message = "Koşulların hiçbiri sağlanmadı: " + "; ".join(o.message for o in outs)
    elif mode == "any" and status in (PASS, WARN):
        message = next(o.message for o in outs if o.status == status)
    else:
        message = "; ".join(o.message for o in outs if o.status == status)
    return Outcome(status, message, children=outs)


@dataclass(frozen=True, slots=True)
class RuleResult:
    rule_id: str
    status: str
    outcome: Outcome
    duration_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {"rule": self.rule_id, "duration_ms": round(self.duration_ms, 2), **self.outcome.to_dict()}


def evaluate_rule(rule: dict[str, Any], page: Page, ctx: Context) -> RuleResult:
    start = time.perf_counter()
    ctx.rule_key = rule.get("id")
    if rule.get("enabled", True) is False:
        out = Outcome(SKIPPED, "Kural devre dışı", reason="disabled")
    else:
        out = run_spec(rule["detector"], page, ctx)
    return RuleResult(rule.get("id", "?"), out.status, out, (time.perf_counter() - start) * 1000)


def evaluate_rules(rules: list[dict[str, Any]], page: Page, ctx: Context) -> list[RuleResult]:
    return [evaluate_rule(r, page, ctx) for r in rules]
