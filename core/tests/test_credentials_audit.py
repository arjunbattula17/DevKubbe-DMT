# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kimlik bilgisi deposu (DPAPI) ve denetim kaydı zinciri."""

import json
import sys

import pytest
from fastapi.testclient import TestClient

from pcc import logsetup
from pcc.credentials import CredentialError, protect, unprotect
from pcc.services import Services

SIR = "cok-gizli-deger-ABC123xyz"
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI yalnızca Windows'ta (sunucu: AES-GCM)")


@windows_only
def test_dpapi_gidis_donus() -> None:
    blob = protect(SIR.encode())
    assert SIR.encode() not in blob
    assert unprotect(blob).decode() == SIR


@windows_only
def test_dpapi_bozuk_blob_cozulmez() -> None:
    blob = bytearray(protect(b"deger"))
    blob[-5] ^= 0xFF
    with pytest.raises(CredentialError):
        unprotect(bytes(blob))


def test_depo_duz_metin_saklamaz(svc: Services) -> None:
    svc.credentials.put("gsc-oauth", "oauth", SIR, {"hesap": "ornek"})
    raw = svc.db.scalar("SELECT secret_blob FROM credentials WHERE label='gsc-oauth'")
    assert SIR.encode() not in raw
    assert svc.credentials.get_secret("gsc-oauth") == SIR
    assert svc.credentials.test("gsc-oauth") is True
    assert svc.credentials.test("yok") is False


def test_api_gizli_degeri_asla_dondurmez(client: TestClient) -> None:
    r = client.put("/api/credentials/anahtar1", json={"kind": "api_key", "secret": SIR, "meta": {"not": "x"}})
    assert r.status_code == 200
    assert SIR not in r.text
    lst = client.get("/api/credentials")
    assert SIR not in lst.text and lst.json()[0]["label"] == "anahtar1"
    assert client.post("/api/credentials/anahtar1/test").json() == {"ok": True}
    assert client.delete("/api/credentials/anahtar1").status_code == 200
    assert client.delete("/api/credentials/anahtar1").status_code == 404


def test_log_maskeleme() -> None:
    logsetup.register_secret("uretilen-token-XYZ987")
    text = logsetup.redact(
        'Authorization: Bearer abcdefghijklmnop {"refresh_token": "1//gizli-yenileme"} '
        "client_secret=GOCSPX-gizli code=4/0AbCdEfGhIjKlMnOp uretilen-token-XYZ987"
    )
    for secret in ("abcdefghijklmnop", "1//gizli-yenileme", "GOCSPX-gizli", "4/0AbCdEfGhIjKlMnOp",
                   "uretilen-token-XYZ987"):
        assert secret not in text


def test_denetim_zinciri_saglam_ve_kurcalama_tespit_edilir(svc: Services) -> None:
    before = svc.audit.verify_chain()["checked"]  # açılışta hazır stratejiler de kayıt düşer
    ids = [svc.audit.record("test.islem", f"İşlem {i}", details={"i": i}) for i in range(5)]
    assert svc.audit.verify_chain() == {"ok": True, "checked": before + 5, "broken_at": None}
    with svc.db.tx() as c:
        c.execute("UPDATE audit_logs SET summary_tr='değiştirildi' WHERE id=?", (ids[2],))
    result = svc.audit.verify_chain()
    assert result["ok"] is False and result["broken_at"] == ids[2]


def test_denetim_kaydi_detaylari(svc: Services) -> None:
    svc.audit.record("x.y", "Özet", actor_type="user", actor="kullanici", risk="C", result="pending",
                     details={"anahtar": "değer"})
    row = svc.audit.list(limit=1)[0]
    assert row["risk"] == "C" and row["result"] == "pending" and row["details"] == {"anahtar": "değer"}
    assert json.dumps(row, ensure_ascii=False)


def test_denetim_suzgecleri_ve_kisiler(client: TestClient, svc: Services) -> None:
    """Kişi, sonuç, risk, tarih aralığı ve metin araması birlikte uygulanır; % ve _ joker sayılmaz."""
    svc.audit.record("backup.create", "Yedek alındı", actor_type="user", actor="ayse", risk="A")
    svc.audit.record("backup.restore", "Geri yükleme başarısız", actor_type="user", actor="ayse", risk="C",
                     result="error")
    svc.audit.record("crawl.start", "Tarama %50_bitti", actor_type="system", actor="pcc")
    with svc.db.tx() as c:
        c.execute("UPDATE audit_logs SET ts='2026-01-01T10:00:00.000Z' WHERE action='backup.create'")

    def summaries(**params: str) -> list[str]:
        r = client.get("/api/audit", params=params)
        assert r.status_code == 200
        return [x["summary_tr"] for x in r.json() if x["action"] in ("backup.create", "backup.restore", "crawl.start")]

    assert summaries(actor="ayse") == ["Geri yükleme başarısız", "Yedek alındı"]
    assert summaries(actor="ayse", result="error") == ["Geri yükleme başarısız"]
    assert summaries(risk="A") == ["Yedek alındı"]
    assert summaries(actor_type="system", action="crawl") == ["Tarama %50_bitti"]
    assert summaries(since="2026-01-01T00:00:00.000Z", until="2026-01-02T00:00:00.000Z") == ["Yedek alındı"]
    assert summaries(q="başarısız") == ["Geri yükleme başarısız"]
    assert summaries(q="%50_") == ["Tarama %50_bitti"]
    assert summaries(q="5%") == []
    assert summaries(q="restore") == ["Geri yükleme başarısız"]
    actors = {(a["actor_type"], a["actor"]): a["n"] for a in client.get("/api/audit/actors").json()}
    assert actors[("user", "ayse")] == 2
