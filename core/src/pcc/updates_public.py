# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Herkese açık güncelleme sunucusuna yayın (Faz 83).

Güncelleme sunucusu (`update-server/`, ayrı Coolify uygulaması) bizim hiçbir verimizi tutmaz; yalnız imzalı paketi ve
indirme sayfasını dağıtır. Yeni sürümü bu bilgisayardan (paketi derleyen bilgisayar) o sunucuya yollayan
taraf burasıdır:

- Yayın anahtarı yalnız `pcc.credentials` ile (DPAPI) saklanır; yanıtta, denetim kaydında, logda görünmez.
  Adres de kayıtla birlikte durur: adres değişirse anahtar yeniden girilir (eski anahtar yeni adrese gitmez).
- Yayın herkese açıktır ve geri alınamaz; her yayın `confirm: true` ister (arayüzde onay penceresi).
- Yalnız masaüstü çekirdeğinde (derleyen bilgisayar); sunucu kipinde kapalıdır.
- Giden-kutusundaki paket `scripts/build-app.ps1` çıktısıdır (`pcc.updates.Updates.outbox`); imzasız paket gitmez.
  Kurulup denenmemiş paket arayüzde uyarıyla gösterilir (kural: derlenmiş ama denenmemiş paket yayınlanmaz).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc import __version__, compat
from pcc.credentials import CredentialError

if TYPE_CHECKING:
    from pcc.services import Services

LABEL = "update-publish"
USER_AGENT = f"ProjectControlCenter/{__version__} (guncelleme-yayini)"
_HOST = re.compile(r"^[a-z0-9.-]+(:\d{1,5})?$")
_LOCAL = ("localhost", "127.0.0.1")
_MAX_ANSWER = 64 * 1024
_CHUNK = 1 << 20


class PublicUpdateError(RuntimeError):
    """Kullanıcıya gösterilecek Türkçe hata."""


def clean_url(value: str) -> str:
    """'https://indir.ornek.com/' -> 'https://indir.ornek.com'. Yol/sorgu/kimlik bilgisi kabul edilmez; anahtar
    şifresiz ağda gitmesin diye yerel adres dışında https zorunludur."""
    raw = (value or "").strip().rstrip("/")
    parts = urlsplit(raw)
    host = (parts.netloc or "").lower()
    if parts.scheme not in ("http", "https") or not host or not _HOST.match(host):
        raise PublicUpdateError("Adres geçersiz: https://indir.ornek.com biçiminde, yolsuz yazın")
    if parts.path or parts.query or parts.fragment:
        raise PublicUpdateError("Adreste yol olmamalı: yalnız https://indir.ornek.com biçiminde yazın")
    if parts.scheme == "http" and host.split(":")[0] not in _LOCAL:
        raise PublicUpdateError("Adres https olmalı (yayın anahtarı şifresiz ağda gönderilmez)")
    return f"{parts.scheme}://{host}"


class PublicUpdates:
    def __init__(self, svc: Services, transport: Any = None) -> None:
        self.svc = svc
        self.transport = transport  # testlerde httpx2.MockTransport

    # --- yardımcılar ----------------------------------------------------------------------------------
    def _desktop_only(self) -> None:
        if self.svc.cfg.server:
            raise PublicUpdateError("Herkese açık yayın yalnız paketi derleyen masaüstü uygulamasından yapılır")

    def _meta(self) -> dict[str, Any] | None:
        try:
            return self.svc.credentials.describe(LABEL)
        except CredentialError:
            return None

    def _client(self, base: str, token: str | None = None, *, timeout: float = 15.0) -> Any:
        import httpx2

        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return httpx2.Client(base_url=base, headers=headers, transport=self.transport, follow_redirects=False,
                             timeout=httpx2.Timeout(timeout, connect=8.0))

    @staticmethod
    def _error(status: int, body: bytes) -> str:
        detail = ""
        try:
            data = json.loads(body.decode("utf-8"))
            detail = str(data.get("detail") or "") if isinstance(data, dict) else ""
        except (UnicodeDecodeError, ValueError):
            detail = ""
        detail = " ".join(detail.split())[:300]
        if status in (401, 403):
            return ("Yayın anahtarı kabul edilmedi: anahtarı güncelleme sunucusundaki "
                    "UPDATE_PUBLISH_TOKEN ile karşılaştırın")
        if status == 429:
            return "Güncelleme sunucusu çok fazla başarısız deneme gördü; biraz sonra yeniden deneyin"
        if status == 503:
            return "Güncelleme sunucusunda yayın kapalı (UPDATE_PUBLISH_TOKEN tanımlı değil)"
        if status in (301, 302, 303, 307, 308):
            return f"Adres yönlendiriyor (HTTP {status}): güncelleme sunucusunun adresini kontrol edin"
        return detail or f"Güncelleme sunucusu isteği reddetti (HTTP {status})"

    # --- durum ----------------------------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        """Kayıtlı bağlantı + sunucunun şu an yayınladığı sürüm (ölçülemezse neden; "yok" denmez)."""
        if self.svc.cfg.server:
            return {"supported": False, "reason_tr": "Yalnız masaüstü uygulamasında"}
        meta = self._meta()
        url = (meta or {}).get("meta", {}).get("url") if meta else None
        out: dict[str, Any] = {"supported": True, "configured": bool(meta and url), "url": url or None,
                               "usable": bool(meta and self._usable(meta))}
        if url:
            out["live"] = self.live(url)
        return out

    def _usable(self, meta: dict[str, Any]) -> bool:
        return meta.get("protection") == self.svc.credentials.box.scheme

    def live(self, url: str) -> dict[str, Any]:
        """Güncelleme sunucusunun herkese açık son sürüm bilgisi (anahtar gerekmez)."""
        try:
            with self._client(url, timeout=10.0) as http, http.stream("GET", "/api/updates/latest") as r:
                body = b"".join(r.iter_bytes())[:_MAX_ANSWER]
                status = r.status_code
        except Exception as exc:
            return {"ok": False, "reason_tr": f"Güncelleme sunucusuna ulaşılamadı ({type(exc).__name__})"}
        if status != 200:
            return {"ok": False, "reason_tr": f"Güncelleme sunucusu yanıt vermedi (HTTP {status})"}
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return {"ok": False, "reason_tr": "Adres bir DevKubbe güncelleme sunucusunu göstermiyor"}
        if not isinstance(data, dict) or "available" not in data:
            return {"ok": False, "reason_tr": "Adres bir DevKubbe güncelleme sunucusunu göstermiyor"}
        return {"ok": True, "available": bool(data.get("available")), "version": data.get("version"),
                "sha256": data.get("sha256"), "pub_date": data.get("pub_date"),
                "reason_tr": data.get("reason_tr")}

    # --- bağlantı kaydı -------------------------------------------------------------------------------
    def save(self, url: str, token: str) -> dict[str, Any]:
        self._desktop_only()
        base = clean_url(url)
        token = token.strip()
        if not token or len(token) > 300 or any(c.isspace() for c in token):
            raise PublicUpdateError("Yayın anahtarı geçersiz")
        found = self.live(base)
        if not found.get("ok"):
            raise PublicUpdateError(str(found.get("reason_tr")))
        self.svc.credentials.put(LABEL, "update-publish", token, {"url": base})
        self.svc.audit.record("updates.public_connect", f"Herkese açık güncelleme sunucusu bağlandı: {base}",
                              actor_type="user", actor="kullanici", entity_type="update", entity_id=base, risk="B")
        return self.status()

    def clear(self) -> dict[str, Any]:
        self._desktop_only()
        if self.svc.credentials.delete(LABEL):
            self.svc.audit.record("updates.public_disconnect", "Herkese açık güncelleme sunucusu bağlantısı silindi",
                                  actor_type="user", actor="kullanici", entity_type="update", entity_id=LABEL,
                                  risk="B")
        return self.status()

    # --- yayın ----------------------------------------------------------------------------------------
    def publish(self, *, confirm: bool) -> dict[str, Any]:
        self._desktop_only()
        if not confirm:
            raise PublicUpdateError("Herkese açık yayın onay ister")
        meta = self._meta()
        url = (meta or {}).get("meta", {}).get("url") if meta else None
        if not meta or not url:
            raise PublicUpdateError("Önce güncelleme sunucusunun adresini ve yayın anahtarını kaydedin")
        try:
            token = self.svc.credentials.get_secret(LABEL)
        except CredentialError as exc:
            raise PublicUpdateError(str(exc)) from exc
        box = self.svc.updates.outbox()
        if not box.get("available"):
            raise PublicUpdateError(str(box.get("reason_tr") or "Bu bilgisayarda yayınlanacak paket yok"))
        version, name, sha = str(box["version"]), str(box["file"]), str(box["sha256"]).lower()
        live = self.live(url)
        if not live.get("ok"):
            raise PublicUpdateError(str(live.get("reason_tr")))
        if live.get("available") and compat.older(version, str(live.get("version"))):
            raise PublicUpdateError(f"Sunucuda daha yeni bir sürüm ({live['version']}) yayında; "
                                    f"bu bilgisayardaki paket {version}")
        path = self.svc.updates.outbox_file(name)

        def chunks() -> Iterator[bytes]:
            with path.open("rb") as f:
                yield from iter(lambda: f.read(_CHUNK), b"")

        digest = hashlib.sha256()
        for part in chunks():
            digest.update(part)
        if digest.hexdigest() != sha:
            raise PublicUpdateError("Giden-kutusundaki paket latest.json özetiyle tutmuyor; paketi yeniden derleyin")
        try:
            with self._client(url, token, timeout=600.0) as http:
                up = http.put(f"/api/publish/upload/{name}", content=chunks(),
                              headers={"Content-Type": "application/octet-stream"})
                if up.status_code != 200:
                    raise PublicUpdateError(self._error(up.status_code, up.content[:_MAX_ANSWER]))
                if str(up.json().get("sha256", "")).lower() != sha:
                    raise PublicUpdateError("Sunucuya ulaşan dosyanın özeti tutmadı; yeniden deneyin")
                pub = http.post("/api/publish", json={"version": version, "file": name, "sha256": sha,
                                                      "signature": box["signature"], "notes": box.get("notes") or ""})
                if pub.status_code != 200:
                    raise PublicUpdateError(self._error(pub.status_code, pub.content[:_MAX_ANSWER]))
        except PublicUpdateError:
            raise
        except Exception as exc:
            raise PublicUpdateError(f"Güncelleme sunucusuna ulaşılamadı ({type(exc).__name__})") from exc
        self.svc.audit.record("updates.public_publish", f"Masaüstü güncellemesi herkese açık yayınlandı: {version}",
                              actor_type="user", actor="kullanici", entity_type="update", entity_id=version,
                              risk="C")
        return self.status()


# --- 0.8.3+: ana DevKubbe sunucusuna gönderim (yerel çekirdekten) ---------------------------------------------------
# 0.8.2/0.8.3'te arayüz 26 MB'lık paketi WebView içinden yüklüyordu ve yalnız "Failed to fetch" görülüyordu (nedeni
# görünmez). Yükleme artık yerel çekirdekte yapılır: dosya diskten akıtılır, geçici hatada yeniden denenir, sunucunun
# gerçek yanıtı Türkçe gösterilir. Oturum belirteci yalnız bu istek için gelir; saklanmaz, loga/denetim kaydına
# yazılmaz.

SEND_RETRY_S = (5.0, 20.0, 45.0, 90.0)
_RETRY_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


def _server_error(status: int, body: bytes) -> str:
    detail = ""
    try:
        data = json.loads(body.decode("utf-8"))
        detail = str(data.get("detail") or "") if isinstance(data, dict) else ""
    except (UnicodeDecodeError, ValueError):
        detail = ""
    detail = " ".join(detail.split())[:300]
    if status == 401:
        return "DevKubbe sunucusu oturumu kabul etmedi: çıkış yapıp yeniden giriş yapın, sonra yeniden gönderin"
    if status == 403:
        return detail or "Paketi yalnız yönetici gönderebilir"
    if status == 413:
        return ("Paket sunucuya ulaşmadan reddedildi (HTTP 413, istek çok büyük): sunucunun önündeki vekil "
                "(Coolify/Traefik) yükleme sınırını kontrol edin")
    if status in (301, 302, 303, 307, 308):
        return f"Sunucu adresi yönlendiriyor (HTTP {status}): bağlı sunucu adresini kontrol edin"
    return detail or f"DevKubbe sunucusu paketi kabul etmedi (HTTP {status})"


def send_to_server(updates: PublicUpdates, server_url: str, token: str, *, sleep: Any = None,
                   delays: tuple[float, ...] = SEND_RETRY_S) -> dict[str, Any]:
    """Giden kutusundaki paketi bağlı DevKubbe sunucusuna yükler ve yayınlar (`/api/updates/upload` + `/publish`)."""
    import time

    updates._desktop_only()
    pause = sleep or time.sleep
    base = clean_url(server_url)
    token = (token or "").strip()
    if not token or len(token) > 512 or any(c.isspace() for c in token):
        raise PublicUpdateError("Sunucu oturumu bulunamadı: yeniden giriş yapın")
    box = updates.svc.updates.outbox()
    if not box.get("available"):
        raise PublicUpdateError(str(box.get("reason_tr") or "Bu bilgisayarda gönderilecek paket yok"))
    version, name, sha = str(box["version"]), str(box["file"]), str(box["sha256"]).lower()
    path = updates.svc.updates.outbox_file(name)

    def chunks() -> Iterator[bytes]:
        with path.open("rb") as f:
            yield from iter(lambda: f.read(_CHUNK), b"")

    digest = hashlib.sha256()
    for part in chunks():
        digest.update(part)
    if digest.hexdigest() != sha:
        raise PublicUpdateError("Giden kutusundaki paket latest.json özetiyle tutmuyor; paketi yeniden derleyin")

    def call(method: str, url: str, **kwargs: Any) -> Any:
        last = ""
        for attempt in range(len(delays) + 1):
            try:
                with updates._client(base, token, timeout=900.0) as http:
                    # `content` üreteçtir: her denemede dosya baştan akıtılsın diye işlev olarak gelir
                    res = http.request(method, url, **{k: (v() if callable(v) else v) for k, v in kwargs.items()})
                    body = res.content[:_MAX_ANSWER]
                    status = res.status_code
            except Exception as exc:  # bağlantı kurulamadı / koptu / zaman aşımı
                last = f"DevKubbe sunucusuna ulaşılamadı ya da bağlantı koptu ({type(exc).__name__})"
                status, body = 0, b""
            if status and status not in _RETRY_STATUS:
                return status, body
            if status:
                last = _server_error(status, body)
            if attempt < len(delays):
                pause(delays[attempt])
        raise PublicUpdateError(f"{last}. {len(delays) + 1} deneme yapıldı; birkaç dakika sonra yeniden gönderin")

    status, body = call("PUT", f"/api/updates/upload/{name}", content=chunks,
                        headers={"Content-Type": "application/octet-stream"})
    if status != 200:
        raise PublicUpdateError(_server_error(status, body))
    try:
        got = str(json.loads(body.decode("utf-8")).get("sha256", "")).lower()
    except (UnicodeDecodeError, ValueError, AttributeError):
        got = ""
    if got != sha:
        raise PublicUpdateError("Sunucuya ulaşan dosyanın özeti tutmadı; yeniden gönderin")
    status, body = call("POST", "/api/updates/publish", json={
        "version": version, "file": name, "sha256": sha, "signature": box["signature"],
        "notes": box.get("notes") or ""})
    if status != 200:
        raise PublicUpdateError(_server_error(status, body))
    updates.svc.audit.record("updates.server_publish",
                             f"Masaüstü güncellemesi DevKubbe sunucusuna gönderildi: {version}",
                             actor_type="user", actor="kullanici", entity_type="update", entity_id=version, risk="B")
    return {"ok": True, "version": version}
