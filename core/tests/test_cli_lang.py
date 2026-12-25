# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Komut satırının dili (PCC_LANG), açılış iletileri ve veri klasörünü hazırlama kilidi."""

from __future__ import annotations

import ast
import base64
import io
import logging
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from pcc import cli, logsetup, services
from pcc.__main__ import main
from pcc.crypto import CryptoError, load_server_key
from pcc.paths import AppPaths
from pcc.proclock import DataDirLock
from pcc.services import RuntimeConfig, Services, StorageBusyError, init_lock
from pcc.transfer import export_package

SRC = Path(cli.__file__).parent
KEY = bytes(range(32))
PASSWORD = "Uzun-Parola-2031"
TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜ]|\b(ve|ile|yok|ya da|Hata|Parola|kapat|proje|strateji|sürüm)\b")
SERVER_ENV = ("PCC_LANG", "PCC_MODE", "LANG", "LC_ALL", "PCC_SECRET_KEY", "PCC_SECRET_KEY_FILE", "PCC_SECRET_KEY_AUTO",
              "PCC_NEW_PASSWORD")


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in SERVER_ENV:
        monkeypatch.delenv(name, raising=False)
    yield
    cli.set_language("tr")


def run(monkeypatch: pytest.MonkeyPatch, data: Path, *argv: str, lang: str = "en", password: str = "") -> int:
    monkeypatch.setenv("PCC_LANG", lang)
    monkeypatch.setenv("PCC_SECRET_KEY", base64.b64encode(KEY).decode())  # komut okuyunca ortamdan siler
    if password:
        monkeypatch.setenv("PCC_NEW_PASSWORD", password)
    return main(["--mode", "server", "--data-dir", str(data), *argv])


# --- dil seçimi ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("argv", "env", "platform", "expected"), [
    ([], {}, "win32", "tr"),                                                  # Windows masaüstü: bugünkü gibi Türkçe
    ([], {"LANG": "en_US.UTF-8"}, "win32", "tr"),
    ([], {"PCC_LANG": "en"}, "win32", "en"),
    (["--mode", "server"], {}, "win32", "en"),
    (["--mode=server"], {"LANG": "tr_TR.UTF-8"}, "linux", "tr"),
    (["--mode", "desktop"], {"PCC_MODE": "server"}, "win32", "tr"),
    ([], {"PCC_MODE": "server", "LANG": "C.UTF-8"}, "linux", "en"),           # Docker imajının varsayılanı
    ([], {"PCC_MODE": "server", "LANG": "C.UTF-8", "PCC_LANG": ""}, "linux", "en"),  # compose boş geçirir
    ([], {"PCC_MODE": "server", "LANG": "tr_TR.UTF-8", "LC_ALL": "en_US.UTF-8"}, "linux", "en"),
    ([], {"PCC_MODE": "server", "LC_ALL": "tr_TR"}, "linux", "tr"),
    ([], {"PCC_MODE": "server", "PCC_LANG": " TR "}, "linux", "tr"),
    ([], {"PCC_MODE": "server", "PCC_LANG": "de"}, "linux", "en"),            # tanınmayan dil: verilmemiş sayılır
])
def test_dil_secimi(argv: list[str], env: dict[str, str], platform: str, expected: str) -> None:
    assert cli.choose_language(argv, env, platform) == expected


@pytest.mark.parametrize("command", [(), ("user",), ("user", "add"), ("user", "reset-2fa"), ("transfer",),
                                     ("transfer", "import"), ("secret-key",)])
def test_yardim_iki_dilde(command: tuple[str, ...], monkeypatch: pytest.MonkeyPatch,
                          capsys: pytest.CaptureFixture[str]) -> None:
    out = {}
    for lang in ("tr", "en"):
        monkeypatch.setenv("PCC_LANG", lang)
        with pytest.raises(SystemExit) as stop:
            main(["--mode", "server", *command, "--help"])
        assert stop.value.code == 0
        out[lang] = capsys.readouterr().out
    assert out["tr"].startswith("kullanım: ") and "bu yardımı göster" in out["tr"]
    assert out["en"].startswith("usage: ") and "show this help" in out["en"]
    assert not TURKISH.search(out["en"]), out["en"]


def test_ayristirma_hatalari_ingilizce(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("PCC_LANG", "en")
    for argv in (["--mode", "yanlis"], ["user"], ["user", "add"], ["user", "add", "ornek", "--role", "x"],
                 ["--bilinmez"], ["bilinmez"]):
        with pytest.raises(SystemExit) as stop:
            main(argv)
        err = capsys.readouterr().err
        assert stop.value.code == 2 and "error: " in err and not TURKISH.search(err), err


# --- kullanıcı komutları ------------------------------------------------------------------------------------
def test_kullanici_komutlari_ingilizce(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                       capsys: pytest.CaptureFixture[str]) -> None:
    data = tmp_path / "sunucu"
    steps = (
        (("user", "list"), "", 0, "No users yet. Add the first admin: pcc-core user add <name> --role admin"),
        (("user", "add", "ornek", "--role", "admin"), PASSWORD, 0, "User created: ornek (Admin)"),
        (("user", "add", "proje", "--role", "viewer"), PASSWORD, 0, "User created: proje (Viewer)"),
        (("user", "add", "kisa"), "123", 1, "Error: Password must be at least 8 characters"),
        (("user", "disable", "ornek"), "", 1, "Error: The last active admin cannot be removed or disabled"),
        (("user", "disable", "proje"), "", 0, "proje: disabled (sessions signed out)"),
        (("user", "enable", "proje"), "", 0, "proje: active"),
        (("user", "reset-password", "ornek"), "", 0, "Temporary password (shown only now): "),
        (("user", "reset-2fa", "ornek"), "", 0, "2FA reset: ornek. All sessions were signed out"),
        (("user", "reset-2fa", "yok-boyle"), "", 1, "Error: User not found: yok-boyle"),
        (("transfer", "import", "yok.zip"), "", 1, "Error: Package not found: yok.zip"),
    )
    for argv, password, code, expected in steps:
        assert run(monkeypatch, data, *argv, password=password) == code, argv
        captured = capsys.readouterr()
        text = captured.err if code else captured.out
        assert expected in text, text
        # Kullanıcının yazdığı ad ("proje") katalogdaki bir sözcük olsa da çevrilmez
        assert not TURKISH.search(text.replace("proje", "").replace("yok", "")), text
    assert run(monkeypatch, data, "user", "list") == 0
    head, *rows = capsys.readouterr().out.splitlines()
    assert head.split() == ["NAME", "ROLE", "2FA", "STATUS", "LAST", "SIGN-IN"]
    assert [r.split()[:4] for r in rows] == [["ornek", "Admin", "off", "active"], ["proje", "Viewer", "off", "active"]]


def test_parola_istemi_ve_terminalsiz_hata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    prompts: list[str] = []
    monkeypatch.setattr(cli.getpass, "getpass", lambda text: prompts.append(text) or f"Farkli-{len(prompts)}-Parola")
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    assert run(monkeypatch, tmp_path / "v", "user", "add", "ornek") == 1
    assert prompts == ["Password (at least 8 characters): ", "Password (again): "]
    assert capsys.readouterr().err == "Error: Passwords do not match\n"
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False))
    assert run(monkeypatch, tmp_path / "v", "user", "add", "ornek") == 1
    err = capsys.readouterr().err
    assert "PCC_NEW_PASSWORD" in err and not TURKISH.search(err)


def test_anahtar_ciktisi_dile_gore_degismez(monkeypatch: pytest.MonkeyPatch,
                                            capsys: pytest.CaptureFixture[str]) -> None:
    notes = []
    for lang in ("tr", "en"):
        monkeypatch.setenv("PCC_LANG", lang)
        assert main(["secret-key"]) == 0
        captured = capsys.readouterr()
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}\n", captured.out)  # betikler yalnız bu satırı okur
        notes.append(captured.err)
    assert notes[0].startswith("Bu anahtarı") and notes[1].startswith("Store this key")


def test_sunucu_ayari_hatasi_ingilizce(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                       capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("PCC_PUBLIC_URL", "http://devkubbe.example.com")
    assert run(monkeypatch, tmp_path / "v") == 2
    assert "Error: PCC_PUBLIC_URL: Server address must start with https://" in capsys.readouterr().err
    monkeypatch.delenv("PCC_PUBLIC_URL")
    monkeypatch.setenv("PCC_LANG", "en")
    monkeypatch.delenv("PCC_SECRET_KEY", raising=False)
    assert main(["--mode", "server", "--data-dir", str(tmp_path / "v"), "user", "list"]) == 1
    err = capsys.readouterr().err
    assert "Error: PCC_SECRET_KEY (or PCC_SECRET_KEY_FILE) is required in server mode" in err


def test_bos_ortam_degiskeni_verilmemis_sayilir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Compose dosyaları tanımsız değişkeni `${AD:-}` ile boş geçirir."""
    args = SimpleNamespace(host=None, port=None)
    names = ("PCC_HOST", "PCC_PORT", "PCC_PUBLIC_URL", "PCC_ALLOWED_ORIGINS", "PCC_ALLOWED_HOSTS", "PCC_WEB_DIR",
             "PCC_FORWARDED_ALLOW_IPS", "PCC_EGRESS_ALLOW")
    empty = cli.server_settings(args, {})
    assert empty.web_dir is None and empty.hosts == frozenset() and empty.egress_allow == ()
    for blank in ("", " "):
        assert cli.server_settings(args, dict.fromkeys(names[2:], blank)) == empty
    assert cli.server_settings(args, dict.fromkeys(names, "")) == empty
    monkeypatch.setenv("PCC_SECRET_KEY_FILE", "")
    with pytest.raises(CryptoError, match="gerekli"):
        load_server_key()
    monkeypatch.setenv("PCC_SECRET_KEY", base64.b64encode(KEY).decode())
    assert load_server_key() == KEY
    monkeypatch.setenv("PCC_UPDATES_DIR", "")
    s = Services(AppPaths(tmp_path / "v"), RuntimeConfig(boot_id="b", token="t" * 20))
    assert s.updates.folder() == s.paths.root / "updates"


# --- katalog ------------------------------------------------------------------------------------------------
def _templates(name: str, func: str) -> list[str]:
    tree = ast.parse((SRC / name).read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant)
             and (n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")) == func]
    return [n.args[0].value for n in calls]


def test_butun_komut_satiri_metinlerinin_ingilizcesi_var() -> None:
    cli.set_language("en")
    texts = _templates("cli.py", "t") + _templates("cli.py", "CliError") + _templates("__main__.py", "t")
    assert len(texts) > 40
    for text in (*texts, *cli.LOG_NOTICES):
        done = cli.t(text)
        assert done != text and done.count("{}") == text.count("{}"), text
        assert not TURKISH.search(done), done
    for word in _templates("cli.py", "_w"):
        assert not TURKISH.search(cli._w(word))


def test_konsolda_cevrilen_gunluk_iletileri_kaynakta_var() -> None:
    """Kaynaktaki metin değişirse `LOG_NOTICES` de değişmeli; yoksa ileti İngilizce konsolda Türkçe kalır."""
    logged: set[str] = set()
    for name in ("crypto.py", "db/migrate.py", "transfer.py", "profile.py", "services.py"):
        for level in ("info", "warning", "error"):
            logged |= {re.sub(r"%(\d*[sd])", "{}", text) for text in _templates(name, level)}
    assert set(cli.LOG_NOTICES) <= logged


def _console(tmp_path: Path, lang: str) -> io.StringIO:
    """Sunucunun konsol günlüğü (logsetup + çeviri süzgeci) bellekteki bir akışa."""
    logsetup.setup(tmp_path / "logs", console=True)
    cli.set_language(lang)
    cli.translate_console_log()
    stream = io.StringIO()
    for handler in logging.getLogger().handlers:
        if type(handler) is logging.StreamHandler:
            handler.setStream(stream)
    return stream


@pytest.fixture
def root_logging() -> Iterator[None]:
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield
    for h in list(root.handlers):
        if h not in before:
            root.removeHandler(h)
            h.close()
    for h in before:
        if h not in root.handlers:
            root.addHandler(h)
    root.setLevel(level)


@pytest.mark.parametrize(("lang", "expected"), [("en", "Back this file up SEPARATELY"),
                                                ("tr", "veriden AYRI yedekleyin")])
def test_acilis_iletileri_konsolda_secili_dilde(lang: str, expected: str, tmp_path: Path, root_logging: None,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    stream = _console(tmp_path, lang)
    key_file = tmp_path / "secret.key"
    monkeypatch.setenv("PCC_SECRET_KEY_FILE", str(key_file))
    monkeypatch.setenv("PCC_SECRET_KEY_AUTO", "1")
    load_server_key()
    s = Services(AppPaths(tmp_path / "v"), RuntimeConfig(boot_id="b", token="t" * 20, mode="server"))
    s.init_storage()
    s.db.close_all()
    text = stream.getvalue()
    assert expected in text and str(key_file) in text
    assert bool(TURKISH.search(text)) == (lang == "tr"), text
    logged = (tmp_path / "logs" / "core.jsonl").read_text(encoding="utf-8")
    assert "Yeni sunucu anahtarı üretildi" in logged  # dosyadaki kayıt kaynak dilinde kalır


# --- taşıma paketi ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("running", [False, True])
def test_kullanicili_paket_parola_sifirlama_ister(running: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    source = Services(AppPaths(tmp_path / "kaynak"), RuntimeConfig(boot_id="b", token="t" * 20, mode="server",
                                                                   secret_key=KEY))
    source.init_storage()
    source.auth.create_user("ornek", PASSWORD, role="admin")
    package = export_package(source)["path"]
    source.db.close_all()
    target = AppPaths(tmp_path / "hedef")
    lock = DataDirLock(target.core_lock)
    if running:
        assert lock.acquire()
    try:
        assert run(monkeypatch, target.root, "transfer", "import", package) == 0
    finally:
        lock.release()
    out = capsys.readouterr().out
    assert "User accounts in the package: 1." in out and "pcc-core user reset-password <name>" in out
    assert not TURKISH.search(out.replace("tasima", "")), out
    if running:
        assert "will be applied when the core restarts" in out
        return
    assert "Transfer package imported." in out
    assert run(monkeypatch, target.root, "user", "reset-password", "ornek") == 0
    with sqlite3.connect(target.db) as c:
        assert c.execute("SELECT password_hash FROM users").fetchone()[0] != "!"
        body = c.execute("SELECT body_tr FROM notifications WHERE kind='transfer.import'").fetchone()[0]
        assert "reset-password" in body


# --- veri klasörünü hazırlama kilidi ------------------------------------------------------------------------
def test_hazirlik_kilidi_bekler_ve_sure_dolunca_acik_hata_verir(tmp_path: Path) -> None:
    paths = AppPaths(tmp_path / "v")
    with init_lock(paths):
        started = time.monotonic()
        with pytest.raises(StorageBusyError, match="başka bir DevKubbe süreci"), init_lock(paths, 0.3):
            pass
        assert time.monotonic() - started >= 0.3
    with init_lock(paths, 0):  # bırakılınca hemen alınır
        pass
    # Çalışan çekirdeğin ömür boyu tuttuğu kilit hazırlığı engellemez
    core = DataDirLock(paths.core_lock)
    assert core.acquire()
    with init_lock(paths, 0):
        pass
    core.release()


def test_ayni_bos_klasor_iki_yerden_ayni_anda_kurulmaz(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = AppPaths(tmp_path / "v")
    real, active, most = services.migrate, [0], [0]

    def slow(*args, **kwargs):
        active[0] += 1
        most[0] = max(most[0], active[0])
        time.sleep(0.3)
        try:
            return real(*args, **kwargs)
        finally:
            active[0] -= 1

    monkeypatch.setattr(services, "migrate", slow)
    barrier, errors, applied = threading.Barrier(2), [], []

    def start() -> None:
        s = Services(paths, RuntimeConfig(boot_id="b", token="t" * 20))
        barrier.wait()
        try:
            applied.append(s.init_storage())
        except Exception as exc:
            errors.append(exc)
        finally:
            s.db.close_all()

    threads = [threading.Thread(target=start) for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors and most == [1]
    assert sorted(map(len, applied))[0] == 0  # ikinci gelen hazır veritabanı bulur


def test_sunucuyla_ayni_anda_calisan_komutlar(tmp_path: Path) -> None:
    """`up -d` ve hemen ardından `user add`: ayrı süreçler aynı boş klasörde; tek anahtar üretilir, hiçbiri düşmez."""
    data = tmp_path / "v"
    env = {k: v for k, v in os.environ.items() if k not in SERVER_ENV}
    env |= {"PCC_MODE": "server", "PCC_DATA_DIR": str(data), "PCC_SECRET_KEY_FILE": str(data / "secret.key"),
            "PCC_SECRET_KEY_AUTO": "1", "PCC_LANG": "en", "PCC_NEW_PASSWORD": PASSWORD, "PYTHONIOENCODING": "utf-8"}
    procs = [subprocess.Popen([sys.executable, "-m", "pcc", "user", "add", name, "--role", "admin"], env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
             for name in ("ornek-bir", "ornek-iki", "ornek-uc")]
    for p in procs:
        out, err = p.communicate(timeout=120)
        assert p.returncode == 0, err.decode("utf-8", "replace")
        assert b"User created: ornek-" in out
        assert not TURKISH.search(err.decode("utf-8")), err  # anahtarı üreten süreç yedekleme uyarısını da yazar
    with sqlite3.connect(data / "data" / "pcc.db") as c:
        assert c.execute("SELECT count(*) FROM users").fetchone()[0] == 3
