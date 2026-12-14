# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Hazırlık taslakları (sitenin blog sistemi dışındaki klasör) ve mükerrerlik denetimi."""

from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from pcc.blog import staging
from pcc.services import Services
from pcc.timeutil import now_iso

EN = ('---\nslug: "istanbul-weather-april"\ntitle: "Istanbul Weather in April"\n'
      'titleEn: "Istanbul Weather in April: Temps, Rain, What to Wear"\ntargetKeyword: "طقس اسطنبول في أبريل"\n'
      'published: "false"\n---\n\n## Overview\n\nApril in Istanbul is mild &amp; green.\n')
AR = ('\ufeff---\nslug: "istanbul-weather-april"\ntitle: "Istanbul Weather in April"\n'
      'titleAr: "طقس اسطنبول في أبريل: الحرارة والمطر"\npublished: "false"\n---\n\nنيسان في إسطنبول معتدل.\n')
CITY = "# Antalya'dan Umreye Gitmek: Uçuşlar ve Maliyet\n\nAntalya çıkışlı umre uçuşları anlatılır.\n"


def _repo(root: Path) -> Path:
    d = root / "plans" / "taslaklar"
    d.mkdir(parents=True)
    (d / "en-istanbul-weather-april.md").write_bytes(EN.encode("utf-8"))
    (d / "ar-istanbul-weather-april.md").write_bytes(AR.encode("utf-8"))
    sabiha = '---\nslug: "sabiha-gokcen-airport-guide"\ntitle: "Sabiha Gökçen Airport Guide"\n---\n\nMetin.\n'
    (d / "tr-sabiha-gokcen-airport-guide.md").write_bytes(sabiha.encode("utf-8"))
    (d / "antalya-den-umreye-gitmek.md").write_bytes(CITY.encode("utf-8"))
    return root


def test_dil_onekli_dosyalar_birlesir_ve_baslik_okunur(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    assert staging.find_dirs(repo) == ["plans/taslaklar"]
    by = {d.slug: d for d in staging.scan(repo, ["plans/taslaklar"])}
    assert set(by) == {"istanbul-weather-april", "sabiha-gokcen-airport-guide", "antalya-den-umreye-gitmek"}
    w = by["istanbul-weather-april"]
    assert sorted(w.langs) == ["ar", "en"] and len(w.files) == 2
    assert w.titles["ar"].startswith("طقس") and w.titles["en"].endswith("Wear") and w.keyword
    # Ön bilgisi olmayan dosya: başlık "# ..." satırından.
    assert by["antalya-den-umreye-gitmek"].title == "Antalya'dan Umreye Gitmek: Uçuşlar ve Maliyet"


def test_karsilastirma_siniflari(tmp_path: Path) -> None:
    drafts = staging.scan(_repo(tmp_path), ["plans/taslaklar"])
    pages = [
        {"path": "/en/blog/istanbul-weather-november",
         "title": "Istanbul Weather in November 2026: Temps, Rain, What to Wear"},
        {"path": "/blog/istanbul-weather-november", "title": "طقس اسطنبول في نوفمبر 2026: الحرارة والمطر"},
        {"path": "/en/blog/sabiha-airport-transfer-guide-2026", "title": "Sabiha Gokcen Airport Transfer Guide 2026"},
        {"path": "/umre-turlari/sure/5-gunluk", "title": None},
        {"path": "/blog/antalya-den-umreye-gitmek-2026", "title": "Antalya'dan umreye gitmek", "kind": "redirect"},
    ] + [{"path": f"/en/blog/x-{i}", "title": f"Istanbul hotel guide {i}"} for i in range(30)]
    res = staging.compare(drafts, pages)
    # Aynı başlık kalıbındaki seri yazı (Nisan ≠ Kasım) benzer sayılmaz.
    assert res["istanbul-weather-april"]["kind"] == "new"
    assert res["sabiha-gokcen-airport-guide"]["kind"] == "similar"
    assert res["sabiha-gokcen-airport-guide"]["matches"][0]["path"] == "/en/blog/sabiha-airport-transfer-guide-2026"
    # Yıl eki yok sayılır; birleştirilmiş eski yazı da "aynı adres" sayılır.
    city = res["antalya-den-umreye-gitmek"]
    assert city["kind"] == "same_slug" and city["matches"][0]["kind"] == "redirect"
    assert staging.compare(drafts, []) == dict.fromkeys(res)        # taranmamış site: "yeni" denmez


def test_tek_ortak_kelime_benzer_sayilmaz() -> None:
    d = staging.StagingDraft(slug="umre-gunlugu", titles={"tr": "Umre Günlüğü"}, files=[], langs=[],
                             keyword="umre günlüğü")
    res = staging.compare([d], [{"path": "/umre-turlari/sure/5-gunluk", "title": None}])
    assert res["umre-gunlugu"] == {"kind": "new", "matches": []}


def test_blog_merkezi_hazirlik_bolumu(client: TestClient, svc: Services, tmp_path: Path) -> None:
    repo = _repo(tmp_path / "ornekgezi")
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True, stdin=subprocess.DEVNULL)
    pid = svc.projects.create({"name": "Örnek Gezi", "primary_domain": "ornekgezi.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    body = client.get(f"/api/blog/{pid}/posts").json()
    st = body["staging"]
    assert st["dirs"] == ["plans/taslaklar"] and st["counts"]["all"] == 3
    assert st["counts"]["unchecked"] == 3                          # hiç taranmamış: karşılaştırma yok
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO pages(project_id, url, path, page_type, state, last_status, first_seen_at, last_seen_at,"
                  " last_checked_at) VALUES (?,?,?,?,?,?,?,?,?)",
                  (pid, "https://ornekgezi.com/blog/antalya-den-umreye-gitmek", "/blog/antalya-den-umreye-gitmek",
                   "blog_article", "ok", 200, now, now, now))
    ov = {o["project_id"]: o for o in client.get("/api/blog/overview").json()}
    assert ov[pid]["staging"]["same_slug"] == 1 and ov[pid]["staging"]["unchecked"] == 0
    item = next(x for x in client.get(f"/api/blog/{pid}/posts").json()["staging"]["items"]
                if x["slug"] == "antalya-den-umreye-gitmek")
    assert item["check"]["matches"][0]["url"] == "https://ornekgezi.com/blog/antalya-den-umreye-gitmek"
    # Hazırlık klasörü olmayan proje: bölüm yok (None), sayı uydurulmaz.
    other = svc.projects.create({"name": "Boş", "primary_domain": "bos.test"})["id"]
    assert client.get(f"/api/blog/{other}/posts").json()["staging"] is None
