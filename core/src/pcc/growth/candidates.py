# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80: Search Console fırsatlarını sayfa bazında deney adayına çevirir.

Sorgu fırsatları (gsc/opportunities.py) binlerce satırdır ve iş üretmez. Burada aynı sayfanın sorguları toplanır,
sayfa blog yazısının kaynak dosyasıyla eşlenir (kapsam: yalnız blog yazıları, kullanıcı kararı 2026-11-23) ve her
uygun eylem için beklenen ek tık (TAHMİN) × öğrenilmiş başarı olasılığı ile puanlanır. Az veriyle aday üretilmez.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.growth import guards, learning, measure, model, sourcefind
from pcc.timeutil import now_iso, utcnow

if TYPE_CHECKING:
    from pcc.db.database import Database


def latest_period(db: Database, project_id: int, property_: str) -> tuple[str, str] | None:
    row = db.one("SELECT period_start, period_end FROM gsc_page_query WHERE project_id=? AND property=?"
                 " ORDER BY period_end DESC, period_start DESC LIMIT 1", (project_id, property_))
    return (row["period_start"], row["period_end"]) if row else None


def page_stats(db: Database, project_id: int, property_: str) -> tuple[tuple[str, str] | None, dict[str, Any]]:
    """Son senkron döneminde sayfa anahtarı → {adresler, toplam, sorgular}. Toplamlar günlük sayfa verisinden
    (sayfa×sorgu verisi satır sınırına takılabildiği için eksik kalabilir), sorgular sayfa×sorgu verisinden."""
    period = latest_period(db, project_id, property_)
    if period is None:
        return None, {}
    start, end = period
    pages: dict[str, dict[str, Any]] = {}
    for r in db.query("SELECT page, SUM(clicks) AS clicks, SUM(impressions) AS impressions,"
                      " SUM(position*impressions) AS pos_w FROM gsc_page_daily WHERE project_id=? AND property=?"
                      " AND date>=? AND date<? GROUP BY page", (project_id, property_, start, end)):
        key = measure.page_key(r["page"])
        p = pages.setdefault(key, {"urls": [], "clicks": 0, "impressions": 0, "pos_w": 0.0, "queries": {}})
        p["urls"].append(r["page"])
        p["clicks"] += int(r["clicks"] or 0)
        p["impressions"] += int(r["impressions"] or 0)
        p["pos_w"] += float(r["pos_w"] or 0.0)
    for r in db.query("SELECT page, query, clicks, impressions, position FROM gsc_page_query WHERE project_id=?"
                      " AND property=? AND period_start=? AND period_end=?", (project_id, property_, start, end)):
        p = pages.get(measure.page_key(r["page"]))
        if p is None:
            continue
        q = p["queries"].setdefault(r["query"], {"clicks": 0, "impressions": 0, "pos_w": 0.0})
        q["clicks"] += int(r["clicks"] or 0)
        q["impressions"] += int(r["impressions"] or 0)
        q["pos_w"] += float(r["position"] or 0.0) * int(r["impressions"] or 0)
    return period, pages


def _top_queries(queries: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for q, m in sorted(queries.items(), key=lambda kv: -kv[1]["impressions"])[:model.TOP_QUERIES]:
        imp = m["impressions"]
        out.append({"query": q, "clicks": m["clicks"], "impressions": imp,
                    "position": round(m["pos_w"] / imp, 1) if imp else None,
                    "ctr": round(m["clicks"] / imp, 4) if imp else None})
    return out


def expected_clicks(action: str, impressions: int, clicks: int, position: float,
                    curve: dict[int, float] | None = None, question: float = 0.0) -> float:
    """28 günlük beklenen ek tık (TAHMİN). Beklenen tıklama oranı sitenin kendi eğrisinden (`guards.site_curve`;
    verilmezse sektör ortalaması); soru sorgularında başlık denemesinin kazancı indirilir (yapay zekâ özeti)."""
    ctr = clicks / impressions if impressions else 0.0
    if action == "snippet":
        target = model.SNIPPET_TARGET_RATIO * guards.ctr_at(curve, position)
        gain = impressions * (target - ctr) * (1 - guards.QUESTION_DISCOUNT * question)
    else:
        gain = impressions * (guards.ctr_at(curve, max(1.0, position - model.CONTENT_POSITION_GAIN)) - ctr)
    return round(max(0.0, gain), 1)


def eligible_actions(impressions: int, clicks: int, position: float,
                     curve: dict[int, float] | None = None) -> list[str]:
    ctr = clicks / impressions if impressions else 0.0
    out = []
    if position <= model.SNIPPET_MAX_POSITION and ctr < model.SNIPPET_CTR_RATIO * guards.ctr_at(curve, position):
        out.append("snippet")
    if model.CONTENT_MIN_POSITION <= position <= model.CONTENT_MAX_POSITION:
        out.append("content")
    return out


# Yazı klasörü sayılan ilk yol parçaları (yalnız `/<klasör>/<kısa-ad>` biçimindeki sayfalar).
ARTICLE_DIRS = frozenset({"blog", "rehber", "rehberler", "makale", "makaleler", "yazi", "yazilar", "bilgi",
                          "ansiklopedi", "haber", "haberler", "icerik", "guide", "guides", "articles", "news"})


def blog_posts(db: Database, project_id: int, repo: Path | None = None) -> dict[str, dict[str, Any]]:
    """Sayfa anahtarı → yazı. Kaynak dosyası Blog Merkezi'nde bilinmeyen (`crawl_only`) yazılarda dosya depoda aranır
    (`sourcefind`); bulunamayanın `source_file`'ı boş kalır (veritabanındaki yazı aday olamaz)."""
    out: dict[str, dict[str, Any]] = {}
    for r in db.query("SELECT slug, title, status, url_path, source_file FROM blog_posts WHERE project_id=?"
                      " AND removed_at IS NULL AND url_path IS NOT NULL", (project_id,)):
        out[measure.page_key("https://x" + r["url_path"])] = dict(r)
    if not out:
        # Blog biçimi tanınmayan sitede (crawl_only) Blog Merkezi kaynak okumaz; yazılar taramanın blog yazısı diye
        # sınıfladığı sayfalar ile yazı klasörlerindeki (`/rehber/<kısa-ad>` gibi) sayfalardır. Bir sitenin rehber
        # yazıları taramada "other" sınıflanıyordu (2026-11-23).
        for r in db.query("SELECT p.url, p.path, p.page_type, s.fields_json FROM pages p LEFT JOIN page_snapshots s"
                          " ON s.id=p.current_snapshot_id WHERE p.project_id=?"
                          " AND p.state NOT IN ('excluded', 'redirect', 'removed')", (project_id,)):
            key = measure.page_key(r["url"])
            parts = [x for x in key.split("/") if x]
            if parts and sourcefind.url_locale(key):
                parts = parts[1:]  # dil öneki: /en/blog/<kısa-ad> da yazı klasöründedir (Faz 81)
            if r["page_type"] != "blog_article" and not (len(parts) == 2 and parts[0].lower() in ARTICLE_DIRS):
                continue
            slug = key.rstrip("/").rsplit("/", 1)[-1]
            try:
                title = json.loads(r["fields_json"] or "{}").get("title")
            except ValueError:
                title = None
            if slug:
                out.setdefault(key, {"slug": slug, "title": title or slug, "status": "published", "url_path": key,
                                     "source_file": None})
    # Çok dilli sitede aynı kısa ad her dilde ayrı dosyadır (ör. `/blog/x` Arapça, `/en/blog/x` İngilizce): kaynak
    # sayfanın diline göre aranır (Faz 81).
    prefixed = frozenset(loc for loc in map(sourcefind.url_locale, out) if loc)
    missing: dict[str | None, list[str]] = {}
    for key, p in out.items():
        if not p["source_file"] and p["status"] == "published":
            missing.setdefault(sourcefind.url_locale(key), []).append(p["slug"])
    if repo is not None:
        for locale, slugs in missing.items():
            found = sourcefind.find_sources(repo, slugs, locale=locale, prefixed=prefixed)
            for key, p in out.items():
                if not p["source_file"] and sourcefind.url_locale(key) == locale and p["slug"] in found:
                    p["source_file"] = found[p["slug"]]
    # Ortak kayıt dosyasındaki yazının gövdesi ayrı dosyada olabilir (ör. blog-posts.ts'de başlık/açıklama,
    # blog-content/<kısa-ad>.md'de gövde). İçerik deneyi gövde dosyasında yapılır.
    shared = shared_of(out)
    need_body = [p["slug"] for p in out.values() if p["source_file"] and _norm(p["source_file"]) in shared]
    if need_body and repo is not None:
        bodies = sourcefind.find_by_name(repo, need_body)
        for p in out.values():
            body = bodies.get(p["slug"])
            if body and body != p["source_file"]:
                p["body_file"] = body
    return out


def _norm(path: str) -> str:
    return str(path).replace("\\", "/")


def shared_of(posts: dict[str, dict[str, Any]]) -> set[str]:
    """Birden çok yazının durduğu dosyalar."""
    count: dict[str, int] = {}
    for p in posts.values():
        if p["source_file"]:
            f = str(p["source_file"]).replace("\\", "/")
            count[f] = count.get(f, 0) + 1
    return {f for f, n in count.items() if n > 1}


def _live_fields(db: Database, project_id: int) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in db.query("SELECT p.url, p.state, s.fields_json FROM pages p LEFT JOIN page_snapshots s"
                      " ON s.id=p.current_snapshot_id WHERE p.project_id=?", (project_id,)):
        try:
            fields = json.loads(r["fields_json"] or "{}")
        except ValueError:
            fields = {}
        key = measure.page_key(r["url"])
        if key not in out or r["state"] == "ok":
            out[key] = {"title": fields.get("title"), "description": fields.get("description"),
                        "robots": " ".join(str(fields.get(k) or "") for k in ("robots", "x_robots")).lower(),
                        "state": r["state"]}
    return out


def _recent_commit_files(db: Database, project_id: int, since: str) -> set[str]:
    files: set[str] = set()
    for r in db.query("SELECT files_json FROM repo_commits WHERE project_id=?"
                      " AND coalesce(committed_at, detected_at)>=?",
                      (project_id, since)):
        files.update(str(f).replace("\\", "/") for f in json.loads(r["files_json"] or "[]"))
    return files


# Yazının kendisine ait alanlar. Gövde/ara başlık/bağlantı değişimi sayılmaz: şablondaki "ilgili yazılar" gibi ortak
# bloklar her gece binlerce sayfada değişmiş görünür (büyük bir site, 2026-10: ~35.000 kayıt).
OWN_FIELDS = ("title", "description", "h1")


def recent_page_changes(db: Database, project_id: int, since: str) -> dict[str, list[str]]:
    """Taramanın `since`'ten sonra başlık/açıklama/H1 değişikliği gördüğü sayfalar: anahtar → tespit zamanları."""
    out: dict[str, list[str]] = {}
    for r in db.query("SELECT p.url, c.detected_at, c.fields_json FROM page_changes c JOIN pages p ON p.id=c.page_id"
                      " WHERE c.project_id=? AND c.kind='changed' AND c.detected_at>=?", (project_id, since)):
        try:
            fields = set(json.loads(r["fields_json"] or "[]"))
        except ValueError:
            continue
        if fields & set(OWN_FIELDS):
            out.setdefault(measure.page_key(r["url"]), []).append(r["detected_at"])
    return out


def shared_files(db: Database, project_id: int) -> set[str]:
    """Birden çok yazının aynı dosyada durduğu kaynaklar (blog-posts.ts gibi): dosya commit'i yazının değiştiğini
    göstermez; o yazılar için taramanın sayfa değişikliği kaydına bakılır."""
    rows = db.query("SELECT source_file FROM blog_posts WHERE project_id=? AND removed_at IS NULL"
                    " AND source_file IS NOT NULL GROUP BY source_file HAVING count(*)>1", (project_id,))
    return {str(r["source_file"]).replace("\\", "/") for r in rows}


def _blocked_pages(db: Database, project_id: int) -> tuple[set[str], set[tuple[str, str, str]]]:
    """Etkin deneyi olan sayfalar ve bekleme süresindeki (sayfa, eylem, dosya) üçlüleri. Dosya da anahtardadır:
    yanlış dosyada denenip değişiklik üretmeyen deney, doğru dosya bulununca yeniden denenebilir."""
    active: set[str] = set()
    cooldown: set[tuple[str, str, str]] = set()
    # created_at UTC'dir; bekleme süresi de UTC takvim gününe göre hesaplanır.
    since = (utcnow().date() - timedelta(days=model.COOLDOWN_DAYS)).isoformat()
    for r in db.query("SELECT page_url, action, source_file, state, note_tr, created_at FROM growth_experiments"
                      " WHERE project_id=?", (project_id,)):
        key = measure.page_key(r["page_url"])
        if r["state"] in model.ACTIVE_STATES:
            active.add(key)
        elif ((r["state"] != model.CANCELLED or r["note_tr"] == model.NO_CHANGE_NOTE)
              and r["created_at"][:10] >= since):
            cooldown.add((key, r["action"], _norm(r["source_file"])))
    return active, cooldown


def _opportunity_counts(db: Database, project_id: int, property_: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in db.query("SELECT json_extract(detail_json, '$.query') AS q FROM gsc_opportunities WHERE project_id=?"
                      " AND property=? AND status='open' AND kind IN ('low_ctr', 'position_4_10', 'position_11_20')",
                      (project_id, property_)):
        if r["q"]:
            out[r["q"]] = out.get(r["q"], 0) + 1
    return out


def build(db: Database, project_id: int, property_: str, *, limit: int = 50,
          repo: Path | None = None, islamic_calendar: bool | None = None) -> dict[str, Any]:
    """Aday listesi ve neden aday olmadığının sayıları (şeffaflık: "neden bu sayfa yok" sorusu cevapsız kalmaz)."""
    if islamic_calendar is None:
        from pcc.settings import Settings

        islamic_calendar = bool(Settings(db).get("impact.islamic_calendar"))
    period, pages = page_stats(db, project_id, property_)
    skipped = {"not_blog": 0, "no_file": 0, "low_data": 0, "active": 0, "cooldown": 0, "recent_change": 0, "noindex": 0,
               "seasonal": 0, "volatile": 0, "protected": 0, "no_gain": 0}
    if period is None:
        return {"period": None, "candidates": [], "skipped": skipped, "blocked": {}}
    curve = guards.site_curve(db, project_id, property_, period[0], period[1])
    ratios_page = guards.page_ratios(db, project_id, property_, period[0], period[1])
    # Sitenin tıklamasının büyük payını taşıyan sayfalar içerik deneyine girmez (ana trafiği riske atmamak için);
    # başlık denemesi zaten yalnız tıklama oranı düşük sayfada açılır.
    total_clicks = sum(p["clicks"] for p in pages.values()) or 0
    top_pages = {k for k, p in pages.items()
                 if total_clicks and p["clicks"] / total_clicks >= model.PROTECTED_CLICK_SHARE}
    blocked: dict[str, str] = {}
    today = date.today()
    posts = blog_posts(db, project_id, repo)
    live = _live_fields(db, project_id)
    active, cooldown = _blocked_pages(db, project_id)
    stable_since = (date.fromisoformat(period[1]) - timedelta(days=model.STABLE_DAYS)).isoformat()
    recent = _recent_commit_files(db, project_id, stable_since)
    shared = shared_of(posts)
    changed_pages = recent_page_changes(db, project_id, stable_since)
    opps = _opportunity_counts(db, project_id, property_)
    probs = {a: learning.win_prob(db, project_id, a) for a in model.ACTIONS}
    ratios = {a: learning.gain_ratio(db, project_id, a) for a in model.ACTIONS}
    out: list[dict[str, Any]] = []
    for key, p in pages.items():
        post = posts.get(key)
        if post is None or post["status"] != "published":
            skipped["not_blog"] += 1
            continue
        if not post["source_file"]:
            skipped["no_file"] += 1
            continue
        if p["impressions"] < model.CANDIDATE_MIN_IMPRESSIONS:
            skipped["low_data"] += 1
            continue
        position = p["pos_w"] / p["impressions"]
        queries = _top_queries(p["queries"])
        # Korumalar etkin deneyi olan sayfada da hesaplanır: push edilmemiş deney sonradan takılırsa geri alınır.
        season = guards.seasonal_block(queries, today) if islamic_calendar else None
        wobbly = guards.volatile(ratios_page.get(key))
        if season:
            blocked[key] = season
        elif wobbly:
            blocked[key] = "Gösterimi son haftalarda site genelinden çok farklı oynuyor; taban güvenilir değil"
        elif key in top_pages:
            blocked[key] = "Sitenin en çok tık alan yazılarından; içerik deneyine girmez"
        if key in active:
            skipped["active"] += 1
            continue
        if season:
            skipped["seasonal"] += 1
            continue
        if wobbly:
            skipped["volatile"] += 1
            continue
        src = str(post["source_file"]).replace("\\", "/")
        if (key in changed_pages) if src in shared else (src in recent):
            skipped["recent_change"] += 1
            continue
        lf = live.get(key) or {}
        if "noindex" in (lf.get("robots") or ""):
            skipped["noindex"] += 1
            continue
        question = guards.question_share(queries)
        found = False
        for action in eligible_actions(p["impressions"], p["clicks"], position, curve):
            if action == "content" and key in top_pages:
                skipped["protected"] += 1
                continue
            source = post["body_file"] if action == "content" and post.get("body_file") else post["source_file"]
            if (key, action, _norm(source)) in cooldown:
                skipped["cooldown"] += 1
                continue
            gain = round(expected_clicks(action, p["impressions"], p["clicks"], position, curve, question)
                         * ratios[action], 1)
            if gain < model.MIN_EXPECTED_CLICKS:
                continue
            found = True
            # Veri güveni: gösterim arttıkça 1'e yaklaşır (200 gösterimde ~0,5).
            confidence = min(1.0, p["impressions"] / (2 * model.CANDIDATE_MIN_IMPRESSIONS))
            out.append({
                "page_key": key, "page_url": sorted(p["urls"], key=lambda u: ("#" in u, len(u)))[0],
                "post_slug": post["slug"], "post_title": post["title"], "source_file": source,
                # Sayfanın dili: adres öneki, yoksa dosyanın dil işareti; ikisi de yoksa bilinmiyor (tek dilli site).
                "lang": sourcefind.url_locale(key) or sourcefind.path_locale(source),
                "shared_file": source == post["source_file"] and src in shared,
                "action": action, "clicks": p["clicks"], "impressions": p["impressions"],
                "position": round(position, 1), "ctr": round(p["clicks"] / p["impressions"], 4),
                "expected_ctr": round(guards.ctr_at(curve, position), 4), "expected_clicks": gain,
                "question_share": question,
                "win_prob": round(probs[action], 3), "score": round(gain * probs[action] * confidence, 2),
                "live_title": lf.get("title"), "live_description": lf.get("description"),
                "queries": queries, "opportunity_count": sum(opps.get(q["query"], 0) for q in queries),
            })
        if not found and not any(c[0] == key for c in cooldown):
            skipped["no_gain"] += 1
    out.sort(key=lambda c: -c["score"])
    return {"period": {"start": period[0], "end": period[1]}, "candidates": out[:limit], "skipped": skipped,
            "total": len(out), "computed_at": now_iso(), "blocked": blocked}

