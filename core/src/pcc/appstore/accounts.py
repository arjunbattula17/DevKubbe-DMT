# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Mağaza geliştirici hesapları (Faz 48): App Store Connect API anahtarı ve Google Play servis hesabı.

Gizli değerler (`.p8`, servis hesabı JSON'u) yalnız `pcc.credentials` ile şifreli saklanır; bu modül API'ye
yalnız gizli olmayan alanları (Issuer ID, Key ID, Vendor Number, servis hesabı e-postası, rapor kovası) döndürür.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import TYPE_CHECKING, Any

from pcc.appstore.asc import AscClient, AscError
from pcc.appstore.jwt import JwtError, check_es256_key
from pcc.appstore.play import PlayClient, PlayError, normalize_bucket, parse_service_account
from pcc.credentials import CredentialError
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

_ISSUER = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_KEY_ID = re.compile(r"[A-Z0-9]{10}")
_VENDOR = re.compile(r"\d{5,12}")


class AccountError(ValueError):
    pass


def _clean_p8(text: str) -> str:
    text = text.strip()
    if "BEGIN PRIVATE KEY" not in text:
        raise AccountError(".p8 dosyasının içeriği tanınmadı (-----BEGIN PRIVATE KEY----- ile başlamalı)")
    try:
        check_es256_key(text)
    except JwtError as exc:
        raise AccountError(str(exc)) from exc
    return text


class Accounts:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self.transport: Any = None  # testlerde httpx2.MockTransport

    # --- okuma ---------------------------------------------------------------------------------------
    @staticmethod
    def _public(row: dict[str, Any]) -> dict[str, Any]:
        meta = json.loads(row.pop("meta_json") or "{}")
        row.pop("credential_label", None)
        row["meta"] = meta
        row["last_test_ok"] = None if row["last_test_ok"] is None else bool(row["last_test_ok"])
        return row

    def list(self) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT a.*, (SELECT count(*) FROM app_store_listings l WHERE l.account_id=a.id AND l.archived_at IS NULL)"
            " AS app_count FROM app_store_accounts a ORDER BY a.platform, a.label")
        return [self._public(r) for r in rows]

    def get(self, account_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM app_store_accounts WHERE id=?", (account_id,))
        if row is None:
            raise AccountError("Mağaza hesabı bulunamadı")
        return row

    def describe(self, account_id: int) -> dict[str, Any]:
        row = self.db.one(
            "SELECT a.*, (SELECT count(*) FROM app_store_listings l WHERE l.account_id=a.id AND l.archived_at IS NULL)"
            " AS app_count FROM app_store_accounts a WHERE a.id=?", (account_id,))
        if row is None:
            raise AccountError("Mağaza hesabı bulunamadı")
        return self._public(row)

    # --- ekleme / güncelleme / silme -------------------------------------------------------------------
    def _insert(self, platform: str, label: str, secret: str, meta: dict[str, Any], *, actor: str) -> dict[str, Any]:
        label = (label or "").strip() or ("App Store Connect" if platform == "ios" else "Google Play Console")
        cred = f"appstore-{platform}-{uuid.uuid4().hex[:12]}"
        try:
            self.svc.credentials.put(cred, f"appstore_{platform}", secret, {"account_label": label})
        except CredentialError as exc:
            raise AccountError(str(exc)) from exc
        now = now_iso()
        with self.db.tx() as c:
            cur = c.execute("INSERT INTO app_store_accounts(platform, label, credential_label, meta_json, created_at,"
                            " updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                            (platform, label, cred, json.dumps(meta, ensure_ascii=False), now, now))
            account_id = int(cur.lastrowid)
        self.svc.audit.record("appstore.account.add", f"Mağaza hesabı eklendi: {label}", actor_type="user",
                              actor=actor, entity_type="app_store_account", entity_id=account_id, risk="B",
                              details={"platform": platform, **meta})
        return self.describe(account_id)

    def add_ios(self, *, label: str, issuer_id: str, key_id: str, private_key: str, vendor_number: str | None,
                actor: str = "kullanici") -> dict[str, Any]:
        issuer_id, key_id = issuer_id.strip(), key_id.strip().upper()
        if not _ISSUER.fullmatch(issuer_id):
            raise AccountError("Issuer ID tanınmadı (ör. 57246542-96fe-1a63-e053-0824d011072a)")
        if not _KEY_ID.fullmatch(key_id):
            raise AccountError("Key ID 10 karakterli olmalı (ör. 2X9R4HXF34)")
        vendor = (vendor_number or "").strip() or None
        if vendor and not _VENDOR.fullmatch(vendor):
            raise AccountError("Vendor Number yalnız rakamlardan oluşur (ör. 85012345)")
        pem = _clean_p8(private_key)
        return self._insert("ios", label, json.dumps({"private_key": pem}),
                            {"issuer_id": issuer_id, "key_id": key_id, "vendor_number": vendor}, actor=actor)

    def add_android(self, *, label: str, service_account_json: str, bucket: str | None,
                    actor: str = "kullanici") -> dict[str, Any]:
        try:
            sa = parse_service_account(service_account_json)
            bucket_name = normalize_bucket(bucket)
        except PlayError as exc:
            raise AccountError(str(exc)) from exc
        return self._insert("android", label,
                            json.dumps({"client_email": sa["client_email"], "private_key": sa["private_key"]}),
                            {"client_email": sa["client_email"], "project_id": sa["project_id"],
                             "bucket": bucket_name}, actor=actor)

    def update(self, account_id: int, *, label: str | None = None, vendor_number: str | None = None,
               bucket: str | None = None, actor: str = "kullanici") -> dict[str, Any]:
        row = self.get(account_id)
        meta = json.loads(row["meta_json"] or "{}")
        if vendor_number is not None and row["platform"] == "ios":
            vendor = vendor_number.strip() or None
            if vendor and not _VENDOR.fullmatch(vendor):
                raise AccountError("Vendor Number yalnız rakamlardan oluşur (ör. 85012345)")
            meta["vendor_number"] = vendor
        if bucket is not None and row["platform"] == "android":
            try:
                meta["bucket"] = normalize_bucket(bucket)
            except PlayError as exc:
                raise AccountError(str(exc)) from exc
        new_label = (label or "").strip() or row["label"]
        with self.db.tx() as c:
            c.execute("UPDATE app_store_accounts SET label=?, meta_json=?, updated_at=? WHERE id=?",
                      (new_label, json.dumps(meta, ensure_ascii=False), now_iso(), account_id))
        self.svc.audit.record("appstore.account.update", f"Mağaza hesabı güncellendi: {new_label}",
                              actor_type="user", actor=actor, entity_type="app_store_account", entity_id=account_id,
                              risk="B", details=meta)
        return self.describe(account_id)

    def remove(self, account_id: int, *, actor: str = "kullanici") -> None:
        """Hesap bağlantısı kaldırılır (anahtar silinir). Uygulamalar ve toplanmış veriler kalır (kural 2)."""
        row = self.get(account_id)
        self.svc.credentials.delete(row["credential_label"])
        with self.db.tx() as c:
            c.execute("UPDATE app_store_listings SET account_id=NULL WHERE account_id=?", (account_id,))
            c.execute("DELETE FROM app_store_accounts WHERE id=?", (account_id,))
        self.svc.audit.record("appstore.account.remove", f"Mağaza hesabı kaldırıldı: {row['label']}",
                              actor_type="user", actor=actor, entity_type="app_store_account", entity_id=account_id,
                              risk="B")

    # --- istemci -------------------------------------------------------------------------------------
    def client(self, account: dict[str, Any]) -> AscClient | PlayClient:
        try:
            secret = json.loads(self.svc.credentials.get_secret(account["credential_label"]))
        except CredentialError as exc:
            # İç etiket (appstore-ios-…) kullanıcıya gösterilmez; yalnız ne yapılacağı söylenir.
            raise AccountError("Hesap anahtarı bu bilgisayarda/sunucuda bulunamadı ya da çözülemedi; hesabı kaldırıp"
                               " anahtarla yeniden bağlayın.") from exc
        meta = json.loads(account["meta_json"] or "{}")
        if account["platform"] == "ios":
            return AscClient(issuer_id=meta["issuer_id"], key_id=meta["key_id"], private_key=secret["private_key"],
                             transport=self.transport)
        return PlayClient(secret, transport=self.transport)

    def remote_apps(self, account_id: int) -> list[dict[str, Any]]:
        account = self.get(account_id)
        try:
            with self.client(account) as cl:
                apps = cl.apps()
        except (AscError, PlayError) as exc:
            raise AccountError(str(exc)) from exc
        linked = {(r["store_id"]): r for r in self.db.query(
            "SELECT l.id, l.store_id, l.project_id, p.name AS project_name FROM app_store_listings l"
            " JOIN projects p ON p.id=l.project_id WHERE l.platform=? AND l.archived_at IS NULL",
            (account["platform"],))}
        for a in apps:
            hit = linked.get(a["store_id"])
            a["listing_id"] = hit["id"] if hit else None
            a["project_name"] = hit["project_name"] if hit else None
        return apps

    def test(self, account_id: int, *, actor: str = "kullanici") -> dict[str, Any]:
        account = self.get(account_id)
        ok, error, count = False, None, None
        try:
            with self.client(account) as cl:
                count = len(cl.apps())
            ok = True
        except (AscError, PlayError, AccountError) as exc:
            error = str(exc)
        with self.db.tx() as c:
            c.execute("UPDATE app_store_accounts SET last_test_at=?, last_test_ok=?, last_error=? WHERE id=?",
                      (now_iso(), 1 if ok else 0, error, account_id))
        self.svc.audit.record("appstore.account.test", f"Mağaza hesabı denendi: {account['label']}",
                              actor_type="user", actor=actor, entity_type="app_store_account", entity_id=account_id,
                              risk="A", details={"ok": ok, "apps": count, "error": error})
        return {"ok": ok, "error": error, "app_count": count}
