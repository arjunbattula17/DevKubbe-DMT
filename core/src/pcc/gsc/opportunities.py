# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Fırsat motoru: yüksek gösterim+düşük CTR, pozisyon 4-10/11-20, trafik/sıralama düşüşü, yeni/kaybolan
sorgu, yamyamlaşma, indeks anomalisi. Çıktılar `gsc_opportunities` tablosuna yazılır (fingerprint ile
tekilleştirilir — aynı fırsat tekrar tekrar oluşmaz, yalnızca `last_seen_at` güncellenir).

Minimum veri eşikleri altındaki sinyaller görmezden gelinir (az veriyle sahte fırsat üretilmez)."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc.gsc import compare
from pcc.i18n import tr_dec
from pcc.rules.urls import normalize
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.db.database import Database

MIN_IMPRESSIONS = 20          # low_ctr / pozisyon fırsatları için
MIN_IMPRESSIONS_NEW_LOST = 10
MIN_IMPRESSIONS_DROP = 20
MIN_CLICKS_DROP = 5           # 1 tık → 0 tık "%100 düşüş" değildir, gürültüdür
DROP_RATIO = 0.3              # trafik/sıralama düşüşü eşiği
RANK_DROP_POSITIONS = 3.0     # ortalama pozisyonun en az bu kadar kötüleşmesi
CANNIBAL_MIN_PAGE_IMPRESSIONS = 5

# Organik pozisyon başına kabaca beklenen CTR (sektör ortalaması, kaba sezgisel eğri).
BENCHMARK_CTR = {1: 0.28, 2: 0.15, 3: 0.11, 4: 0.08, 5: 0.07, 6: 0.05, 7: 0.04, 8: 0.03, 9: 0.03, 10: 0.02}
LOW_CTR_RATIO = 0.5
LOW_CTR_MAX_POSITION = 10.5   # eğri ilk sayfa için; 30. sıradaki sorguda tık almamak beklenen durumdur


def benchmark_ctr(position: float) -> float:
    bucket = max(1, min(10, round(position)))
    return BENCHMARK_CTR.get(bucket, 0.01)


def _fingerprint(project_id: int, property_: str, kind: str, key: str) -> str:
    return hashlib.sha256(f"{project_id}|{property_}|{kind}|{key}".encode()).hexdigest()


def _severity_by_impressions(impressions: int) -> str:
    if impressions >= 500:
        return "high"
    if impressions >= 100:
        return "medium"
    return "low"


def _upsert(c, project_id: int, property_: str, kind: str, key: str, severity: str, title_tr: str,
           detail: dict[str, Any], metrics: dict[str, Any], now: str) -> str:
    fp = _fingerprint(project_id, property_, kind, key)
    detail_json = json.dumps(detail, ensure_ascii=False)
    metrics_json = json.dumps(metrics, ensure_ascii=False)
    row = c.execute("SELECT id, status FROM gsc_opportunities WHERE fingerprint=?", (fp,)).fetchone()
    if row:
        # Kullanıcının "yok say" kararı her senkronda geri açılmaz; çözülen fırsat sinyal dönünce yeniden açılır.
        status = "ignored" if row["status"] == "ignored" else "open"
        c.execute(
            "UPDATE gsc_opportunities SET severity=?, title_tr=?, detail_json=?, metrics_json=?,"
            " status=?, resolved_at=CASE WHEN ?='open' THEN NULL ELSE resolved_at END, last_seen_at=?, updated_at=?"
            " WHERE id=?",
            (severity, title_tr, detail_json, metrics_json, status, status, now, now, row["id"]),
        )
    else:
        c.execute(
            "INSERT INTO gsc_opportunities(project_id, property, kind, fingerprint, severity, title_tr,"
            " detail_json, metrics_json, status, opened_at, last_seen_at, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?)",
            (project_id, property_, kind, fp, severity, title_tr, detail_json, metrics_json, now, now, now, now),
        )
    return fp


def data_end(db: Database, project_id: int, property_: str, end_date: str) -> str | None:
    """Pencerenin (hariç) bitişi: Search Console verisi 2-3 gün geriden gelir; pencere bugüne değil son veri
    gününe dayanır. Yoksa son günleri boş "bu hafta" dolu "geçen hafta"yla karşılaşır ve her sorgu düşmüş görünür."""
    last = db.scalar("SELECT max(d) FROM (SELECT max(date) AS d FROM gsc_query_daily WHERE project_id=? AND"
                     " property=? UNION ALL SELECT max(date) FROM gsc_page_daily WHERE project_id=? AND property=?)",
                     (project_id, property_, project_id, property_))
    if not last:
        return None
    return min(end_date, (date.fromisoformat(last) + timedelta(days=1)).isoformat())


def detect(db: Database, project_id: int, property_: str, *, end_date: str, days: int = 7) -> dict[str, int]:
    """Son veri gününe kadarki `days` günü önceki `days` günle karşılaştırarak fırsatları tespit eder ve kaydeder.
    Bu çalıştırmada artık görülmeyen açık fırsat "çözüldü"ye alınır (silinmez; sinyal dönerse yeniden açılır)."""
    counts = {k: 0 for k in ("low_ctr", "position_4_10", "position_11_20", "traffic_drop", "rank_drop",
                              "new_query", "lost_query", "cannibalization", "index_anomaly")}
    end = data_end(db, project_id, property_, end_date)
    if end is None:
        return counts
    cur_start, cur_end = compare.period_range(end, days)
    prev_start, prev_end = compare.period_range(cur_start, days)

    cur_queries = compare.query_totals(db, project_id, property_, cur_start, cur_end)
    prev_queries = compare.query_totals(db, project_id, property_, prev_start, prev_end)

    now = now_iso()
    seen: set[str] = set()
    with db.tx() as c:
        def up(*args: Any) -> None:
            seen.add(_upsert(c, *args))

        for query, m in cur_queries.items():
            impressions = m["impressions"]
            if impressions < MIN_IMPRESSIONS:
                continue
            clicks, position = m["clicks"], m["position"]
            ctr = clicks / impressions if impressions else 0.0
            if position < LOW_CTR_MAX_POSITION and ctr < LOW_CTR_RATIO * benchmark_ctr(position):
                up(project_id, property_, "low_ctr", query, _severity_by_impressions(impressions),
                        f"'{query}' sorgusu yüksek gösterim alıyor ama CTR düşük",
                        {"query": query}, {"clicks": clicks, "impressions": impressions, "ctr": ctr,
                                           "position": position, "benchmark_ctr": benchmark_ctr(position)}, now)
                counts["low_ctr"] += 1
            if 4.0 <= position <= 10.0:
                up(project_id, property_, "position_4_10", query, _severity_by_impressions(impressions),
                        f"'{query}' sorgusu pozisyon 4-10 aralığında, güçlendirilebilir",
                        {"query": query}, {"clicks": clicks, "impressions": impressions, "position": position}, now)
                counts["position_4_10"] += 1
            elif 11.0 <= position <= 20.0:
                up(project_id, property_, "position_11_20", query, _severity_by_impressions(impressions),
                        f"'{query}' sorgusu pozisyon 11-20 aralığında, ilk sayfaya taşınabilir",
                        {"query": query}, {"clicks": clicks, "impressions": impressions, "position": position}, now)
                counts["position_11_20"] += 1

        for query, cur in cur_queries.items():
            prev = prev_queries.get(query)
            if prev is None or prev["impressions"] < MIN_IMPRESSIONS_DROP:
                continue
            if prev["clicks"] < MIN_CLICKS_DROP:
                continue
            drop = 1 - (cur["clicks"] / prev["clicks"])
            if drop >= DROP_RATIO:
                up(project_id, property_, "traffic_drop", query,
                        "high" if drop >= 0.5 else "medium",
                        f"'{query}' sorgusunda trafik düşüşü (%{drop * 100:.0f})",
                        {"query": query}, {"current_clicks": cur["clicks"], "previous_clicks": prev["clicks"],
                                           "drop_ratio": drop}, now)
                counts["traffic_drop"] += 1
            rank_delta = cur["position"] - prev["position"]
            if rank_delta >= RANK_DROP_POSITIONS and cur["impressions"] >= MIN_IMPRESSIONS_DROP:
                up(project_id, property_, "rank_drop", query,
                        "high" if rank_delta >= 6 else "medium",
                        f"'{query}' sorgusunda sıralama düşüşü"
                        f" ({tr_dec(prev['position'])} → {tr_dec(cur['position'])})",
                        {"query": query}, {"current_position": cur["position"],
                                           "previous_position": prev["position"], "delta": rank_delta}, now)
                counts["rank_drop"] += 1

        for query, cur in cur_queries.items():
            if query not in prev_queries and cur["impressions"] >= MIN_IMPRESSIONS_NEW_LOST:
                up(project_id, property_, "new_query", query, "info",
                        f"'{query}' yeni görünen bir sorgu", {"query": query},
                        {"clicks": cur["clicks"], "impressions": cur["impressions"]}, now)
                counts["new_query"] += 1
        for query, prev in prev_queries.items():
            if query not in cur_queries and prev["impressions"] >= MIN_IMPRESSIONS_NEW_LOST:
                up(project_id, property_, "lost_query", query, "low",
                        f"'{query}' sorgusu kayboldu", {"query": query},
                        {"previous_clicks": prev["clicks"], "previous_impressions": prev["impressions"]}, now)
                counts["lost_query"] += 1

        # Google bir yazının atlama bağlantılarını (#bölüm) ayrı adres olarak raporlar; aynı sayfadır.
        # Sayfa×sorgu verisi dönem olarak saklanır (senkron penceresi); eşleşme istenen bitişle aranır.
        pq_start, pq_end = compare.period_range(end_date, days)
        cannibal_rows = c.execute(
            "SELECT query, page, SUM(impressions) AS impressions FROM gsc_page_query"
            " WHERE project_id=? AND property=? AND period_start=? AND period_end=?"
            " GROUP BY query, page ORDER BY query",
            (project_id, property_, pq_start, pq_end),
        ).fetchall()
        merged: dict[str, dict[str, int]] = {}
        for r in cannibal_rows:
            page_imps = merged.setdefault(r["query"], {})
            page = normalize(r["page"])
            page_imps[page] = page_imps.get(page, 0) + r["impressions"]
        by_query: dict[str, list[dict[str, Any]]] = {}
        for query, page_imps in merged.items():
            for page, imps in page_imps.items():
                if imps >= CANNIBAL_MIN_PAGE_IMPRESSIONS:
                    by_query.setdefault(query, []).append({"page": page, "impressions": imps})
        for query, pages in by_query.items():
            if len(pages) >= 2:
                up(project_id, property_, "cannibalization", query, "medium",
                        f"'{query}' sorgusu birden fazla sayfa tarafından karşılanıyor",
                        {"query": query, "pages": pages}, {"page_count": len(pages)}, now)
                counts["cannibalization"] += 1

        # Alan adı mülkü www'lu ve www'suz adresi ayrı raporlar; biri diğerine yönlenir, aynı sayfadır.
        crawled = {_host_free(r["url"]) for r in c.execute("SELECT url FROM pages WHERE project_id=?", (project_id,))}
        gsc_pages = {normalize(r["page"]) for r in c.execute(
            "SELECT DISTINCT page FROM gsc_page_daily WHERE project_id=? AND property=? AND date>=? AND date<?",
            (project_id, property_, cur_start, cur_end))}
        for page in sorted(u for u in gsc_pages if _host_free(u) not in crawled):
            up(project_id, property_, "index_anomaly", page, "medium",
                    f"'{page}' GSC'de trafik alıyor ama DevKubbe'de taranmamış",
                    {"page": page}, {}, now)
            counts["index_anomaly"] += 1
        # Eski sürüm #bölüm adreslerini ayrı anomali açıyordu; sayfanın kendisi yukarıda değerlendirildi.
        # Silinmez, geri açılabilir biçimde "yok sayıldı"ya alınır.
        counts["index_anomaly_fragment_ignored"] = c.execute(
            "UPDATE gsc_opportunities SET status='ignored', updated_at=? WHERE project_id=? AND property=?"
            " AND kind='index_anomaly' AND status='open' AND json_extract(detail_json, '$.page') LIKE '%#%'",
            (now, project_id, property_),
        ).rowcount
        stale = [r["id"] for r in c.execute(
            "SELECT id, fingerprint FROM gsc_opportunities WHERE project_id=? AND property=? AND status='open'",
            (project_id, property_)) if r["fingerprint"] not in seen]
        c.executemany("UPDATE gsc_opportunities SET status='resolved', resolved_at=?, updated_at=? WHERE id=?",
                      [(now, now, i) for i in stale])
        counts["closed"] = len(stale)

    return counts


def _host_free(url: str) -> str:
    """Karşılaştırma anahtarı: normalize edilmiş adresin 'www.'suz alan adı + yol + sorgu kısmı."""
    p = urlsplit(normalize(url))
    host = p.netloc[4:] if p.netloc.startswith("www.") else p.netloc
    return host + (p.path or "/") + (f"?{p.query}" if p.query else "")
