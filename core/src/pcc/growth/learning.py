# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80: deney sonuçlarından öğrenme.

Her (proje, eylem) için başarı olasılığı: kazanan deney sayısı + genel deneyimden (tüm projelerin aynı eylemi) gelen
önsel. Az deneyde genel deneyim, çok deneyde projenin kendi sonucu ağır basar. "Karışık" sonuç düşük ağırlıkla,
"yetersiz veri" hiç sayılmaz (ölçülemeyen deney ders sayılmaz — kural 6). Zarar oranı yüksek eylem o projede otomatik
pilottan çıkar; elle denenebilir.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pcc.growth import model

if TYPE_CHECKING:
    from pcc.db.database import Database

_COUNTED = ("kazandi", "notr", "zararli", "karisik")


def _rows(db: Database, action: str, project_id: int | None) -> list[dict[str, Any]]:
    marks = ",".join("?" * len(_COUNTED))
    where = f"action=? AND verdict IN ({marks}) AND coalesce(learning_weight, 1) > 0"
    params: list[Any] = [action, *_COUNTED]
    if project_id is not None:
        where += " AND project_id=?"
        params.append(project_id)
    return db.query(f"SELECT verdict, coalesce(learning_weight, 1) AS w, measure_json FROM growth_experiments"  # noqa: S608
                    f" WHERE {where}", tuple(params))


def _tally(rows: list[dict[str, Any]]) -> dict[str, float]:
    n = wins = harms = 0.0
    for r in rows:
        w = float(r["w"])
        n += w
        if r["verdict"] == "kazandi":
            wins += w
        elif r["verdict"] == "zararli":
            harms += w
    return {"n": n, "wins": wins, "harms": harms}


def win_prob(db: Database, project_id: int, action: str) -> float:
    """Bu projede bu eylemin kazandırma olasılığı (0–1)."""
    glob = _tally(_rows(db, action, None))
    prior = (glob["wins"] + model.DEFAULT_WIN_PROB) / (glob["n"] + 1.0)
    own = _tally(_rows(db, action, project_id))
    return (own["wins"] + model.PRIOR_STRENGTH * prior) / (own["n"] + model.PRIOR_STRENGTH)


def gain_ratio(db: Database, project_id: int, action: str) -> float:
    """Beklenen ek tıkın gerçekleşme oranı (ölçülen / beklenen), önselle küçültülmüş. Tahmini tutmayan eylemin
    beklenen kazancı ve puanı zamanla aşağı çekilir."""
    import json

    obs: list[float] = []
    for r in db.query("SELECT expected_clicks, measure_json FROM growth_experiments WHERE project_id=? AND action=?"
                      " AND verdict IN ('kazandi', 'notr', 'zararli') AND coalesce(learning_weight, 1) > 0"
                      " AND expected_clicks > 0", (project_id, action)):
        point = model.decisive_point(json.loads(r["measure_json"] or "[]"))
        if point is not None and point.get("extra_clicks") is not None:
            ratio = float(point["extra_clicks"]) / float(r["expected_clicks"])
            obs.append(max(-1.0, min(model.GAIN_RATIO_MAX, ratio)))
    prior = model.GAIN_RATIO_PRIOR.get(action, 1.0)
    value = (sum(obs) + model.PRIOR_STRENGTH * prior) / (len(obs) + model.PRIOR_STRENGTH)
    return round(max(model.GAIN_RATIO_MIN, min(model.GAIN_RATIO_MAX, value)), 3)


def blocked_for_autopilot(db: Database, project_id: int, action: str) -> bool:
    own = _tally(_rows(db, action, project_id))
    return own["n"] >= model.AUTOPILOT_BLOCK_MIN_RUNS and own["harms"] / own["n"] >= model.AUTOPILOT_BLOCK_HARM_RATE


def summary(db: Database, project_id: int | None) -> list[dict[str, Any]]:
    """Eylem başına sonuç tablosu ("Öğrenilenler"). Ortalama ek tık yalnız kararı verilmiş deneylerden; hiç yoksa
    None."""
    import json

    out = []
    for action in model.ACTIONS:
        params: list[Any] = [action]
        where = "action=? AND verdict IS NOT NULL"
        if project_id is not None:
            where += " AND project_id=?"
            params.append(project_id)
        rows = db.query(f"SELECT verdict, measure_json FROM growth_experiments WHERE {where}",  # noqa: S608
                        tuple(params))
        counts = {v: 0 for v in model.VERDICTS}
        extras: list[float] = []
        for r in rows:
            counts[r["verdict"]] += 1
            if r["verdict"] in ("kazandi", "notr", "zararli"):
                # Kararı veren noktanın ek tıkı (izlemedeki 56./90. gün noktaları ya da "yetersiz" ara nokta değil).
                point = model.decisive_point(json.loads(r["measure_json"] or "[]"))
                if point is not None and point.get("extra_clicks") is not None:
                    extras.append(float(point["extra_clicks"]))
        decided = counts["kazandi"] + counts["notr"] + counts["zararli"]
        out.append({
            "action": action, "counts": counts, "decided": decided,
            "win_rate": round(counts["kazandi"] / decided, 3) if decided else None,
            "harm_rate": round(counts["zararli"] / decided, 3) if decided else None,
            "avg_extra_clicks": round(sum(extras) / len(extras), 1) if extras else None,
            "win_prob": round(win_prob(db, project_id, action), 3) if project_id is not None else None,
            "gain_ratio": gain_ratio(db, project_id, action) if project_id is not None else None,
            "autopilot_blocked": blocked_for_autopilot(db, project_id, action) if project_id is not None else False,
        })
    return out
