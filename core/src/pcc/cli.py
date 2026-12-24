# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Komut satırı (Türkçe): çekirdeği başlatma seçenekleri, sunucu ayarları ve yönetim komutları.

  pcc-core [--mode desktop|server] [...]       çekirdeği başlat (varsayılan)
  pcc-core secret-key                          sunucu için yeni ana anahtar üret (PCC_SECRET_KEY)
  pcc-core user add <ad> --role admin          kullanıcı ekle (yalnızca sunucu kipi)
  pcc-core user list | reset-2fa | reset-password | disable | enable <ad>
  pcc-core transfer import <paket.zip>         taşıma paketini boş bir PCC'ye al

Sunucu kipinde yönetim komutları çalışan sunucuyla aynı veri klasöründe çalıştırılabilir (ör. docker exec -it).
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import secrets
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from pcc.paths import AppPaths, default_root

if TYPE_CHECKING:
    from pcc.services import Services

MODES = ("desktop", "server")
ROLES = ("admin", "editor", "viewer")
DEFAULT_SERVER_PORT = 8080
CLI_ACTOR = "komut-satiri"

# argparse'ın kendi iletileri (kullanım, hata, yardım başlıkları) Türkçe görünsün.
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
    return _ARGPARSE_TR.get(text, text)


def _ntr(singular: str, plural: str, n: int) -> str:
    return _tr(singular if n == 1 else plural)


argparse._ = _tr  # type: ignore[attr-defined]
argparse.ngettext = _ntr  # type: ignore[attr-defined]


class CliError(Exception):
    """Kullanıcıya gösterilecek, yığın izi gerektirmeyen hata (çıkış kodu 1)."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pcc-core", description="DevKubbe çekirdeği. Komut verilmezse çekirdeği başlatır.",
        epilog="Sunucu kipi ayarları ortam değişkenleriyle verilir: PCC_PUBLIC_URL, PCC_SECRET_KEY, "
               "PCC_ALLOWED_ORIGINS, PCC_ALLOWED_HOSTS, PCC_WEB_DIR, PCC_FORWARDED_ALLOW_IPS, PCC_HOST, PCC_PORT.")
    parser.add_argument("--mode", default=os.environ.get("PCC_MODE") or "desktop", metavar="KİP",
                        help="desktop (yerel, varsayılan) ya da server (merkezi sunucu); ortam: PCC_MODE")
    parser.add_argument("--host", metavar="ADRES", help="dinlenecek adres (masaüstü: 127.0.0.1; sunucu: 0.0.0.0)")
    parser.add_argument("--port", type=int, metavar="PORT", help="port (masaüstü: rastgele; sunucu: 8080)")
    parser.add_argument("--data-dir", metavar="KLASÖR", help="veri klasörü (ortam: PCC_DATA_DIR)")
    parser.add_argument("--dev", action="store_true", help="geliştirme kipi (Vite origin'leri, /docs)")
    parser.add_argument("--print-openapi", action="store_true", help="OpenAPI şemasını yazdır ve çık")
    parser.add_argument("--rules-selftest", action="store_true",
                        help="kural motorunun örnek paketini çalıştır, sonucu yazdır ve çık (paket doğrulaması)")
    parser.add_argument("--crawl-selftest", action="store_true",
                        help="tarayıcı parçalarını (robots, sitemap, ayrıştırıcı, zstd, HTTP istemcisi) ağa çıkmadan "
                             "dene ve çık (paket doğrulaması)")
    parser.add_argument("--speech-selftest", action="store_true",
                        help="sesle yazma kütüphanelerini (faster-whisper, CTranslate2, VAD) modelsiz dene ve çık "
                             "(paket doğrulaması)")
    sub = parser.add_subparsers(dest="command", title="komutlar", metavar="<komut>")

    sub.add_parser("secret-key", help="sunucu için yeni ana anahtar üret (PCC_SECRET_KEY)")

    user = sub.add_parser("user", help="kullanıcı hesapları (yalnızca sunucu kipi)")
    users = user.add_subparsers(dest="user_command", title="işlemler", metavar="<işlem>", required=True)
    add = users.add_parser("add", help="kullanıcı ekle (parola sorulur ya da PCC_NEW_PASSWORD'dan alınır)")
    add.add_argument("username", metavar="ad")
    add.add_argument("--role", choices=ROLES, default="editor", metavar="ROL",
                     help="admin (yönetici), editor (düzenleyici) ya da viewer (izleyici); varsayılan: editor")
    add.add_argument("--display-name", metavar="AD", help="görünen ad")
    users.add_parser("list", help="kullanıcıları listele")
    for name, help_tr in (
        ("reset-2fa", "2FA'yı sıfırla (kullanıcı sonraki girişte yeniden kurar)"),
        ("reset-password", "geçici parola üret (ilk girişte değiştirilir)"),
        ("disable", "hesabı devre dışı bırak (tüm oturumları kapanır)"),
        ("enable", "hesabı yeniden etkinleştir"),
    ):
        p = users.add_parser(name, help=help_tr)
        p.add_argument("username", metavar="ad")

    transfer = sub.add_parser("transfer", help="taşıma paketi")
    transfers = transfer.add_subparsers(dest="transfer_command", title="işlemler", metavar="<işlem>", required=True)
    imp = transfers.add_parser("import", help="taşıma paketini boş bir DevKubbe'ye al")
    imp.add_argument("package", metavar="paket", help="pcc-tasima-....zip dosyası")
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
    """Sunucu kipi ayarlarını okur ve doğrular; hatalı değerde açık Türkçe ValueError."""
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
        web_dir=env.get("PCC_WEB_DIR") or None,
        forwarded_allow_ips=env.get("PCC_FORWARDED_ALLOW_IPS") or "127.0.0.1",
        egress_allow=egress.parse_allow(env.get("PCC_EGRESS_ALLOW", "")))


# --- yönetim komutları ----------------------------------------------------------------------------------
def run(args: argparse.Namespace) -> int:
    from pcc.auth import AuthInputError
    from pcc.crypto import CryptoError
    from pcc.transfer import TransferError

    try:
        if args.command == "secret-key":
            return _secret_key()
        paths = AppPaths(Path(args.data_dir) if args.data_dir else default_root())
        if args.command == "user":
            return _user(args, paths)
        if args.command == "transfer":
            return _transfer_import(args, paths)
    except (CliError, AuthInputError, CryptoError, TransferError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1
    print(f"Bilinmeyen komut: {args.command}", file=sys.stderr)
    return 2


def _server_key(mode: str) -> bytes | None:
    from pcc.crypto import load_server_key

    return load_server_key() if mode == "server" else None


def _services(paths: AppPaths, mode: str, secret_key: bytes | None = None) -> Services:
    from pcc.services import RuntimeConfig, Services

    cfg = RuntimeConfig(boot_id=f"cli-{uuid.uuid4().hex[:8]}", token=secrets.token_urlsafe(32), mode=mode,
                        secret_key=secret_key or _server_key(mode))
    svc = Services(paths, cfg)
    svc.init_storage()
    return svc


def _secret_key() -> int:
    from pcc.crypto import generate_key

    print(generate_key())
    print("Bu anahtarı sunucuda PCC_SECRET_KEY olarak saklayın (parola yöneticisi + güvenli yedek). Anahtar "
          "kaybolursa sunucudaki şifreli değerler (API anahtarları, 2FA) çözülemez; değiştirilirse yeniden "
          "girilmeleri gerekir.", file=sys.stderr)
    return 0


def _new_password() -> str:
    password = os.environ.pop("PCC_NEW_PASSWORD", "")
    if password:
        return password
    if not sys.stdin.isatty():
        raise CliError("Parola girilemedi: etkileşimli terminal yok. Komutu 'docker exec -it ...' ile çalıştırın "
                       "ya da parolayı PCC_NEW_PASSWORD ortam değişkeniyle verin.")
    first = getpass.getpass("Parola (en az 8 karakter): ")
    if getpass.getpass("Parola (tekrar): ") != first:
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
                print("Henüz kullanıcı yok. İlk yöneticiyi ekleyin: pcc-core user add <ad> --role admin")
                return 0
            print(f"{'AD':<24} {'ROL':<13} {'2FA':<7} {'DURUM':<14} SON GİRİŞ")
            for u in rows:
                state = "devre dışı" if u["disabled_at"] else "etkin"
                print(f"{u['username']:<24} {u['role_tr']:<13} {'açık' if u['totp_enabled'] else 'kapalı':<7} "
                      f"{state:<14} {u['last_login_at'] or '-'}")
            return 0
        if args.user_command == "add":
            password = _new_password()
            u = auth.create_user(args.username, password, role=args.role, display_name=args.display_name,
                                 actor=CLI_ACTOR)
            print(f"Kullanıcı oluşturuldu: {u['username']} ({u['role_tr']})")
            print("İlk girişte iki adımlı doğrulama (2FA) kurulumu istenecek; bir doğrulayıcı uygulama "
                  "(ör. Google Authenticator, Aegis, 1Password) hazır olsun.")
            return 0
        user = auth.find_user(args.username)
        if user is None:
            raise CliError(f"Kullanıcı bulunamadı: {args.username}")
        if args.user_command == "reset-2fa":
            auth.reset_2fa(user["id"], actor=CLI_ACTOR)
            print(f"2FA sıfırlandı: {user['username']}. Tüm oturumları kapatıldı; sonraki girişte 2FA yeniden "
                  "kurulacak.")
        elif args.user_command == "reset-password":
            temp = auth.reset_password(user["id"], actor=CLI_ACTOR)
            print(f"Geçici parola (yalnızca şimdi gösterilir): {temp}")
            print(f"{user['username']} ilk girişte parolasını değiştirmek zorunda; tüm oturumları kapatıldı.")
        elif args.user_command in ("disable", "enable"):
            disabled = args.user_command == "disable"
            auth.update_user(user["id"], disabled=disabled, actor=CLI_ACTOR)
            print(f"{user['username']}: {'devre dışı bırakıldı (oturumları kapatıldı)' if disabled else 'etkin'}")
        return 0
    finally:
        svc.db.close_all()


def _transfer_import(args: argparse.Namespace, paths: AppPaths) -> int:
    from pcc.proclock import DataDirLock
    from pcc.transfer import apply_pending_import, record_import, stage_import

    package = Path(args.package)
    if not package.is_file():
        raise CliError(f"Paket bulunamadı: {package}")
    secret_key = _server_key(args.mode)  # anahtar eksikse paket hiç uygulanmadan dur
    paths.ensure()
    staged = stage_import(paths, package)
    counts = staged.get("counts") or {}
    print(f"Paket doğrulandı: {staged['package']} (DevKubbe {staged.get('app_version')}, {staged.get('created_at')})")
    print(f"  {counts.get('projects', 0)} proje · {counts.get('strategies', 0)} strateji · "
          f"{counts.get('audit_logs', 0)} denetim kaydı · {counts.get('legacy_url_inspection_history', 0)} URL "
          "denetim geçmişi satırı")
    lock = DataDirLock(paths.core_lock)
    if not lock.acquire():
        print("DevKubbe çekirdeği şu anda çalışıyor: paket hazırlandı, çekirdek yeniden başlatıldığında uygulanacak "
              "(ör. docker compose restart pcc).")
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
        raise CliError(str(result.get("error")))
    print("Taşıma paketi içe alındı.")
    if result.get("pre_import_backup"):
        print(f"Önceki (boş) veritabanının yedeği: {result['pre_import_backup']}")
    print("Gizli değerler (API anahtarları, OAuth) pakette yoktur; Ayarlar > Kimlik bilgileri'nden yeniden girin.")
    if staged.get("users"):
        print(f"Pakette {staged['users']} kullanıcı hesabı var. Sunucu anahtarı kaynaktakinden farklıysa bu "
              "kullanıcıların 2FA'sını sıfırlayın: pcc-core user reset-2fa <ad>")
    return 0
