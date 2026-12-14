# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Web hosting / reseller hosting bağlantıları (Faz 83).

Coolify'ın yanında, kullanıcının kendi hosting panelini SALT-OKUNUR bağlar: cPanel (hosting), WHM (reseller),
Plesk ve DirectAdmin. DevKubbe panelde yalnız alan adı listesini OKUR; ayar değiştirmez, dosya yazmaz, silmez,
yeniden başlatmaz. Listedeki alan adı kullanıcı "Projeye ekle" derse projeye dönüşür ve ilk tarama kuyruğa girer.

- Gizli değer (API belirteci / anahtar) yalnız `pcc.credentials` (`hosting:<ad>`); adres, tür ve kullanıcı adı kayıtla
  birlikte durur. Yanıtta, denetim kaydında ve logda görünmez. Adres ya da kullanıcı değişirse anahtar yeniden girilir
  (kayıtlı anahtar yeni adrese gönderilmez; bu yüzden "güncelle" yoktur: sil + yeniden ekle).
- Bağlantı https olmak zorundadır (belirteç şifresiz ağda gitmez; yalnız localhost http); sertifika doğrulanır,
  yönlendirme izlenmez, yanıt boyutu sınırlıdır.
- Paylaşımlı/reseller hosting DevKubbe sunucusunu (Docker/Python) çalıştıramaz; burada yalnız siteleri bağlanır.
- Sunucuda iç ağ adresleri `pcc.egress` ile bağlanma anında engellenir (SSRF).
- Yalnız yönetici (`server_guard.ADMIN_ONLY`): reseller listesi başkalarının alan adlarını içerir.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

from pcc import __version__
from pcc.credentials import CredentialError
from pcc.projects import ProjectError, normalize_host, slugify

if TYPE_CHECKING:
    from pcc.services import Services

LABEL_PREFIX = "hosting:"
USER_AGENT = f"ProjectControlCenter/{__version__} (hosting-baglantisi)"
MAX_RESPONSE = 4 * 1024 * 1024
MAX_DOMAINS = 5000
_HOST = re.compile(r"^[a-z0-9.-]+(:\d{1,5})?$")
_LOCAL = ("localhost", "127.0.0.1")

# tür -> (görünen ad, varsayılan port, kullanıcı adı gerekir mi)
KINDS: dict[str, tuple[str, int, bool]] = {
    "cpanel": ("cPanel (hosting)", 2083, True),
    "whm": ("WHM (reseller hosting)", 2087, True),
    "plesk": ("Plesk", 8443, False),
    "directadmin": ("DirectAdmin", 2222, True),
}


class HostingError(ProjectError):
    """Kullanıcıya gösterilecek Türkçe hata (400)."""


def clean_url(kind: str, value: str) -> str:
    """'panel.ornek.com' ya da 'https://panel.ornek.com:2087/' -> 'https://panel.ornek.com:2087'. Yol, sorgu ve kimlik
    bilgisi kabul edilmez; port yoksa türün varsayılanı eklenir."""
    if kind not in KINDS:
        raise HostingError("Hosting türü geçersiz")
    raw = (value or "").strip().rstrip("/")
    if "://" not in raw:
        raw = f"https://{raw}"
    parts = urlsplit(raw)
    host = (parts.netloc or "").lower()
    if parts.scheme not in ("http", "https") or not host or not _HOST.match(host):
        raise HostingError("Adres geçersiz: https://panel.ornek.com biçiminde, yolsuz yazın")
    if parts.path or parts.query or parts.fragment:
        raise HostingError("Adreste yol olmamalı: yalnız panelin alan adı (ve varsa portu) yazılır")
    if parts.scheme == "http" and host.split(":")[0] not in _LOCAL:
        raise HostingError("Bağlantı https olmalı (anahtar şifresiz ağda gönderilmez)")
    if ":" not in host:
        host = f"{host}:{KINDS[kind][1]}"
    return f"{parts.scheme}://{host}"


def _error_text(kind: str, status: int) -> str:
    name = KINDS[kind][0]
    if status in (401, 403):
        return f"{name} anahtarı ya da kullanıcı adı kabul edilmedi ({status}); belirtecin okuma yetkisi olmalı"
    if status == 404:
        return f"{name} bu adreste bulunamadı (404): adres ya da port yanlış olabilir"
    if status == 429:
        return f"{name} çok sık istek nedeniyle geçici olarak reddetti (429)"
    if status >= 500:
        return f"{name} sunucu hatası verdi (HTTP {status})"
    return f"{name} isteği reddetti (HTTP {status})"


def _get(kind: str, base: str, path: str, headers: dict[str, str], *, auth: tuple[str, str] | None = None,
         transport: Any = None) -> tuple[int, bytes]:
    import httpx2

    try:
        with httpx2.Client(base_url=base, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **headers},
                           transport=transport, follow_redirects=False, auth=auth,
                           timeout=httpx2.Timeout(20.0, connect=8.0)) as http, http.stream("GET", path) as r:
            body = b""
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_RESPONSE:
                    raise HostingError(f"{KINDS[kind][0]} yanıtı çok büyük (4 MB üstü)")
            status = r.status_code
    except HostingError:
        raise
    except Exception as exc:
        raise HostingError(f"{KINDS[kind][0]} paneline ulaşılamadı ({type(exc).__name__}): adresi, portu ve "
                           "sertifikayı kontrol edin") from exc
    if status in (301, 302, 303, 307, 308):
        raise HostingError(f"Adres yönlendiriyor (HTTP {status}): panelin gerçek adresini yazın")
    if status >= 400:
        raise HostingError(_error_text(kind, status))
    return status, body


def _json(kind: str, body: bytes) -> Any:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise HostingError(f"Yanıt {KINDS[kind][0]} biçiminde değil: adres başka bir şeyi gösteriyor "
                           "olabilir") from None


def _domain(value: Any) -> str | None:
    try:
        return normalize_host(str(value))
    except ProjectError:
        return None


def fetch_domains(kind: str, base: str, user: str, secret: str, *, transport: Any = None) -> dict[str, Any]:
    """Panelden alan adlarını okur (yalnız GET). Dönüş: {"version": str|None, "domains": [{"domain", "owner"}]}."""
    rows: list[tuple[str, str | None]] = []
    version: str | None = None
    if kind == "whm":
        # WHM JSON API 1: hesap listesi (her hesabın ana alan adı). Ek alan adları hesabın cPanel'inden okunur.
        _, body = _get(kind, base, "/json-api/listaccts?api.version=1",
                       {"Authorization": f"whm {user}:{secret}"}, transport=transport)
        data = _json(kind, body)
        accts = (data.get("data") or {}).get("acct") if isinstance(data, dict) else None
        if not isinstance(accts, list):
            raise HostingError(f"WHM yanıtı beklenen biçimde değil: {_whm_reason(data)}")
        rows = [(a.get("domain"), a.get("user")) for a in accts if isinstance(a, dict)]
    elif kind == "cpanel":
        # cPanel UAPI: ana, ek ve park edilmiş alan adları (alt alan adları proje sayılmaz).
        _, body = _get(kind, base, "/execute/DomainInfo/list_domains",
                       {"Authorization": f"cpanel {user}:{secret}"}, transport=transport)
        data = _json(kind, body)
        if not isinstance(data, dict) or data.get("status") != 1 or not isinstance(data.get("data"), dict):
            errs = data.get("errors") if isinstance(data, dict) else None
            raise HostingError("cPanel alan adlarını vermedi" + (f": {str(errs[0])[:200]}" if errs else ""))
        d = data["data"]
        for key in ("main_domain", "addon_domains", "parked_domains"):
            vals = d.get(key)
            for v in ([vals] if isinstance(vals, str) else (vals or [])):
                rows.append((v, user))
    elif kind == "plesk":
        _, body = _get(kind, base, "/api/v2/domains", {"X-API-Key": secret}, transport=transport)
        data = _json(kind, body)
        if not isinstance(data, list):
            raise HostingError("Plesk yanıtı beklenen biçimde değil")
        rows = [(x.get("name"), (x.get("hosting_type") or None)) for x in data if isinstance(x, dict)]
        try:
            _, vb = _get(kind, base, "/api/v2/server", {"X-API-Key": secret}, transport=transport)
            info = _json(kind, vb)
            version = str(info.get("panel_version")) if isinstance(info, dict) and info.get("panel_version") else None
        except HostingError:
            version = None
    else:  # directadmin
        _, body = _get(kind, base, "/CMD_API_SHOW_DOMAINS", {}, auth=(user, secret), transport=transport)
        text = body.decode("utf-8", errors="replace")
        listed = parse_qs(text).get("list[]")
        if listed is None:
            if "error" in text.lower() or "<html" in text.lower():
                raise HostingError("DirectAdmin kullanıcı adı ya da giriş anahtarı kabul edilmedi")
            listed = []
        rows = [(v, user) for v in listed]
    seen: set[str] = set()
    domains: list[dict[str, Any]] = []
    for value, owner in rows:
        host = _domain(value)
        if host and host not in seen:
            seen.add(host)
            domains.append({"domain": host, "owner": owner})
        if len(domains) >= MAX_DOMAINS:
            break
    return {"version": version, "domains": domains}


def _whm_reason(data: Any) -> str:
    meta = data.get("metadata") if isinstance(data, dict) else None
    reason = str((meta or {}).get("reason") or "")[:200]
    return reason or "yetki ya da adres hatalı olabilir"


class Hosting:
    def __init__(self, svc: Services, transport: Any = None) -> None:
        self.svc = svc
        self.transport = transport  # testlerde httpx2.MockTransport

    # --- kayıtlı bağlantılar --------------------------------------------------------------------
    def list(self) -> list[dict[str, Any]]:
        out = []
        for c in self.svc.credentials.list():
            if not c["label"].startswith(LABEL_PREFIX):
                continue
            m = c["meta"]
            out.append({"name": m.get("name") or c["label"].removeprefix(LABEL_PREFIX), "kind": m.get("kind"),
                        "kind_label": KINDS.get(str(m.get("kind")), ("?",))[0], "base_url": m.get("base_url"),
                        "user": m.get("user") or None, "usable": bool(c.get("usable")), "created_at": c["created_at"]})
        return out

    def _conn(self, name: str) -> tuple[str, dict[str, Any]]:
        label = f"{LABEL_PREFIX}{slugify(name)}"
        try:
            meta = self.svc.credentials.describe(label)["meta"]
        except CredentialError:
            raise HostingError("Hosting bağlantısı bulunamadı") from None
        return label, meta

    @staticmethod
    def _check_input(kind: str, base_url: str, user: str | None, token: str) -> tuple[str, str]:
        url = clean_url(kind, base_url)
        user = (user or "").strip()
        if KINDS[kind][2] and not user:
            raise HostingError("Kullanıcı adı gerekli")
        if not token.strip() or len(token) > 500 or any(c.isspace() for c in token.strip()):
            raise HostingError("API anahtarı geçersiz")
        return url, user

    def test(self, kind: str, base_url: str, user: str | None, token: str) -> dict[str, Any]:
        url, usr = self._check_input(kind, base_url, user, token)
        got = fetch_domains(kind, url, usr, token.strip(), transport=self.transport)
        return {"ok": True, "version": got["version"], "domain_count": len(got["domains"])}

    def add(self, name: str, kind: str, base_url: str, user: str | None, token: str, *,
            actor: str = "kullanici") -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise HostingError("Bağlantı adı boş olamaz")
        label = f"{LABEL_PREFIX}{slugify(name)}"
        if any(c["label"] == label for c in self.svc.credentials.list()):
            raise HostingError(f"'{name}' adlı hosting bağlantısı zaten var")
        probe = self.test(kind, base_url, user, token)  # anahtar doğrulanmadan saklanmaz
        url, usr = self._check_input(kind, base_url, user, token)
        self.svc.credentials.put(label, "hosting_token", token.strip(),
                                 {"name": name, "kind": kind, "base_url": url, "user": usr})
        self.svc.audit.record("hosting.connect", f"Hosting bağlandı: {name} ({KINDS[kind][0]})", actor_type="user",
                              actor=actor, entity_type="hosting", entity_id=label, risk="B",
                              details={"tur": kind, "adres": url, "alan_adi": probe["domain_count"]})
        return next(c for c in self.list() if c["name"] == name)

    def remove(self, name: str, *, actor: str = "kullanici") -> dict[str, Any]:
        label, meta = self._conn(name)
        self.svc.credentials.delete(label)
        self.svc.audit.record("hosting.disconnect", f"Hosting bağlantısı silindi: {meta.get('name') or name}",
                              actor_type="user", actor=actor, entity_type="hosting", entity_id=label, risk="B")
        return {"ok": True}

    # --- alan adları ----------------------------------------------------------------------------
    def domains(self, name: str) -> dict[str, Any]:
        """Panelden güncel alan adları + hangisi bir projeyle eşleşiyor (www. farkı yok sayılır)."""
        label, meta = self._conn(name)
        try:
            secret = self.svc.credentials.get_secret(label)
        except CredentialError as exc:
            raise HostingError(str(exc)) from exc
        got = fetch_domains(str(meta["kind"]), str(meta["base_url"]), str(meta.get("user") or ""), secret,
                            transport=self.transport)
        owners: dict[str, tuple[int, str]] = {}
        for r in self.svc.db.query("SELECT h.host, p.id, p.name FROM project_hosts h"
                                   " JOIN projects p ON p.id=h.project_id WHERE p.status<>'archived'"):
            owners[r["host"].removeprefix("www.")] = (r["id"], r["name"])
        rows = []
        for d in got["domains"]:
            hit = owners.get(d["domain"].removeprefix("www."))
            rows.append({**d, "project": {"id": hit[0], "name": hit[1]} if hit else None})
        return {"name": meta.get("name") or name, "version": got["version"], "domains": rows}

    def add_project(self, name: str, domain: str, *, actor: str = "kullanici") -> dict[str, Any]:
        """Panelin listesindeki bir alan adını projeye çevirir ve ilk taramayı kuyruğa koyar. Alan adı panelden yeniden
        okunup doğrulanır (listede olmayan adres eklenmez)."""
        host = normalize_host(domain)
        listed = {d["domain"]: d for d in self.domains(name)["domains"]}
        row = listed.get(host)
        if row is None:
            raise HostingError("Bu alan adı panelin listesinde yok")
        if row["project"]:
            raise HostingError(f"Bu alan adı zaten '{row['project']['name']}' projesinde")
        base = slugify(host.removeprefix("www.").split(".")[0])
        if len(base) < 2:
            base = f"proje-{base}"
        slug = base
        for i in range(2, 100):
            if not self.svc.db.one("SELECT 1 FROM projects WHERE slug=?", (slug,)):
                break
            slug = f"{base[:55]}-{i}"
        title = base.replace("-", " ").title()
        project = self.svc.projects.create({"name": title, "slug": slug, "primary_domain": host}, actor=actor)
        pid = int(project["id"])
        job_id, _ = self.svc.queue.enqueue("crawl.project", project_id=pid, payload={"project_id": pid},
                                           dedupe_key=f"crawl.project:{pid}",
                                           title_tr=f"{project['name']}: ilk analiz (hosting)")
        self.svc.audit.record("hosting.add_project", f"Hosting listesinden proje eklendi: {host}", actor_type="user",
                              actor=actor, project_id=pid, entity_type="project", entity_id=pid, risk="A",
                              details={"baglanti": name, "tarama_isi": job_id})
        return {"project_id": pid, "name": project["name"], "job_id": job_id, "crawl_started": True}
