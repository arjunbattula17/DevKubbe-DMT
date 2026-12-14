# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kimlik bilgisi deposu — gizli değerler yalnızca şifreli saklanır.

- Masaüstünde Windows DPAPI, sunucuda AES-256-GCM (bkz. pcc.crypto); düz metin asla saklanmaz.
- API katmanı gizli değeri yalnızca YAZAR; geri okuma API'si yoktur. get_secret() yalnızca
  çekirdek içi kullanım içindir (ör. GSC istemcisi).
- Bir ortamda (ör. masaüstü DPAPI) şifrelenen değer diğerinde (sunucu) çözülemez: taşımada gizli değerler
  aktarılmaz, yeni ortamda yeniden girilir.
"""

from __future__ import annotations

import json
from typing import Any

from pcc.crypto import CryptoError, DpapiBox, SecretBox, dpapi_protect, dpapi_unprotect
from pcc.db.database import Database
from pcc.logsetup import register_secret
from pcc.timeutil import now_iso


class CredentialError(RuntimeError):
    pass


def protect(plain: bytes) -> bytes:
    """DPAPI ile şifreler (geriye dönük uyumluluk)."""
    try:
        return dpapi_protect(plain)
    except CryptoError as exc:
        raise CredentialError(str(exc)) from exc


def unprotect(cipher: bytes) -> bytes:
    try:
        return dpapi_unprotect(cipher)
    except CryptoError as exc:
        raise CredentialError(str(exc)) from exc


class CredentialStore:
    def __init__(self, db: Database, box: SecretBox | None = None) -> None:
        self.db = db
        self.box: SecretBox = box or DpapiBox()

    @staticmethod
    def _context(label: str) -> str:
        return f"credential:{label}"

    def put(self, label: str, kind: str, secret: str, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        if not label or not secret:
            raise CredentialError("Etiket ve gizli değer boş olamaz")
        register_secret(secret)
        try:
            blob = self.box.seal(secret.encode("utf-8"), context=self._context(label))
        except CryptoError as exc:
            raise CredentialError(str(exc)) from exc
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO credentials(label, kind, secret_blob, protection, meta_json, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(label) DO UPDATE SET kind=excluded.kind,"
                " secret_blob=excluded.secret_blob, protection=excluded.protection, meta_json=excluded.meta_json,"
                " rotated_at=?",
                (label, kind, blob, self.box.scheme, json.dumps(meta or {}, ensure_ascii=False), now, now),
            )
        return self.describe(label)

    def get_secret(self, label: str) -> str:
        """Yalnızca çekirdek içi kullanım. API'ye asla bağlanmaz."""
        row = self.db.one("SELECT id, secret_blob, protection FROM credentials WHERE label=?", (label,))
        if row is None:
            raise CredentialError(f"Kimlik bilgisi bulunamadı: {label}")
        if row["protection"] != self.box.scheme:
            raise CredentialError(f"'{label}' başka bir ortamda şifrelenmiş ({row['protection']}); bu ortamda "
                                  "yeniden girilmesi gerekiyor")
        try:
            value = self.box.open(row["secret_blob"], context=self._context(label)).decode("utf-8")
        except CryptoError as exc:
            raise CredentialError(str(exc)) from exc
        register_secret(value)
        with self.db.tx() as c:
            c.execute("UPDATE credentials SET last_used_at=? WHERE id=?", (now_iso(), row["id"]))
        return value

    def describe(self, label: str) -> dict[str, Any]:
        row = self.db.one(
            "SELECT id, label, kind, protection, meta_json, created_at, rotated_at, last_used_at,"
            " length(secret_blob) AS blob_bytes FROM credentials WHERE label=?", (label,)
        )
        if row is None:
            raise CredentialError(f"Kimlik bilgisi bulunamadı: {label}")
        row["meta"] = json.loads(row.pop("meta_json"))
        return row

    def list(self) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT id, label, kind, protection, meta_json, created_at, rotated_at, last_used_at FROM credentials"
            " ORDER BY label"
        )
        for r in rows:
            r["meta"] = json.loads(r.pop("meta_json"))
            r["usable"] = r["protection"] == self.box.scheme
        return rows

    def delete(self, label: str) -> bool:
        with self.db.tx() as c:
            return c.execute("DELETE FROM credentials WHERE label=?", (label,)).rowcount > 0

    def test(self, label: str) -> bool:
        """Şifre çözme gidiş-dönüşünü doğrular; değeri döndürmez."""
        try:
            return len(self.get_secret(label)) > 0
        except CredentialError:
            return False
