# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80 — Büyüme Deneyleri: karar kuralları, ters yama, aday seçimi, yaşam döngüsü (canlı tespiti → ölçüm →
kazandı/zararlı → geri alma → toparlanma), öğrenme ve otomatik pilot. Gerçek Claude/GitHub/Google'a çıkılmaz."""

from __future__ import annotations

import json
import subprocess
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from pcc.growth import candidates as cand
from pcc.growth import learning, measure, model
from pcc.growth.revert import RevertConflict, reverse_apply, revert_file
from pcc.growth.service import GrowthError
from pcc.services import Services
from pcc.timeutil import now_iso, pacific_date
from test_claude_fix import _claude_cli_present  # noqa: F401 — Claude CLI taklidi (autouse; CI'da claude yok)

PROPERTY = "https://www.ornek.test/"
SLUG = "ornek-konu"
SOURCE = "web/blogs/ornek-konu.md"
PAGE = f"https://www.ornek.test/blog/{SLUG}"


# ==== saf kurallar ====
def T(clicks: int, impressions: int, position: float = 5.0, days: int = 28) -> model.Totals:
    return model.Totals(clicks, impressions, position, days)


def test_decide_kazandi_notr_zararli_sinirlari() -> None:
    site = T(1000, 50_000)
    win = model.decide(action="content", page_before=T(40, 2000), page_after=T(60, 2200), site_before=site,
                       site_after=site, after_days=28, final=True)
    assert win.verdict == "kazandi" and win.relative_pct == 50.0 and win.extra_clicks == 20.0
    flat = model.decide(action="content", page_before=T(40, 2000), page_after=T(43, 2000), site_before=site,
                        site_after=site, after_days=28, final=True)
    assert flat.verdict == "notr"
    harm = model.decide(action="content", page_before=T(40, 2000), page_after=T(25, 2000), site_before=site,
                        site_after=site, after_days=28, final=True)
    assert harm.verdict == "zararli" and harm.extra_clicks == -15.0


def test_decide_site_geneli_dusus_sayfaya_yazilmaz() -> None:
    """Tüm site %30 düştüyse sayfanın %30 düşmesi zarar değildir (kontrol grubu)."""
    d = model.decide(action="content", page_before=T(40, 2000), page_after=T(28, 2000), site_before=T(1000, 50_000),
                     site_after=T(700, 40_000), after_days=28, final=True)
    assert d.verdict == "notr" and d.relative_pct == 0.0


def test_decide_yetersiz_veri_ve_ilk_bakis() -> None:
    site = T(1000, 50_000)
    few = model.decide(action="snippet", page_before=T(3, 100), page_after=T(10, 300), site_before=site,
                       site_after=site, after_days=28, final=True)
    assert few.verdict == "yetersiz"
    # 14. gün: orta düşüş karar değildir, yalnız güçlü düşüş zararlıdır (14 gün 28'e oranlanır).
    mild = model.decide(action="content", page_before=T(40, 2000), page_after=T(15, 1000, days=14),
                        site_before=site, site_after=T(500, 25_000, days=14), after_days=14, final=False)
    assert mild.verdict is None
    strong = model.decide(action="content", page_before=T(40, 2000), page_after=T(8, 1000, days=14),
                          site_before=site, site_after=T(500, 25_000, days=14), after_days=14, final=False)
    assert strong.verdict == "zararli"


def test_decide_snippet_ctr_endeksi_dustuyse_karisik() -> None:
    site = T(1000, 50_000)
    d = model.decide(action="snippet", page_before=T(40, 2000), page_after=T(60, 4000), site_before=site,
                     site_after=site, after_days=28, final=True, ctr_index_before=1.0, ctr_index_after=0.7)
    assert d.verdict == "karisik"


# ==== ters yama ====
DIFF = """diff --git a/web/blogs/ornek-konu.md b/web/blogs/ornek-konu.md
index 111..222 100644
--- a/web/blogs/ornek-konu.md
+++ b/web/blogs/ornek-konu.md
@@ -1,4 +1,4 @@
 ---
-title: "Eski başlık"
+title: "Örnek konu nedir? Kısa açıklama"
 slug: ornek-konu
 ---
"""
BEFORE = '---\ntitle: "Eski başlık"\nslug: ornek-konu\n---\nGövde\n'
AFTER = '---\ntitle: "Örnek konu nedir? Kısa açıklama"\nslug: ornek-konu\n---\nGövde\n'


def test_reverse_apply_lf_ve_crlf() -> None:
    assert reverse_apply(AFTER, DIFF, SOURCE) == BEFORE
    crlf = AFTER.replace("\n", "\r\n")
    assert reverse_apply(crlf, DIFF, SOURCE) == BEFORE.replace("\n", "\r\n")
    # Dosyanın başına sonradan satır eklenmişse parça kaymış hâliyle bulunur.
    assert reverse_apply("Not\n" + AFTER, DIFF, SOURCE) == "Not\n" + BEFORE


def test_reverse_apply_dosya_degistiyse_yazmaz() -> None:
    with pytest.raises(RevertConflict):
        reverse_apply(AFTER.replace("Kısa açıklama", "Başka"), DIFF, SOURCE)
    with pytest.raises(RevertConflict):
        reverse_apply(AFTER, DIFF, "baska/dosya.md")


def test_revert_file_bom_korur_ve_depo_disina_cikmaz(tmp_path: Path) -> None:
    f = tmp_path / SOURCE
    f.parent.mkdir(parents=True)
    f.write_bytes(b"\xef\xbb\xbf" + AFTER.encode())
    revert_file(tmp_path, SOURCE, DIFF, backup=tmp_path / "yedek.bak")
    assert f.read_bytes() == b"\xef\xbb\xbf" + BEFORE.encode()
    assert (tmp_path / "yedek.bak").read_bytes() == b"\xef\xbb\xbf" + AFTER.encode()
    with pytest.raises(RevertConflict):
        revert_file(tmp_path, "../disari.md", DIFF, backup=tmp_path / "x.bak")


# ==== veri kurulumu ====
def _project(svc: Services) -> int:
    return svc.projects.create({"name": "Örnek", "primary_domain": "www.ornek.test",
                                "connections": [{"kind": "gsc", "config": {"property": PROPERTY}}]})["id"]


def _post(svc: Services, pid: int, slug: str = SLUG, source: str = SOURCE, status: str = "published") -> None:
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO blog_posts(project_id, slug, title, status, url_path, source_file, source_hash,"
                  " first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, 'x', ?, ?)",
                  (pid, slug, slug.replace("-", " ").title(), status, f"/blog/{slug}", source, now, now))


def _days(start: date, n: int) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


def _page_daily(svc: Services, pid: int, page: str, days: list[str], clicks: int, impressions: int,
                position: float) -> None:
    now = now_iso()
    with svc.db.tx() as c:
        for d in days:
            c.execute("INSERT INTO gsc_page_daily(project_id, property, date, page, clicks, impressions, position,"
                      " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET"
                      " clicks=excluded.clicks, impressions=excluded.impressions, position=excluded.position",
                      (pid, PROPERTY, d, page, clicks, impressions, position, now, now))


def _site(svc: Services, pid: int, days: list[str], clicks: int = 100, impressions: int = 5000) -> None:
    now = now_iso()
    with svc.db.tx() as c:
        for d in days:
            c.execute("INSERT INTO gsc_site_totals(project_id, property, date, clicks, impressions, position,"
                      " created_at, updated_at) VALUES (?, ?, ?, ?, ?, 8, ?, ?) ON CONFLICT DO NOTHING",
                      (pid, PROPERTY, d, clicks, impressions, now, now))


def _page_query(svc: Services, pid: int, start: str, end: str, page: str, query: str, clicks: int,
                impressions: int, position: float) -> None:
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO gsc_page_query(project_id, property, period_start, period_end, page, query, clicks,"
                  " impressions, position, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (pid, PROPERTY, start, end, page, query, clicks, impressions, position, now, now))


def _seed_candidate(svc: Services, pid: int, *, end: date) -> None:
    """Son 28 gün: sayfa 1,5. sırada, günde 20 gösterim ama tık neredeyse yok (snippet adayı)."""
    days = _days(end - timedelta(days=28), 28)
    _page_daily(svc, pid, PAGE, days, 0, 20, 1.5)
    _page_daily(svc, pid, PAGE + "#tarihi", days[:5], 1, 4, 2.0)  # #bölüm aynı sayfadır
    _site(svc, pid, days)
    start, stop = days[0], end.isoformat()
    _page_query(svc, pid, start, stop, PAGE, "örnek konu", 2, 500, 1.5)
    _page_query(svc, pid, start, stop, PAGE + "#tarihi", "örnek konu nerede", 1, 40, 2.0)
    # Blogda olmayan ve az gösterimli sayfalar aday olmaz.
    _page_daily(svc, pid, "https://www.ornek.test/turlar", days, 0, 30, 2.0)
    _post(svc, pid, "az-okunan", "web/blogs/az-okunan.md")
    _page_daily(svc, pid, "https://www.ornek.test/blog/az-okunan", days[:3], 0, 10, 3.0)


# ==== adaylar ====
def test_adaylar_sayfa_bazinda_birlesir_ve_bloga_sinirli(svc: Services) -> None:
    pid = _project(svc)
    _post(svc, pid)
    _seed_candidate(svc, pid, end=date(2026, 11, 20))
    out = cand.build(svc.db, pid, PROPERTY)
    assert [c["action"] for c in out["candidates"]] == ["snippet"]
    c = out["candidates"][0]
    assert c["page_key"] == f"/blog/{SLUG}" and c["source_file"] == SOURCE
    assert c["impressions"] == 28 * 20 + 5 * 4 and c["clicks"] == 5
    assert c["expected_clicks"] > 0 and 0 < c["win_prob"] < 1
    assert [q["query"] for q in c["queries"]] == ["örnek konu", "örnek konu nerede"]
    assert out["skipped"]["not_blog"] == 1 and out["skipped"]["low_data"] == 1


def test_aday_etkin_deneyde_ve_son_degisiklikte_dislanir(svc: Services) -> None:
    pid = _project(svc)
    _post(svc, pid)
    _seed_candidate(svc, pid, end=date(2026, 11, 20))
    with svc.db.tx() as c:
        c.execute("INSERT INTO repo_commits(project_id, sha, committed_at, files_json, detected_at)"
                  " VALUES (?, 'abc', '2026-11-10T10:00:00Z', ?, '2026-11-10T10:00:00Z')", (pid, json.dumps([SOURCE])))
    out = cand.build(svc.db, pid, PROPERTY)
    assert out["candidates"] == [] and out["skipped"]["recent_change"] == 1


# ==== yaşam döngüsü ====
class FakeClaude:
    """claude_fix.start_growth yerine: çalışma kaydı açar, Claude'un değişikliğini temsil eden diff'i yazar."""

    def __init__(self, svc: Services, diff: str = DIFF) -> None:
        self.svc = svc
        self.diff = diff
        self.prompts: list[str] = []

    def __call__(self, project_id: int, prompt: str, **kw: Any) -> dict[str, Any]:
        self.prompts.append(prompt)
        with self.svc.db.tx() as c:
            cur = c.execute("INSERT INTO claude_fix_runs(project_id, status, prompt_tr, repo_path, created_at, kind)"
                            " VALUES (?, 'kuyrukta', ?, 'x', ?, 'growth')", (project_id, prompt, now_iso()))
            return {"run_id": int(cur.lastrowid), "skipped_tr": None}

    def finish(self, run_id: int, files: list[str] | None = None) -> None:
        changed = [{"path": f, "added": 1, "deleted": 1, "was_dirty_before": False} for f in (files or [SOURCE])]
        with self.svc.db.tx() as c:
            c.execute("UPDATE claude_fix_runs SET status='tamam', changed_files_json=?, diff_text=? WHERE id=?",
                      (json.dumps(changed), self.diff, run_id))
        self.svc.growth.run_finished(run_id)


@pytest.fixture
def lab(svc: Services, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    pid = _project(svc)
    _post(svc, pid)
    end = date(2026, 9, 1)
    _seed_candidate(svc, pid, end=end)
    fake = FakeClaude(svc)
    monkeypatch.setattr(svc.claude_fix, "start_growth", fake)
    monkeypatch.setattr(svc.growth, "_local_dirty", lambda *a: None)
    repo = tmp_path / "repo"
    (repo / SOURCE).parent.mkdir(parents=True)
    (repo / SOURCE).write_text(AFTER, encoding="utf-8")
    monkeypatch.setattr(svc.localrepo, "repo_path", lambda project_id: repo)
    return {"pid": pid, "fake": fake, "repo": repo, "end": end}


def _start(svc: Services, lab: dict[str, Any]) -> dict[str, Any]:
    res = svc.growth.start(lab["pid"], f"/blog/{SLUG}", "snippet")
    assert res["skipped_tr"] is None, res
    return res


def _go_live(svc: Services, lab: dict[str, Any], exp_id: int, sha: str) -> str:
    """Commit şimdi görüldü (Coolify yok → commit zamanı canlı zamanıdır); çapa günü döner."""
    when = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO repo_commits(project_id, sha, committed_at, files_json, detected_at)"
                  " VALUES (?, ?, ?, ?, ?)", (lab["pid"], sha, when, json.dumps([SOURCE]), when))
    svc.growth.cycle(lab["pid"])
    return str(svc.growth.get(exp_id)["anchor_date"] or "")


def _after_data(svc: Services, lab: dict[str, Any], anchor: str, days: int, clicks: int, impressions: int) -> None:
    a = date.fromisoformat(anchor)
    after = _days(a + timedelta(days=1), days)
    before = _days(a - timedelta(days=28), 28)
    _page_daily(svc, lab["pid"], PAGE, before, 1, 20, 1.5)
    _page_daily(svc, lab["pid"], PAGE, after, clicks, impressions, 1.5)
    _site(svc, lab["pid"], before + after)


def test_deney_kazandi_izlenir_ve_ogrenilir(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.PREPARING
    assert "EYLEM: BAŞLIK VE AÇIKLAMA" in lab["fake"].prompts[0] and SOURCE in lab["fake"].prompts[0]
    lab["fake"].finish(res["run_id"])
    # Kullanıcı kararı: onay beklenmez, deney doğrudan push bekler; Claude çalışması onaylanmış sayılır.
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT
    assert svc.db.scalar("SELECT review_state FROM claude_fix_runs WHERE id=?", (res["run_id"],)) == "onaylandi"
    # Push bekleyen sayfa yeniden aday olmaz.
    assert svc.growth.candidates(lab["pid"])["candidates"] == []
    svc.growth.cycle(lab["pid"])  # commit yok → hâlâ push bekliyor
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT
    anchor = _go_live(svc, lab, res["experiment_id"], "c0ffee1")
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.MEASURING and anchor == pacific_date()
    _after_data(svc, lab, anchor, 28, 3, 20)  # günde 3 tık: 28 → 84
    svc.growth.cycle(lab["pid"])
    exp = svc.growth.get(res["experiment_id"])
    assert exp["verdict"] == "kazandi" and exp["state"] == model.WATCHING
    assert [m["day"] for m in exp["measure"]] == [14, 28]
    assert [bool(m.get("decisive")) for m in exp["measure"]] == [False, True]  # kararı 28. gün verdi
    assert exp["extra_clicks"] is not None and exp["extra_clicks"] > 50
    summary = {s["action"]: s for s in learning.summary(svc.db, lab["pid"])}
    assert summary["snippet"]["counts"]["kazandi"] == 1 and summary["snippet"]["win_rate"] == 1.0
    assert learning.win_prob(svc.db, lab["pid"], "snippet") > model.DEFAULT_WIN_PROB
    ov = svc.growth.overview(lab["pid"])
    assert ov["measured_extra_clicks"] == exp["extra_clicks"] and ov["active"] == 1


def test_deney_zararliysa_geri_alinir_ve_toparlanma_olculur(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    lab["fake"].finish(res["run_id"])
    a = date.fromisoformat(_go_live(svc, lab, res["experiment_id"], "bad0001"))
    before = _days(a - timedelta(days=28), 28)
    _page_daily(svc, lab["pid"], PAGE, before, 3, 40, 1.5)  # önce günde 3 tık
    after = _days(a + timedelta(days=1), 28)
    _page_daily(svc, lab["pid"], PAGE, after, 0, 40, 1.5)   # sonra hiç tık yok
    _site(svc, lab["pid"], before + after)
    svc.growth.cycle(lab["pid"])
    exp = svc.growth.get(res["experiment_id"])
    assert exp["verdict"] == "zararli" and exp["state"] == model.REVERT_READY
    assert [m["day"] for m in exp["measure"]] == [14]  # 14. günde güçlü düşüş → hemen geri alma
    assert (lab["repo"] / SOURCE).read_text(encoding="utf-8") == BEFORE
    notes = svc.db.query("SELECT kind FROM notifications WHERE kind LIKE 'growth.%'")
    assert {"growth.ready", "growth.harm"} <= {n["kind"] for n in notes}
    # Geri alma push edildi → toparlanma ölçümü. Testte iki çapa aynı güne düştüğü için deney sonrası verisi
    # silinir (gerçekte geri almanın sonrası henüz gelmemiş olur).
    with svc.db.tx() as c:
        c.execute("DELETE FROM gsc_page_daily WHERE date>?", (a.isoformat(),))
        c.execute("DELETE FROM gsc_site_totals WHERE date>?", (a.isoformat(),))
    _go_live(svc, lab, res["experiment_id"], "f1x0001")
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.RECOVERY and exp["revert_anchor"] == pacific_date()
    r = date.fromisoformat(exp["revert_anchor"])
    rec = _days(r + timedelta(days=1), 28)
    _page_daily(svc, lab["pid"], PAGE, rec, 3, 40, 1.5)
    _site(svc, lab["pid"], rec)
    svc.growth.cycle(lab["pid"])
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.CLOSED and exp["recovery"][0]["recovered"] is True
    assert learning.blocked_for_autopilot(svc.db, lab["pid"], "snippet") is False  # tek deney yetmez


def test_geri_alma_tutmazsa_dosyaya_dokunmaz(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    lab["fake"].finish(res["run_id"])
    _go_live(svc, lab, res["experiment_id"], "bad0002")
    changed = AFTER.replace("Kısa açıklama", "Elle değişti")
    (lab["repo"] / SOURCE).write_text(changed, encoding="utf-8")
    out = svc.growth.request_revert(res["experiment_id"])
    assert out["state"] == model.MEASURING and "Otomatik geri alınamadı" in (out["warning_tr"] or "")
    assert (lab["repo"] / SOURCE).read_text(encoding="utf-8") == changed


def test_red_yalniz_yazinin_dosyasini_geri_alir(svc: Services, lab: dict[str, Any]) -> None:
    """Kullanıcının klasöründe aynı anda başka oturumlar çalışır: depoda başka dosyalar da değişmiş olabilir. Deney
    yalnız yazının dosyasıdır; ayrıntıdaki diff ve reddetme yalnız o dosyaya dokunur."""
    lab["fake"].diff = DIFF + "diff --git a/package.json b/package.json\n@@ -1 +1 @@\n-a\n+b\n"
    other = lab["repo"] / "package.json"
    other.write_text("b\n", encoding="utf-8")
    res = _start(svc, lab)
    lab["fake"].finish(res["run_id"], files=[SOURCE, "package.json"])
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.PUSH_WAIT and "1 başka dosya" in exp["warning_tr"]
    assert "package.json" not in exp["claude_run"]["diff_text"] and SOURCE in exp["claude_run"]["diff_text"]
    svc.growth.reject(res["experiment_id"])
    assert (lab["repo"] / SOURCE).read_text(encoding="utf-8") == BEFORE
    assert other.read_text(encoding="utf-8") == "b\n"  # başka oturumun dosyasına dokunulmadı
    assert svc.growth.get(res["experiment_id"])["state"] == model.REJECTED
    # Otomatik onaylanmış Claude çalışması da "geri alındı" olur (push edilecek değişiklik kalmadı).
    assert svc.db.scalar("SELECT review_state FROM claude_fix_runs WHERE id=?", (res["run_id"],)) == "geri_alindi"
    # Reddedilen sayfa + eylem + dosya 90 gün yeniden önerilmez.
    assert svc.growth.candidates(lab["pid"])["candidates"] == []
    with pytest.raises(GrowthError):
        svc.growth.approve(res["experiment_id"])


def test_yazinin_dosyasi_degismediyse_iptal(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    lab["fake"].finish(res["run_id"], files=["scripts/rapor.txt"])  # başka bir oturumun dosyası
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.CANCELLED and exp["note_tr"] == model.NO_CHANGE_NOTE


def test_ortak_kayit_dosyasinda_icerik_govde_dosyasinda_denenir(svc: Services, tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    from pcc.growth.sourcefind import clear_cache

    pid = _project(svc)
    _post(svc, pid, source="web/blog-posts.ts")
    _post(svc, pid, "baska-yazi", "web/blog-posts.ts")
    days = _days(date(2026, 10, 23), 28)
    _page_daily(svc, pid, PAGE, days, 0, 30, 8.0)  # 8. sıra, tık yok: iki eylemin de adayı
    _site(svc, pid, days)
    _page_query(svc, pid, days[0], "2026-11-20", PAGE, "örnek", 50, 800, 8.0)
    (tmp_path / "blog-content").mkdir()
    (tmp_path / "blog-content" / f"{SLUG}.md").write_text("Gövde", encoding="utf-8")
    clear_cache()
    monkeypatch.setattr(svc.growth, "_repo", lambda project_id: tmp_path)
    got = {c["action"]: c["source_file"] for c in svc.growth.candidates(pid)["candidates"]}
    assert got == {"snippet": "web/blog-posts.ts", "content": f"blog-content/{SLUG}.md"}


def test_claude_degisiklik_uretmezse_iptal(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    with svc.db.tx() as c:
        c.execute("UPDATE claude_fix_runs SET status='tamam', changed_files_json='[]' WHERE id=?", (res["run_id"],))
    svc.growth.run_finished(res["run_id"])
    assert svc.growth.get(res["experiment_id"])["state"] == model.CANCELLED
    # Claude uygun değişiklik bulamadıysa (ya da kaynak dosya yanlışsa) aynı aday her gün yeniden açılmaz.
    assert svc.growth.candidates(lab["pid"])["candidates"] == []


def test_otomatik_pilot_gunde_bir_ve_bekleyen_sinirinda(svc: Services, lab: dict[str, Any]) -> None:
    assert svc.growth.cycle(lab["pid"])["started"] == 0  # kapalı
    svc.growth.update_settings(lab["pid"], autopilot=True)
    out = svc.growth.cycle(lab["pid"])
    assert out["started"] == 1
    exp = svc.growth.list_experiments(lab["pid"])[0]
    assert exp["origin"] == "otomatik" and exp["state"] == model.PREPARING
    assert svc.growth.cycle(lab["pid"])["started"] == 0  # aynı gün ikinci kez yok
    with pytest.raises(GrowthError):
        svc.growth.update_settings(lab["pid"], actions=["yanlis"])


def test_ogrenme_zarar_orani_yuksekse_pilottan_cikar(svc: Services) -> None:
    pid = _project(svc)
    now = now_iso()
    with svc.db.tx() as c:
        for i, verdict in enumerate(["zararli", "zararli", "notr"]):
            c.execute("INSERT INTO growth_experiments(project_id, page_url, post_slug, source_file, action, state,"
                      " verdict, learning_weight, created_at, updated_at) VALUES (?, ?, 's', 'f', 'content', 'kapandi',"
                      " ?, 1, ?, ?)", (pid, f"{PAGE}-{i}", verdict, now, now))
    assert learning.blocked_for_autopilot(svc.db, pid, "content") is True
    assert learning.blocked_for_autopilot(svc.db, pid, "snippet") is False
    assert learning.win_prob(svc.db, pid, "content") < model.DEFAULT_WIN_PROB


def test_olcum_sayfa_varyantlarini_birlestirir(svc: Services) -> None:
    pid = _project(svc)
    days = _days(date(2026, 10, 1), 3)
    _page_daily(svc, pid, PAGE, days, 1, 10, 2.0)
    _page_daily(svc, pid, "https://ornek.test/blog/ornek-konu/", days, 1, 10, 4.0)
    _page_daily(svc, pid, PAGE + "#bolum", days, 1, 10, 3.0)
    _page_daily(svc, pid, PAGE + "-2", days, 9, 90, 1.0)  # başka yazı
    pages = measure.page_variants(svc.db, pid, PROPERTY, f"/blog/{SLUG}")
    assert len(pages) == 3
    t = measure.page_totals(svc.db, pid, PROPERTY, pages, "2026-10-01", "2026-10-04")
    assert (t.clicks, t.impressions, t.position) == (9, 90, 3.0)


# ==== API, ajan, Claude akışı ====
def test_api_uc_noktalari(client: Any, svc: Services, lab: dict[str, Any]) -> None:
    h = {"X-PCC-Request": "1"}
    r = client.get(f"/api/projects/{lab['pid']}/growth/candidates")
    assert r.status_code == 200 and r.json()["candidates"][0]["action"] == "snippet"
    r = client.post(f"/api/projects/{lab['pid']}/growth/experiments", json={"page_key": f"/blog/{SLUG}",
                                                                           "action": "snippet"}, headers=h)
    assert r.status_code == 200 and r.json()["experiment_id"]
    exp_id = r.json()["experiment_id"]
    assert client.get(f"/api/growth/experiments/{exp_id}").json()["state"] == model.PREPARING
    assert client.get("/api/growth/overview").json()["active"] == 1
    assert client.post(f"/api/growth/experiments/{exp_id}/approve", headers=h).status_code == 400
    assert client.post(f"/api/projects/{lab['pid']}/growth/settings", json={"max_active": 99},
                       headers=h).status_code == 422
    assert client.get("/api/growth/experiments/99999").status_code == 404


def test_ajan_geri_alma_yontemi(svc: Services, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "depo"
    (repo / SOURCE).parent.mkdir(parents=True)
    (repo / SOURCE).write_text(AFTER, encoding="utf-8")
    monkeypatch.setattr(svc.localrepo, "agent_project",
                        lambda slug: {"slug": slug, "local_repo_path": str(repo)})

    class Rep:
        def event(self, evt: dict[str, Any]) -> None: ...

        def cancelled(self) -> bool:
            return False

    out = svc.agent_executor.execute("growth.revert_patch", {"slug": "ornek", "path": SOURCE, "diff": DIFF,
                                                             "experiment_id": 7}, Rep())
    assert out["ok"] is True and (repo / SOURCE).read_text(encoding="utf-8") == BEFORE
    bad = svc.agent_executor.execute("growth.revert_patch", {"slug": "ornek", "path": SOURCE, "diff": DIFF,
                                                             "experiment_id": 7}, Rep())
    assert bad["ok"] is False and "değişmiş" in bad["error"]


def test_claude_growth_calismasi_kuyruga_alinir(svc: Services, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pid = _project(svc)
    repo = tmp_path / "r"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, stdin=subprocess.DEVNULL)
    monkeypatch.setattr(svc.claude_fix, "_local_target",
                        lambda project: {"repo_path": str(repo), "branch": "main", "payload": {}})
    res = svc.claude_fix.start_growth(pid, "istem", title_tr="Örnek: deney")
    run = svc.db.one("SELECT kind, tool_profile FROM claude_fix_runs WHERE id=?", (res["run_id"],))
    assert dict(run) == {"kind": "growth", "tool_profile": "fix"}
    job = svc.db.one("SELECT kind FROM jobs WHERE id=(SELECT job_id FROM claude_fix_runs WHERE id=?)",
                     (res["run_id"],))
    assert job["kind"] == "claude.growth_run"


def test_growth_istemi_kurallari_icerir() -> None:
    from pcc.claude.package import build_growth_prompt

    info = {"page_url": PAGE, "source_file": SOURCE, "queries": [{"query": "a <b> `c`", "impressions": 5,
                                                                   "clicks": 0, "position": 2.0}],
            "impressions": 500, "clicks": 2, "position": 1.5, "live_title": "Eski"}
    p = build_growth_prompt("Örnek", info, action="content", site="ornek.test")
    assert "EYLEM: İÇERİK GÜÇLENDİRME" in p and "Başlığa, meta açıklamaya" in p and "<b>" not in p
    assert p.rstrip().endswith("işareti başka hiçbir yerde ve iş bitmeden yazma.")
    r = build_growth_prompt("Örnek", info, action="snippet", revert_diff=DIFF)
    assert "GERİ AL" in r and "<diff>" in r


def test_kazanc_orani_onselden_baslar_ve_olcumle_guncellenir(svc: Services) -> None:
    pid = _project(svc)
    assert learning.gain_ratio(svc.db, pid, "content") == 0.5
    assert learning.gain_ratio(svc.db, pid, "snippet") == 1.0
    now = now_iso()
    final = json.dumps([{"day": 28, "final": True, "verdict": "notr", "extra_clicks": 0.0}])
    with svc.db.tx() as c:
        for i in range(4):
            c.execute("INSERT INTO growth_experiments(project_id, page_url, post_slug, source_file, action, state,"
                      " verdict, learning_weight, expected_clicks, measure_json, created_at, updated_at)"
                      " VALUES (?, ?, 's', 'f', 'snippet', 'kapandi', 'notr', 1, 100, ?, ?, ?)",
                      (pid, f"{PAGE}-{i}", final, now, now))
    # Dört deneyde beklenen 100 tıkın hiçbiri gerçekleşmedi: oran 1,0'dan (2×1 + 4×0) / 6 = 0,333'e iner.
    assert learning.gain_ratio(svc.db, pid, "snippet") == 0.333


def test_ortak_dosyali_yazida_dosya_commiti_adayi_dislamaz(svc: Services) -> None:
    pid = _project(svc)
    _post(svc, pid, source="web/blog-posts.ts")
    _post(svc, pid, "baska-yazi", "web/blog-posts.ts")
    _seed_candidate(svc, pid, end=date(2026, 11, 20))
    with svc.db.tx() as c:
        c.execute("INSERT INTO repo_commits(project_id, sha, committed_at, files_json, detected_at)"
                  " VALUES (?, 'abc', '2026-11-10T10:00:00Z', ?, '2026-11-10T10:00:00Z')",
                  (pid, json.dumps(["web/blog-posts.ts"])))
    assert cand.shared_files(svc.db, pid) == {"web/blog-posts.ts"}
    out = cand.build(svc.db, pid, PROPERTY)
    assert [c["action"] for c in out["candidates"]] == ["snippet"]


def test_tum_projeler_listesi_ve_toplu_otomatik_pilot(svc: Services, client: Any) -> None:
    pid = _project(svc)
    _post(svc, pid)
    with svc.db.tx() as c:
        c.execute("INSERT INTO blog_sources(project_id, adapter, config_json, mode, detected_at) VALUES"
                  " (?, 'frontmatter_md', '{}', 'auto', ?)", (pid, now_iso()))
    other = svc.projects.create({"name": "Veritabanlı", "primary_domain": "vt.test"})["id"]
    rows = {r["project_id"]: r for r in svc.growth.all_settings()}
    assert rows[pid]["eligible"] is True and rows[pid]["autopilot"] is False
    assert rows[other]["eligible"] is False and "Search Console" in rows[other]["reason_tr"]
    h = {"X-PCC-Request": "1"}
    r = client.post("/api/growth/settings/bulk", json={"autopilot": True}, headers=h)
    assert r.status_code == 200 and all(x["autopilot"] for x in r.json())
    r = client.post("/api/growth/settings/bulk", json={"autopilot": False, "project_ids": [other]}, headers=h)
    got = {x["project_id"]: x["autopilot"] for x in r.json()}
    assert got == {pid: True, other: False}
    assert client.get("/api/growth/settings").status_code == 200


def test_kaynak_bulucu_html_md_ortak_ts_ve_belirsiz(tmp_path: Path) -> None:
    from pcc.growth.sourcefind import clear_cache, find_sources

    (tmp_path / "blog").mkdir()
    (tmp_path / "blog" / "ornek-hizmet.html").write_text("<title>x</title>", encoding="utf-8")
    (tmp_path / "content" / "articles").mkdir(parents=True)
    md = tmp_path / "content" / "articles" / "ornek-makale.md"
    md.write_text("---\nslug: ornek-makale\n---\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "kayitlar.ts").write_text("export const a = [{ slug: 'ortak-kayit' }]", encoding="utf-8")
    (tmp_path / "src" / "related.ts").write_text("const r = ['ortak-kayit', 'iki-yerde']", encoding="utf-8")
    (tmp_path / "src" / "baska.ts").write_text("const r = ['iki-yerde']", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "veritabani.ts").write_text("slug: 'db-yazisi'", encoding="utf-8")
    # `semrush/` yalnız kökte atlanır (araştırma verisi); alt klasördeki aynı adlı klasör yazı barındırabilir.
    for folder in (tmp_path / "semrush", tmp_path / "src" / "semrush"):
        folder.mkdir()
        (folder / "alt-klasor.md").write_text("metin", encoding="utf-8")
    clear_cache()
    got = find_sources(tmp_path, ["ornek-hizmet", "ornek-makale", "ortak-kayit", "iki-yerde", "db-yazisi",
                                  "alt-klasor"])
    assert got == {"ornek-hizmet": "blog/ornek-hizmet.html", "ornek-makale": "content/articles/ornek-makale.md",
                   "ortak-kayit": "src/kayitlar.ts", "alt-klasor": "src/semrush/alt-klasor.md"}


def test_veritabanli_gorunen_sitede_dosyasi_bulunan_yazi_aday_olur(svc: Services, tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    from pcc.growth.sourcefind import clear_cache

    pid = _project(svc)
    now = now_iso()
    with svc.db.tx() as c:  # crawl_only: kaynak dosyası Blog Merkezi'nde bilinmiyor
        c.execute("INSERT INTO blog_posts(project_id, slug, title, status, url_path, source_file, source_hash,"
                  " first_seen_at, last_seen_at) VALUES (?, ?, 'Örnek konu', 'published', ?, NULL, 'x', ?, ?)",
                  (pid, SLUG, f"/blog/{SLUG}", now, now))
    _seed_candidate(svc, pid, end=date(2026, 11, 20))
    (tmp_path / "blog").mkdir()
    (tmp_path / "blog" / f"{SLUG}.html").write_text("<title>Eski</title>", encoding="utf-8")
    clear_cache()
    monkeypatch.setattr(svc.growth, "_repo", lambda project_id: tmp_path)
    out = svc.growth.candidates(pid)
    assert [(c["source_file"], c["action"]) for c in out["candidates"]] == [(f"blog/{SLUG}.html", "snippet")]
    monkeypatch.setattr(svc.growth, "_repo", lambda project_id: None)
    assert svc.growth.candidates(pid)["skipped"]["no_file"] == 1


def test_elle_baglanmamis_mulk_eslesmeden_kullanilir_ve_site_olmayan_gizlenir(svc: Services) -> None:
    pid = svc.projects.create({"name": "Kurban", "primary_domain": "kurban.test"})["id"]
    svc.projects.create({"name": "pcc"})
    _post(svc, pid)
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_sites(engine, site, project_id) VALUES ('google', 'sc-domain:kurban.test', ?)",
                  (pid,))
    rows = {r["name"]: r for r in svc.growth.all_settings()}
    assert "pcc" not in rows
    assert rows["Kurban"]["eligible"] is True and rows["Kurban"]["posts_with_file"] == 1
    assert svc.growth._property(pid) == "sc-domain:kurban.test"


def test_otomatik_pilot_siniri_izlenen_deneyi_saymaz(svc: Services, lab: dict[str, Any]) -> None:
    now = now_iso()
    with svc.db.tx() as c:
        for i in range(5):
            c.execute("INSERT INTO growth_experiments(project_id, page_url, post_slug, source_file, action, state,"
                      " origin, created_at, updated_at) VALUES (?, ?, 's', 'f', 'content', 'izleniyor', 'elle',"
                      " '2026-01-01T00:00:00Z', ?)", (lab["pid"], f"{PAGE}-{i}", now))
    svc.growth.update_settings(lab["pid"], autopilot=True)
    assert svc.growth.settings(lab["pid"])["max_active"] == model.DEFAULT_MAX_ACTIVE
    assert svc.growth.cycle(lab["pid"])["started"] == 1


def test_yazi_klasorundeki_sayfa_tarama_siniflamasindan_bagimsiz_yazi_sayilir(svc: Services) -> None:
    pid = _project(svc)
    now = now_iso()
    with svc.db.tx() as c:
        for path, ptype in (("/rehber/ornek-yer", "other"), ("/sehirler/konya", "other"), ("/rehber", "blog_index")):
            c.execute("INSERT INTO pages(project_id, url, path, page_type, state, first_seen_at, last_seen_at)"
                      " VALUES (?, ?, ?, ?, 'ok', ?, ?)", (pid, f"https://www.ornek.test{path}", path, ptype, now, now))
    posts = cand.blog_posts(svc.db, pid)
    assert sorted(posts) == ["/rehber/ornek-yer"]


# ==== Faz 81: çok dilli site ====
def _multilingual_repo(root: Path) -> None:
    """Çok dilli düzen: yazı her dilin klasöründe, dosya adı kısa addan farklı, kısa ad ön bilgide."""
    base = root / "content"
    for loc in ("ar", "en"):
        (base / f"articles-{loc}").mkdir(parents=True)
        (base / f"articles-{loc}" / f"{loc}-ornek-yazi.md").write_bytes(
            f'---\r\nslug: "ornek-yazi"\r\ntitle: "{loc}"\r\n---\r\nmetin\r\n'.encode())
    (base / "articles-archive" / "en").mkdir(parents=True)
    (base / "articles-archive" / "en" / "en-eski-yazi.md").write_text('---\nslug: "eski-yazi"\n---\n', encoding="utf-8")
    (base / "articles-manifest.json").write_text('[{"slug": "ornek-yazi"}]', encoding="utf-8")
    (root / "audit-report.json").write_text('[{"slug": "eski-yazi"}]', encoding="utf-8")
    (root / "semrush").mkdir()  # kökteki semrush/ araştırma verisidir
    (root / "semrush" / "ornek-yazi.md").write_text("rapor", encoding="utf-8")


def test_kaynak_bulucu_cok_dilli_sitede_sayfanin_dilindeki_dosyayi_secer(tmp_path: Path) -> None:
    from pcc.growth.sourcefind import clear_cache, find_sources, path_locale, url_locale

    _multilingual_repo(tmp_path)
    clear_cache()
    both = frozenset({"en", "tr"})
    # Öneksiz adres varsayılan dil (Arapça): önek olarak kullanılan İngilizce/Türkçe dosyası seçilmez.
    assert find_sources(tmp_path, ["ornek-yazi"], prefixed=both) == {
        "ornek-yazi": "content/articles-ar/ar-ornek-yazi.md"}
    assert find_sources(tmp_path, ["ornek-yazi"], locale="en", prefixed=both) == {
        "ornek-yazi": "content/articles-en/en-ornek-yazi.md"}
    # Türkçe dosya yok: başka dilin dosyası ya da dil işaretsiz liste dosyası seçilmez.
    assert find_sources(tmp_path, ["ornek-yazi"], locale="tr", prefixed=both) == {}
    # Arşivlenmiş yazı ve kökteki rapor kaynak değildir.
    assert find_sources(tmp_path, ["eski-yazi"], locale="en", prefixed=both) == {}
    assert url_locale("/en/blog/x") == "en" and url_locale("/blog/x") is None and url_locale("/en") is None
    assert path_locale("content/articles-en/en-x.md") == "en" and path_locale("content/x.ar.md") == "ar"
    assert path_locale("content/articles-archive/x.md") is None and path_locale("blog/x.md") is None


def test_cok_dilli_sitede_her_dil_kendi_dosyasiyla_aday_olur(svc: Services, tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    from pcc.claude.package import build_growth_prompt
    from pcc.growth.sourcefind import clear_cache

    pid = _project(svc)
    now = now_iso()
    end = date(2026, 11, 20)
    days = _days(end - timedelta(days=28), 28)
    _site(svc, pid, days)
    with svc.db.tx() as c:  # veritabanlı görünen site: yazılar taramadan; dil kopyası taramada "other" olabilir
        for path, ptype in (("/blog/ornek-yazi", "blog_article"), ("/en/blog/ornek-yazi", "other"),
                            ("/tr/blog/ornek-yazi", "blog_article")):
            c.execute("INSERT INTO pages(project_id, url, path, page_type, state, first_seen_at, last_seen_at)"
                      " VALUES (?, ?, ?, ?, 'ok', ?, ?)", (pid, f"https://www.ornek.test{path}", path, ptype, now, now))
    for path in ("/blog/ornek-yazi", "/en/blog/ornek-yazi", "/tr/blog/ornek-yazi"):
        page = f"https://www.ornek.test{path}"
        _page_daily(svc, pid, page, days, 0, 20, 1.5)
        _page_query(svc, pid, days[0], end.isoformat(), page, "example article", 0, 560, 1.5)
    _multilingual_repo(tmp_path)
    clear_cache()
    monkeypatch.setattr(svc.growth, "_repo", lambda project_id: tmp_path)
    out = svc.growth.candidates(pid)
    got = {(c["page_key"], c["action"]): (c["source_file"], c["lang"]) for c in out["candidates"]}
    assert got == {
        ("/blog/ornek-yazi", "snippet"): ("content/articles-ar/ar-ornek-yazi.md", "ar"),
        ("/en/blog/ornek-yazi", "snippet"): ("content/articles-en/en-ornek-yazi.md", "en"),
    }
    assert out["skipped"]["no_file"] == 1  # Türkçe yazı veritabanında (dosyası yok)
    ar = next(c for c in out["candidates"] if c["lang"] == "ar")
    prompt = build_growth_prompt("Örnek Gezi", {**ar, "page_url": ar["page_url"]}, action="snippet")
    assert "SAYFANIN DİLİ: ar (Arapça)" in prompt and "Diğer dillerin alanlarına dokunma" in prompt


def test_dosyada_onceden_degisiklik_varsa_inceleme_bekler_digerleri_turda_onaylanir(svc: Services,
                                                                                   lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    with svc.db.tx() as c:
        c.execute("UPDATE claude_fix_runs SET status='tamam', changed_files_json=?, diff_text=? WHERE id=?",
                  (json.dumps([{"path": SOURCE, "was_dirty_before": True}]), DIFF, res["run_id"]))
    svc.growth.run_finished(res["run_id"])
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.REVIEW and model.DIRTY_WARNING in exp["warning_tr"]
    svc.growth.cycle(lab["pid"])  # uyarılı deney turda da onaylanmaz
    assert svc.growth.get(res["experiment_id"])["state"] == model.REVIEW
    svc.growth.approve(res["experiment_id"])  # elle onay hâlâ mümkün
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT
    # Otomatik onaydan önce incelemede kalmış uyarısız deney turda onaylanır.
    with svc.db.tx() as c:
        c.execute("UPDATE growth_experiments SET state='inceleme', warning_tr=NULL WHERE id=?",
                  (res["experiment_id"],))
    assert svc.growth.cycle(lab["pid"])["auto_approved"] == 1
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT



def test_siteye_ozel_egri_ve_soru_sorgusu_indirimi() -> None:
    from pcc.growth import guards

    assert guards.question_share([{"query": "kabe nerede", "impressions": 300},
                                  {"query": "kabe fotoğrafları", "impressions": 100}]) == 0.75
    base = cand.expected_clicks("snippet", 1000, 0, 2.0)
    assert cand.expected_clicks("snippet", 1000, 0, 2.0, question=1.0) == round(base * 0.5, 1)
    low = {b: 0.01 for b in range(1, 21)}  # sitede bu sıralarda gerçekte az tıklanıyor (ör. AI özeti)
    assert cand.expected_clicks("snippet", 1000, 0, 2.0, curve=low) < base
    assert cand.eligible_actions(1000, 9, 2.0, curve=low) == []  # siteye göre CTR zaten normal


def test_site_egrisi_az_veride_sektor_egrisine_yakin(svc: Services) -> None:
    from pcc.growth import guards

    pid = _project(svc)
    _page_query(svc, pid, "2026-10-01", "2026-10-29", PAGE, "a", 0, 50, 1.0)
    _page_query(svc, pid, "2026-10-01", "2026-10-29", PAGE + "-2", "b", 20, 10_000, 2.0)
    curve = guards.site_curve(svc.db, pid, PROPERTY, "2026-10-01", "2026-10-29")
    assert 0.25 < curve[1] < 0.28          # 50 gösterim: sektör (0,28) baskın
    assert curve[2] < 0.02                  # 10.000 gösterimde %0,2: sitenin gerçeği baskın


def test_mevsimsel_yazi_donem_yaklasirken_denenmez() -> None:
    from pcc.growth import guards

    ramazan = [{"query": "ramazan imsakiyesi", "impressions": 900}, {"query": "umre", "impressions": 100}]
    assert guards.seasonal_block(ramazan, date(2026, 11, 23)) is not None   # Ramazan 2027-02-08
    assert guards.seasonal_block(ramazan, date(2026, 6, 1)) is None
    kurban = [{"query": "kurban bayramı ne zaman", "impressions": 500}]
    assert guards.seasonal_block(kurban, date(2026, 11, 23)) is not None    # Hac 2027-05-13, 120 gün önceden
    assert guards.seasonal_block([{"query": "örnek konu", "impressions": 500}], date(2026, 11, 23)) is None


def test_karar_ana_sorgularda_sira_dususu() -> None:
    site = T(1000, 50_000)
    flat = model.decide(action="content", page_before=T(40, 2000), page_after=T(41, 2000), site_before=site,
                        site_after=site, after_days=28, final=True, rank_before=4.0, rank_after=6.5)
    assert flat.verdict == "zararli" and "Sıra düştü" in flat.reason_tr
    win = model.decide(action="content", page_before=T(40, 2000), page_after=T(70, 2000), site_before=site,
                       site_after=site, after_days=28, final=True, rank_before=4.0, rank_after=6.5)
    assert win.verdict == "karisik"
    early = model.decide(action="content", page_before=T(40, 2000), page_after=T(20, 1000, days=14),
                         site_before=site, site_after=T(500, 25_000, days=14), after_days=14, final=False,
                         rank_before=4.0, rank_after=7.5)
    assert early.verdict == "zararli"
    ok = model.decide(action="content", page_before=T(40, 2000), page_after=T(41, 2000), site_before=site,
                      site_after=site, after_days=28, final=True, rank_before=4.0, rank_after=5.0)
    assert ok.verdict == "notr"
    # Tık belirgin arttı (+10) ama göreli eşik (%15) tutmadı: sıra düşse de zararlı değil, karışık (Faz 80 belgesi).
    rose = model.decide(action="content", page_before=T(100, 4000), page_after=T(110, 4000), site_before=site,
                        site_after=site, after_days=28, final=True, rank_before=4.0, rank_after=6.5)
    assert rose.verdict == "karisik"


def test_ana_sorgu_sirasi_sabit_kumeyle_olculur(svc: Services) -> None:
    pid = _project(svc)
    _page_query(svc, pid, "2026-10-01", "2026-10-29", PAGE, "ana", 10, 900, 4.0)
    _page_query(svc, pid, "2026-11-01", "2026-11-29", PAGE, "ana", 10, 900, 6.0)
    _page_query(svc, pid, "2026-11-01", "2026-11-29", PAGE, "yeni uzun kuyruk", 0, 5000, 40.0)
    w = {"ana": 900.0}
    assert measure.query_rank(svc.db, pid, PROPERTY, [PAGE], w, "2026-10-30") == 4.0
    assert measure.query_rank(svc.db, pid, PROPERTY, [PAGE], w, "2026-11-30") == 6.0  # yeni sorgu ortalamayı bozmaz
    assert measure.query_rank(svc.db, pid, PROPERTY, [PAGE], {"yok": 1.0}, "2026-11-30") is None


def test_push_bekleyen_deney_korumaya_takilirsa_geri_alinir(svc: Services, lab: dict[str, Any],
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    res = _start(svc, lab)
    lab["fake"].finish(res["run_id"])
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT
    from pcc.growth import guards

    monkeypatch.setattr(guards, "seasonal_block", lambda queries, today: "Ramazan 1448 dönemine bağlı yazı")
    assert svc.growth.cycle(lab["pid"])["guarded"] == 1
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.REJECTED and "Ramazan" in exp["note_tr"]
    assert (lab["repo"] / SOURCE).read_text(encoding="utf-8") == BEFORE


# ==== 2026-11-25 hata düzeltmeleri (denetim) ====
def _push_wait(svc: Services, lab: dict[str, Any], created_at: str = "2026-11-25T10:00:00.000Z") -> dict[str, Any]:
    res = _start(svc, lab)
    lab["fake"].finish(res["run_id"])
    with svc.db.tx() as c:
        c.execute("UPDATE growth_experiments SET created_at=? WHERE id=?", (created_at, res["experiment_id"]))
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT
    return res


def _commit(svc: Services, pid: int, sha: str, committed_at: str, files: list[str] | None = None) -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO repo_commits(project_id, sha, committed_at, files_json, detected_at)"
                  " VALUES (?, ?, ?, ?, ?)", (pid, sha, committed_at, json.dumps(files or [SOURCE]), now_iso()))


def test_canli_tespiti_saat_dilimlerini_zaman_olarak_karsilastirir(svc: Services, lab: dict[str, Any]) -> None:
    """git `+03:00`/`-05:00`, DevKubbe `Z` yazar: metin karşılaştırması deneyden önceki commit'i canlı sayar, sonraki
    commit'i kaçırır."""
    res = _push_wait(svc, lab)
    _commit(svc, lab["pid"], "once001", "2026-11-25T12:30:00+03:00")  # 09:30Z: deneyden önce
    svc.growth.cycle(lab["pid"])
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT
    _commit(svc, lab["pid"], "sonra01", "2026-11-25T08:00:00-05:00")  # 13:00Z: deneyden sonra
    svc.growth.cycle(lab["pid"])
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.MEASURING and exp["commit_sha"] == "sonra01"


def test_canli_tespiti_onaydan_once_yapilan_commiti_gorur(svc: Services, lab: dict[str, Any]) -> None:
    res = _push_wait(svc, lab)
    with svc.db.tx() as c:
        c.execute("UPDATE growth_experiments SET approved_at='2026-11-25T12:00:00.000Z' WHERE id=?",
                  (res["experiment_id"],))
    _commit(svc, lab["pid"], "erken01", "2026-11-25T11:00:00Z")  # onaydan önce, deneyden sonra
    svc.growth.cycle(lab["pid"])
    assert svc.growth.get(res["experiment_id"])["commit_sha"] == "erken01"


def _coolify_app(svc: Services, pid: int) -> int:
    now = now_iso()
    with svc.db.tx() as c:
        sid = c.execute("INSERT INTO coolify_servers(name, base_url, credential_label, created_at, updated_at)"
                        " VALUES ('s', 'https://c.test', 'x', ?, ?)", (now, now)).lastrowid
        return int(c.execute("INSERT INTO coolify_apps(server_id, uuid, name, project_id, first_seen_at, last_seen_at)"
                             " VALUES (?, 'u1', 'site', ?, ?, ?)", (sid, pid, now, now)).lastrowid)


def test_coolify_deploy_zamani_farkli_bicimde_karsilastirilir(svc: Services, lab: dict[str, Any]) -> None:
    res = _push_wait(svc, lab)
    app = _coolify_app(svc, lab["pid"])
    _commit(svc, lab["pid"], "dep0001", "2026-11-25T14:00:00+03:00")  # 11:00Z
    svc.growth.cycle(lab["pid"])
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT  # deploy henüz yok
    now = now_iso()
    with svc.db.tx() as c:  # commit kimliği yazılmamış deploy; Coolify mikro saniyeli `Z` yazar (11:30Z)
        c.execute("INSERT INTO coolify_deployments(app_id, deployment_uuid, status, commit_sha, created_at,"
                  " finished_at,"
                  " first_seen_at, updated_at) VALUES (?, 'd1', 'finished', NULL, '2026-11-25T11:30:00.000000Z',"
                  " '2026-11-25T11:34:00.000000Z', ?, ?)", (app, now, now))
    svc.growth.cycle(lab["pid"])
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.MEASURING and exp["live_at"] == "2026-11-25T11:34:00.000000Z"


def test_commit_edilmis_deney_reddedilmez_ve_koruma_ters_uygulamaz(svc: Services, lab: dict[str, Any],
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    from pcc.growth import guards

    res = _push_wait(svc, lab)
    _coolify_app(svc, lab["pid"])  # deploy bitmedi: deney hâlâ push bekliyor görünür
    _commit(svc, lab["pid"], "push001", "2026-11-25T11:00:00Z")
    monkeypatch.setattr(guards, "seasonal_block", lambda queries, today: "Ramazan 1448 dönemine bağlı yazı")
    out = svc.growth.cycle(lab["pid"])
    assert out.get("guarded", 0) == 0
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT
    assert (lab["repo"] / SOURCE).read_text(encoding="utf-8") == AFTER  # canlıya giden değişiklik yerinde
    with pytest.raises(GrowthError):
        svc.growth.reject(res["experiment_id"])
    assert (lab["repo"] / SOURCE).read_text(encoding="utf-8") == AFTER


def test_olen_claude_oturumu_hazirlanan_deneyi_takili_birakmaz(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    svc.growth.cycle(lab["pid"])  # yeni açılmış deneye (kuyruğa alınıyor olabilir) dokunulmaz
    assert svc.growth.get(res["experiment_id"])["state"] == model.PREPARING
    with svc.db.tx() as c:  # 1 saat önce açıldı; çalışmanın işi yok (iptal edildi / çekirdek yeniden başladı)
        c.execute("UPDATE growth_experiments SET created_at='2026-01-01T00:00:00Z' WHERE id=?",
                  (res["experiment_id"],))
    assert svc.growth.cycle(lab["pid"])["healed"] == 1
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.CANCELLED
    assert svc.db.scalar("SELECT status FROM claude_fix_runs WHERE id=?", (res["run_id"],)) == "iptal"


def test_biten_ama_islenmeyen_oturum_turda_islenir(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    with svc.db.tx() as c:  # oturum bitti ama run_finished çağrılamadı (çekirdek tam o an kapandı)
        c.execute("UPDATE claude_fix_runs SET status='tamam', changed_files_json=?, diff_text=? WHERE id=?",
                  (json.dumps([{"path": SOURCE, "was_dirty_before": False}]), DIFF, res["run_id"]))
        c.execute("UPDATE growth_experiments SET created_at='2026-01-01T00:00:00Z' WHERE id=?",
                  (res["experiment_id"],))
    svc.growth.cycle(lab["pid"])
    assert svc.growth.get(res["experiment_id"])["state"] == model.PUSH_WAIT


def test_claude_kaydi_kendiliginden_iptale_cekilince_deney_kapanir(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    assert svc.claude_fix._active_run_or_heal(lab["pid"]) is None  # işi olmayan çalışma "iptal"e çekilir
    assert svc.growth.get(res["experiment_id"])["state"] == model.CANCELLED


def test_hazirlanan_deney_iptalinde_claude_isi_de_durur(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    job_id, _ = svc.queue.enqueue("claude.growth_run", project_id=lab["pid"], payload={"run_id": res["run_id"]},
                                  dedupe_key="test-growth", title_tr="deney")
    with svc.db.tx() as c:
        c.execute("UPDATE claude_fix_runs SET job_id=? WHERE id=?", (job_id, res["run_id"]))
    assert svc.growth.cancel(res["experiment_id"])["state"] == model.CANCELLED
    assert svc.db.scalar("SELECT status FROM jobs WHERE id=?", (job_id,)) == "cancelled"


def test_claude_ile_geri_alma_baska_calismaya_baglanmaz(svc: Services, lab: dict[str, Any],
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    res = _start(svc, lab)
    lab["fake"].finish(res["run_id"])
    _go_live(svc, lab, res["experiment_id"], "live001")
    monkeypatch.setattr(svc.claude_fix, "start_growth",
                        lambda *a, **kw: {"run_id": 999, "skipped_tr": "Zaten bir Claude çalışması sürüyor"})
    with pytest.raises(GrowthError):
        svc.growth.request_revert(res["experiment_id"], use_claude=True)
    assert svc.growth.get(res["experiment_id"])["revert_run_id"] is None


def test_calisma_bitisi_geri_alma_rolunu_once_arar(svc: Services, lab: dict[str, Any]) -> None:
    """Eski deneyin hazırlık çalışması ile yeni deneyin geri alma çalışması aynı kayıtsa geri alma işlenir."""
    res = _start(svc, lab)
    lab["fake"].finish(res["run_id"])
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("UPDATE growth_experiments SET state='kapandi' WHERE id=?", (res["experiment_id"],))
        other = int(c.execute(
            "INSERT INTO growth_experiments(project_id, page_url, post_slug, source_file, action, state, revert_run_id,"
            " created_at, updated_at) VALUES (?, ?, 's', ?, 'snippet', 'olculuyor', ?, ?, ?)",
            (lab["pid"], PAGE + "-2", SOURCE, res["run_id"], now, now)).lastrowid)
    svc.growth.run_finished(res["run_id"])
    assert svc.growth.get(other)["state"] == model.REVERT_READY


def test_zararli_deneyin_geri_almasi_sonraki_turda_yeniden_denenir(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    lab["fake"].finish(res["run_id"])
    _go_live(svc, lab, res["experiment_id"], "harm001")
    changed = AFTER.replace("Kısa açıklama", "Elle değişti")
    (lab["repo"] / SOURCE).write_text(changed, encoding="utf-8")
    exp = svc.growth._load(res["experiment_id"])
    svc.growth._set(exp, "decided", "Zararlı", verdict="zararli", verdict_tr="28 günde ~20 tık kaybı")
    assert svc.growth._prepare_revert(exp, "28 günde ~20 tık kaybı") is False
    svc.growth.cycle(lab["pid"])  # dosya hâlâ değişik: aynı engel yeniden olay yazmaz
    events = [e["event"] for e in svc.growth.get(res["experiment_id"])["events"]]
    assert events.count("revert_failed") == 1
    (lab["repo"] / SOURCE).write_text(AFTER, encoding="utf-8")  # kullanıcı dosyayı düzeltti
    assert svc.growth.cycle(lab["pid"])["reverted"] == 1
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.REVERT_READY and exp["measure"] == []  # ölçüm sürmedi
    assert (lab["repo"] / SOURCE).read_text(encoding="utf-8") == BEFORE


def _closed_exp(svc: Services, pid: int, verdict: str, measure_points: list[dict[str, Any]],
                state: str = "kapandi", n: int = 0) -> int:
    now = now_iso()
    with svc.db.tx() as c:
        return int(c.execute(
            "INSERT INTO growth_experiments(project_id, page_url, post_slug, source_file, action, state, verdict,"
            " learning_weight, expected_clicks, measure_json, created_at, updated_at)"
            " VALUES (?, ?, 's', 'f', 'content', ?, ?, 1, 10, ?, ?, ?)",
            (pid, f"{PAGE}-{n}", state, verdict, json.dumps(measure_points), now, now)).lastrowid)


def test_ek_tik_karari_veren_noktadan_okunur(svc: Services) -> None:
    pid = _project(svc)
    # 28. gün "yetersiz" (ek tık yok), karar 56. günde: ek tık 56. günden (eski kayıt, işaretsiz).
    late = _closed_exp(svc, pid, "notr", [{"day": 14, "final": False, "verdict": None},
                                          {"day": 28, "final": True, "verdict": "yetersiz", "extra_clicks": None},
                                          {"day": 56, "final": True, "verdict": "notr", "extra_clicks": 3.0}])
    # Kazandı (28. gün, işaretli) sonra izlemede 56. gün: ek tık 28. günden.
    won = _closed_exp(svc, pid, "kazandi", [{"day": 28, "final": True, "verdict": "kazandi", "extra_clicks": 20.0,
                                             "decisive": True},
                                            {"day": 56, "final": True, "verdict": "kazandi", "extra_clicks": 5.0}],
                      state="izleniyor", n=1)
    assert svc.growth.get(late)["extra_clicks"] == 3.0
    assert svc.growth.get(won)["extra_clicks"] == 20.0
    content = {s["action"]: s for s in learning.summary(svc.db, pid)}["content"]
    assert content["avg_extra_clicks"] == round((3.0 + 20.0) / 2, 1)


def test_erken_zarar_karar_sayilir(svc: Services) -> None:
    pid = _project(svc)
    _closed_exp(svc, pid, "zararli", [{"day": 14, "final": False, "verdict": "zararli", "extra_clicks": -20.0}],
                state="geri_alma_hazir")
    ov = svc.growth.overview(pid)
    assert ov["decided"] == 1
    assert svc.growth.list_experiments(pid)[0]["extra_clicks"] == -20.0


def test_reddedilen_claude_calismasi_push_beklemeye_terfi_etmez(svc: Services, lab: dict[str, Any]) -> None:
    res = _start(svc, lab)
    with svc.db.tx() as c:  # incelemede bekleyen deney (dosyada önceden değişiklik yok, eski sürümden kalma)
        c.execute("UPDATE claude_fix_runs SET status='tamam', review_state='reddedildi', changed_files_json=?,"
                  " diff_text=? WHERE id=?", (json.dumps([{"path": SOURCE}]), DIFF, res["run_id"]))
        c.execute("UPDATE growth_experiments SET state='inceleme' WHERE id=?", (res["experiment_id"],))
    svc.growth.cycle(lab["pid"])
    exp = svc.growth.get(res["experiment_id"])
    assert exp["state"] == model.REJECTED and "reddedildi" in (exp["note_tr"] or "")


def test_soru_ve_mevsim_kaliplari_arapca_ve_ingilizce() -> None:
    from pcc.growth import guards

    q = [{"query": "ما هي العمرة", "impressions": 100}, {"query": "what is umrah", "impressions": 100},
         {"query": "is umrah hard", "impressions": 100}, {"query": "umrah package is cheap", "impressions": 100}]
    assert guards.question_share(q) == 0.75  # yardımcı fiil yalnız başta soru sayılır
    assert guards.question_share([{"query": "حجز فندق مكة", "impressions": 10}]) == 0.0
    assert guards.season_of([{"query": "إمساكية رمضان", "impressions": 10}]) == "ramadan"
    assert guards.season_of([{"query": "eid al fitr", "impressions": 10}]) == "ramadan"
    assert guards.season_of([{"query": "مناسك الحج", "impressions": 10}]) == "hajj"
    assert guards.season_of([{"query": "hajj packages", "impressions": 10}]) == "hajj"
    assert guards.season_of([{"query": "حجز فندق", "impressions": 10}]) is None  # "حجز" (rezervasyon) Hac değil
    assert guards.season_of([{"query": "umrah visa", "impressions": 10}]) is None  # umre yıl boyu, mevsimsel değil
