# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Özel dedektörler: insan kontrolü, repo betiği (Faz 14), AI değerlendirmesi (yerel Ollama, varsayılan kapalı) ve
Search Console sayfa metriği eşiği."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from pcc.rules.detectors import detector
from pcc.rules.model import FAIL, NOT_APPLICABLE, PASS, SKIPPED, Context, GscMetrics, Outcome
from pcc.rules.page import Page
from pcc.rules.params import AiJudgementParams, GscMetricThresholdParams, ManualParams, ProjectScriptParams
from pcc.rules.urls import normalize

_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


def duration(value: str) -> timedelta:
    return timedelta(**{_UNITS[value[-1]]: int(value[:-1])})


@detector("manual")
def manual(page: Page, p: ManualParams, ctx: Context) -> Outcome:
    question = p.question or "Bu kural insan kontrolü gerektirir"
    verdict = ctx.manual_verdicts.get(ctx.rule_key or "")
    if not verdict:
        return Outcome(SKIPPED, f"İnsan kontrolü bekleniyor: {question}", reason="manual_pending")
    at = datetime.fromisoformat(str(verdict["at"])).astimezone(UTC)
    if at + duration(p.max_age) < ctx.now:
        return Outcome(SKIPPED, f"İnsan kontrolünün süresi doldu ({at.date().isoformat()}); yeniden kontrol gerekli",
                       reason="manual_expired")
    status = PASS if verdict.get("verdict") == PASS else FAIL
    who = verdict.get("by") or "kullanıcı"
    note = f" — {verdict['note']}" if verdict.get("note") else ""
    return Outcome(status, f"İnsan kontrolü ({who}, {at.date().isoformat()}){note}",
                   {"verdict": status, "at": at.isoformat()})


@detector("project_script")
def project_script(page: Page, p: ProjectScriptParams, ctx: Context) -> Outcome:
    # Repo betikleri yalnızca izole klonda, hash onayı ve zaman sınırıyla çalışabilir; klonlama bu sürümde kapalı.
    return Outcome(SKIPPED, f"Repo betiği kontrolleri bu sürümde kapalı (izole proje klonu gerekir): {p.path}",
                   reason="phase_pending")


@detector("ai_judgement", needs_network=True)
def ai_judgement(page: Page, p: AiJudgementParams, ctx: Context) -> Outcome:
    if ctx.ai is None:
        return Outcome(SKIPPED, "AI değerlendirmesi kapalı (Ayarlar → Kural motoru)", reason="ai_disabled")
    return ctx.ai.judge(page, p, ctx)


# --- Search Console eşiği ----------------------------------------------------------------------------
GSC_STALE_DAYS = 10          # son veri günü bundan eskiyse veri bayat sayılır (GSC normalde 2-3 gün geriden gelir)
_GSC_LABELS = {"clicks": "Tıklama", "impressions": "Gösterim", "ctr": "Tıklama oranı (CTR)",
               "position": "Ortalama konum"}


def _gsc_number(metric: str, value: float) -> str:
    if metric == "ctr":
        return "%" + f"{value * 100:.1f}".replace(".", ",")
    if metric == "position":
        return f"{value:.1f}".replace(".", ",")
    return f"{round(value):,}".replace(",", ".")


@detector("gsc_metric_threshold")
def gsc_metric_threshold(page: Page, p: GscMetricThresholdParams, ctx: Context) -> Outcome:
    gsc = ctx.gsc
    if gsc is None:
        return Outcome(SKIPPED, "Search Console verisi yok (projeye mülk bağlanmamış ya da veri henüz çekilmedi)",
                       reason="gsc_unavailable")
    last, first = date.fromisoformat(gsc.last_date), date.fromisoformat(gsc.first_date)
    lag = (ctx.now.date() - last).days
    if lag > GSC_STALE_DAYS:
        return Outcome(SKIPPED, f"Search Console verisi eski: son veri günü {gsc.last_date} ({lag} gün önce)",
                       {"last_date": gsc.last_date}, reason="gsc_stale")
    window = gsc.windows.get(p.days)
    if window is None:
        return Outcome(SKIPPED, f"Search Console'un {p.days} günlük dönemi yüklenmedi", reason="gsc_window_missing")
    if (last - first).days + 1 < p.days:
        return Outcome(SKIPPED, f"Search Console geçmişi {p.days} günden kısa ({gsc.first_date} – {gsc.last_date})",
                       {"first_date": gsc.first_date, "last_date": gsc.last_date}, reason="gsc_short_history")
    key = normalize(ctx.http.final_url if ctx.http else page.url)
    m = window.pages.get(key) or GscMetrics(0, 0, None)     # dönemde listede yoksa gösterim almamış
    period = f"son {p.days} gün: {window.start} – {window.end}"
    label = _GSC_LABELS[p.metric]
    measured: dict[str, Any] = {"metric": p.metric, "clicks": m.clicks, "impressions": m.impressions,
                                "days": p.days, "start": window.start, "end": window.end}
    evidence = ({"property": gsc.property, "page": key, "start": window.start, "end": window.end},)
    if m.impressions < p.min_impressions:
        return Outcome(NOT_APPLICABLE, f"Gösterim {_gsc_number('impressions', m.impressions)}; değerlendirme için "
                                       f"en az {_gsc_number('impressions', p.min_impressions)} gerekli ({period})",
                       measured, evidence,
                       reason="few_impressions")
    value = {"clicks": m.clicks, "impressions": m.impressions, "ctr": m.ctr, "position": m.position}[p.metric]
    if value is None:
        return Outcome(NOT_APPLICABLE, f"Sayfa dönemde gösterim almadı; {label[0].lower() + label[1:]} hesaplanamaz "
                                       f"({period})",
                       measured, evidence, reason="no_impressions")
    measured["value"] = round(value, 4) if isinstance(value, float) else value
    text = f"{label} {_gsc_number(p.metric, value)}"
    if p.min is not None and value < p.min:
        return Outcome(FAIL, f"{text} (en az {_gsc_number(p.metric, p.min)}; {period})", measured, evidence,
                       reason="below_min")
    if p.max is not None and value > p.max:
        return Outcome(FAIL, f"{text} (en fazla {_gsc_number(p.metric, p.max)}; {period})", measured, evidence,
                       reason="above_max")
    bounds = " – ".join(_gsc_number(p.metric, b) for b in (p.min, p.max) if b is not None)
    side = "aralıkta" if p.min is not None and p.max is not None else ("en az" if p.min is not None else "en fazla")
    limit = f"{bounds} {side}" if side == "aralıkta" else f"{side} {bounds}"
    return Outcome(PASS, f"{text} — sınır içinde ({limit}; {period})", measured, evidence)
