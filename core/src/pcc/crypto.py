# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gizli değer şifreleme.

- Masaüstü (Windows): DPAPI (CryptProtectData) — şifre yalnızca bu Windows kullanıcısında çözülür.
- Sunucu (Linux/Docker): AES-256-GCM; ana anahtar ortamdan (PCC_SECRET_KEY) ya da dosyadan (PCC_SECRET_KEY_FILE)
  okunur, veritabanında ASLA durmaz. Her şifreli değer bağlamına (ör. 'credential:gsc-oauth') bağlanır (AAD):
  bir satırın şifreli değeri başka bir satıra kopyalanırsa çözülmez.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import os
import sys
from ctypes import wintypes
from typing import Protocol

# Eski adla kalır: değişirse kayıtlı gizli değerler çözülemez (ad DevKubbe oldu, 0.7.2).
_DPAPI_ENTROPY = b"ProjectControlCenter/credentials/v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01
_AES_MAGIC = b"PCC1"


class CryptoError(RuntimeError):
    pass


# --- DPAPI (Windows) ------------------------------------------------------------------------------
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _to_blob(data: bytes) -> tuple[_Blob, ctypes.Array]:
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _from_blob(blob: _Blob) -> bytes:
    try:
        return ctypes.string_at(blob.pbData, blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob.pbData)


def dpapi_protect(plain: bytes) -> bytes:
    if sys.platform != "win32":
        raise CryptoError("DPAPI yalnızca Windows'ta kullanılabilir")
    src, _keep1 = _to_blob(plain)
    ent, _keep2 = _to_blob(_DPAPI_ENTROPY)
    out = _Blob()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(src), "PCC", ctypes.byref(ent), None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        raise CryptoError(f"Şifreleme başarısız (Windows hata kodu {ctypes.GetLastError()})")
    return _from_blob(out)


def dpapi_unprotect(cipher: bytes) -> bytes:
    if sys.platform != "win32":
        raise CryptoError("DPAPI yalnızca Windows'ta kullanılabilir")
    src, _keep1 = _to_blob(cipher)
    ent, _keep2 = _to_blob(_DPAPI_ENTROPY)
    out = _Blob()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(src), None, ctypes.byref(ent), None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        raise CryptoError("Şifre çözülemedi: kayıt başka bir Windows kullanıcısında/bilgisayarda oluşturulmuş olabilir")
    return _from_blob(out)


# --- kutular ----------------------------------------------------------------------------------------
class SecretBox(Protocol):
    scheme: str

    def seal(self, plain: bytes, *, context: str) -> bytes: ...

    def open(self, blob: bytes, *, context: str) -> bytes: ...


class DpapiBox:
    """Masaüstü: Windows DPAPI. Bağlam DPAPI'de ayrıca kullanılmaz (veri kullanıcı hesabına bağlıdır)."""

    scheme = "dpapi"

    def seal(self, plain: bytes, *, context: str) -> bytes:
        return dpapi_protect(plain)

    def open(self, blob: bytes, *, context: str) -> bytes:
        return dpapi_unprotect(blob)


class AesGcmBox:
    """Sunucu: AES-256-GCM. Biçim: 'PCC1' + anahtar kimliği (8) + rastgele nonce (12) + şifreli metin + etiket."""

    scheme = "aesgcm-v1"

    def __init__(self, key: bytes) -> None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if len(key) != 32:
            raise CryptoError("Sunucu anahtarı 32 bayt olmalı")
        self._aes = AESGCM(key)
        self.key_id = hashlib.sha256(b"pcc-key-id:" + key).digest()[:8]
        self._pepper = hmac.new(key, b"pcc-pepper/v1", hashlib.sha256).digest()

    def seal(self, plain: bytes, *, context: str) -> bytes:
        nonce = os.urandom(12)
        return _AES_MAGIC + self.key_id + nonce + self._aes.encrypt(nonce, plain, context.encode("utf-8"))

    def open(self, blob: bytes, *, context: str) -> bytes:
        from cryptography.exceptions import InvalidTag

        if blob[:4] != _AES_MAGIC or len(blob) < 4 + 8 + 12 + 16:
            raise CryptoError("Şifreli değer biçimi tanınmadı")
        if blob[4:12] != self.key_id:
            raise CryptoError("Bu değer başka bir sunucu anahtarıyla şifrelenmiş")
        try:
            return self._aes.decrypt(blob[12:24], blob[24:], context.encode("utf-8"))
        except InvalidTag as exc:
            raise CryptoError("Şifre çözülemedi (değer bozuk ya da başka bir kayda ait)") from exc

    def keyed_hash(self, value: str) -> str:
        """Tek kullanımlık kodlar için anahtarlı özet (veritabanı çalınsa bile anahtarsız denenemez)."""
        return hmac.new(self._pepper, value.encode("utf-8"), hashlib.sha256).hexdigest()


def generate_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode("ascii").rstrip("=")


def decode_key(text: str) -> bytes:
    raw = text.strip()
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except (ValueError, TypeError) as exc:
        raise CryptoError("Sunucu anahtarı base64 biçiminde değil") from exc
    if len(key) != 32:
        raise CryptoError(f"Sunucu anahtarı 32 bayt olmalı (okunan: {len(key)})")
    return key


def _write_new_key_file(path: str) -> None:
    import logging

    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    tmp = f"{path}.yeni"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, generate_key().encode("ascii"))
    finally:
        os.close(fd)
    os.replace(tmp, path)
    logging.getLogger("pcc.crypto").warning(
        "Yeni sunucu anahtarı üretildi: %s (hızlı kurulum). Bu dosyayı veriden AYRI yedekleyin; kaybolursa kayıtlı "
        "gizli değerler (API anahtarları, 2FA) çözülemez.", path)


def load_server_key() -> bytes:
    """PCC_SECRET_KEY ya da PCC_SECRET_KEY_FILE. Anahtar yoksa sunucu kipi başlamaz (açık hata)."""
    value = os.environ.pop("PCC_SECRET_KEY", "")
    path = os.environ.get("PCC_SECRET_KEY_FILE", "")
    if not value and path and os.environ.get("PCC_SECRET_KEY_AUTO") == "1" and not os.path.exists(path):
        # Faz 93 (hızlı kurulum, docker-compose.quickstart.yml): ilk açılışta anahtar üretilip veri birimine yazılır.
        # Anahtar verinin yanında durduğu için birimi ele geçiren gizli değerleri de çözebilir; üretimde kullanılmaz.
        _write_new_key_file(path)
    if not value and path:
        try:
            with open(path, encoding="utf-8") as fh:
                value = fh.read()
        except OSError as exc:
            raise CryptoError(f"Anahtar dosyası okunamadı: {path}") from exc
    if not value:
        raise CryptoError("Sunucu kipinde PCC_SECRET_KEY (ya da PCC_SECRET_KEY_FILE) gerekli. "
                          "Yeni anahtar üretmek için: pcc-core secret-key")
    return decode_key(value)
