# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yapay zekâ ile kurulum: plan şeması, istem, oturum, uygulama, yetki ve belirteç sızıntısı.

Gerçek yardımcı başlatılmaz: oturum testlerinde `claude` yerine geçici klasördeki sahte bir `.cmd` çalışır."""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import TOKEN, wait_for
from pcc.app import create_app
from pcc.server_guard import permitted
from pcc.services import Services
from pcc.setup import SetupError
from pcc.setup_assistant import (
    FIRST_PROMPT,
    MAX_PLAN_BYTES,
    MAX_PLAN_CHARS,
    MAX_PROJECTS,
    PLAN_FILE,
    PLAN_SCHEMA,
    PROMPT_FILE,
    SetupPlanChanged,
    SetupPlanInvalid,
    parse_plan,
    plan_digest,
)
from pcc.strategy.schema import StrategyValidationError, load_text
from pcc.terminal import catalog
from pcc.terminal.service import BUFFER_BYTES
from test_server import CSRF, SERVER_URL, add_user, enroll, server_services

API = "/api/setup/assistant"
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="oturum yalnız Windows'ta açılır")


def project(**kw: Any) -> dict[str, Any]:
    return {"name": "Örnek", "domain": "ornek.com", "folder": None, "first_crawl": True, **kw}


def plan(*projects: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {"schema": PLAN_SCHEMA, "purposes": ["site"], "projects": list(projects), "notes": "", **kw}


def dumps(p: dict[str, Any]) -> str:
    return json.dumps(p, ensure_ascii=False)


def errors_of(text: str) -> list[dict[str, str]]:
    with pytest.raises(SetupPlanInvalid) as exc:
        parse_plan(text)
    assert exc.value.errors
    return exc.value.errors


def work_folder(svc: Services) -> Path:
    """Oturum açılmış gibi: yardımcının çalıştığı klasör."""
    return svc.setup_assistant._new_folder()


def state_of(svc: Services) -> tuple[int, int, int]:
    return (svc.db.scalar("SELECT count(*) FROM projects"), svc.db.scalar("SELECT count(*) FROM jobs"),
            svc.db.scalar("SELECT count(*) FROM audit_logs"))


# --- şema ------------------------------------------------------------------------------------------------------
def test_valid_plan_is_normalized() -> None:
    p = parse_plan(dumps(plan(project(domain="https://www.Ornek.com/iletisim"), purposes=["blog", "site", "blog"],
                              notes="  satır 1\r\nsatır\t2 ")))
    assert p.projects[0].domain == "www.ornek.com" and p.purposes == ["site", "blog"]
    assert p.notes == "satır 1\nsatır 2"
    assert parse_plan(dumps(plan(purposes=["site", "hepsi"]))).purposes == ["hepsi"]


def test_plan_in_a_single_code_block_is_accepted() -> None:
    body = json.dumps(plan(project()), indent=2)
    assert plan_digest(parse_plan(f"Plan hazır:\r\n```json\r\n{body}\r\n```\nOnaylayın.")) == plan_digest(
        parse_plan("\ufeff" + body))
    assert "birden çok" in errors_of(f"```json\n{body}\n```\n```json\n{body}\n```")[0]["message"]


@pytest.mark.parametrize("text", [
    "", "   ", "merhaba", "[]", "null", "{", '{"schema": ', dumps(plan(project()))[:-5], "```json\n```",
    "\x00", '{"a": 1, "a": 2', "[" * 5000, '{"a":' * 3000 + "1" + "}" * 3000,
    '{"schema": ' + "9" * 5000 + "}", dumps(plan(project(name="a" * MAX_PLAN_CHARS))),
], ids=lambda t: repr(t[:12]))
def test_broken_huge_and_deep_documents_are_refused_in_turkish(text: str) -> None:
    for e in errors_of(text):
        assert e["message"] and len(e["message"]) <= 300 and "\n" not in e["message"]
        assert not re.search(r"\b(expected|expecting|invalid|input should|exceeds)\b", e["message"], re.I)


def test_load_text_reports_unreadable_number_as_validation_error() -> None:
    with pytest.raises(StrategyValidationError):
        load_text('{"a": ' + "9" * 5000 + "}", "json")


@pytest.mark.parametrize("field", ["delete", "publish", "users", "rules", "api_key", "password", "command", "token"])
def test_unknown_fields_are_refused_everywhere(field: str) -> None:
    assert errors_of(dumps(plan(project(), **{field: "x"})))[0]["path"].startswith(field)
    assert field in errors_of(dumps(plan(project(**{field: "x"}))))[0]["path"]


@pytest.mark.parametrize("bad", [
    {"schema": "devkubbe.setup-plan/v2"}, {"purposes": ["yonetim"]}, {"purposes": []}, {"purposes": "site"},
    {"projects": None}, {"projects": {}}, {"notes": "a" * 501}, {"notes": 5}, {"notes": "gizli\u202emetin"},
    {"projects": [project(name=f"P{i}", domain=f"p{i}.ornek.com") for i in range(MAX_PROJECTS + 1)]},
])
def test_bad_top_level_values(bad: dict[str, Any]) -> None:
    errors_of(dumps({**plan(), **bad}))


@pytest.mark.parametrize("bad", [
    {"name": ""}, {"name": "a" * 121}, {"name": "a\nb"}, {"name": "a\u200bb"}, {"first_crawl": "true"},
    {"first_crawl": 1}, {"domain": None}, {"domain": "alan adı değil"}, {"domain": "http://"}, {"domain": 5},
    {"folder": "goreli\\yol"}, {"folder": "..\\ust"}, {"folder": "C:\\projeler\\..\\Windows"},
    {"folder": "C:/projeler/../Windows"}, {"folder": "\\\\sunucu\\paylasim"}, {"folder": "//sunucu/paylasim"},
    {"folder": "\\\\?\\C:\\x"}, {"folder": "\\\\.\\pipe\\x"}, {"folder": "C:goreli"}, {"folder": "\\kok"},
    {"folder": "C:\\a|b"}, {"folder": "C:\\site:akis"}, {"folder": "C:\\a\u202eb"}, {"folder": "C:\\" + "a" * 1000},
])
def test_bad_project_values(bad: dict[str, Any]) -> None:
    errors_of(dumps(plan(project(**bad))))


def test_lone_surrogate_is_refused() -> None:
    errors_of(json.dumps(plan(notes="\ud800")))


def test_missing_field_and_duplicates() -> None:
    without = project()
    del without["first_crawl"]
    assert "first_crawl" in errors_of(dumps(plan(without)))[0]["path"]
    assert "alan adı" in errors_of(dumps(plan(project(), project(domain="www.ornek.com"))))[0]["message"]
    same = [project(domain=None, folder="C:\\projeler\\a"), project(name="B", domain=None, folder="C:/projeler/a/")]
    if sys.platform == "win32":
        assert "klasör" in errors_of(dumps(plan(*same)))[0]["message"]


def test_digest_follows_content_not_formatting() -> None:
    a = plan(project())
    base = plan_digest(parse_plan(dumps(a)))
    assert re.fullmatch(r"[0-9a-f]{64}", base) and plan_digest(parse_plan(json.dumps(a, indent=4))) == base
    for other in (plan(project(first_crawl=False)), plan(project(name="Başka")), plan(project(), notes="x"),
                  plan(project(), purposes=["blog"]), plan(project(domain="ornek.net"))):
        assert plan_digest(parse_plan(dumps(other))) != base


# --- istem -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("lang", ["tr", "en"])
@pytest.mark.parametrize("server", [False, True])
@pytest.mark.parametrize("to_file", [False, True])
def test_prompt_example_is_a_valid_plan(svc: Services, lang: str, server: bool, to_file: bool) -> None:
    svc.cfg.mode = "server" if server else "desktop"
    text = svc.setup_assistant.prompt(lang, to_file=to_file)["text"]
    example = parse_plan("```json\n" + re.findall(r"```json\n(.*?)```", text, re.S)[0] + "```")
    assert example.projects and all(p.folder is None for p in example.projects) == server
    assert "@@" not in text and PLAN_SCHEMA in text and (PLAN_FILE in text) == to_file


def test_prompt_states_limits_and_carries_no_private_data(svc: Services, tmp_path: Path) -> None:
    svc.projects.create({"name": "Gizli Müşteri", "slug": "gizli-musteri", "primary_domain": "gizli-musteri.com"},
                        actor="test")
    tr, en = (svc.setup_assistant.prompt(x)["text"] for x in ("tr", "en"))
    for text in (tr, en):
        for secret in (TOKEN, "Gizli Müşteri", "gizli-musteri", str(tmp_path), str(svc.paths.root), Path.home().name):
            assert secret not in text
    for word in ("parola", "anahtar", "Google", "talimat", "silme", "uydurma"):
        assert word.lower() in tr.lower(), word
    for word in ("password", "key", "Google", "instruction", "delete", "guess"):
        assert word.lower() in en.lower(), word


def test_prompt_endpoint_uses_request_language(client: TestClient) -> None:
    assert client.get(f"{API}/prompt").json()["lang"] == "tr"
    assert client.get(f"{API}/prompt", headers={"Accept-Language": "en"}).json()["lang"] == "en"
    assert client.get(f"{API}/prompt?lang=en").json()["lang"] == "en"
    assert client.get(f"{API}/prompt?lang=de").status_code == 422


# --- planı okuma -----------------------------------------------------------------------------------------------
def test_file_plan_is_shown_but_starts_nothing(svc: Services) -> None:
    sa = svc.setup_assistant
    assert sa.read_plan()["state"] == "none"
    folder = work_folder(svc)
    assert sa.read_plan()["state"] == "none"
    before = state_of(svc)
    (folder / PLAN_FILE).write_text(dumps(plan(project())), encoding="utf-8")
    view = sa.read_plan()
    assert view["state"] == "ready" and view["source"] == "file" and view["written_at"] and len(view["digest"]) == 64
    assert view["plan"]["counts"] == {"new": 1, "exists": 0, "problem": 0}
    assert view["plan"]["projects"][0]["will_crawl"] is True
    assert state_of(svc) == before  # dosyanın oluşması ve okunması hiçbir şeyi başlatmaz
    (folder / PLAN_FILE).write_text(dumps(plan(project())), encoding="utf-16")  # PowerShell 5 yönlendirmesi
    assert sa.read_plan()["digest"] == view["digest"]


def test_bad_files_are_reported_not_raised(svc: Services) -> None:
    f = work_folder(svc) / PLAN_FILE
    for raw in (b"", b"{", b"\xff\xfe\x00", b"\xe7\xfe", b"x" * (MAX_PLAN_BYTES + 10), b"{}"):
        f.write_bytes(raw)
        view = svc.setup_assistant.read_plan()
        assert view["state"] == "invalid" and view["errors"] and view["plan"] is None and view["digest"] is None


def test_only_the_newest_and_recent_folder_is_read(svc: Services) -> None:
    sa = svc.setup_assistant
    old = sa.base / "20200101-000000000000-0123abcd"
    old.mkdir(parents=True)
    (old / PLAN_FILE).write_text(dumps(plan(project())), encoding="utf-8")
    (sa.base / "zzz").mkdir()
    (sa.base / "zzz" / PLAN_FILE).write_text(dumps(plan(project())), encoding="utf-8")
    assert sa.read_plan()["state"] == "none"  # eski oturumun ve yabancı klasörün planı okunmaz
    first = work_folder(svc)
    (first / PLAN_FILE).write_text(dumps(plan(project())), encoding="utf-8")
    assert sa.read_plan()["state"] == "ready"
    work_folder(svc)
    assert sa.read_plan()["state"] == "none"


@windows_only
def test_plan_folder_junction_is_refused(svc: Services, tmp_path: Path) -> None:
    import _winapi

    target = tmp_path / "baska-yer"
    target.mkdir()
    (target / PLAN_FILE).write_text(dumps(plan(project())), encoding="utf-8")
    folder = work_folder(svc)
    folder.rmdir()
    _winapi.CreateJunction(str(target), str(folder))
    view = svc.setup_assistant.read_plan()
    assert view["state"] == "invalid" and "bağlantı" in view["errors"][0]["message"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows yolları")
def test_folder_problems_and_escapes(svc: Services, tmp_path: Path) -> None:
    import _winapi

    link = tmp_path / "baglanti"
    _winapi.CreateJunction(str(svc.paths.root), str(link))  # veri klasörüne masum görünen adla ulaşma
    cases = {str(tmp_path / "yok"): "bulunamadı", str(svc.paths.root): "veri klasörü", str(link): "veri klasörü",
             str(svc.setup_assistant.base.parent / "logs"): "veri klasörü", str(tmp_path): "veri klasörü",
             Path(tmp_path).anchor: "geniş", str(Path.home()): "geniş",
             os.environ["SYSTEMROOT"] + "\\System32": "Windows klasörü"}
    (svc.paths.root / "logs").mkdir(exist_ok=True)
    for folder, expected in cases.items():
        view = svc.setup_assistant.check_text(dumps(plan(project(folder=folder))))
        row = view["plan"]["projects"][0]
        assert row["state"] == "problem" and expected in row["problem_tr"], folder
        out = svc.setup_assistant.apply(source="text", digest=view["digest"], text=dumps(plan(project(folder=folder))))
        assert out["results"][0]["state"] == "failed" and expected in out["results"][0]["error_tr"]
    assert svc.db.scalar("SELECT count(*) FROM projects") == 0


# --- uygulama --------------------------------------------------------------------------------------------------
def apply_text(svc: Services, p: dict[str, Any]) -> dict[str, Any]:
    digest = svc.setup_assistant.check_text(dumps(p))["digest"]
    return svc.setup_assistant.apply(source="text", digest=digest, text=dumps(p))


def test_apply_creates_projects_and_only_requested_crawls(svc: Services, tmp_path: Path) -> None:
    (tmp_path / "kod").mkdir()
    out = apply_text(svc, plan(
        project(), project(name="Blog", domain="blog.ornek.com", first_crawl=False),
        project(name="Kod", domain="kod.ornek.com", folder=str(tmp_path / "kod")),
        project(name="Yalnız klasör", domain=None, folder=str(tmp_path / "kod2"))))
    assert [r["state"] for r in out["results"]] == ["created", "created", "created", "failed"]
    assert [r["crawl_started"] for r in out["results"]] == [True, False, True, False]
    assert out["counts"] == {"created": 3, "exists": 0, "failed": 1, "crawls": 2} and out["purposes"] == ["site"]
    jobs = svc.db.query("SELECT kind, project_id FROM jobs ORDER BY id")
    assert [(j["kind"], j["project_id"]) for j in jobs] == [
        ("crawl.project", out["results"][0]["project_id"]), ("crawl.project", out["results"][2]["project_id"])]
    row = svc.db.one("SELECT * FROM audit_logs WHERE action='setup.assistant_apply'")
    assert row["actor_type"] == "user" and row["result"] == "error" and out["digest"] in row["details_json"]
    assert svc.db.scalar("SELECT count(*) FROM strategy_assignments") == 0  # kural kendiliğinden açılmaz


def test_folder_without_domain_is_added_without_crawl(svc: Services, tmp_path: Path) -> None:
    (tmp_path / "kod").mkdir()
    p = plan(project(domain=None, folder=str(tmp_path / "kod")))
    assert svc.setup_assistant.check_text(dumps(p))["plan"]["projects"][0]["notes_tr"]
    out = apply_text(svc, p)["results"][0]
    assert out["state"] == "created" and out["crawl_started"] is False and out["error_tr"] is None


def test_repeating_the_plan_reports_already_there(svc: Services, tmp_path: Path) -> None:
    (tmp_path / "kod").mkdir()
    p = plan(project(), project(name="Kod", domain=None, folder=str(tmp_path / "kod")))
    first = apply_text(svc, p)
    again = apply_text(svc, p)
    assert again["counts"] == {"created": 0, "exists": 2, "failed": 0, "crawls": 0}
    assert [r["project_id"] for r in again["results"]] == [r["project_id"] for r in first["results"]]
    assert svc.db.scalar("SELECT count(*) FROM projects") == 2 and svc.db.scalar("SELECT count(*) FROM jobs") == 1
    www = apply_text(svc, plan(project(name="Başka ad", domain="www.ornek.com", folder=str(tmp_path / "kod"))))
    r = www["results"][0]
    assert r["state"] == "exists" and r["name"] == "Örnek" and "Klasör bu projeye bağlanmadı" in r["notes_tr"][0]
    r = apply_text(svc, plan(project(domain="yeni.com", folder=str(tmp_path / "kod"))))["results"][0]
    assert r["state"] == "exists" and r["name"] == "Kod" and "Alan adı bu projeye eklenmedi" in r["notes_tr"][0]


def test_archived_project_is_not_touched(svc: Services) -> None:
    pid = apply_text(svc, plan(project()))["results"][0]["project_id"]
    with svc.db.tx() as c:
        c.execute("UPDATE projects SET status='archived' WHERE id=?", (pid,))
    r = apply_text(svc, plan(project()))["results"][0]
    assert r["state"] == "exists" and "arşiv" in r["notes_tr"][0]
    assert svc.db.scalar("SELECT status FROM projects WHERE id=?", (pid,)) == "archived"


def test_one_failure_does_not_stop_others(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    real = svc.setup.add_domain

    def flaky(domain: str, **kw: Any) -> dict[str, Any]:
        if domain == "bozuk.com":
            raise RuntimeError(f"iç ayrıntı {TOKEN}")
        return real(domain, **kw)

    monkeypatch.setattr(svc.setup, "add_domain", flaky)
    out = apply_text(svc, plan(project(domain="bozuk.com"), project(domain="saglam.com")))
    assert [r["state"] for r in out["results"]] == ["failed", "created"]
    assert out["results"][0]["error_tr"] == "Proje eklenemedi; ayrıntı günlükte" and TOKEN not in dumps(out)

    def no_queue(*_a: Any, **_k: Any) -> int:
        raise RuntimeError("kuyruk")

    monkeypatch.setattr(svc.setup, "start_first_crawl", no_queue)
    r = apply_text(svc, plan(project(domain="ucuncu.com")))["results"][0]
    assert r["state"] == "created" and r["crawl_started"] is False and "başlatılamadı" in r["notes_tr"][-1]


def test_changed_or_missing_plan_is_refused(svc: Services) -> None:
    sa = svc.setup_assistant
    f = work_folder(svc) / PLAN_FILE
    f.write_text(dumps(plan(project())), encoding="utf-8")
    digest = sa.read_plan()["digest"]
    f.write_text(dumps(plan(project(domain="baska.com"))), encoding="utf-8")
    before = state_of(svc)
    with pytest.raises(SetupPlanChanged):
        sa.apply(source="file", digest=digest)
    f.write_text("{", encoding="utf-8")
    with pytest.raises(SetupPlanInvalid):
        sa.apply(source="file", digest=digest)
    f.unlink()
    with pytest.raises(SetupPlanChanged):
        sa.apply(source="file", digest=digest)
    assert state_of(svc) == before
    f.write_text(json.dumps(plan(project()), indent=3), encoding="utf-8")  # aynı içerik, başka biçim
    assert sa.apply(source="file", digest=digest)["counts"]["created"] == 1


# --- API -------------------------------------------------------------------------------------------------------
def test_api_contract(client: TestClient) -> None:
    st = client.get(API).json()
    assert st["desktop"] is True and st["folders_allowed"] is True and st["session"] is None
    assert PROMPT_FILE in st["first_message"]
    assert st["purposes"] == ["site", "blog", "mobil", "gelistirme", "hepsi"] and st["max_projects"] == MAX_PROJECTS
    assert client.get(f"{API}/plan").json()["state"] == "none"
    text = dumps(plan(project()))
    view = client.post(f"{API}/plan/check", json={"text": text}).json()
    assert view["state"] == "ready" and view["source"] == "text"
    bad = client.post(f"{API}/plan/check", json={"text": "{"})
    assert bad.status_code == 200 and bad.json()["state"] == "invalid"
    assert client.post(f"{API}/plan/check", json={"text": "a" * (MAX_PLAN_CHARS + 1)}).status_code == 422

    body = {"source": "text", "digest": view["digest"], "text": text}
    assert client.post(f"{API}/apply", json={**body, "digest": "0" * 64}).status_code == 409
    assert client.post(f"{API}/apply", json={"source": "file", "digest": view["digest"]}).status_code == 409
    for wrong in ({"source": "text", "digest": view["digest"]}, {**body, "source": "file"}, {**body, "digest": "x"},
                  {"source": "text", "text": text}):
        assert client.post(f"{API}/apply", json=wrong).status_code == 422
    r = client.post(f"{API}/apply", json={**body, "text": "{"})
    assert r.status_code == 422 and r.json()["detail"] == "Kurulum planı geçersiz" and r.json()["errors"]
    done = client.post(f"{API}/apply", json=body)
    assert done.status_code == 200 and done.json()["counts"]["created"] == 1


def test_errors_are_translated(client: TestClient) -> None:
    r = client.post(f"{API}/plan/check", json={"text": dumps(plan(project(folder="goreli")))},
                    headers={"Accept-Language": "en"}).json()
    assert r["errors"][0]["message"].startswith("the folder path must be a full path")


def test_roles_only_admin() -> None:
    for method, path in (("GET", API), ("GET", f"{API}/prompt"), ("GET", f"{API}/plan"), ("POST", f"{API}/sessions"),
                         ("POST", f"{API}/plan/check"), ("POST", f"{API}/apply")):
        assert permitted("admin", method, path), path
        assert not permitted("editor", method, path) and not permitted("viewer", method, path), path


def test_server_mode_allows_only_pasted_domain_plans(paths, tmp_path: Path) -> None:
    ssvc = server_services(paths)
    (tmp_path / "kod").mkdir()
    try:
        add_user(ssvc, "yonetici")
        add_user(ssvc, "duzenleyici", role="editor")
        app = create_app(ssvc, start_background=False)
        with TestClient(app, base_url=SERVER_URL) as c:
            enroll(c, "duzenleyici")
            assert c.get(API).status_code == 403
            assert c.post(f"{API}/apply", json={}, headers=CSRF).status_code == 403
        with TestClient(app, base_url=SERVER_URL) as c:
            enroll(c, "yonetici")
            st = c.get(API).json()
            assert st["desktop"] is False and st["can_start"] is False and st["folders_allowed"] is False
            assert st["tools"] == [] and "sunucuda" in st["reason_tr"]
            r = c.post(f"{API}/sessions", json={"tool": "claude"}, headers=CSRF)
            assert r.status_code == 400 and "sunucuda" in r.json()["detail"]
            assert not ssvc.setup_assistant.base.exists()
            assert c.get(f"{API}/prompt").status_code == 200
            folder = ssvc.setup_assistant._new_folder()
            (folder / PLAN_FILE).write_text(dumps(plan(project())), encoding="utf-8")
            assert c.get(f"{API}/plan").json()["state"] == "none"  # sunucuda dosyadan plan okunmaz
            text = dumps(plan(project(), project(name="Kod", domain="kod.com", folder=str(tmp_path / "kod"))))
            view = c.post(f"{API}/plan/check", json={"text": text}, headers=CSRF).json()
            assert [p["state"] for p in view["plan"]["projects"]] == ["new", "problem"]
            body = {"source": "text", "digest": view["digest"], "text": text}
            assert c.post(f"{API}/apply", json=body).status_code == 403  # CSRF başlığı yok
            out = c.post(f"{API}/apply", json=body, headers=CSRF).json()
            assert [r["state"] for r in out["results"]] == ["created", "failed"]
        row = ssvc.db.one("SELECT actor FROM audit_logs WHERE action='setup.assistant_apply'")
        assert row["actor"] == "yonetici"
    finally:
        ssvc.stop_background()
        ssvc.db.close_all()


# --- oturum (sahte yardımcı) -----------------------------------------------------------------------------------
@pytest.fixture
def fake_ai(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`claude` yerine geçen, boşluklu klasördeki .cmd: ortamını ve aldığı değişkenleri yazar, sonra bekler."""
    folder = tmp_path / "sahte arac (x86)"
    folder.mkdir()
    exe = folder / "claude.cmd"
    exe.write_text("@echo off\r\nchcp 65001 >nul\r\nset > ortam.txt\r\necho %*> degiskenler.txt\r\nset\r\n"
                   "echo ARG=%*\r\necho SAHTE-HAZIR\r\nset /p x=\r\n", encoding="utf-8")
    monkeypatch.setattr(catalog, "resolve_exe",
                        lambda name, extra=(): str(exe) if name in ("claude", "aider") else None)
    return exe


def output(svc: Services, sid: str) -> str:
    return svc.terminal.session(sid).read_from(0, BUFFER_BYTES)[0].decode("utf-8", "replace")


@windows_only
def test_session_gets_prompt_by_file_and_never_the_token(
        svc: Services, fake_ai: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setenv("PCC_TOKEN", TOKEN)
    monkeypatch.setenv("PCC_SECRET_KEY", "cok-gizli-anahtar")
    caplog.set_level(logging.DEBUG)
    argvs: list[list[str]] = []
    real = catalog.build_argv
    monkeypatch.setattr(catalog, "build_argv", lambda exe, args: argvs.append(real(exe, args)) or argvs[-1])
    out = svc.setup_assistant.start("claude", lang="tr")
    sid = out["session"]["id"]
    try:
        assert out["reused"] is False and out["first_message"] == FIRST_PROMPT["tr"] and out["first_message_sent"]
        assert wait_for(lambda: "SAHTE-HAZIR" in output(svc, sid), 20)
        folder = Path(out["session"]["cwd"])
        assert folder.parent == svc.setup_assistant.base
        prompt = (folder / PROMPT_FILE).read_text(encoding="utf-8")
        assert prompt == svc.setup_assistant.prompt("tr", to_file=True)["text"]
        # Komut satırında yalnız kısa, sabit cümle var; izin atlatan bayrak yok.
        assert (folder / "degiskenler.txt").read_text(encoding="utf-8").strip() == f'"{FIRST_PROMPT["tr"]}"'
        assert argvs[0][-1] == FIRST_PROMPT["tr"] and argvs[0][-2] == str(fake_ai)
        env = (folder / "ortam.txt").read_bytes().decode("utf-8", "replace")
        assert "PCC_" not in env and "TERM_PROGRAM" in env
        everything = [env, output(svc, sid), json.dumps(argvs), caplog.text, json.dumps(out),
                      prompt, json.dumps([dict(r) for r in svc.db.query("SELECT * FROM audit_logs")]),
                      *(p.read_text(encoding="utf-8", errors="replace")
                        for p in svc.paths.root.rglob("*.log") if p.is_file())]
        for text in everything:
            assert TOKEN not in text and "cok-gizli-anahtar" not in text
        # Açık oturum varken ikinci istek yenisini başlatmaz; başka yardımcı istenirse söylenir.
        again = svc.setup_assistant.start("claude")
        assert again["reused"] is True and again["session"]["id"] == sid
        with pytest.raises(SetupError, match="zaten açık"):
            svc.setup_assistant.start("aider")
        assert svc.setup_assistant.status()["session"]["id"] == sid
        assert svc.db.one("SELECT 1 FROM audit_logs WHERE action='setup.assistant_start'")
    finally:
        svc.terminal.close(sid)
        assert wait_for(lambda: svc.terminal.get(sid)["state"] == "exited", 15)


@windows_only
def test_tool_without_known_flag_opens_bare(svc: Services, fake_ai: Path) -> None:
    out = svc.setup_assistant.start("aider", lang="en")
    sid = out["session"]["id"]
    try:
        assert out["first_message_sent"] is False and out["first_message"] == FIRST_PROMPT["en"]
        assert wait_for(lambda: "SAHTE-HAZIR" in output(svc, sid), 20)
        assert FIRST_PROMPT["en"] not in output(svc, sid)  # terminale kendiliğinden yazılmaz
    finally:
        svc.terminal.close(sid)
        assert wait_for(lambda: svc.terminal.get(sid)["state"] == "exited", 15)


@windows_only
def test_missing_shell_and_custom_tools_are_refused(client: TestClient, svc: Services,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(catalog, "resolve_exe", lambda name, extra=(): None)
    st = client.get(API).json()
    assert st["can_start"] is False and st["reason_tr"] and all(not t["available"] for t in st["tools"])
    for tool in ("cmd", "custom:Tehlikeli", "claude --dangerously-skip-permissions", "claude"):
        r = client.post(f"{API}/sessions", json={"tool": tool})
        assert r.status_code == 400, tool
    # Açılamayan oturumun boş klasörü kalmaz
    assert not svc.setup_assistant.base.exists() or not list(svc.setup_assistant.base.iterdir())


def test_no_permission_bypass_in_tool_specs() -> None:
    from pcc.setup_assistant import _FIRST_PROMPT_ARGS

    assert set(_FIRST_PROMPT_ARGS) <= {t.id for t in catalog.AI_TOOLS}
    words = [w for t in catalog.AI_TOOLS for w in t.args] + [w for a in _FIRST_PROMPT_ARGS.values() for w in a]
    assert not [w for w in words if re.search(r"danger|skip|yolo|bypass|full-auto|allow-all|yes", w, re.I)]


def test_cmd_files_keep_quotes() -> None:
    exe = "C:\\a b\\claude.cmd"
    assert catalog.build_argv(exe, ("-c",)) == ["cmd.exe", "/d", "/c", exe, "-c"]
    assert catalog.build_argv(exe, ("iki kelime",)) == ["cmd.exe", "/d", "/c", "call", exe, "iki kelime"]
    assert catalog.build_argv("C:\\x.exe", ("iki kelime",)) == ["C:\\x.exe", "iki kelime"]
