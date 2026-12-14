# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 48b: Play Console okuyucusu (Chrome ile salt-okunur). Ayrıştırıcılar kaydedilmiş HTML örnekleriyle
(`fixtures/play_console`), hizmet `FakePlayConsoleReader` ile, Chrome okuyucusunun gezinme sırası sahte CDP ile
denenir; gerçek Chrome'a ya da Play Console'a hiç çıkılmaz."""

from __future__ import annotations

import inspect
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import pytest

from pcc.appstore import console as console_mod
from pcc.appstore.console import (
    LOGIN_MSG,
    PAGE_JS,
    ChromePlayConsoleReader,
    FakePlayConsoleReader,
    app_result,
)
from pcc.appstore.console_parse import (
    classify_app_status,
    decide_status,
    describe_console,
    developer_ids,
    fold,
    issue_status,
    page_state,
    parse_app_list,
    parse_console_url,
    parse_date,
    parse_policy,
    parse_publishing,
)
from pcc.server_guard import permitted
from pcc.services import Services

FIX = Path(__file__).parent / "fixtures" / "play_console"
DEV = "5551234567890123456"
BASE = f"https://play.google.com/console/u/0/developers/{DEV}"


# ==== HTML örneği → sayfa betiğinin döndürdüğü biçim (PAGE_JS'in Python karşılığı) =============================
_BLOCK = {"div", "p", "li", "ul", "ol", "section", "main", "header", "nav", "h1", "h2", "h3", "h4", "table",
          "thead", "tbody", "tr", "console-table", "br"}


class _Node:
    def __init__(self, tag: str, attrs: dict[str, str], parent: _Node | None) -> None:
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children: list[_Node | str] = []

    def role(self) -> str:
        return self.attrs.get("role", "")

    def walk(self):
        yield self
        for c in self.children:
            if isinstance(c, _Node):
                yield from c.walk()

    def inner_text(self) -> str:
        out: list[str] = []

        def rec(n: _Node | str) -> None:
            if isinstance(n, str):
                out.append(re.sub(r"\s+", " ", n))
                return
            if n.tag in ("script", "style", "title", "head"):
                return
            cell = n.tag in ("td", "th") or n.role() in ("gridcell", "cell", "columnheader")
            block = n.tag in _BLOCK or n.role() in ("row", "listitem")
            if block:
                out.append("\n")
            for c in n.children:
                rec(c)
            if cell:
                out.append("\t")
            elif block:
                out.append("\n")

        rec(self)
        text = "".join(out)
        lines = [re.sub(r"[ ]+", " ", ln).strip(" ") for ln in text.split("\n")]
        return "\n".join(ln.strip("\t ") for ln in lines if ln.strip("\t "))

    def closest(self, pred) -> _Node | None:
        n: _Node | None = self
        while n is not None:
            if pred(n):
                return n
            n = n.parent
        return None


class _Tree(HTMLParser):
    VOID = frozenset({"img", "br", "meta", "input", "link", "hr"})

    def __init__(self) -> None:
        super().__init__()
        self.root = _Node("#doc", {}, None)
        self.cur = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, {k: v or "" for k, v in attrs}, self.cur)
        self.cur.children.append(node)
        if tag not in self.VOID:
            self.cur = node

    def handle_endtag(self, tag: str) -> None:
        n: _Node | None = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data: str) -> None:
        self.cur.children.append(data)


def page_from_html(name: str, url: str) -> dict[str, Any]:
    tree = _Tree()
    tree.feed((FIX / name).read_text(encoding="utf-8"))
    body = next((n for n in tree.root.walk() if n.tag == "body"), tree.root)
    links = []
    for a in body.walk():
        href = urljoin(url, a.attrs.get("href", "")) if a.tag == "a" else ""
        if not re.search(r"/console/(u/\d+/)?developers/\d+", href):
            continue
        row = a.closest(lambda n: n.role() in ("row", "listitem") or n.tag in ("tr", "li")) or a.parent or a
        links.append({"href": href, "text": a.inner_text(), "row": row.inner_text()})
    rows = []
    for r in body.walk():
        if r.role() != "row" and r.tag != "tr":
            continue
        cells = [c.inner_text() for c in r.walk() if c is not r and (
            c.tag in ("td", "th") or c.role() in ("gridcell", "cell", "columnheader"))]
        rows.append({"header": any(c.tag == "th" or c.role() == "columnheader" for c in r.walk()),
                     "cells": [c for c in cells if c], "text": r.inner_text()})
    return {"url": url, "title": "", "text": body.inner_text(), "links": links, "rows": [r for r in rows if r["text"]]}


# ==== saf ayrıştırıcılar ===========================================================================================
def test_fold_ve_tarih() -> None:
    assert fold("  İNCELEMEDE\tDeğişiklik ") == "incelemede değişiklik"
    assert fold("Yayınlandı") == "yayinlandi"
    assert parse_date("15 Kas 2026") == "2026-11-15"
    assert parse_date("Son tarih: 31 Ağustos 2027") == "2027-08-31"
    assert parse_date("Deadline: Nov 30, 2026") == "2026-11-30"
    assert parse_date("15.11.2026") == "2026-11-15"
    assert parse_date("2026-02-30") is None and parse_date("—") is None


def test_uygulama_durumu_turkce_ingilizce_ve_bilinmeyen() -> None:
    assert classify_app_status("Üretim\tYayınlandı") == "published"
    assert classify_app_status("Kapalı test\tReddedildi") == "rejected"
    assert classify_app_status("Update rejected") == "update_rejected"
    assert classify_app_status("Changes in review") == "update_in_review"
    assert classify_app_status("In review") == "in_review"
    assert classify_app_status("Not published") == "not_published"  # "published" sanılmaz
    assert classify_app_status("Yayından kaldırıldı") == "unpublished"
    assert classify_app_status("Askıya alındı") == "suspended"
    assert classify_app_status("12.480 · 21 Eki 2026") is None  # durum yok = okunmadı, "yayında" değil
    assert describe_console(None)["status_tr"] == "Okunmadı"
    assert describe_console("bilinmeyen-kod") == {"status_tr": "Bilinmeyen durum", "tone": "neutral", "notify": None}


def test_giris_ve_yetki_sayfalari_taninir() -> None:
    assert page_state("https://accounts.google.com/v3/signin/identifier?continue=x", "") == "giris"
    assert page_state("https://play.google.com/console/about/", "Play Console ile işinizi büyütün") == "giris"
    assert page_state("https://play.google.com/console/signup", "Geliştirici hesabı oluşturun") == "yetki"
    assert page_state(f"{BASE}/app-list", "Bu sayfaya erişiminiz yok") == "yetki"
    assert page_state(f"{BASE}/app-list", "Tüm uygulamalar") == "tamam"


def test_uygulama_listesi_kimlik_ve_durum() -> None:
    page = page_from_html("uygulama_listesi_tr.html", f"{BASE}/app-list")
    found = parse_app_list(page["links"], ["com.ornekseyahat.app", "com.ornekumre.app", "com.ornekkarayolu.app",
                                           "com.olmayan.app"])
    assert set(found) == {"com.ornekseyahat.app", "com.ornekumre.app", "com.ornekkarayolu.app"}
    sef = found["com.ornekseyahat.app"]
    # "com.ornekseyahat.app.beta" satırı (Taslak) "com.ornekseyahat.app" ile karışmaz
    assert sef["app_id"] == "4971234567890123451" and sef["developer_id"] == DEV
    assert sef["app_status"] == "published" and sef["app_status_text"] == "Üretim · Yayınlandı"
    assert found["com.ornekumre.app"]["app_status"] == "update_in_review"
    assert found["com.ornekkarayolu.app"]["app_status"] == "rejected"
    assert found["com.ornekkarayolu.app"]["app_status_text"] == "Kapalı test · Reddedildi"


def test_hesap_secimi_gelistirici_kimlikleri() -> None:
    page = page_from_html("hesap_secimi_tr.html", "https://play.google.com/console/u/0/developers")
    assert parse_app_list(page["links"], ["com.ornekseyahat.app"]) == {}
    assert developer_ids(page["links"]) == [DEV, "7770000000000000001"]


def test_play_console_adresi_elle() -> None:
    assert parse_console_url(f"https://play.google.com/console/u/2/developers/{DEV}/app/497/app-dashboard?tab=x") == {
        "account": 2, "developer_id": DEV, "app_id": "497"}
    assert parse_console_url(f"https://play.google.com/console/developers/{DEV}/app/497/") == {
        "account": 0, "developer_id": DEV, "app_id": "497"}
    assert parse_console_url(f"http://play.google.com/console/u/0/developers/{DEV}/app/497") is None
    assert parse_console_url(f"https://evil.example/console/u/0/developers/{DEV}/app/497") is None
    assert parse_console_url("rastgele metin") is None


def test_yayin_ozeti_incelemede() -> None:
    pub = parse_publishing(page_from_html("yayin_ozeti_incelemede_tr.html", f"{BASE}/app/2/publishing")["text"])
    assert pub["measured"] is True
    assert pub["in_review"] == ["Üretim · Sürüm 1.4.0 (42) yayını", "Mağaza girişi: Kısa açıklama (tr-TR)"]
    assert pub["not_sent"] == [] and pub["rejected"] == []
    assert decide_status("update_in_review", pub) == "update_in_review"
    assert decide_status("published", pub) == "update_in_review"
    assert decide_status("draft", pub) == "in_review"


def test_yayin_ozeti_reddedildi() -> None:
    pub = parse_publishing(page_from_html("yayin_ozeti_reddedildi_tr.html", f"{BASE}/app/3/publishing")["text"])
    assert pub["measured"] is True
    assert pub["rejected"] == ["Güncellemeniz reddedildi"]  # "reddedilirse" yardım cümlesi ret sayılmaz
    assert pub["in_review"] == []
    assert decide_status("testing", pub) == "rejected"
    assert decide_status("published", pub) == "update_rejected"


def test_durum_karari_okunmadi_ve_bilinmeyen() -> None:
    assert decide_status(None, None) is None
    assert decide_status(None, {"measured": False}) is None
    assert decide_status(None, {"measured": True, "in_review": [], "ready": [], "rejected": []}) == "unknown"
    assert decide_status("suspended", {"measured": True, "in_review": ["x"], "rejected": []}) == "suspended"
    assert decide_status("published", None) == "published"


def test_politika_tablosu_basliga_gore() -> None:
    page = page_from_html("politika_durumu_tr.html", f"{BASE}/app/3/policy-center")
    pol = parse_policy(page["text"], page["rows"])
    assert pol["measured"] is True
    by = {i["title"]: i for i in pol["issues"]}
    assert list(by) == ["Veri güvenliği formu eksik veya hatalı", "Hedef API düzeyi gereksinimi (API 35)",
                        "Yanıltıcı davranış politikası", "Fotoğraf ve video izinleri beyanı"]
    veri = by["Veri güvenliği formu eksik veya hatalı"]
    assert (veri["status_code"], veri["severity"], veri["deadline"]) == ("action_required", "warning", "2026-11-15")
    assert veri["status_text"] == "İşlem gerekli" and veri["detail"] == "Üretim, Kapalı test"
    assert by["Hedef API düzeyi gereksinimi (API 35)"]["deadline"] == "2027-08-31"
    ret = by["Yanıltıcı davranış politikası"]
    assert (ret["severity"], ret["deadline"]) == ("error", None)
    assert by["Fotoğraf ve video izinleri beyanı"]["severity"] == "resolved"


def test_politika_ingilizce_basliksiz_ve_bilinmeyen_durum() -> None:
    page = page_from_html("policy_status_en.html", f"{BASE}/app/9/policy-center")
    pol = parse_policy(page["text"], page["rows"])
    by = {i["title"]: i for i in pol["issues"]}
    fam = by["Families policy requirements"]
    assert (fam["severity"], fam["deadline"]) == ("warning", "2026-11-30")
    assert fam["deadline_text"] == "Deadline: Nov 30, 2026"
    assert by["Data safety section"]["severity"] == "resolved"
    ads = by["Ads declaration"]
    assert ads["severity"] == "unknown" and ads["status_tr"] == "Bilinmiyor"  # tanınmayan durum "sorun yok" değil


def test_politika_sorun_yok_ancak_acikca_yazildiysa() -> None:
    none = page_from_html("politika_sorun_yok_tr.html", f"{BASE}/app/1/policy-center")
    pol = parse_policy(none["text"], none["rows"])
    assert pol == {"measured": True, "issues": [], "none_text": "politika sorunu yok"}
    loading = page_from_html("politika_yukleniyor_tr.html", f"{BASE}/app/1/policy-center")
    pol = parse_policy(loading["text"], loading["rows"])
    assert pol["measured"] is False and pol["issues"] == []  # okunmadı; "sorun yok" denmez (kural 6)
    assert pol["reason"] == "Politika durumu sayfası tanınmadı"
    assert issue_status("Bekliyor") == (None, "unknown")


def test_uygulama_sonucu_giris_sayfasi() -> None:
    info = {"hesap": 0, "developer_id": DEV, "app_id": "3", "app_status": "rejected", "app_status_text": "Reddedildi"}
    ok = app_result(info, page_from_html("yayin_ozeti_reddedildi_tr.html", f"{BASE}/app/3/publishing"),
                    page_from_html("politika_durumu_tr.html", f"{BASE}/app/3/policy-center"))
    assert ok["publishing"]["rejected"] and ok["policy"]["measured"] and len(ok["policy"]["issues"]) == 4
    login = app_result(info, {"url": "https://accounts.google.com/ServiceLogin", "text": "Oturum açın"},
                       {"hata": "giris"})
    assert login["publishing"] == {"measured": False, "hata": LOGIN_MSG}
    assert login["policy"] == {"measured": False, "hata": LOGIN_MSG}


# ==== salt-okunur: sayfa betiği ve Chrome okuyucusu hiçbir şeye tıklamaz / yazmaz ===============================
def test_okuyucu_tiklamaz_yazmaz() -> None:
    js = PAGE_JS.lower()
    for bad in (".click(", "dispatchevent", ".focus(", ".value =", ".value=", "submit(", "inserttext",
                "execcommand", "keydown", "keyup"):
        assert bad not in js, bad
    source = inspect.getsource(console_mod)
    for bad in ("Input.", "dispatchKeyEvent", "insertText", ".click()", "DOM.setAttribute", "Runtime.callFunctionOn"):
        assert bad not in source, bad


class _FakeCdp:
    """Sahte CDP: Page.navigate adresine göre örnek HTML'i 'okur'; çağrılan her yöntem kaydedilir."""

    def __init__(self, pages: dict[str, dict[str, Any]], login_redirect: set[int]) -> None:
        self.pages = pages
        self.login_redirect = login_redirect
        self.url = "about:blank"
        self.methods: list[str] = []
        self.navigated: list[str] = []

    def cmd(self, method: str, params: dict[str, Any] | None = None, session: str | None = None,
            timeout: float = 60) -> dict[str, Any]:
        self.methods.append(method)
        if method == "Target.createTarget":
            return {"targetId": "sekme"}
        if method == "Target.attachToTarget":
            return {"sessionId": "oturum"}
        if method == "Page.navigate":
            url = str((params or {})["url"])
            self.navigated.append(url)
            m = re.search(r"/console/u/(\d+)/", url)
            self.url = ("https://accounts.google.com/AccountChooser" if m and int(m[1]) in self.login_redirect
                        else url)
            return {}
        if method == "Runtime.evaluate":
            if self.url.startswith("https://accounts."):
                return {"result": {"value": {"hata": "giris"}}}
            page = self.pages.get(self.url) or {"url": self.url, "text": "Sayfa bulunamadı", "links": [], "rows": []}
            return {"result": {"value": page}}
        return {}

    def js(self, session: str, expression: str, timeout: float = 20) -> Any:
        return f"{self.url}|complete"

    def close(self) -> None:
        self.methods.append("close")


def _chrome_reader(fake: _FakeCdp) -> ChromePlayConsoleReader:
    reader = ChromePlayConsoleReader(9333, Path("."))
    reader._connect = lambda: (False, fake)  # type: ignore[method-assign]
    return reader


def test_chrome_okuyucu_yalniz_gezinir_ve_okur() -> None:
    app3 = f"{BASE}/app/4971234567890123453"
    pages = {
        "https://play.google.com/console/u/0/developers": page_from_html(
            "uygulama_listesi_tr.html", "https://play.google.com/console/u/0/developers"),
        f"{app3}/publishing": page_from_html("yayin_ozeti_reddedildi_tr.html", f"{app3}/publishing"),
        f"{app3}/policy-center": page_from_html("politika_durumu_tr.html", f"{app3}/policy-center"),
    }
    fake = _FakeCdp(pages, login_redirect={1, 2, 3})
    got: dict[str, dict[str, Any]] = {}
    _chrome_reader(fake).read_apps(["com.ornekkarayolu.app", "com.yok.app"], {}, lambda p, r: got.update({p: r}),
                                   stop=lambda: False)
    assert set(fake.methods) <= {"Target.createTarget", "Target.attachToTarget", "Page.navigate", "Runtime.evaluate",
                                 "Target.closeTarget", "close"}
    assert all(u.startswith("https://play.google.com/console/") for u in fake.navigated)
    kar = got["com.ornekkarayolu.app"]
    assert kar["app_id"] == "4971234567890123453" and kar["app_status"] == "rejected"
    assert kar["publishing"]["rejected"] and len(kar["policy"]["issues"]) == 4
    assert got["com.yok.app"] == {"hata": "bulunamadi"}


def test_chrome_okuyucu_giris_yoksa_notloggedin() -> None:
    from pcc.indexing.chrome import NotLoggedIn

    fake = _FakeCdp({}, login_redirect={0, 1, 2, 3})
    with pytest.raises(NotLoggedIn):
        _chrome_reader(fake).read_apps(["com.ornekseyahat.app"], {}, lambda p, r: None, stop=lambda: False)


# ==== hizmet: saklama, bildirim, denetim kaydı ======================================================================
def _result(app_status: str | None = "published", *, pub: dict[str, Any] | None = None,
            issues: list[dict[str, Any]] | None = None, policy_measured: bool = True) -> dict[str, Any]:
    pub = pub if pub is not None else {"measured": True, "in_review": [], "ready": [], "not_sent": [], "rejected": []}
    policy = ({"measured": True, "issues": issues or [], "none_text": None if issues else "politika sorunu yok"}
              if policy_measured else {"measured": False, "hata": "Politika durumu sayfası tanınmadı"})
    return {"hesap": 0, "developer_id": DEV, "app_id": "4971", "link_source": "list", "app_status": app_status,
            "app_status_text": "Üretim · Yayınlandı", "publishing": pub, "policy": policy}


def _issue(title: str, severity: str = "warning", code: str | None = "action_required",
           deadline: str | None = "2026-11-15") -> dict[str, Any]:
    return {"key": fold(title), "title": title, "status_code": code, "status_tr": "İşlem gerekli",
            "status_text": "İşlem gerekli", "severity": severity, "deadline": deadline,
            "deadline_text": "15 Kas 2026" if deadline else None, "detail": "Üretim"}


def _android(svc: Services, store_id: str = "com.ornek.umre") -> dict[str, Any]:
    p = svc.projects.create({"name": "Umre"})
    return svc.appstore.add(p["id"], "android", store_id, "Örnek Umre")


def _notes(svc: Services, kind: str) -> list[dict[str, Any]]:
    return svc.db.query("SELECT title_tr, severity FROM notifications WHERE kind=? ORDER BY id", (kind,))


def test_okunmamis_uygulama_okunmadi_gorunur(svc: Services) -> None:
    listing = _android(svc)
    c = svc.appstore.views.list_apps()[0]["console"]
    assert c["status_code"] is None and c["status_tr"] == "Okunmadı"
    assert c["active_issues"] is None and c["policy_read_at"] is None  # "sorun yok" değil
    ios_p = svc.projects.create({"name": "iOS"})
    ios = svc.appstore.add(ios_p["id"], "ios", "com.ornek.ios")
    assert svc.appstore.views.detail(ios["id"])["console"] is None
    assert svc.appstore.views.detail(listing["id"])["console"]["issues"] == []


def test_ret_ve_politika_sorunu_bildirim_ve_denetim(svc: Services) -> None:
    listing = _android(svc)
    pub = {"measured": True, "in_review": [], "ready": [], "not_sent": [], "rejected": ["Güncellemeniz reddedildi"]}
    fake = FakePlayConsoleReader({"com.ornek.umre": _result("published", pub=pub, issues=[
        _issue("Veri güvenliği formu"), _issue("Yanıltıcı davranış", "error", "rejected", None),
        _issue("Eski sorun", "resolved", "resolved", None)])})
    svc.appstore.console.reader = fake
    out = svc.appstore.console.read_all()
    assert out == {"apps": 1, "read": 1, "failed": 0, "issues_new": 3}
    d = svc.appstore.views.detail(listing["id"])["console"]
    assert d["status_code"] == "update_rejected" and d["tone"] == "bad" and d["status_read_at"]
    assert d["active_issues"] == 2 and d["worst"] == "error"
    assert d["review"]["rejected"] == ["Güncellemeniz reddedildi"]
    assert d["console_url"] == f"{BASE}/app/4971/publishing"
    # ret ilk okumada da bildirilir; çözülmüş sorun bildirilmez
    assert _notes(svc, "appstore.status") == [{"title_tr": "Örnek Umre: Play Console — Güncelleme reddedildi",
                                               "severity": "error"}]
    titles = [n["title_tr"] for n in _notes(svc, "appstore.policy")]
    assert titles == ["Örnek Umre: Play Console politika sorunu — Veri güvenliği formu",
                      "Örnek Umre: Play Console politika sorunu — Yanıltıcı davranış"]
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='appstore.console.read'") == 1
    # ikinci okuma: aynı sonuç yeni bildirim üretmez
    svc.appstore.console.read_all()
    assert len(_notes(svc, "appstore.policy")) == 2 and len(_notes(svc, "appstore.status")) == 1


def test_ikinci_okuma_gecis_kaybolan_sorun_silinmez(svc: Services) -> None:
    listing = _android(svc)
    fake = FakePlayConsoleReader({"com.ornek.umre": _result("published", issues=[_issue("Veri güvenliği formu")])})
    svc.appstore.console.reader = fake
    svc.appstore.console.read_all()
    assert _notes(svc, "appstore.status") == []  # ilk okumada "yayında" bildirilmez
    fake.results["com.ornek.umre"] = _result("published", pub={
        "measured": True, "in_review": ["Üretim · Sürüm 1.5.0"], "ready": [], "not_sent": [], "rejected": []},
        issues=[_issue("Hedef API düzeyi", "warning")])
    svc.appstore.console.read_all()
    d = svc.appstore.views.detail(listing["id"])["console"]
    assert d["status_code"] == "update_in_review"
    assert _notes(svc, "appstore.status") == [{"title_tr": "Örnek Umre: Play Console — Güncelleme incelemede",
                                               "severity": "info"}]
    by = {i["title"]: i for i in d["issues"]}
    assert by["Veri güvenliği formu"]["present"] is False and by["Veri güvenliği formu"]["gone_at"]  # kural 2
    assert by["Hedef API düzeyi"]["present"] is True
    assert d["active_issues"] == 1
    kinds = [e["kind"] for e in d["events"]]
    assert "issue_gone" in kinds and "issue_new" in kinds and kinds.count("status") == 2
    assert fake.known[-1] == {"com.ornek.umre": {"account": 0, "developer_id": DEV, "app_id": "4971",
                                                 "manual": False}}


def test_kismi_okuma_eski_degeri_ezmez(svc: Services) -> None:
    listing = _android(svc)
    fake = FakePlayConsoleReader({"com.ornek.umre": _result("published", issues=[_issue("Veri güvenliği formu")])})
    svc.appstore.console.reader = fake
    svc.appstore.console.read_all()
    first = svc.appstore.views.detail(listing["id"])["console"]
    fake.results["com.ornek.umre"] = _result(None, pub={"measured": False, "hata": "Play Console sayfası okunamadı"},
                                             policy_measured=False)
    svc.appstore.console.read_all()
    d = svc.appstore.views.detail(listing["id"])["console"]
    assert d["status_code"] == "published" and d["status_read_at"] == first["status_read_at"]
    assert d["active_issues"] == 1  # önceki okuma korunur; tarihleriyle gösterilir
    assert "Yayın durumu okunamadı" in d["last_error"] and "Politika durumu okunamadı" in d["last_error"]


def test_giris_yoksa_turkce_ileti_bildirim_is_cokmez(svc: Services) -> None:
    listing = _android(svc)
    svc.appstore.console.reader = FakePlayConsoleReader(logged_in=False)
    out = svc.appstore.console.read_all()
    assert out["error_tr"] == LOGIN_MSG and out["read"] == 0
    c = svc.appstore.views.detail(listing["id"])["console"]
    assert c["last_error"] == LOGIN_MSG and c["status_tr"] == "Okunmadı"
    assert _notes(svc, "appstore.console") == [{"title_tr": "Play Console okunamadı: giriş gerekli",
                                                "severity": "warning"}]
    svc.appstore.console.read_all()
    assert len(_notes(svc, "appstore.console")) == 1  # günde bir


def test_chrome_profili_yoksa_chrome_acilmaz(svc: Services) -> None:
    _android(svc)
    out = svc.appstore.console.read_all()  # okuyucu yok, profil klasörü yok → giriş iletisi, Chrome başlatılmaz
    assert out["error_tr"] == LOGIN_MSG


def test_bulunamayan_uygulama_ve_elle_baglama(svc: Services, client: Any) -> None:
    listing = _android(svc)
    fake = FakePlayConsoleReader({})
    svc.appstore.console.reader = fake
    svc.appstore.console.read_all()
    c = svc.appstore.views.detail(listing["id"])["console"]
    assert "bulunamadı" in c["last_error"] and c["linked"] is False
    r = client.put(f"/api/apps/{listing['id']}/console-link", json={"url": "https://ornek.com/x"})
    assert r.status_code == 400 and "Adres tanınmadı" in r.json()["detail"]
    r = client.put(f"/api/apps/{listing['id']}/console-link",
                   json={"url": f"https://play.google.com/console/u/1/developers/{DEV}/app/4979/app-dashboard"})
    assert r.status_code == 200, r.text
    svc.appstore.console.read_all()
    assert fake.known[-1]["com.ornek.umre"] == {"account": 1, "developer_id": DEV, "app_id": "4979", "manual": True}
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='appstore.console.link'") == 1


def test_api_tetikleme_ve_is(svc: Services, client: Any) -> None:
    listing = _android(svc)
    p = svc.projects.create({"name": "iOS"})
    ios = svc.appstore.add(p["id"], "ios", "com.ornek.ios")
    r = client.post("/api/apps/console/read", json={})
    assert r.status_code == 202, r.text
    job = svc.queue.get(r.json()["job_id"])
    assert job["kind"] == "appstore.console" and job["payload"] == {"manual": True}
    r = client.post(f"/api/apps/{listing['id']}/console/read", json={})
    assert r.status_code == 202 and svc.queue.get(r.json()["job_id"])["payload"]["listing_ids"] == [listing["id"]]
    assert client.post(f"/api/apps/{ios['id']}/console/read", json={}).status_code == 400
    assert client.get(f"/api/apps/{listing['id']}").json()["console"]["status_tr"] == "Okunmadı"
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='appstore.console.start'") == 2


def test_zamanlanmis_is_ayar_kapaliysa_atlar(svc: Services) -> None:
    from pcc.appstore.jobs import console_job

    _android(svc)
    svc.appstore.console.reader = FakePlayConsoleReader({"com.ornek.umre": _result()})

    class Ctx:
        def __init__(self, payload: dict[str, Any]) -> None:
            self.svc, self.payload = svc, payload

        def progress(self, *a: Any, **k: Any) -> None: ...

        def cancelled(self) -> bool:
            return False

    svc.settings.update({"appstore.console_enabled": False})
    assert console_job(Ctx({}))["skipped_tr"]  # type: ignore[arg-type]
    assert console_job(Ctx({"manual": True}))["read"] == 1  # type: ignore[arg-type]
    svc.scheduler.ensure_defaults()
    row = svc.db.one("SELECT job_kind, enabled, params_json FROM schedules WHERE key='appstore.console'")
    assert row["job_kind"] == "appstore.console" and row["enabled"] == 0
    assert json.loads(row["params_json"]) == {"at_tr": "08:15"}
    spec = svc.registry.get("appstore.console")
    assert spec.resource == "indexing-send" and spec.agent_needs is not None


def test_rol_tablosu() -> None:
    assert not permitted("editor", "POST", "/api/apps/console/read")
    assert not permitted("editor", "POST", "/api/apps/5/console/read")
    assert not permitted("editor", "PUT", "/api/apps/5/console-link")
    assert not permitted("viewer", "POST", "/api/apps/5/console/read")
    assert permitted("viewer", "GET", "/api/apps/5")
    assert permitted("admin", "POST", "/api/apps/console/read")
