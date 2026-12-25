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

EN = ('---\nslug: "garden-care-april"\ntitle: "Garden Care in April"\n'
      'titleEn: "Garden Care in April: Watering, Pruning, What to Plant"\ntargetKeyword: "العناية بالحديقة في أبريل"\n'
      'published: "false"\n---\n\n## Overview\n\nApril in the garden is mild &amp; green.\n')
AR = ('\ufeff---\nslug: "garden-care-april"\ntitle: "Garden Care in April"\n'
      'titleAr: "العناية بالحديقة في أبريل: الري والتقليم"\npublished: "false"\n---\n\nنيسان في الحديقة معتدل.\n')
CITY = "# Örnek Şehirden Yola Çıkmak: Rota ve Maliyet\n\nÖrnek şehir çıkışlı rotalar anlatılır.\n"


def _repo(root: Path) -> Path:
    d = root / "plans" / "taslaklar"
    d.mkdir(parents=True)
    (d / "en-garden-care-april.md").write_bytes(EN.encode("utf-8"))
    (d / "ar-garden-care-april.md").write_bytes(AR.encode("utf-8"))
    kardelen = '---\nslug: "kardelen-cicegi-planting-guide"\ntitle: "Kardelen Çiçeği Planting Guide"\n---\n\nMetin.\n'
    (d / "tr-kardelen-cicegi-planting-guide.md").write_bytes(kardelen.encode("utf-8"))
    (d / "ornek-sehirden-yola-cikmak.md").write_bytes(CITY.encode("utf-8"))
    return root


def test_dil_onekli_dosyalar_birlesir_ve_baslik_okunur(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    assert staging.find_dirs(repo) == ["plans/taslaklar"]
    by = {d.slug: d for d in staging.scan(repo, ["plans/taslaklar"])}
    assert set(by) == {"garden-care-april", "kardelen-cicegi-planting-guide", "ornek-sehirden-yola-cikmak"}
    w = by["garden-care-april"]
    assert sorted(w.langs) == ["ar", "en"] and len(w.files) == 2
    assert w.titles["ar"].startswith("العناية") and w.titles["en"].endswith("Plant") and w.keyword
    # Ön bilgisi olmayan dosya: başlık "# ..." satırından.
    assert by["ornek-sehirden-yola-cikmak"].title == "Örnek Şehirden Yola Çıkmak: Rota ve Maliyet"


def test_karsilastirma_siniflari(tmp_path: Path) -> None:
    drafts = staging.scan(_repo(tmp_path), ["plans/taslaklar"])
    pages = [
        {"path": "/en/blog/garden-care-november",
         "title": "Garden Care in November 2026: Watering, Pruning, What to Plant"},
        {"path": "/blog/garden-care-november", "title": "العناية بالحديقة في نوفمبر 2026: الري والتقليم"},
        {"path": "/en/blog/kardelen-planting-tools-guide-2026", "title": "Kardelen Cicegi Planting Tools Guide 2026"},
        {"path": "/turlar/ornek-kategori/5-gunluk", "title": None},
        {"path": "/blog/ornek-sehirden-yola-cikmak-2026", "title": "Örnek şehirden yola çıkmak", "kind": "redirect"},
    ] + [{"path": f"/en/blog/x-{i}", "title": f"Garden tool guide {i}"} for i in range(30)]
    res = staging.compare(drafts, pages)
    # Aynı başlık kalıbındaki seri yazı (Nisan ≠ Kasım) benzer sayılmaz.
    assert res["garden-care-april"]["kind"] == "new"
    assert res["kardelen-cicegi-planting-guide"]["kind"] == "similar"
    assert res["kardelen-cicegi-planting-guide"]["matches"][0]["path"] == "/en/blog/kardelen-planting-tools-guide-2026"
    # Yıl eki yok sayılır; birleştirilmiş eski yazı da "aynı adres" sayılır.
    city = res["ornek-sehirden-yola-cikmak"]
    assert city["kind"] == "same_slug" and city["matches"][0]["kind"] == "redirect"
    assert staging.compare(drafts, []) == dict.fromkeys(res)        # taranmamış site: "yeni" denmez


def test_tek_ortak_kelime_benzer_sayilmaz() -> None:
    d = staging.StagingDraft(slug="tur-gunlugu", titles={"tr": "Tur Günlüğü"}, files=[], langs=[],
                             keyword="tur günlüğü")
    res = staging.compare([d], [{"path": "/turlar/ornek-kategori/5-gunluk", "title": None}])
    assert res["tur-gunlugu"] == {"kind": "new", "matches": []}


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
                  (pid, "https://ornekgezi.com/blog/ornek-sehirden-yola-cikmak", "/blog/ornek-sehirden-yola-cikmak",
                   "blog_article", "ok", 200, now, now, now))
    ov = {o["project_id"]: o for o in client.get("/api/blog/overview").json()}
    assert ov[pid]["staging"]["same_slug"] == 1 and ov[pid]["staging"]["unchecked"] == 0
    item = next(x for x in client.get(f"/api/blog/{pid}/posts").json()["staging"]["items"]
                if x["slug"] == "ornek-sehirden-yola-cikmak")
    assert item["check"]["matches"][0]["url"] == "https://ornekgezi.com/blog/ornek-sehirden-yola-cikmak"
    # Hazırlık klasörü olmayan proje: bölüm yok (None), sayı uydurulmaz.
    other = svc.projects.create({"name": "Boş", "primary_domain": "bos.test"})["id"]
    assert client.get(f"/api/blog/{other}/posts").json()["staging"] is None
