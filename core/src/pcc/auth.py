# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sunucu kipi kimlik doğrulama: kullanıcılar, parola (scrypt), TOTP 2FA (RFC 6238), kurtarma kodları,
oturumlar (her oturum bir cihazdır), deneme sınırı, roller ve yerel ajan belirteçleri.

Kurallar:
- Sunucu kipinde 2FA zorunludur: 2FA'sı olmayan kullanıcı parolayla girince yalnızca 2FA kurulumu yapabilen
  kısıtlı bir oturum alır.
- Belirteçler (oturum, ajan) veritabanında yalnızca özetleriyle durur; düz belirteç istemciye bir kez verilir.
- Hata mesajları kullanıcı adının var olup olmadığını sızdırmaz; zamanlama da eşitlenir.
- Aynı TOTP kodu ikinci kez kullanılamaz; kurtarma kodları tek kullanımlıktır.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import secrets
import struct
import threading
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from pcc.crypto import CryptoError
from pcc.timeutil import iso, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.services import Services

ROLES = ("admin", "editor", "viewer")
ROLE_TR = {"admin": "Yönetici", "editor": "Düzenleyici", "viewer": "İzleyici"}
SESSION_TTL = {"browser": timedelta(days=7), "desktop": timedelta(days=30)}
# Kayan süreye rağmen bir oturum en çok bu kadar yaşar; sonra parola + 2FA yeniden istenir.
SESSION_MAX_AGE = timedelta(days=90)
ENROLL_TTL = timedelta(minutes=15)
CHALLENGE_TTL = timedelta(minutes=5)
FAIL_WINDOW = timedelta(minutes=15)
USER_FAIL_LIMIT = 5
IP_FAIL_LIMIT = 20
# Parola doğru, kod hatalı: parola sızmış demektir. Bu sayaç parolayla sıfırlanmaz, yalnız tam girişle (24 saat).
TOTP_FAIL_WINDOW = timedelta(hours=24)
TOTP_FAIL_LIMIT = 10
CHALLENGE_ATTEMPTS = 5
TOTP_STEP = 30
TOTP_DIGITS = 6
SESSION_PREFIX = "pcs_"
AGENT_PREFIX = "agt_"
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}
_DUMMY_HASH = "scrypt$32768$8$1$AAAAAAAAAAAAAAAAAAAAAA$" + "A" * 43
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # karışan harfler (i, l, o, 0, 1) yok
GENERIC_LOGIN_ERROR = "Kullanıcı adı, parola ya da kod hatalı"


def ip_key(ip: str) -> str:
    """Hız sınırı anahtarı: IPv6'da tek kullanıcı genelde bir /64 bloğunun tamamına sahiptir; blok tek sayılır."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return f"ip:{ip[:64]}"
    if addr.version == 6:
        if addr.ipv4_mapped is not None:
            return f"ip:{addr.ipv4_mapped}"
        return f"ip:{ipaddress.ip_network(f'{addr}/64', strict=False)}"
    return f"ip:{addr}"


class AuthError(Exception):
    """Kimlik doğrulama hatası (HTTP 401/403)."""

    status = 401


class RateLimited(AuthError):
    status = 429

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class AuthInputError(ValueError):
    """Kullanıcı girdisi hatası (zayıf parola, geçersiz rol…) → HTTP 400."""


# --- parola ----------------------------------------------------------------------------------------
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# scrypt (n=2^15, r=8) her çağrıda ~32 MiB bellek ister; eşzamanlı giriş seli 1 GB'lık konteyneri
# çökertmesin diye aynı anda en çok 4 hesaplama yapılır (kimlik doğrulamasız bellek DoS'una karşı).
_SCRYPT_SLOTS = threading.BoundedSemaphore(4)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    with _SCRYPT_SLOTS:
        dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, dklen=32, maxmem=64 * 1024 * 1024, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, expected = stored.split("$")
        with _SCRYPT_SLOTS:
            dk = hashlib.scrypt(password.encode("utf-8"), salt=_unb64(salt), n=int(n), r=int(r), p=int(p),
                                dklen=32, maxmem=64 * 1024 * 1024)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk, _unb64(expected))


_COMMON = {"password", "parola123", "123456789012", "qwertyuiopas", "sifre123456", "admin1234567",
           "12345678", "123456789", "1234567890", "password1", "parola12", "qwerty12", "qwertyui",
           "admin123", "sifre123", "abcd1234", "abc12345"}

PASSWORD_MIN_LENGTH = 8


def check_password_policy(password: str, username: str) -> None:
    if len(password) < PASSWORD_MIN_LENGTH:
        raise AuthInputError("Parola en az 8 karakter olmalı")
    if len(password) > 256:
        raise AuthInputError("Parola en fazla 256 karakter olabilir")
    if len(set(password)) < 6:
        raise AuthInputError("Parola en az 6 farklı karakter içermeli")
    low = password.lower()
    if username and username.lower() in low:
        raise AuthInputError("Parola kullanıcı adını içeremez")
    if low in _COMMON:
        raise AuthInputError("Bu parola çok yaygın; başka bir parola seçin")


# --- TOTP (RFC 6238) ---------------------------------------------------------------------------------
def new_totp_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")


def _hotp(secret_b32: str, counter: int) -> str:
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** TOTP_DIGITS)
    return str(code).zfill(TOTP_DIGITS)


def totp_step(at: float | None = None) -> int:
    return int((time.time() if at is None else at) // TOTP_STEP)


def totp_code(secret_b32: str, at: float | None = None) -> str:
    return _hotp(secret_b32, totp_step(at))


def verify_totp(secret_b32: str, code: str, last_step: int | None, at: float | None = None) -> int | None:
    """Doğruysa kullanılan adımı döndürür (±1 adım saat kayması); daha önce kullanılmış adım reddedilir."""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != TOTP_DIGITS:
        return None
    now = totp_step(at)
    for step in (now - 1, now, now + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(_hotp(secret_b32, step), code):
            return step
    return None


def otpauth_uri(secret_b32: str, username: str) -> str:
    issuer = "DevKubbe"
    return (f"otpauth://totp/{quote(issuer)}:{quote(username)}?secret={secret_b32}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_STEP}")


def qr_svg(text: str) -> str:
    import segno

    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=5, border=2, dark="#0f172a", light="#ffffff")
    return buf.getvalue().decode("utf-8")


# --- belirteçler -------------------------------------------------------------------------------------
def new_token(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_recovery_code() -> str:
    raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
    return f"{raw[:5]}-{raw[5:]}"


_GITHUB_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


@dataclass(frozen=True, slots=True)
class SessionInfo:
    session_id: int
    user_id: int
    username: str
    display_name: str | None
    role: str
    kind: str
    scope: str
    auth_at: str
    must_change_password: bool


@dataclass(frozen=True, slots=True)
class AgentInfo:
    agent_id: int
    name: str
    user_id: int
    username: str
    capabilities: tuple[str, ...]


class Auth:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- yardımcılar ---
    def _box(self):
        box = self.svc.secret_box
        if not hasattr(box, "keyed_hash"):
            raise AuthInputError("Kullanıcı hesapları yalnızca sunucu kipinde (sunucu anahtarıyla) kullanılabilir")
        return box

    def _audit(self, action: str, summary: str, *, actor: str, result: str = "ok", entity_id: Any = None,
               details: dict[str, Any] | None = None) -> None:
        self.svc.audit.record(action, summary, actor_type="user", actor=actor, entity_type="user",
                              entity_id=entity_id, details=details or {}, result=result)

    def _failures(self, key: str, window: timedelta = FAIL_WINDOW) -> int:
        since = iso(utcnow() - window)
        return int(self.db.scalar("SELECT count(*) FROM auth_failures WHERE key=? AND at>=?", (key, since)) or 0)

    def _fail(self, *keys: str) -> None:
        now = now_iso()
        with self.db.tx() as c:
            for k in keys:
                c.execute("INSERT INTO auth_failures(key, at) VALUES (?, ?)", (k, now))
            c.execute("DELETE FROM auth_failures WHERE at < ?",
                      (iso(utcnow() - timedelta(days=1)),))

    def _check_rate(self, username: str, ip: str | None) -> None:
        if self._failures(f"user:{username.lower()}") >= USER_FAIL_LIMIT or (
                ip and self._failures(ip_key(ip)) >= IP_FAIL_LIMIT):
            raise RateLimited("Çok fazla başarısız deneme; 15 dakika sonra tekrar deneyin",
                              int(FAIL_WINDOW.total_seconds()))

    def _user(self, username: str) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,))

    def _seal_totp(self, user_id: int, secret: str) -> bytes:
        return self._box().seal(secret.encode("ascii"), context=f"totp:{user_id}")

    def _open_totp(self, user: dict[str, Any]) -> str:
        try:
            return self._box().open(user["totp_secret_blob"], context=f"totp:{user['id']}").decode("ascii")
        except CryptoError as exc:
            raise AuthError("2FA anahtarı çözülemedi; yöneticiden 2FA sıfırlaması isteyin") from exc

    def _new_session(self, user: dict[str, Any], *, kind: str, scope: str, device_name: str | None,
                     user_agent: str | None, ip: str | None) -> dict[str, Any]:
        token = new_token(SESSION_PREFIX)
        now = utcnow()
        ttl = ENROLL_TTL if scope == "enroll" else SESSION_TTL[kind]
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO user_sessions(user_id, token_hash, kind, scope, device_name, user_agent, ip, created_at,"
                " last_seen_at, expires_at, auth_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (user["id"], token_hash(token), kind, scope, (device_name or "")[:80] or None, (user_agent or "")[:200]
                 or None, ip, now_iso(), now_iso(), iso(now + ttl), now_iso()))
            sid = int(cur.lastrowid)
            if scope == "full":
                c.execute("UPDATE users SET last_login_at=? WHERE id=?", (now_iso(), user["id"]))
        return {"token": token, "session_id": sid, "scope": scope, "kind": kind,
                "expires_at": iso(now + ttl)}

    # --- kullanıcı yönetimi ---
    def count_users(self) -> int:
        return int(self.db.scalar("SELECT count(*) FROM users") or 0)

    def create_user(self, username: str, password: str, *, role: str = "editor", display_name: str | None = None,
                    actor: str = "sistem", must_change_password: bool = False) -> dict[str, Any]:
        username = username.strip()
        if not (3 <= len(username) <= 40) or not all(ch.isalnum() or ch in "._-" for ch in username):
            raise AuthInputError("Kullanıcı adı 3–40 karakter olmalı (harf, rakam, . _ -)")
        if role not in ROLES:
            raise AuthInputError(f"Rol şunlardan biri olmalı: {', '.join(ROLES)}")
        check_password_policy(password, username)
        if self._user(username):
            raise AuthInputError("Bu kullanıcı adı zaten var")
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO users(username, display_name, role, password_hash, must_change_password, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (username, display_name, role, hash_password(password), 1 if must_change_password else 0, now_iso(),
                 now_iso()))
            uid = int(cur.lastrowid)
        self._audit("user.create", f"Kullanıcı oluşturuldu: {username} ({ROLE_TR[role]})", actor=actor, entity_id=uid,
                    details={"role": role})
        return self.user(uid)

    def user(self, user_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT id, username, display_name, role, totp_enabled, must_change_password, disabled_at,"
                          " created_at, last_login_at, github_login, git_emails_json FROM users WHERE id=?", (user_id,))
        if row is None:
            raise AuthInputError("Kullanıcı bulunamadı")
        row["git_emails"] = json.loads(row.pop("git_emails_json") or "[]")
        row["totp_enabled"] = bool(row["totp_enabled"])
        row["must_change_password"] = bool(row["must_change_password"])
        row["role_tr"] = ROLE_TR[row["role"]]
        row["active_sessions"] = int(self.db.scalar(
            "SELECT count(*) FROM user_sessions WHERE user_id=? AND revoked_at IS NULL AND expires_at>?",
            (user_id, now_iso())) or 0)
        return row

    def list_users(self) -> list[dict[str, Any]]:
        return [self.user(r["id"]) for r in self.db.query("SELECT id FROM users ORDER BY username")]

    def find_user(self, username: str) -> dict[str, Any] | None:
        row = self._user(username.strip())
        return self.user(row["id"]) if row else None

    def find_by_git(self, *, email: str | None = None, login: str | None = None) -> dict[str, Any] | None:
        """Commit yazarını (git e-postası) ya da GitHub hesabını PCC kullanıcısına bağlar (Faz 43 git izleme)."""
        if login:
            row = self.db.one("SELECT id FROM users WHERE github_login=? COLLATE NOCASE", (login.strip(),))
            if row:
                return self.user(row["id"])
        if email:
            row = self.db.one("SELECT u.id FROM users u, json_each(u.git_emails_json) e WHERE e.value=? LIMIT 1",
                              (email.strip().lower(),))
            if row:
                return self.user(row["id"])
        return None

    def _git_identity(self, user_id: int, github_login: str | None,
                      git_emails: list[str] | None) -> tuple[str | None, str | None]:
        login = None
        if github_login is not None:
            login = github_login.strip().lstrip("@") or None
            if login is not None and not _GITHUB_LOGIN.fullmatch(login):
                raise AuthInputError("GitHub kullanıcı adı geçersiz (harf, rakam ve tire; en çok 39 karakter)")
            if login and self.db.one("SELECT 1 FROM users WHERE github_login=? COLLATE NOCASE AND id<>?",
                                     (login, user_id)):
                raise AuthInputError("Bu GitHub hesabı başka bir kullanıcıya bağlı")
        emails_json = None
        if git_emails is not None:
            emails = sorted({e.strip().lower() for e in git_emails if e.strip()})
            if len(emails) > 10:
                raise AuthInputError("En çok 10 git e-postası girilebilir")
            for e in emails:
                if len(e) > 254 or not _EMAIL.fullmatch(e):
                    raise AuthInputError(f"Geçersiz e-posta: {e[:80]}")
                other = self.db.one("SELECT u.username FROM users u, json_each(u.git_emails_json) x"
                                    " WHERE x.value=? AND u.id<>?", (e, user_id))
                if other:
                    raise AuthInputError(f"{e} başka bir kullanıcıya bağlı: {other['username']}")
            emails_json = json.dumps(emails)
        return login, emails_json

    def update_user(self, user_id: int, *, role: str | None = None, disabled: bool | None = None,
                    display_name: str | None = None, github_login: str | None = None,
                    git_emails: list[str] | None = None, actor: str) -> dict[str, Any]:
        u = self.user(user_id)
        login, emails_json = self._git_identity(user_id, github_login, git_emails)
        if role is not None and role not in ROLES:
            raise AuthInputError(f"Rol şunlardan biri olmalı: {', '.join(ROLES)}")
        if (role not in (None, "admin") or disabled) and u["role"] == "admin" and not u["disabled_at"]:
            admins = int(self.db.scalar("SELECT count(*) FROM users WHERE role='admin' AND disabled_at IS NULL") or 0)
            if admins <= 1:
                raise AuthInputError("Son etkin yönetici kaldırılamaz ya da devre dışı bırakılamaz")
        with self.db.tx() as c:
            if role is not None:
                c.execute("UPDATE users SET role=?, updated_at=? WHERE id=?", (role, now_iso(), user_id))
            if display_name is not None:
                c.execute("UPDATE users SET display_name=?, updated_at=? WHERE id=?",
                          (display_name.strip() or None, now_iso(), user_id))
            if github_login is not None:
                c.execute("UPDATE users SET github_login=?, updated_at=? WHERE id=?", (login, now_iso(), user_id))
            if emails_json is not None:
                c.execute("UPDATE users SET git_emails_json=?, updated_at=? WHERE id=?",
                          (emails_json, now_iso(), user_id))
            if disabled is not None:
                c.execute("UPDATE users SET disabled_at=?, updated_at=? WHERE id=?",
                          (now_iso() if disabled else None, now_iso(), user_id))
                if disabled:
                    c.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                              (now_iso(), user_id))
                    c.execute("UPDATE agents SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                              (now_iso(), user_id))
        self._audit("user.update", f"Kullanıcı güncellendi: {u['username']}", actor=actor, entity_id=user_id,
                    details={"role": role, "disabled": disabled, "github_login": login if github_login is not None
                             else None, "git_emails": json.loads(emails_json) if emails_json else None})
        return self.user(user_id)

    def reset_password(self, user_id: int, *, actor: str) -> str:
        """Geçici parola üretir (bir kez gösterilir); kullanıcı ilk girişte değiştirir; tüm oturumlar kapanır."""
        u = self.user(user_id)
        temp = "-".join(secrets.token_urlsafe(4) for _ in range(4))
        with self.db.tx() as c:
            c.execute("UPDATE users SET password_hash=?, must_change_password=1, updated_at=? WHERE id=?",
                      (hash_password(temp), now_iso(), user_id))
            c.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                      (now_iso(), user_id))
            # Hesap ele geçirilmiş olabilir: o kullanıcının ürettiği ajan belirteçleri de kapanır
            c.execute("UPDATE agents SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now_iso(), user_id))
        self._audit("user.reset_password", f"Parola sıfırlandı: {u['username']}", actor=actor, entity_id=user_id)
        return temp

    def reset_2fa(self, user_id: int, *, actor: str) -> None:
        u = self.user(user_id)
        with self.db.tx() as c:
            c.execute("UPDATE users SET totp_secret_blob=NULL, totp_enabled=0, totp_last_step=NULL, updated_at=?"
                      " WHERE id=?", (now_iso(), user_id))
            c.execute("DELETE FROM recovery_codes WHERE user_id=?", (user_id,))
            c.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                      (now_iso(), user_id))
            c.execute("UPDATE agents SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now_iso(), user_id))
        self._audit("user.reset_2fa", f"2FA sıfırlandı: {u['username']}", actor=actor, entity_id=user_id)

    # --- giriş ---
    def login(self, username: str, password: str, *, kind: str, device_name: str | None = None,
              user_agent: str | None = None, ip: str | None = None) -> dict[str, Any]:
        if kind not in SESSION_TTL:
            raise AuthInputError("Geçersiz istemci türü")
        self._check_rate(username, ip)
        user = self._user(username)
        ok = verify_password(password, user["password_hash"] if user else _DUMMY_HASH)
        if not user or not ok or user["disabled_at"]:
            self._fail(f"user:{username.lower()}", *([ip_key(ip)] if ip else []))
            self._audit("auth.login", f"Başarısız giriş denemesi: {username[:40]}", actor=username[:40] or "?",
                        result="denied", details={"ip": ip, "kind": kind})
            if user and self._failures(f"user:{username.lower()}") == USER_FAIL_LIMIT:
                self.svc.notifications.create(
                    "auth.lockout", f"{user['username']} hesabı 15 dakika kilitlendi (art arda hatalı parola)",
                    severity="warning", body_tr=f"Son deneme IP: {ip or '-'}",
                    dedupe_key=f"auth.lockout:user:{user['id']}", dedupe_hours=0.25)
            raise AuthError(GENERIC_LOGIN_ERROR)
        with self.db.tx() as c:
            c.execute("DELETE FROM auth_failures WHERE key=?", (f"user:{username.lower()}",))
            c.execute("DELETE FROM login_challenges WHERE expires_at < ?", (now_iso(),))
        if not user["totp_enabled"]:
            session = self._new_session(user, kind=kind, scope="enroll", device_name=device_name,
                                        user_agent=user_agent, ip=ip)
            self._audit("auth.login", f"Parola doğrulandı, 2FA kurulumu gerekli: {user['username']}",
                        actor=user["username"], entity_id=user["id"], details={"kind": kind, "ip": ip})
            return {"stage": "enroll", **session}
        challenge = secrets.token_urlsafe(24)
        with self.db.tx() as c:
            c.execute("INSERT INTO login_challenges(id, user_id, kind, device_name, user_agent, ip, created_at,"
                      " expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                      (challenge, user["id"], kind, device_name, user_agent, ip, now_iso(),
                       iso(utcnow() + CHALLENGE_TTL)))
        return {"stage": "totp", "challenge": challenge}

    def login_second_factor(self, challenge: str, code: str, *, ip: str | None = None) -> dict[str, Any]:
        ch = self.db.one("SELECT * FROM login_challenges WHERE id=?", (challenge,))
        if ch is None or parse_iso(ch["expires_at"]) < utcnow() or ch["attempts"] >= CHALLENGE_ATTEMPTS:
            raise AuthError("Giriş süresi doldu; parolayla yeniden başlayın")
        user = self.db.one("SELECT * FROM users WHERE id=?", (ch["user_id"],))
        if user is None or user["disabled_at"]:
            raise AuthError(GENERIC_LOGIN_ERROR)
        self._check_rate(user["username"], ip)
        totp_key = f"totp:{user['id']}"
        if self._failures(totp_key, TOTP_FAIL_WINDOW) >= TOTP_FAIL_LIMIT:
            raise RateLimited("Çok fazla hatalı 2FA kodu; hesap 24 saat kilitli. Yöneticiye başvurun",
                              int(TOTP_FAIL_WINDOW.total_seconds()))
        method = "totp"
        step = verify_totp(self._open_totp(user), code, user["totp_last_step"])
        if step is None:
            method = "recovery"
            if not self._use_recovery_code(user["id"], code):
                with self.db.tx() as c:
                    c.execute("UPDATE login_challenges SET attempts=attempts+1 WHERE id=?", (challenge,))
                self._fail(f"user:{user['username'].lower()}", totp_key, *([ip_key(ip)] if ip else []))
                self._audit("auth.login", f"Hatalı 2FA kodu: {user['username']}", actor=user["username"],
                            entity_id=user["id"], result="denied", details={"ip": ip})
                # Parola doğru ama kod yanlış: parola başkasının elinde olabilir — yönetici her seferinde haberdar
                self.svc.notifications.create(
                    "auth.totp_failed", f"{user['username']}: parola doğru, 2FA kodu hatalı",
                    severity="critical" if self._failures(totp_key, TOTP_FAIL_WINDOW) >= TOTP_FAIL_LIMIT
                    else "warning",
                    body_tr=f"IP: {ip or '-'}. Siz değilseniz parolayı hemen değiştirin.",
                    dedupe_key=f"auth.totp_failed:{user['id']}", dedupe_hours=1)
                raise AuthError(GENERIC_LOGIN_ERROR)
        with self.db.tx() as c:
            if step is not None:
                c.execute("UPDATE users SET totp_last_step=? WHERE id=?", (step, user["id"]))
            c.execute("DELETE FROM login_challenges WHERE id=?", (challenge,))
            c.execute("DELETE FROM auth_failures WHERE key=?", (totp_key,))
        session = self._new_session(user, kind=ch["kind"], scope="full", device_name=ch["device_name"],
                                    user_agent=ch["user_agent"], ip=ip or ch["ip"])
        left = int(self.db.scalar("SELECT count(*) FROM recovery_codes WHERE user_id=? AND used_at IS NULL",
                                  (user["id"],)) or 0)
        self._audit("auth.login", f"Giriş yapıldı: {user['username']} ({ch['kind']})", actor=user["username"],
                    entity_id=user["id"], details={"method": method, "kind": ch["kind"], "ip": ip,
                                                   "session_id": session["session_id"]})
        if method == "recovery":
            self.svc.notifications.create("auth.recovery_used", f"{user['username']} kurtarma koduyla giriş yaptı",
                                          severity="warning", body_tr=f"Kalan kurtarma kodu: {left}")
        return {"stage": "done", **session, "recovery_codes_left": left}

    def _use_recovery_code(self, user_id: int, code: str) -> bool:
        normalized = code.strip().lower()
        if len(normalized.replace("-", "")) != 10:
            return False
        if "-" not in normalized:
            normalized = f"{normalized[:5]}-{normalized[5:]}"
        h = self._box().keyed_hash(normalized)
        with self.db.tx() as c:
            row = c.execute("SELECT id FROM recovery_codes WHERE user_id=? AND code_hash=? AND used_at IS NULL",
                            (user_id, h)).fetchone()
            if row is None:
                return False
            c.execute("UPDATE recovery_codes SET used_at=? WHERE id=?", (now_iso(), row[0]))
        return True

    # --- 2FA kurulumu ---
    def _ensure_not_enrolled(self, user_id: int) -> None:
        # Kurulu 2FA oturumdan yeniden kurulamaz: aksi hâlde ele geçirilmiş bir oturum 2FA'yı kapatıp hesabı
        # yalnızca parolaya düşürebilirdi. Cihaz değişince yönetici (ya da komut satırı) 2FA'yı sıfırlar.
        if self.db.scalar("SELECT totp_enabled FROM users WHERE id=?", (user_id,)):
            raise AuthInputError("2FA zaten kurulu. Yeni cihaz için yöneticiden 2FA sıfırlaması isteyin")

    def enroll_begin(self, info: SessionInfo) -> dict[str, Any]:
        self._ensure_not_enrolled(info.user_id)
        secret = new_totp_secret()
        with self.db.tx() as c:
            c.execute("UPDATE users SET totp_secret_blob=?, totp_enabled=0, updated_at=? WHERE id=?",
                      (self._seal_totp(info.user_id, secret), now_iso(), info.user_id))
        uri = otpauth_uri(secret, info.username)
        return {"secret": secret, "otpauth_uri": uri, "qr_svg": qr_svg(uri)}

    def enroll_confirm(self, info: SessionInfo, code: str) -> dict[str, Any]:
        self._ensure_not_enrolled(info.user_id)
        user = self.db.one("SELECT * FROM users WHERE id=?", (info.user_id,))
        if user is None or user["totp_secret_blob"] is None:
            raise AuthInputError("Önce 2FA kurulumunu başlatın")
        step = verify_totp(self._open_totp(user), code, None)
        if step is None:
            raise AuthInputError("Kod doğrulanamadı; uygulamadaki güncel 6 haneli kodu girin")
        codes = [new_recovery_code() for _ in range(10)]
        box = self._box()
        with self.db.tx() as c:
            c.execute("UPDATE users SET totp_enabled=1, totp_last_step=?, updated_at=? WHERE id=?",
                      (step, now_iso(), info.user_id))
            c.execute("DELETE FROM recovery_codes WHERE user_id=?", (info.user_id,))
            for code_plain in codes:
                c.execute("INSERT INTO recovery_codes(user_id, code_hash, created_at) VALUES (?, ?, ?)",
                          (info.user_id, box.keyed_hash(code_plain), now_iso()))
            if info.scope == "enroll":
                c.execute("UPDATE user_sessions SET scope='full', expires_at=?, auth_at=? WHERE id=?",
                          (iso(utcnow() + SESSION_TTL[info.kind]), now_iso(),
                           info.session_id))
                c.execute("UPDATE users SET last_login_at=? WHERE id=?", (now_iso(), info.user_id))
        self._audit("auth.2fa.enroll", f"2FA kuruldu: {info.username}", actor=info.username, entity_id=info.user_id)
        return {"recovery_codes": codes}

    # --- oturum ---
    def authenticate(self, token: str) -> SessionInfo | None:
        if not token.startswith(SESSION_PREFIX):
            return None
        row = self.db.one(
            "SELECT s.id, s.user_id, s.kind, s.scope, s.auth_at, s.expires_at, s.last_seen_at, s.revoked_at,"
            " u.username, u.display_name, u.role, u.disabled_at, u.must_change_password"
            " FROM user_sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash=?", (token_hash(token),))
        if row is None or row["revoked_at"] or row["disabled_at"] or parse_iso(row["expires_at"]) < utcnow():
            return None
        if utcnow() - parse_iso(row["auth_at"]) > SESSION_MAX_AGE:
            return None
        if utcnow() - parse_iso(row["last_seen_at"]) > timedelta(minutes=5):
            with self.db.tx() as c:  # kayan süre: etkin cihaz oturumu uzar
                extra = SESSION_TTL[row["kind"]] if row["scope"] == "full" else ENROLL_TTL
                c.execute("UPDATE user_sessions SET last_seen_at=?, expires_at=? WHERE id=?",
                          (now_iso(), iso(utcnow() + extra), row["id"]))
        return SessionInfo(row["id"], row["user_id"], row["username"], row["display_name"], row["role"], row["kind"],
                           row["scope"], row["auth_at"], bool(row["must_change_password"]))

    def session_active(self, session_id: int) -> bool:
        """Uzun süren bağlantılar (olay akışı) için: oturum kapatıldı, süresi doldu ya da kullanıcı kapatıldı mı?"""
        row = self.db.one("SELECT s.revoked_at, s.expires_at, s.auth_at, u.disabled_at FROM user_sessions s"
                          " JOIN users u ON u.id = s.user_id WHERE s.id=?", (session_id,))
        return bool(row and not row["revoked_at"] and not row["disabled_at"]
                    and parse_iso(row["expires_at"]) >= utcnow()
                    and utcnow() - parse_iso(row["auth_at"]) <= SESSION_MAX_AGE)

    def me(self, info: SessionInfo) -> dict[str, Any]:
        u = self.user(info.user_id)
        left = int(self.db.scalar("SELECT count(*) FROM recovery_codes WHERE user_id=? AND used_at IS NULL",
                                  (info.user_id,)) or 0)
        return {**u, "session_id": info.session_id, "session_kind": info.kind, "scope": info.scope,
                "recovery_codes_left": left}

    def logout(self, info: SessionInfo) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE user_sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
                      (now_iso(), info.session_id))
        self._audit("auth.logout", f"Çıkış yapıldı: {info.username}", actor=info.username, entity_id=info.user_id)

    def sessions(self, user_id: int, current_session_id: int | None = None) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT id, kind, scope, device_name, user_agent, ip, created_at, last_seen_at, expires_at"
            " FROM user_sessions"
            " WHERE user_id=? AND revoked_at IS NULL AND expires_at>? ORDER BY last_seen_at DESC", (user_id, now_iso()))
        for r in rows:
            r["current"] = r["id"] == current_session_id
        return rows

    def revoke_session(self, info: SessionInfo, session_id: int, *, any_user: bool = False) -> None:
        row = self.db.one("SELECT user_id FROM user_sessions WHERE id=?", (session_id,))
        if row is None or (row["user_id"] != info.user_id and not any_user):
            raise AuthInputError("Oturum bulunamadı")
        with self.db.tx() as c:
            c.execute("UPDATE user_sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
                      (now_iso(), session_id))
        self._audit("auth.session.revoke", f"Oturum kapatıldı (#{session_id})", actor=info.username,
                    entity_id=row["user_id"], details={"session_id": session_id})

    def change_password(self, info: SessionInfo, current: str, new: str) -> None:
        self._check_rate(info.username, None)  # ele geçirilmiş oturumla mevcut parolayı deneme yanılma sınırlı
        user = self.db.one("SELECT * FROM users WHERE id=?", (info.user_id,))
        if user is None or not verify_password(current, user["password_hash"]):
            self._fail(f"user:{info.username.lower()}")
            raise AuthError("Mevcut parola hatalı")
        check_password_policy(new, info.username)
        with self.db.tx() as c:
            c.execute("UPDATE users SET password_hash=?, must_change_password=0, updated_at=? WHERE id=?",
                      (hash_password(new), now_iso(), info.user_id))
            # Diğer cihazlar kapanır; bu oturum açık kalır
            c.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND id<>? AND revoked_at IS NULL",
                      (now_iso(), info.user_id, info.session_id))
        self._audit("auth.password.change", f"Parola değiştirildi: {info.username}", actor=info.username,
                    entity_id=info.user_id)

    # --- yerel ajanlar ---
    def register_agent(self, info: SessionInfo, name: str, capabilities: list[str]) -> dict[str, Any]:
        """Faz 44: yönetici her yeteneği verebilir; diğer kişiler kendi bilgisayarları için yalnız depo, Claude ve
        UI testi yeteneğini (`caps.SELF_GRANTABLE`). Google (Chrome) ve eski GSC verisi yöneticinin kararıdır.
        İzleyici bilgisayar bağlayamaz (yalnız okur)."""
        from pcc.agents import caps as capmod

        if info.role == "viewer":
            raise AuthInputError("İzleyici rolündeki kullanıcı bilgisayar bağlayamaz")
        name = name.strip()[:80] or "Yerel ajan"
        wanted = capmod.clean(capabilities)
        allowed = capmod.KNOWN if info.role == "admin" else capmod.SELF_GRANTABLE
        caps = sorted(c for c in wanted if c in allowed or (capmod.repo_slug(c) and capmod.REPO_ANY in allowed))
        token = new_token(AGENT_PREFIX)
        with self.db.tx() as c:
            cur = c.execute("INSERT INTO agents(name, user_id, token_hash, capabilities_json, created_at)"
                            " VALUES (?, ?, ?, ?, ?)",
                            (name, info.user_id, token_hash(token), json.dumps(caps), now_iso()))
            aid = int(cur.lastrowid)
        self._audit("agent.register", f"Yerel ajan kaydedildi: {name}", actor=info.username, entity_id=info.user_id,
                    details={"agent_id": aid, "capabilities": caps,
                             "reddedilen": sorted(set(wanted) - set(caps))})
        return {"agent_id": aid, "token": token, "capabilities": caps}

    def authenticate_agent(self, token: str) -> AgentInfo | None:
        if not token.startswith(AGENT_PREFIX):
            return None
        row = self.db.one("SELECT a.*, u.username, u.disabled_at FROM agents a JOIN users u ON u.id = a.user_id"
                          " WHERE a.token_hash=?", (token_hash(token),))
        if row is None or row["revoked_at"] or row["disabled_at"]:
            return None
        return AgentInfo(row["id"], row["name"], row["user_id"], row["username"],
                         tuple(json.loads(row["capabilities_json"])))

    def agent_seen(self, agent: AgentInfo, *, capabilities: list[str] | None = None,
                   version: str | None = None) -> None:
        # Yetenekler kayıtta (yönetici) verilir; ajanın bildirdiği liste yetkiyi genişletemez (bkz. agents/hub.py:
        # kullanılabilir = bildirilen ∩ verilen).
        with self.db.tx() as c:
            c.execute("UPDATE agents SET last_seen_at=?, version=coalesce(?, version) WHERE id=?",
                      (now_iso(), version, agent.agent_id))
        self.svc.hub.touch(agent, reported=capabilities, version=version)

    def _agent_rows(self, where: str = "", params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        # `where` yalnız bu sınıftaki sabit koşullardır (değerler `params` ile).
        sql = ("SELECT a.id, a.name, a.user_id, a.capabilities_json, a.reported_json, a.version, a.last_seen_at,"  # noqa: S608
               " a.created_at, a.revoked_at, u.username, u.display_name FROM agents a JOIN users u ON u.id = a.user_id"
               f"{where} ORDER BY a.id")
        rows = self.db.query(sql, params)
        presence = self.svc.hub.presence()
        for r in rows:
            r["capabilities"] = json.loads(r.pop("capabilities_json"))
            r["reported"] = json.loads(r.pop("reported_json") or "[]")
            live = presence.get(r["id"])
            r["online"] = bool(not r["revoked_at"] and (
                live["online"] if live else r["last_seen_at"] and utcnow() - parse_iso(r["last_seen_at"])
                < timedelta(minutes=2)))
            r["usable"] = live["caps"] if live and r["online"] else []
            r["busy"] = live["busy"] if live and r["online"] else []
        return rows

    def list_agents(self) -> list[dict[str, Any]]:
        return self._agent_rows()

    def my_agents(self, info: SessionInfo) -> list[dict[str, Any]]:
        return self._agent_rows(" WHERE a.user_id=? AND a.revoked_at IS NULL", (info.user_id,))

    def team_agents(self) -> list[dict[str, Any]]:
        """Ekipte kimin bilgisayarı bağlı (herkes görür): ad, kişi, çevrimiçi, kullanılabilir yetenekler.
        Belirteç ya da klasör yolu içermez."""
        keep = ("id", "name", "username", "display_name", "online", "usable", "busy", "version", "last_seen_at")
        return [{k: r[k] for k in keep} for r in self._agent_rows(" WHERE a.revoked_at IS NULL")]

    def set_agent_capabilities(self, agent_id: int, capabilities: list[str], *, actor: str) -> dict[str, Any]:
        from pcc.agents import caps as capmod

        caps = capmod.clean(capabilities)
        with self.db.tx() as c:
            n = c.execute("UPDATE agents SET capabilities_json=? WHERE id=? AND revoked_at IS NULL",
                          (json.dumps(caps), agent_id)).rowcount
        if not n:
            raise AuthInputError("Ajan bulunamadı ya da kapatılmış")
        self.svc.hub.forget(agent_id)  # bir sonraki yoklamada yeni yetkiyle yeniden hesaplanır
        self._audit("agent.capabilities", f"Ajan yetkileri değiştirildi (#{agent_id})", actor=actor,
                    entity_id=agent_id, details={"capabilities": caps})
        return next(r for r in self._agent_rows(" WHERE a.id=?", (agent_id,)))

    def revoke_agent(self, agent_id: int, *, actor: str, owner_id: int | None = None) -> None:
        """`owner_id`: kişi yalnız kendi bilgisayarının bağını kapatabilir."""
        with self.db.tx() as c:
            n = c.execute("UPDATE agents SET revoked_at=? WHERE id=? AND revoked_at IS NULL"
                          " AND (? IS NULL OR user_id=?)", (now_iso(), agent_id, owner_id, owner_id)).rowcount
        if not n:
            raise AuthInputError("Ajan bulunamadı ya da zaten kapatılmış")
        self.svc.hub.forget(agent_id)
        self._audit("agent.revoke", f"Yerel ajan kapatıldı (#{agent_id})", actor=actor, entity_id=agent_id)
