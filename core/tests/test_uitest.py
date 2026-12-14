# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""UI Testleri — yapılandırma, cihaz × tema matrisi, sahte çalıştırıcı; gerçek tarayıcı testi yalnız yerel
(127.0.0.1) deneme sayfasına gider, gerçek siteye istek atılmaz."""

from __future__ import annotations

import pytest

from pcc.services import Services
from pcc.timeutil import now_iso
from pcc.uitest.runner import BrowserUnavailable, DisabledUiTestRunner, FakeUiTestRunner, UiCheckResult, UiTestError
from pcc.uitest.service import UiTestServiceError

_counter = [0]


def make_project(svc: Services) -> int:
    _counter[0] += 1
    return svc.projects.create({"name": f"UI {_counter[0]}", "primary_domain": f"ui{_counter[0]}.com",
                                "connections": []})["id"]


def add_page(svc: Services, pid: int, url: str, page_type: str = "home") -> None:
    now = now_iso()
    with svc.db.tx() as c:
        c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, sources_json, first_seen_at, last_seen_at, state)"
            " VALUES (?, ?, '/x', ?, '[]', ?, ?, 'ok')", (pid, url, page_type, now, now))


def test_default_config(svc: Services) -> None:
    pid = make_project(svc)
    cfg = svc.uitest.get_config(pid)
    assert cfg["dark_mode_method"] == "prefers-color-scheme"
    assert len(cfg["devices"]) == 4


def test_set_config_rejects_unknown_method(svc: Services) -> None:
    pid = make_project(svc)
    try:
        svc.uitest.set_config(pid, dark_mode_method="bilinmeyen")
    except UiTestServiceError:
        pass
    else:
        raise AssertionError("beklenen UiTestServiceError")


def test_set_config_persists_project_specific_dark_mode(svc: Services) -> None:
    pid = make_project(svc)
    svc.uitest.set_config(pid, dark_mode_method="class-localstorage", dark_mode_selector="html.dark",
                          devices=["mobile", "desktop"])
    cfg = svc.uitest.get_config(pid)
    assert cfg["dark_mode_method"] == "class-localstorage"
    assert cfg["dark_mode_selector"] == "html.dark"
    assert cfg["devices"] == ["mobile", "desktop"]


def test_disabled_runner_raises() -> None:
    try:
        DisabledUiTestRunner().run("https://ornek.com/", "mobile", "light")
    except UiTestError:
        pass
    else:
        raise AssertionError("beklenen UiTestError")


def test_run_without_browser_fails_run_with_turkish_note(svc: Services) -> None:
    """Tarayıcı yoksa kalan bileşimler denenmez; çalıştırma başarısız, hiçbir sonuç "geçti" sayılmaz."""
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/")
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["mobile", "desktop"])
    with pytest.raises(UiTestServiceError, match="Edge"):
        svc.uitest.run(pid, runner=DisabledUiTestRunner())
    latest = svc.uitest.latest(pid)
    assert latest["run"]["status"] == "failed"
    assert "Edge" in latest["run"]["note_tr"]
    assert latest["results"] == []


def test_page_error_is_recorded_and_others_continue(svc: Services) -> None:
    pid = make_project(svc)
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["desktop"])

    class HalfBroken(FakeUiTestRunner):
        def run(self, url: str, device: str, theme: str) -> UiCheckResult:
            if url.endswith("/kirik"):
                raise UiTestError("Sayfa HTTP 404 döndü")
            return super().run(url, device, theme)

    result = svc.uitest.run(pid, urls=["https://ornek.com/", "https://ornek.com/kirik"], runner=HalfBroken())
    assert (result["ok"], result["error"]) == (2, 2)
    rows = svc.uitest.latest(pid)["results"]
    assert {r["error_tr"] for r in rows if r["status"] == "error"} == {"Sayfa HTTP 404 döndü"}
    assert svc.uitest.latest(pid)["run"]["status"] == "done"


def test_pages_fall_back_to_homepage_and_are_limited(svc: Services) -> None:
    from pcc.uitest.model import UI_PAGE_LIMIT

    pid = make_project(svc)
    assert svc.uitest.pages(pid) == [f"https://ui{_counter[0]}.com/"]
    for i in range(UI_PAGE_LIMIT + 3):
        add_page(svc, pid, f"https://ornek.com/{i}", page_type=f"tip{i}")
    assert len(svc.uitest.pages(pid)) == UI_PAGE_LIMIT


def test_screenshot_and_details_are_stored(svc: Services) -> None:
    import hashlib

    pid = make_project(svc)
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["mobile"])
    jpeg = b"\xff\xd8\xff sahte-jpeg"
    digest = hashlib.sha256(jpeg).hexdigest()
    shot = UiCheckResult(digest, True, [], [], screenshot=jpeg,
                         details={"overflow_items": ["div.genis (120 px)"], "http_status": 200})
    runner = FakeUiTestRunner({("https://ornek.com/", "mobile", "light"): shot,
                               ("https://ornek.com/", "mobile", "dark"): shot})
    svc.uitest.run(pid, urls=["https://ornek.com/"], runner=runner)
    rows = svc.uitest.latest(pid)["results"]
    assert all(r["has_screenshot"] for r in rows)
    assert rows[0]["details"]["overflow_items"] == ["div.genis (120 px)"]
    assert svc.uitest.screenshot(pid, rows[0]["id"]) == jpeg
    assert len(list((svc.paths.screenshots / "uitest").glob("*.jpg"))) == 1   # aynı görüntü bir kez
    assert svc.uitest.screenshot(pid + 999, rows[0]["id"]) is None


def test_run_with_fake_runner_detects_overflow_and_contrast(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/")
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["mobile", "desktop"])
    runner = FakeUiTestRunner({
        ("https://ornek.com/", "mobile", "light"): UiCheckResult("h1", True, [], []),
        ("https://ornek.com/", "mobile", "dark"): UiCheckResult("h2", False, ["düşük kontrast: #ccc/#fff"], []),
        ("https://ornek.com/", "desktop", "light"): UiCheckResult("h3", False, [], []),
        ("https://ornek.com/", "desktop", "dark"): UiCheckResult("h4", False, [], ["TypeError: x"]),
    })
    result = svc.uitest.run(pid, runner=runner)
    assert result["checked"] == 4
    assert result["fail"] == 3
    assert result["ok"] == 1

    latest = svc.uitest.latest(pid)
    statuses = {(r["device"], r["theme"]): r["status"] for r in latest["results"]}
    assert statuses[("mobile", "light")] == "fail"
    assert statuses[("desktop", "light")] == "ok"


def test_run_results_unknown_run_raises(svc: Services) -> None:
    pid = make_project(svc)
    try:
        svc.uitest.run_results(pid, 9999)
    except UiTestServiceError:
        pass
    else:
        raise AssertionError("beklenen UiTestServiceError")


def test_latest_with_no_runs(svc: Services) -> None:
    pid = make_project(svc)
    latest = svc.uitest.latest(pid)
    assert latest["run"] is None
    assert latest["results"] == []


# --- gerçek tarayıcı (yalnız yerel deneme sayfası) ---------------------------------------------------------

_PAGE = """<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body { margin: 0; font: 16px sans-serif; background: #fff; color: #111; }
  .genis { width: 1200px; height: 20px; background: #eee; }
  .soluk { color: #c8c8c8; }
  @media (prefers-color-scheme: dark) { body { background: #111; color: #eee; } .soluk { color: #333; } }
</style></head><body>
<h1>Umre Rehberi</h1>
<p class="soluk">Düşük kontrastlı açıklama metni</p>
<p>Okunaklı metin</p>
<span class="soluk" aria-hidden="true">Süs yazısı</span>
<div class="genis"></div>
<p><span style="display:inline-block;background:#1a2a44;color:#fff;padding:2px 6px;">Soru</span>
Gerçek açık zeminde yüksek kontrastlı cevap metni</p>
<div style="display:grid;grid-template-rows:0fr;overflow:hidden;">
<div style="min-height:0;overflow:hidden"><p style="color:#fff;margin:0">Gizli akordiyon cevabı</p></div></div>
<table><tr><th style="background:#1B2D4F;color:#fff;padding:4px 8px;">Tablo başlığı</th></tr></table>
<script>console.error("deneme hatası"); undefinedFn();</script>
</body></html>"""

# Yumuşak kaydırmalı uzun sayfa: kontrast için kaydırılan sayfa ekran görüntüsünden önce anında başa dönmeli.
_LONG_PAGE = """<!doctype html><html lang="tr"><head><meta charset="utf-8">
<style>html { scroll-behavior: smooth; } body { margin: 0; } .ekran { height: 900px; }</style></head><body>
<h1>Sayfa başı</h1><div class="ekran"></div><div class="ekran"></div><div class="ekran"></div><div class="ekran"></div>
</body></html>"""


@pytest.fixture
def local_site():
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            pages = {"/": _PAGE, "/uzun": _LONG_PAGE}
            body = pages[self.path].encode("utf-8") if self.path in pages else b"yok"
            self.send_response(200 if self.path in pages else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_real_browser_detects_overflow_contrast_and_console(local_site: str, tmp_path) -> None:
    from pcc.uitest.browser import EdgeUiTestRunner, browser_path

    if browser_path() is None:
        pytest.skip("Edge/Chrome kurulu değil")
    runner = EdgeUiTestRunner(work_dir=tmp_path)
    try:
        light = runner.run(f"{local_site}/", "mobile", "light")
        dark = runner.run(f"{local_site}/", "mobile", "dark")
        with pytest.raises(UiTestError, match="404"):
            runner.run(f"{local_site}/yok", "desktop", "light")
        with pytest.raises(UiTestError, match="404"):            # koyu tema için yeniden istenmez
            runner.run(f"{local_site}/yok", "desktop", "dark")
    finally:
        runner.close()
    assert light.has_overflow and any("div.genis" in x for x in light.details["overflow_items"])
    assert light.details["viewport_width"] == 390
    assert any("Düşük kontrastlı" in x for x in light.contrast_issues)
    assert not any("Okunaklı" in x for x in light.contrast_issues)
    assert any("deneme hatası" in x for x in light.console_errors)
    assert any("undefinedFn" in x for x in light.console_errors)
    assert light.screenshot and light.screenshot[:2] == b"\xff\xd8" and light.details["http_status"] == 200
    assert any("Düşük kontrastlı" in x and "#333333" in x for x in dark.contrast_issues)   # koyu temada da soluk
    assert dark.screenshot_hash != light.screenshot_hash
    assert any("deneme hatası" in x for x in dark.console_errors)     # açılıştaki hata koyu temada da görünür
    assert not any("Süs yazısı" in x for x in light.contrast_issues + dark.contrast_issues)
    # zemin, elementsFromPoint yığınından değil en yakın OPAK atadan hesaplanır: kardeş etiket hapının
    # rengini almaz (1), tablo başlığının kendi arka planını doğru okur (2); kırpılan (0fr + overflow:hidden)
    # akordiyon metni ölçülemediği için hiç raporlanmaz (3).
    all_issues = light.contrast_issues + dark.contrast_issues
    assert not any("Gerçek açık" in x for x in all_issues)
    assert not any("Tablo ba" in x for x in all_issues)
    assert not any("Gizli akord" in x for x in all_issues)
    assert not list(tmp_path.iterdir())           # geçici profil silindi


def test_real_browser_screenshot_at_top_with_smooth_scroll(local_site: str, tmp_path) -> None:
    from pcc.uitest.browser import EdgeUiTestRunner, browser_path

    if browser_path() is None:
        pytest.skip("Edge/Chrome kurulu değil")
    runner = EdgeUiTestRunner(work_dir=tmp_path)
    try:
        runner.run(f"{local_site}/uzun", "desktop", "light")
        assert runner._js("scrollY") == 0       # yumuşak kaydırma sürerken ortadan görüntü alınmadı
    finally:
        runner.close()


def test_browser_unavailable_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    from pcc.uitest import browser

    monkeypatch.setenv("PCC_UITEST_BROWSER", "C:/yok/msedge.exe")
    assert browser.browser_path() is None
    with pytest.raises(BrowserUnavailable):
        browser.EdgeUiTestRunner()
