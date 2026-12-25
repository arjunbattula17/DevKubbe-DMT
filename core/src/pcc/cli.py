# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Komut satırı: çekirdeği başlatma seçenekleri, sunucu ayarları ve yönetim komutları.

  pcc-core [--mode desktop|server] [...]       çekirdeği başlat (varsayılan)
  pcc-core secret-key                          sunucu için yeni ana anahtar üret (PCC_SECRET_KEY)
  pcc-core user add <ad> --role admin          kullanıcı ekle (yalnızca sunucu kipi)
  pcc-core user list | reset-2fa | reset-password | disable | enable <ad>
  pcc-core transfer import <paket.zip>         taşıma paketini boş bir PCC'ye al

Sunucu kipinde yönetim komutları çalışan sunucuyla aynı veri klasöründe çalıştırılabilir (ör. docker exec -it).

Dil: PCC_LANG (tr|en); verilmemişse sunucuda LC_ALL/LANG "tr" ile başlıyorsa Türkçe, değilse İngilizce; Windows
masaüstünde Türkçe. Metinler kaynakta Türkçedir, İngilizcesi `locales/en.json`'dan gelir (`t`). Betiklerin okuduğu
çıktı (el sıkışma satırı, `secret-key`, öz denetim JSON'ları) dile göre değişmez.
"""

from __future__ import annotations

import argparse
import copy
import getpass
import logging
import os
import re
import secrets
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from pcc.i18n import translate
from pcc.paths import AppPaths, default_root

if TYPE_CHECKING:
    from pcc.services import Services

MODES = ("desktop", "server")
ROLES = ("admin", "editor", "viewer")
DEFAULT_SERVER_PORT = 8080
CLI_ACTOR = "komut-satiri"

# --- dil ------------------------------------------------------------------------------------------------
_lang = "tr"
# Tek sözcükler katalogda başka anlamda geçebilir ("açık" → "open"); İngilizceleri burada durur.
_WORDS_EN = {
    "komutlar": "commands", "<komut>": "<command>", "işlemler": "actions", "<işlem>": "<action>", "KİP": "MODE",
    "ADRES": "ADDRESS", "PORT": "PORT", "KLASÖR": "FOLDER", "ROL": "ROLE", "AD": "NAME", "ad": "name",
    "paket": "package", "DURUM": "STATUS", "SON GİRİŞ": "LAST SIGN-IN", "açık": "on", "kapalı": "off",
    "etkin": "active", "devre dışı": "disabled",
}
# Başka modüllerin açılışta konsola (docker logs) yazdığı günlük satırları. Kaynakta ve günlük dosyasında Türkçe
# kalır; İngilizce seçiliyse yalnız konsolda çevrilir (`_ConsoleNotices`).
LOG_NOTICES = (
    "Yeni sunucu anahtarı üretildi: {} (hızlı kurulum). Bu dosyayı veriden AYRI yedekleyin; kaybolursa kayıtlı "
    "gizli değerler (API anahtarları, 2FA) çözülemez.",
    "Baseline uygulandı (0001..{})",
    "Migration uygulandı: {}",
    "Migration öncesi yedek alındı: {}",
    "Taşıma paketi uygulandı: {}",
    "Taşıma paketi uygulanamadı: {}",
    "Profil okunamadı ({}): {}",
    "Veri klasörünü başka bir DevKubbe süreci hazırlıyor; bekleniyor",
)


def choose_language(argv: Sequence[str], env: dict[str, str] | None = None, platform: str = sys.platform) -> str:
    """Komut satırının dili ("tr" ya da "en"). Yardım metni ayrıştırmadan önce gerektiği için kip elle okunur."""
    env = dict(os.environ) if env is None else env
    wanted = env.get("PCC_LANG", "").strip().lower()[:2]
    if wanted in ("tr", "en"):
        return wanted
    mode = env.get("PCC_MODE") or "desktop"
    for i, arg in enumerate(argv):
        if arg == "--mode" and i + 1 < len(argv):
            mode = argv[i + 1]
        elif arg.startswith("--mode="):
            mode = arg.removeprefix("--mode=")
    if mode != "server" and platform == "win32":
        return "tr"
    locale = env.get("LC_ALL") or env.get("LANG") or ""
    return "tr" if locale.lower().startswith("tr") else "en"


def set_language(lang: str) -> None:
    global _lang
    _lang = "en" if lang == "en" else "tr"


def t(template: str, *values: object) -> str:
    """Kalıbı seçili dile çevirir, sonra `{}` yerlerine değerleri koyar: değerler (kullanıcı adı, yol) çevrilmez."""
    text = translate(template, _lang)
    return text.format(*values) if values else text


def message(text: object) -> str:
    """Çekirdeğin başka yerinde üretilmiş, değerleri içine yazılmış Türkçe metin (ör. hata iletisi)."""
    return str(text) if isinstance(text, CliError) else translate(str(text), _lang)


def _w(word: str) -> str:
    return _WORDS_EN[word] if _lang == "en" else word


class _ConsoleNotices(logging.Filter):
    """Konsoldaki açılış iletilerini (`LOG_NOTICES`) İngilizceye çevirir; günlük dosyasına giden kayda dokunmaz."""

    def __init__(self) -> None:
        super().__init__()
        self._patterns = [(re.compile("(.*?)".join(re.escape(part) for part in tpl.split("{}")), re.S), tpl)
                          for tpl in LOG_NOTICES]

    def filter(self, record: logging.LogRecord) -> bool | logging.LogRecord:
        text = record.getMessage() if _lang == "en" else ""
        for pattern, template in self._patterns:
            m = pattern.fullmatch(text)
            if m:
                record = copy.copy(record)
                record.msg, record.args = t(template, *(message(g) for g in m.groups())), None
                return record
        return True


def translate_console_log() -> None:
    """Süzgeci konsola ekler. Yönetim komutlarında günlük kurulmaz (`logsetup`): uyarılar `logging.lastResort`'tan
    çıkar."""
    consoles = [h for h in logging.getLogger().handlers if type(h) is logging.StreamHandler]
    if logging.lastResort is not None:
        consoles.append(logging.lastResort)
    for handler in consoles:
        if not any(isinstance(f, _ConsoleNotices) for f in handler.filters):
            handler.addFilter(_ConsoleNotices())


# argparse'ın kendi iletileri (kullanım, hata, yardım başlıkları) Türkçe seçiliyken Türkçe görünsün.
_ARGPARSE_TR = {
    "usage: ": "kullanım: ",
    "positional arguments": "değerler",
    "options": "seçenekler",
    "subcommands": "komutlar",
    "show this help message and exit": "bu yardımı göster ve çık",
    "%(prog)s: error: %(message)s\n": "%(prog)s: hata: %(message)s\n",
    "%(prog)s: warning: %(message)s\n": "%(prog)s: uyarı: %(message)s\n",
    "the following arguments are required: %s": "şu değerler gerekli: %s",
    "unrecognized arguments: %s": "tanınmayan değerler: %s",
    "invalid choice: %(value)r (choose from %(choices)s)": "geçersiz seçim: %(value)r (seçenekler: %(choices)s)",
    "argument %(argument_name)s: %(message)s": "%(argument_name)s: %(message)s",
    "expected one argument": "bir değer bekleniyor",
    "expected at most one argument": "en fazla bir değer bekleniyor",
    "expected at least one argument": "en az bir değer bekleniyor",
    "invalid %(type)s value: %(value)r": "geçersiz %(type)s değeri: %(value)r",
    "ambiguous option: %(option)s could match %(matches)s": "belirsiz seçenek: %(option)s (olasılar: %(matches)s)",
    "one of the arguments %s is required": "şunlardan biri gerekli: %s",
    "not allowed with argument %s": "%s ile birlikte kullanılamaz",
    " (default: %(default)s)": " (varsayılan: %(default)s)",
    "expected %s argument": "%s değer bekleniyor",
    "expected %s arguments": "%s değer bekleniyor",
}


def _tr(text: str) -> str:
    return _ARGPARSE_TR.get(text, text) if _lang == "tr" else text


def _ntr(singular: str, plural: str, n: int) -> str:
    return _tr(singular if n == 1 else plural)


argparse._ = _tr  # type: ignore[attr-defined]
argparse.ngettext = _ntr  # type: ignore[attr-defined]


class CliError(Exception):
    """Kullanıcıya gösterilecek, yığın izi gerektirmeyen hata (çıkış kodu 1): `CliError(kalıp, *değerler)`."""

    def __str__(self) -> str:
        return t(*self.args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pcc-core", description=t("DevKubbe çekirdeği. Komut verilmezse çekirdeği başlatır."),
        epilog=t("Sunucu kipi ayarları ortam değişkenleriyle verilir: PCC_PUBLIC_URL, PCC_SECRET_KEY, "
                 "PCC_ALLOWED_ORIGINS, PCC_ALLOWED_HOSTS, PCC_WEB_DIR, PCC_FORWARDED_ALLOW_IPS, PCC_HOST, PCC_PORT, "
                 "PCC_LANG (tr ya da en)."))
    parser.add_argument("--mode", default=os.environ.get("PCC_MODE") or "desktop", metavar=_w("KİP"),
                        help=t("desktop (yerel, varsayılan) ya da server (merkezi sunucu); ortam: PCC_MODE"))
    parser.add_argument("--host", metavar=_w("ADRES"),
                        help=t("dinlenecek adres (masaüstü: 127.0.0.1; sunucu: 0.0.0.0)"))
    parser.add_argument("--port", type=int, metavar=_w("PORT"), help=t("port (masaüstü: rastgele; sunucu: 8080)"))
    parser.add_argument("--data-dir", metavar=_w("KLASÖR"), help=t("veri klasörü (ortam: PCC_DATA_DIR)"))
    parser.add_argument("--dev", action="store_true", help=t("geliştirme kipi (Vite origin'leri, /docs)"))
    parser.add_argument("--print-openapi", action="store_true", help=t("OpenAPI şemasını yazdır ve çık"))
    parser.add_argument("--rules-selftest", action="store_true",
                        help=t("kural motorunun örnek paketini çalıştır, sonucu yazdır ve çık (paket doğrulaması)"))
    parser.add_argument("--crawl-selftest", action="store_true",
                        help=t("tarayıcı parçalarını (robots, sitemap, ayrıştırıcı, zstd, HTTP istemcisi) ağa çıkmadan "
                               "dene ve çık (paket doğrulaması)"))
    parser.add_argument("--speech-selftest", action="store_true",
                        help=t("sesle yazma kütüphanelerini (faster-whisper, CTranslate2, VAD) modelsiz dene ve çık "
                               "(paket doğrulaması)"))
    sub = parser.add_subparsers(dest="command", title=_w("komutlar"), metavar=_w("<komut>"))

    sub.add_parser("secret-key", help=t("sunucu için yeni ana anahtar üret (PCC_SECRET_KEY)"))

    user = sub.add_parser("user", help=t("kullanıcı hesapları (yalnızca sunucu kipi)"))
    users = user.add_subparsers(dest="user_command", title=_w("işlemler"), metavar=_w("<işlem>"), required=True)
    add = users.add_parser("add", help=t("kullanıcı ekle (parola sorulur ya da PCC_NEW_PASSWORD'dan alınır)"))
    add.add_argument("username", metavar=_w("ad"))
    add.add_argument("--role", choices=ROLES, default="editor", metavar=_w("ROL"),
                     help=t("admin (yönetici), editor (düzenleyici) ya da viewer (izleyici); varsayılan: editor"))
    add.add_argument("--display-name", metavar=_w("AD"), help=t("görünen ad"))
    users.add_parser("list", help=t("kullanıcıları listele"))
    for name, help_text in (
        ("reset-2fa", t("2FA'yı sıfırla (kullanıcı sonraki girişte yeniden kurar)")),
        ("reset-password", t("geçici parola üret (ilk girişte değiştirilir)")),
        ("disable", t("hesabı devre dışı bırak (tüm oturumları kapanır)")),
        ("enable", t("hesabı yeniden etkinleştir")),
    ):
        p = users.add_parser(name, help=help_text)
        p.add_argument("username", metavar=_w("ad"))

    transfer = sub.add_parser("transfer", help=t("taşıma paketi"))
    transfers = transfer.add_subparsers(dest="transfer_command", title=_w("işlemler"), metavar=_w("<işlem>"),
                                        required=True)
    imp = transfers.add_parser("import", help=t("taşıma paketini boş bir DevKubbe'ye al"))
    imp.add_argument("package", metavar=_w("paket"), help=t("pcc-tasima-....zip dosyası"))
    return parser


# --- sunucu kipi ayarları (ortam değişkenleri) ---------------------------------------------------------
@dataclass(frozen=True)
class ServerSettings:
    host: str
    port: int
    public_url: str | None
    origins: frozenset[str]
    hosts: frozenset[str]
    web_dir: str | None
    forwarded_allow_ips: str
    egress_allow: tuple = ()


_HOST = re.compile(r"^[a-z0-9.-]+(:\d{1,5})?$")


def _origin(value: str, name: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.path not in ("", "/") or parts.query:
        raise ValueError(f"{name}: '{value}' geçerli bir kaynak değil (ör. https://pcc.ornek.com)")
    return f"{parts.scheme}://{parts.netloc}"


def server_settings(args: argparse.Namespace, env: dict[str, str] | None = None) -> ServerSettings:
    """Sunucu kipi ayarlarını okur ve doğrular; hatalı değerde açık Türkçe ValueError. Boş değer verilmemiş sayılır
    (compose dosyaları tanımsız değişkeni boş geçirir)."""
    from pcc import egress
    from pcc.agent_client import AgentClientError, validate_server_url

    env = dict(os.environ) if env is None else env
    raw_port = args.port if args.port is not None else (env.get("PCC_PORT") or DEFAULT_SERVER_PORT)
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError(f"PCC_PORT bir sayı olmalı (okunan: {raw_port})") from exc
    if not 1 <= port <= 65535:
        raise ValueError(f"Port 1–65535 arasında olmalı (okunan: {port})")
    public_url = None
    if env.get("PCC_PUBLIC_URL", "").strip():
        try:
            public_url = validate_server_url(env["PCC_PUBLIC_URL"])
        except AgentClientError as exc:
            raise ValueError(f"PCC_PUBLIC_URL: {exc}") from exc
    origins = frozenset(_origin(o, "PCC_ALLOWED_ORIGINS") for o in env.get("PCC_ALLOWED_ORIGINS", "").split(",")
                        if o.strip())
    hosts = set()
    for h in env.get("PCC_ALLOWED_HOSTS", "").split(","):
        h = h.strip().lower()
        if not h:
            continue
        if not _HOST.match(h):
            raise ValueError(f"PCC_ALLOWED_HOSTS: '{h}' geçerli bir alan adı değil")
        hosts.add(h)
    return ServerSettings(
        host=args.host or env.get("PCC_HOST") or "0.0.0.0",  # noqa: S104 — sunucu kipi ters vekil arkasında
        port=port, public_url=public_url, origins=origins, hosts=frozenset(hosts),
        web_dir=env.get("PCC_WEB_DIR", "").strip() or None,
        forwarded_allow_ips=env.get("PCC_FORWARDED_ALLOW_IPS", "").strip() or "127.0.0.1",
        egress_allow=egress.parse_allow(env.get("PCC_EGRESS_ALLOW", "")))


# --- yönetim komutları ----------------------------------------------------------------------------------
def run(args: argparse.Namespace) -> int:
    from pcc.auth import AuthInputError
    from pcc.crypto import CryptoError
    from pcc.services import StorageBusyError
    from pcc.transfer import TransferError

    translate_console_log()
    try:
        if args.command == "secret-key":
            return _secret_key()
        paths = AppPaths(Path(args.data_dir) if args.data_dir else default_root())
        if args.command == "user":
            return _user(args, paths)
        if args.command == "transfer":
            return _transfer_import(args, paths)
    except (CliError, AuthInputError, CryptoError, TransferError, StorageBusyError) as exc:
        print_error(exc)
        return 1
    print(t("Bilinmeyen komut: {}", args.command), file=sys.stderr)
    return 2


def print_error(exc: Exception) -> None:
    print(t("Hata: {}", message(exc)), file=sys.stderr)


def server_key(paths: AppPaths) -> bytes:
    """Sunucu ana anahtarı. Hızlı kurulumda anahtar dosyası ilk açılışta üretilir: sunucu ile komut satırı aynı anda
    başlarsa iki ayrı anahtar üretilmesin diye veri klasörünü hazırlama kilidi altında okunur."""
    from pcc.crypto import load_server_key
    from pcc.services import init_lock

    if os.environ.get("PCC_SECRET_KEY_AUTO") == "1":
        with init_lock(paths):
            return load_server_key()
    return load_server_key()


def _services(paths: AppPaths, mode: str, secret_key: bytes | None = None) -> Services:
    from pcc.services import RuntimeConfig, Services

    cfg = RuntimeConfig(boot_id=f"cli-{uuid.uuid4().hex[:8]}", token=secrets.token_urlsafe(32), mode=mode,
                        secret_key=secret_key or (server_key(paths) if mode == "server" else None))
    svc = Services(paths, cfg)
    svc.init_storage()
    return svc


def _secret_key() -> int:
    from pcc.crypto import generate_key

    print(generate_key())
    print(t("Bu anahtarı sunucuda PCC_SECRET_KEY olarak saklayın (parola yöneticisi + güvenli yedek). Anahtar "
            "kaybolursa sunucudaki şifreli değerler (API anahtarları, 2FA) çözülemez; değiştirilirse yeniden "
            "girilmeleri gerekir."), file=sys.stderr)
    return 0


def _new_password() -> str:
    password = os.environ.pop("PCC_NEW_PASSWORD", "")
    if password:
        return password
    if not sys.stdin.isatty():
        raise CliError("Parola girilemedi: etkileşimli terminal yok. Komutu 'docker exec -it ...' ile çalıştırın "
                       "ya da parolayı PCC_NEW_PASSWORD ortam değişkeniyle verin.")
    first = getpass.getpass(t("Parola (en az 8 karakter): "))
    if getpass.getpass(t("Parola (tekrar): ")) != first:
        raise CliError("Parolalar aynı değil")
    return first


def _user(args: argparse.Namespace, paths: AppPaths) -> int:
    if args.mode != "server":
        raise CliError("Kullanıcı hesapları yalnızca sunucu kipinde kullanılır (--mode server ya da PCC_MODE=server)")
    svc = _services(paths, "server")
    try:
        auth = svc.auth
        if args.user_command == "list":
            rows = auth.list_users()
            if not rows:
                print(t("Henüz kullanıcı yok. İlk yöneticiyi ekleyin: pcc-core user add <ad> --role admin"))
                return 0
            print(f"{_w('AD'):<24} {_w('ROL'):<13} {'2FA':<7} {_w('DURUM'):<14} {_w('SON GİRİŞ')}")
            for u in rows:
                state = _w("devre dışı" if u["disabled_at"] else "etkin")
                totp = _w("açık" if u["totp_enabled"] else "kapalı")
                print(f"{u['username']:<24} {t(u['role_tr']):<13} {totp:<7} {state:<14} {u['last_login_at'] or '-'}")
            return 0
        if args.user_command == "add":
            password = _new_password()
            u = auth.create_user(args.username, password, role=args.role, display_name=args.display_name,
                                 actor=CLI_ACTOR)
            print(t("Kullanıcı oluşturuldu: {} ({})", u["username"], t(u["role_tr"])))
            print(t("İlk girişte iki adımlı doğrulama (2FA) kurulumu istenecek; bir doğrulayıcı uygulama "
                    "(ör. Google Authenticator, Aegis, 1Password) hazır olsun."))
            return 0
        user = auth.find_user(args.username)
        if user is None:
            raise CliError("Kullanıcı bulunamadı: {}", args.username)
        if args.user_command == "reset-2fa":
            auth.reset_2fa(user["id"], actor=CLI_ACTOR)
            print(t("2FA sıfırlandı: {}. Tüm oturumları kapatıldı; sonraki girişte 2FA yeniden kurulacak.",
                    user["username"]))
        elif args.user_command == "reset-password":
            temp = auth.reset_password(user["id"], actor=CLI_ACTOR)
            print(t("Geçici parola (yalnızca şimdi gösterilir): {}", temp))
            print(t("{} ilk girişte parolasını değiştirmek zorunda; tüm oturumları kapatıldı.", user["username"]))
        elif args.user_command in ("disable", "enable"):
            disabled = args.user_command == "disable"
            auth.update_user(user["id"], disabled=disabled, actor=CLI_ACTOR)
            state = t("devre dışı bırakıldı (oturumları kapatıldı)") if disabled else _w("etkin")
            print(f"{user['username']}: {state}")
        return 0
    finally:
        svc.db.close_all()


def _transfer_import(args: argparse.Namespace, paths: AppPaths) -> int:
    from pcc.proclock import DataDirLock
    from pcc.transfer import TransferError, apply_pending_import, record_import, stage_import, users_notice

    package = Path(args.package)
    if not package.is_file():
        raise CliError("Paket bulunamadı: {}", package)
    # anahtar eksikse paket hiç uygulanmadan dur
    secret_key = server_key(paths) if args.mode == "server" else None
    paths.ensure()
    staged = stage_import(paths, package)
    counts = staged.get("counts") or {}
    print(t("Paket doğrulandı: {} (DevKubbe {}, {})", staged["package"], staged.get("app_version"),
            staged.get("created_at")))
    print("  " + t("{} proje · {} strateji · {} denetim kaydı · {} URL denetim geçmişi satırı",
                   *(counts.get(k, 0) for k in ("projects", "strategies", "audit_logs",
                                                "legacy_url_inspection_history"))))
    lock = DataDirLock(paths.core_lock)
    if not lock.acquire():
        print(t("DevKubbe çekirdeği şu anda çalışıyor: paket hazırlandı, çekirdek yeniden başlatıldığında uygulanacak "
                "(ör. docker compose restart)."))
        if staged.get("users"):
            print(message(users_notice(staged["users"])))
        return 0
    try:
        result = apply_pending_import(paths) or {"ok": False, "error": "Hazırlanan paket bulunamadı"}
        svc = _services(paths, args.mode, secret_key)
        try:
            record_import(svc, result)
        finally:
            svc.db.close_all()
    finally:
        lock.release()
    if not result.get("ok"):
        raise TransferError(str(result.get("error")))
    print(t("Taşıma paketi içe alındı."))
    if result.get("pre_import_backup"):
        print(t("Önceki (boş) veritabanının yedeği: {}", result["pre_import_backup"]))
    print(t("Gizli değerler (API anahtarları, OAuth) pakette yoktur; Ayarlar > Anahtarlar ve servisler'den yeniden "
            "girin."))
    if staged.get("users"):
        print(message(users_notice(staged["users"])))
    return 0
