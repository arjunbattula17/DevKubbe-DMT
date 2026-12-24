# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İndeksleme servisi (Faz 19): bağlantılar, gsc-panel'den aktarma, motor eşitlemesi, URL Denetimi, aday
seçimi ve gönderim partileri.

Kullanıcı kararları (2026-10-15, Faz 26/27'de güncellendi — 2026-10-16; Faz 30 — 2026-10-17):
- PCC artık günlük partileri varsayılan olarak kendi onaylıyor (`indexing.auto_approve`, Faz 26); kapatılırsa
  eski onay-bekleyen akışa döner. 2026-10-17'de kullanıcı gsc-panel'i devreden çıkardı (kısayolları yedeğe
  alındı, süreci durduruldu); bütün işler PCC'de. Google'ın "Dizine eklenmesini iste" kotası Google hesabı
  başınadır (~10/gün); gsc-panel yeniden açılırsa iki araç arasında PAYLAŞILIR: PCC kendi hakkını hesaplarken
  gsc-panel'in aynı gün gönderdiğini düşer (bu koruma yerinde kalır).
- Google yetkisi: okuma + sitemap gönderme (`webmasters`).
- Bing/Yandex'e yalnızca resmî API ile gönderilir; IndexNow kullanılmaz (siteye anahtar dosyası konmaz).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc.agents.hub import AgentCallError, AgentUnavailable
from pcc.context import resolve_actor
from pcc.crawl.alerts import is_noindex
from pcc.gsc import quota as gsc_quota
from pcc.gsc.client import DisabledGscClient, GscAuthError, GscClient, GscError, GscQuotaError, RealGscClient
from pcc.i18n import tr_int
from pcc.indexing import model
from pcc.indexing.bing import BingClient, BingError, iso_date, valid_key
from pcc.indexing.chrome import (
    ChromeError,
    ChromeRequester,
    IndexRequester,
    NotLoggedIn,
    chrome_path,
    launch,
    reachable,
)
from pcc.indexing.chrome import report_date as chrome_report_date
from pcc.indexing.google_auth import GoogleAuth, GoogleAuthError
from pcc.indexing.yandex import YandexClient, YandexError, clean_token, host_name
from pcc.rules.urls import normalize
from pcc.timeutil import PACIFIC_TZ, TR_TZ, iso, now_iso, pacific_date, parse_iso, tr_now, utcnow

if TYPE_CHECKING:
    from collections.abc import Callable

    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.indexing")

_OK_STATES = ("ok", "new")
GSC_PANEL_LOCK_STALE_S = 15 * 60  # gsc-panel is.lock'u bu süreden eskiyse bayat sayar
_BAD_STATES = ("removed", "error", "blocked", "excluded", "redirect")
_INDEX_DROP_RATIO = 0.10        # Faz 26: motor dizin sayısı düşüşü bildirimi eşiği (yüzde)
_INDEX_DROP_MIN_PAGES = 5       # ... ve en az bu kadar sayfa (küçük sitelerde %10 tek sayfa demek olabilir)


class IndexingError(ValueError):
    pass


def _bare(host: str) -> str:
    return host.lower().removeprefix("www.")


def _legacy_time(value: Any) -> str | None:
    """gsc-panel zamanları yerel (Türkiye) saatle, dilimsiz ISO; PCC UTC 'Z' ister."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TR_TZ)
    return iso(dt)


def _days_ago(days: float) -> str:
    return iso(utcnow() - timedelta(days=days))


def _next_pacific_midnight() -> str:
    """Google'ın günlük hakkını yenilediği an (Pasifik gece yarısı; yaz/kış saati zoneinfo'dan)."""
    local = utcnow().astimezone(PACIFIC_TZ)
    nxt = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), tzinfo=PACIFIC_TZ)
    return iso(nxt)


def _tr_clock(dt: datetime) -> str:
    return dt.astimezone(TR_TZ).strftime("%H:%M")


def _isr(result: dict[str, Any]) -> dict[str, Any]:
    return ((result or {}).get("inspectionResult") or {}).get("indexStatusResult") or {}


_INSPECTION_FIELDS = ("verdict", "coverage_state", "indexing_state", "robots_state", "page_fetch_state",
                      "last_crawl_time", "google_canonical", "user_canonical")


def inspection_fields(result: dict[str, Any]) -> dict[str, Any]:
    r = _isr(result)
    return {"verdict": r.get("verdict"), "coverage_state": r.get("coverageState"),
            "indexing_state": r.get("indexingState"), "robots_state": r.get("robotsTxtState"),
            "page_fetch_state": r.get("pageFetchState"), "last_crawl_time": r.get("lastCrawlTime"),
            "google_canonical": r.get("googleCanonical"), "user_canonical": r.get("userCanonical")}


class Indexing:
    def __init__(self, svc: Services, *, transport: Any = None) -> None:
        self.svc = svc
        self.db = svc.db
        self.transport = transport          # testlerde httpx2.MockTransport (Google/Bing/Yandex)
        self.google = GoogleAuth(svc, transport=transport)
        self.requester: IndexRequester | None = None  # testlerde FakeRequester
        self._gsc_real: RealGscClient | None = None
        self._lock = threading.Lock()
        self._chrome: dict[str, Any] = {}

    # ==== Search Console istemcisi ==========================================================================
    def gsc_client(self) -> GscClient:
        if not self.google.connected():
            return DisabledGscClient()
        with self._lock:
            if self._gsc_real is None:
                self._gsc_real = RealGscClient(self.google.access_token, invalidate=self.google.invalidate,
                                               transport=self.transport)
            return self._gsc_real

    def _drop_gsc_client(self) -> None:
        with self._lock:
            if self._gsc_real is not None:
                self._gsc_real.close()
                self._gsc_real = None

    def google_logout(self, *, actor: str = "kullanici") -> dict[str, Any]:
        self._drop_gsc_client()
        return self.google.logout(actor=actor)

    # ==== yardımcılar ======================================================================================
    def _property(self, project_id: int) -> str | None:
        """Projeye elle bağlanan Search Console mülkü; yoksa eşitlemede alan adıyla eşleşen mülk (Bing gibi)."""
        prop = self.db.scalar(
            "SELECT json_extract(config_json, '$.property') FROM project_connections WHERE project_id=? AND kind='gsc'"
            " LIMIT 1", (project_id,))
        if prop:
            return str(prop)
        return self.db.scalar(
            "SELECT site FROM engine_sites WHERE engine='google' AND project_id=?"
            " ORDER BY site LIKE 'sc-domain:%' DESC, site LIMIT 1", (project_id,))

    def property_for(self, project_id: int) -> str | None:
        """Projenin Search Console mülkü (elle bağlanan, yoksa eşitlemede alan adıyla eşleşen). Faz 29: GSC
        senkronu, özet ve tek sayfa da bunu kullanır — ornekbagis/ornekajans gibi elle bağlanmamış ama Google
        hesabında doğrulanmış projeler artık senkrondan düşmez."""
        prop = self._property(project_id)
        return str(prop) if prop else None

    def _require_property(self, project_id: int) -> str:
        prop = self._property(project_id)
        if not prop:
            raise IndexingError("Bu projeye bağlı bir Search Console mülkü yok")
        return str(prop)

    def _hosts(self, project_id: int) -> set[str]:
        return {r["host"].lower() for r in self.db.query("SELECT host FROM project_hosts WHERE project_id=?",
                                                         (project_id,))}

    def _project_for_host(self, host: str) -> int | None:
        h = _bare(host)
        row = self.db.one("SELECT project_id FROM project_hosts WHERE lower(host) IN (?, ?)"
                          " ORDER BY role='primary' DESC LIMIT 1", (h, "www." + h))
        return int(row["project_id"]) if row else None

    @staticmethod
    def site_host(engine: str, site: str) -> str:
        """Motor site kimliğinin alan adı: 'sc-domain:x.com' → x.com, Yandex 'https:www.x.com:443' → www.x.com."""
        if site.startswith("sc-domain:"):
            return site.removeprefix("sc-domain:").lower()
        if engine == "yandex":
            return host_name(site).lower()
        return (urlsplit(site).hostname or "").lower()

    def primary_sites(self, engine: str) -> dict[int, str]:
        """Proje başına motordaki ASIL site (Faz 29). Bir projenin aynı motorda birden çok sitesi olabilir
        (ör. Bing'de https://ornekseyahat.com/ ve https://www.ornekseyahat.com/); sitemap, dizin sayısı, trafik ve
        gönderim bu siteden okunur — yoksa iki site eşitlemede birbirinin kaydının üzerine yazar. Seçim: projenin
        ana alan adıyla birebir eşleşen site → www farkıyla eşleşen → alfabetik ilk."""
        rows = self.db.query(
            "SELECT es.site, es.project_id, lower(coalesce(p.primary_domain, '')) AS primary_host FROM engine_sites es"
            " JOIN projects p ON p.id=es.project_id WHERE es.engine=? ORDER BY es.site", (engine,))
        best: dict[int, tuple[int, str]] = {}
        for r in rows:
            host = self.site_host(engine, r["site"])
            rank = 0 if host == r["primary_host"] else 1 if _bare(host) == _bare(r["primary_host"]) else 2
            if r["project_id"] not in best or rank < best[r["project_id"]][0]:
                best[r["project_id"]] = (rank, r["site"])
        return {pid: site for pid, (_rank, site) in best.items()}

    def _projects(self, project_ids: list[int] | None = None) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT id, name FROM projects WHERE status <> 'archived' ORDER BY name COLLATE TR")
        if project_ids:
            wanted = set(project_ids)
            rows = [r for r in rows if r["id"] in wanted]
        return rows

    def _setting(self, key: str) -> Any:
        return self.svc.settings.get(key)

    def chrome_profile_dir(self) -> Path:
        custom = str(self._setting("indexing.chrome_profile_dir") or "").strip()
        if custom:
            return Path(custom)
        panel = str(self._setting("indexing.gsc_panel_dir") or "").strip()
        return Path(panel) / "chrome" if panel else self.svc.paths.root / "chrome"

    def chrome_profile_name(self) -> str:
        return str(self._setting("indexing.chrome_profile_name") or "").strip()

    def _gsc_panel_busy(self) -> None:
        """gsc-panel bir iş yürütürken (taze is.lock) ortak Chrome profiline dokunulmaz."""
        lock = self.gsc_panel_dir() / "is.lock"
        try:
            age = time.time() - lock.stat().st_mtime
        except OSError:
            return
        if age < GSC_PANEL_LOCK_STALE_S:
            raise IndexingError("gsc-panel şu an bir iş yürütüyor (ortak Chrome profili kullanımda); "
                                "bitince yeniden deneyin")

    def require_chrome_automation(self) -> None:
        """Search Console / Play Console arayüzünü Chrome ile okuyan ve "dizine eklenmesini iste" / "düzeltmeyi
        doğrula" düğmesine basan yollar deneyseldir: Google bu işler için API vermez, arayüz otomasyonu Google
        kurallarına aykırı sayılabilir. Ayarlar'da `experimental.chrome_automation` açılmadıkça hiçbiri çalışmaz."""
        if not self.svc.settings.get("experimental.chrome_automation"):
            raise IndexingError("Chrome ile Search Console/Play Console otomasyonu deneysel bir özelliktir ve "
                                "kapalı. Açmak için: Ayarlar > Genel > Deneysel özellikler.")

    def _requester(self) -> IndexRequester:
        if self.requester is not None:
            return self.requester
        self.require_chrome_automation()
        if self.svc.cfg.server:
            # Faz 45: Search Console'a giriş yapılmış Chrome profili "Chrome (Search Console)" yetkili ajandadır.
            from pcc.agents.proxies import AgentChromeRequester

            return AgentChromeRequester(self.svc)
        self._gsc_panel_busy()
        return ChromeRequester(int(self._setting("indexing.chrome_port")), self.chrome_profile_dir(),
                               self.chrome_profile_name())

    # ==== kimlik bilgileri =================================================================================
    def bing_labels(self) -> list[str]:
        return [r["label"] for r in self.db.query(
            "SELECT label FROM credentials WHERE label LIKE ? ORDER BY id", (model.CREDENTIAL_BING_PREFIX + "%",))]

    def _bing_keys(self) -> dict[str, str]:
        return {label: self.svc.credentials.get_secret(label) for label in self.bing_labels()}

    def _next_bing_label(self) -> str:
        used = {lbl for lbl in self.bing_labels()}
        n = 1
        while f"{model.CREDENTIAL_BING_PREFIX}{n}" in used:
            n += 1
        return f"{model.CREDENTIAL_BING_PREFIX}{n}"

    def _bing(self, key: str) -> BingClient:
        return BingClient(key, transport=self.transport)

    def bing_client_for(self, site: str) -> BingClient:
        """Sitenin bağlı olduğu anahtarla Bing istemcisi (Faz 29: Trafik sayfasındaki haftalık kırılımlar)."""
        label = self.db.scalar("SELECT credential_label FROM engine_sites WHERE engine='bing' AND site=?", (site,))
        keys = self._bing_keys()
        if label not in keys:
            raise BingError("Bu Bing sitesi için kayıtlı API anahtarı yok")
        return self._bing(keys[label])

    def add_bing_key(self, key: str, *, actor: str = "kullanici", test: bool = True,
                     source: str = "elle") -> dict[str, Any]:
        key = (key or "").strip()
        if not valid_key(key):
            raise IndexingError("Bu bir Bing API anahtarına benzemiyor (harf ve rakamlardan oluşan 32 karakter)")
        existing = self._bing_keys()
        for label, value in existing.items():
            if value == key:
                return {"label": label, "added": False}
        sites = None
        if test:
            try:
                with self._bing(key) as b:
                    sites = sum(1 for s in b.user_sites() if s.get("IsVerified"))
            except BingError as exc:
                raise IndexingError(f"Bing anahtarı kabul etmedi: {exc}") from exc
        label = self._next_bing_label()
        self.svc.credentials.put(label, "bing_api_key", key, {"source": source, "verified_sites": sites})
        self.svc.audit.record("bing.key_add", f"Bing API anahtarı eklendi ({label}, {source})", actor_type="user",
                              actor=actor, entity_type="credential", entity_id=label, risk="B",
                              details={"source": source, "verified_sites": sites})
        return {"label": label, "added": True, "verified_sites": sites}

    def remove_bing_key(self, label: str, *, actor: str = "kullanici") -> dict[str, Any]:
        if not label.startswith(model.CREDENTIAL_BING_PREFIX):
            raise IndexingError("Geçersiz Bing anahtar etiketi")
        removed = self.svc.credentials.delete(label)
        with self.db.tx() as c:
            c.execute("UPDATE engine_sites SET credential_label=NULL WHERE engine='bing' AND credential_label=?",
                      (label,))
        self.svc.audit.record("bing.key_remove", f"Bing API anahtarı kaldırıldı ({label})", actor_type="user",
                              actor=actor, entity_type="credential", entity_id=label, risk="B")
        return {"removed": removed}

    def yandex_meta(self) -> dict[str, Any] | None:
        row = self.db.one("SELECT meta_json FROM credentials WHERE label=?", (model.CREDENTIAL_YANDEX,))
        return json.loads(row["meta_json"]) if row else None

    def _yandex(self) -> YandexClient:
        meta = self.yandex_meta()
        if meta is None:
            raise IndexingError("Yandex belirteci girilmemiş")
        token = self.svc.credentials.get_secret(model.CREDENTIAL_YANDEX)
        return YandexClient(token, meta.get("user_id"), transport=self.transport)

    def set_yandex_token(self, raw: str, *, actor: str = "kullanici", test: bool = True,
                         source: str = "elle") -> dict[str, Any]:
        try:
            token = clean_token(raw)
        except YandexError as exc:
            raise IndexingError(str(exc)) from exc
        user_id = None
        hosts = None
        if test:
            try:
                with YandexClient(token, transport=self.transport) as y:
                    user_id = y.me()
                    hosts = sum(1 for h in y.hosts() if h.get("verified"))
            except YandexError as exc:
                raise IndexingError(f"Yandex belirteci kabul etmedi: {exc}") from exc
        self.svc.credentials.put(model.CREDENTIAL_YANDEX, "yandex_oauth", token,
                                 {"user_id": user_id, "verified_hosts": hosts, "source": source,
                                  "saved_at": now_iso()})
        self.svc.audit.record("yandex.token_set", f"Yandex belirteci kaydedildi ({source})", actor_type="user",
                              actor=actor, entity_type="credential", entity_id=model.CREDENTIAL_YANDEX, risk="B",
                              details={"user_id": user_id, "verified_hosts": hosts})
        return {"user_id": user_id, "verified_hosts": hosts}

    def remove_yandex_token(self, *, actor: str = "kullanici") -> dict[str, Any]:
        removed = self.svc.credentials.delete(model.CREDENTIAL_YANDEX)
        self.svc.audit.record("yandex.token_remove", "Yandex belirteci kaldırıldı", actor_type="user", actor=actor,
                              entity_type="credential", entity_id=model.CREDENTIAL_YANDEX, risk="B")
        return {"removed": removed}

    # ==== gsc-panel'den aktarma =============================================================================
    def gsc_panel_dir(self) -> Path:
        """Ayar boşsa (eski araç yok) var olmayan bir klasör döner: içindeki dosyalar yok sayılır."""
        value = str(self._setting("indexing.gsc_panel_dir") or "").strip()
        return Path(value) if value else self.svc.paths.root / "gsc-panel-yok"

    def gsc_panel_sources(self) -> dict[str, Any]:
        root = self.gsc_panel_dir()
        return {"configured": bool(str(self._setting("indexing.gsc_panel_dir") or "").strip()),
                "dir": str(root), "client_secret": (root / "client_secret.json").is_file(),
                "bing": (root / "bing.json").is_file(), "yandex": (root / "yandex.json").is_file()}

    def import_gsc_panel(self, *, actor: str = "kullanici") -> dict[str, Any]:
        """gsc-panel/veri içindeki istemci dosyası, Bing anahtarları ve (varsa) Yandex belirtecini SALT-OKUNUR
        okuyup PCC'nin şifreli deposuna kopyalar. Tekrar çalıştırılırsa yalnızca yenileri ekler; gizli değerler
        yanıtta yer almaz. gsc-panel dosyalarına yazılmaz."""
        if self.svc.cfg.server:
            raise IndexingError("gsc-panel'den aktarma yalnızca masaüstünde yapılabilir")
        root = self.gsc_panel_dir()
        out: dict[str, Any] = {"dir": str(root), "client_secret": "missing", "bing_added": 0, "bing_existing": 0,
                               "bing_invalid": 0, "yandex": "missing"}
        cs = root / "client_secret.json"
        if cs.is_file():
            try:
                text = cs.read_text(encoding="utf-8")
                from pcc.indexing.google_auth import parse_client_secret

                new_id = parse_client_secret(text)["client_id"]
                same = False
                if self.google.client_configured():
                    same = self.google.client_id() == new_id
                if same:
                    out["client_secret"] = "unchanged"  # noqa: S105
                else:
                    self.google.set_client_secret(text, source="gsc-panel", actor=actor)
                    out["client_secret"] = "imported"  # noqa: S105
            except (OSError, GoogleAuthError) as exc:
                out["client_secret"] = "invalid"  # noqa: S105
                out["client_secret_error"] = str(exc)
        bj = root / "bing.json"
        if bj.is_file():
            try:
                data = json.loads(bj.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            keys = list(dict.fromkeys([*(data.get("anahtarlar") or []),
                                       *([data["api_anahtari"]] if data.get("api_anahtari") else [])]))
            for key in keys:
                if not valid_key(str(key)):
                    out["bing_invalid"] += 1
                    continue
                r = self.add_bing_key(str(key), actor=actor, test=False, source="gsc-panel")
                out["bing_added" if r["added"] else "bing_existing"] += 1
        yj = root / "yandex.json"
        if yj.is_file():
            try:
                data = json.loads(yj.read_text(encoding="utf-8"))
                token = str(data.get("belirtec") or "")
                if token:
                    if self.yandex_meta() is not None and self.svc.credentials.get_secret(
                            model.CREDENTIAL_YANDEX) == token:
                        out["yandex"] = "unchanged"
                    else:
                        self.svc.credentials.put(model.CREDENTIAL_YANDEX, "yandex_oauth", token,
                                                 {"user_id": data.get("kullanici"), "source": "gsc-panel",
                                                  "saved_at": now_iso()})
                        out["yandex"] = "imported"
            except (OSError, ValueError):
                out["yandex"] = "invalid"
        self.svc.audit.record("indexing.import_gsc_panel", "gsc-panel bağlantıları DevKubbe'ye aktarıldı",
                              actor_type="user", actor=actor, entity_type="credential", risk="B",
                              details={k: v for k, v in out.items() if k != "client_secret_error"})
        return out

    # ==== Chrome =============================================================================================
    def chrome_status(self) -> dict[str, Any]:
        if self.svc.cfg.server:
            return self._chrome_status_agents()
        port = int(self._setting("indexing.chrome_port"))
        return {"port": port, "profile_dir": str(self.chrome_profile_dir()),
                "profile_exists": self.chrome_profile_dir().is_dir(),
                "chrome_found": chrome_path() is not None, "running": reachable(port),
                "login": self._chrome.get("login"), "login_checked_at": self._chrome.get("checked_at"),
                "server_mode": self.svc.cfg.server}

    def chrome_open(self, *, actor: str = "kullanici") -> dict[str, Any]:
        """PCC'nin Chrome profilini görünür pencerede Search Console'la açar: kullanıcı bir kez Google'a girer."""
        if self.svc.cfg.server:
            return self._chrome_open_agent(actor=actor)
        port = int(self._setting("indexing.chrome_port"))
        if reachable(port):
            return {**self.chrome_status(), "already_running": True}
        self._gsc_panel_busy()
        try:
            launch(port, self.chrome_profile_dir(), profile=self.chrome_profile_name(),
                   url="https://search.google.com/search-console", minimized=False)
        except ChromeError as exc:
            raise IndexingError(str(exc)) from exc
        self.svc.audit.record("indexing.chrome_open", "Chrome profili açıldı (Google girişi için)",
                              actor_type="user", actor=actor, risk="A")
        return self.chrome_status()

    def chrome_check(self) -> dict[str, Any]:
        try:
            r = self._requester().check_login()  # type: ignore[attr-defined]
        except ChromeError as exc:
            raise IndexingError(str(exc)) from exc
        except AgentUnavailable as exc:
            raise IndexingError(str(exc)) from exc
        self._chrome = {"login": bool(r.get("logged_in")), "checked_at": now_iso()}
        return self.chrome_status()

    def _chrome_status_agents(self) -> dict[str, Any]:
        """Sunucu kipi (Faz 45): Chrome, "Chrome (Search Console)" yetkisi verilmiş ajanın bilgisayarındadır."""
        from pcc.agents import caps

        rows = self.db.query("SELECT a.id, a.name, u.username FROM agents a JOIN users u ON u.id=a.user_id"
                             " WHERE a.revoked_at IS NULL ORDER BY a.id")
        presence = self.svc.hub.presence()
        agents = [{"agent_id": r["id"], "name": r["name"], "username": r["username"],
                   "online": bool(presence.get(r["id"], {}).get("online"))}
                  for r in rows if caps.CHROME_GSC in presence.get(r["id"], {}).get("caps", [])
                  or caps.CHROME_GSC in self._granted(r["id"])]
        return {"port": None, "profile_dir": None, "profile_exists": None, "chrome_found": None,
                "running": self.svc.hub.can_serve((caps.CHROME_GSC,)), "login": self._chrome.get("login"),
                "login_checked_at": self._chrome.get("checked_at"), "server_mode": True, "agents": agents}

    def _granted(self, agent_id: int) -> list[str]:
        raw = self.db.scalar("SELECT capabilities_json FROM agents WHERE id=?", (agent_id,))
        return list(json.loads(raw)) if raw else []

    def _chrome_open_agent(self, *, actor: str) -> dict[str, Any]:
        from pcc.agents import caps

        try:
            out = self.svc.hub.call("chrome.open", {}, needs=(caps.CHROME_GSC,), title_tr="Chrome'u aç (Google girişi)",
                                    timeout=120, claim_wait=20)
        except (AgentUnavailable, AgentCallError) as exc:
            raise IndexingError(str(exc)) from exc
        if isinstance(out, dict) and out.get("_error"):
            raise IndexingError(str(out.get("message")))
        self.svc.audit.record("indexing.chrome_open", "Ajanın bilgisayarında Chrome profili açıldı (Google girişi"
                              " için)", actor_type="user", actor=actor, risk="A")
        return {**self.chrome_status(), "already_running": bool((out or {}).get("already_running"))}

    # ==== durum ve kota =====================================================================================
    def _ledger_used(self, engine: str, account: str, day: str) -> int:
        return int(self.db.scalar("SELECT count FROM index_quota_daily WHERE engine=? AND account=? AND day=?",
                                  (engine, account, day)) or 0)

    def _ledger_add(self, engine: str, account: str, day: str, n: int = 1) -> None:
        with self.db.tx() as c:
            c.execute("INSERT INTO index_quota_daily(engine, account, day, count, updated_at) VALUES (?, ?, ?, ?, ?)"
                      " ON CONFLICT(engine, account, day) DO UPDATE SET count=count+excluded.count,"
                      " updated_at=excluded.updated_at", (engine, account, day, n, now_iso()))

    def refresh_legacy_if_stale(self) -> bool:
        """gsc-panel'in aynı günkü gönderim sayısı için kopyayı tazeler (yalnız mode=ro + backup API)."""
        latest = self.svc.legacy.latest()
        if latest and parse_iso(latest["created_at"]) > utcnow() - timedelta(minutes=model.LEGACY_FRESH_MINUTES):
            return False
        if not self.svc.legacy.source_path().is_file():
            return False
        try:
            self.svc.legacy.snapshot()
            return True
        except Exception:
            log.warning("gsc-panel kopyası tazelenemedi", exc_info=True)
            return False

    # ==== Google günlük gönderim düzeni (Faz 63) ===========================================================
    # Faz 49'un kota deneyi (26 Ekim–5 Kasım 2026) şunu ölçtü: "Dizine eklenmesini iste" hakkı Google HESABI
    # başınadır (mülk başına değil — kotadan sonra başka mülkte yapılan 9 denemenin 8'inde o da hemen "kota"
    # dedi), günde ~11'dir; kotadan sonra gün içinde geri gelmez, yaklaşık 24 saat sonra açılır. Deney kaldırıldı:
    # sabit günlük sınır (`indexing.google_daily_limit`) kadar gönderilir, ilk "kota"da bütün parti durur.
    # Deneyin tabloları (google_quota_probe, google_quota_retry) geçmiş olarak durur, artık yazılmaz (kural 2).

    @staticmethod
    def _google_day_start() -> str:
        local = utcnow().astimezone(PACIFIC_TZ)
        return iso(datetime.combine(local.date(), datetime.min.time(), tzinfo=PACIFIC_TZ))

    def _google_kota_at(self, since: str) -> str | None:
        return self.db.scalar("SELECT min(i.at) FROM index_batch_items i JOIN index_batches b ON b.id=i.batch_id"
                              " WHERE b.engine='google' AND i.result='kota' AND i.at >= ?", (since,))

    def _google_busy(self) -> bool:
        """Onaylı/gönderilen parti yalnız işi hâlâ kuyruktaysa ya da çalışıyorsa "sürüyor" sayılır: 5–10 Kasım
        2026'da sunucu yeniden başlarken işi "yarıda kaldı" olan parti 'running' kaldı ve Google gönderimini beş
        gün durdurdu (bkz. `close_orphan_batches`)."""
        stale_cutoff = iso(utcnow() - timedelta(minutes=model.GOOGLE_PENDING_STALE_MINUTES))
        return bool(self.db.scalar(
            "SELECT count(*) FROM index_batches WHERE engine='google' AND ((status IN ('approved', 'running')"
            " AND (job_id IS NULL OR job_id IN (SELECT id FROM jobs WHERE status IN ('queued', 'running',"
            " 'retrying')))) OR (status='pending_approval' AND created_at > ?))", (stale_cutoff,)))

    def close_orphan_batches(self) -> int:
        """İşi bitmiş (yarıda kalmış, iptal ya da hata) ama kendisi 'approved'/'running' kalmış partileri kapatır;
        gönderilmeyen adresler 'atlandi' olur, sonraki partide yeniden aday olur. Kapatılan parti sayısı döner."""
        rows = self.db.query(
            "SELECT b.id FROM index_batches b LEFT JOIN jobs j ON j.id=b.job_id WHERE b.status IN ('approved',"
            " 'running') AND b.job_id IS NOT NULL AND (j.id IS NULL OR j.status NOT IN ('queued', 'running',"
            " 'retrying'))")
        for r in rows:
            self._finish_batch(r["id"], "failed", "Gönderim işi yarıda kaldı (uygulama ya da sunucu yeniden"
                                                  " başladı); parti kapatıldı")
        return len(rows)

    def _google_next_attempt(self, remaining: int) -> dict[str, Any]:
        """Otomatik gönderimin sıradaki adımı. `send`: bir sonraki zamanlayıcı turunda gönderilir. `retry`: son parti
        "kota" ile bitti — hak yaklaşık 24 saatte açıldığından `GOOGLE_KOTA_RETRY_MINUTES` sonra yeniden sorulur
        (kota yanıtı hak harcamaz). `wait`: son parti kotasız bitti (hata, aday tükendi) — `GOOGLE_BATCH_GAP_MINUTES`
        beklenir; hata veren adresler o arada sıradan düşer (bkz. `google_candidates`). `full`: günlük sınır doldu."""
        if self._google_busy():
            return {"kind": "running", "at": None}
        if not self._setting("indexing.auto_approve"):
            return {"kind": "off", "at": None}
        if remaining <= 0:
            return {"kind": "full", "at": _next_pacific_midnight()}
        last = self.db.one("SELECT id, finished_at FROM index_batches WHERE engine='google' AND finished_at IS NOT"
                           " NULL ORDER BY finished_at DESC, id DESC LIMIT 1")
        if last is None:
            return {"kind": "send", "at": None}
        kota = bool(self.db.scalar("SELECT count(*) FROM index_batch_items WHERE batch_id=? AND result='kota'",
                                   (last["id"],)))
        gap = model.GOOGLE_KOTA_RETRY_MINUTES if kota else model.GOOGLE_BATCH_GAP_MINUTES
        at = parse_iso(last["finished_at"]) + timedelta(minutes=gap)
        if at <= utcnow():
            return {"kind": "send", "at": None}
        return {"kind": "retry" if kota else "wait", "at": iso(at)}

    @staticmethod
    def _next_attempt_tr(nxt: dict[str, Any]) -> str:
        at = _tr_clock(parse_iso(nxt["at"])) if nxt.get("at") else None
        return {
            "running": "Önceki Google gönderimi hâlâ sürüyor",
            "off": "Otomatik onay ayarlardan kapalı",
            "full": f"Bugünkü Google hakkı doldu; yeni gün {at} itibarıyla başlar",
            "retry": f"Google kota dedi; {at} sularında yeniden sorulacak",
            "wait": f"Son gönderim kotasız bitti; sıradaki deneme {at} sularında",
        }.get(nxt["kind"], "")

    def google_daily_tick(self) -> dict[str, Any]:
        """Zamanlayıcı 30 dakikada bir çağırır (bkz. scheduler.py, `indexing.google_quota_tick`); günlük
        `indexing.auto_index` işi de Google için bunu çağırır. Sıradaki adım `send` değilse hiçbir şey yapmaz.
        Gönderim her zamanki gibi onaylı partiyle `indexing.send` işine (sunucuda ajana) gider."""
        self.close_orphan_batches()
        if self.requester is None and not self.svc.settings.get("experimental.chrome_automation"):
            return {"skipped_tr": "Chrome ile Google dizine ekleme deneysel özellik olarak kapalı"}
        nxt = self.google_quota()["next_attempt"]
        if nxt["kind"] != "send":
            return {"skipped_tr": self._next_attempt_tr(nxt)}
        try:
            batch = self.prepare_batch("google", actor="otomasyon")
        except IndexingError as exc:
            return {"skipped_tr": str(exc)}
        decided = self.decide_batch(batch["id"], True, actor="otomasyon")
        return {"batch_id": decided["id"], "job_id": decided["job_id"]}

    def _google_history(self) -> list[dict[str, Any]]:
        """Son 14 Pasifik günü: giden adres sayısı ve o gün Google'ın "kota" deyip demediği."""
        sent = {r["day"]: int(r["count"]) for r in self.db.query(
            "SELECT day, count FROM index_quota_daily WHERE engine='google' AND account='google' ORDER BY day DESC"
            " LIMIT 14")}
        kota: set[str] = {pacific_date(parse_iso(r["at"])) for r in self.db.query(
            "SELECT i.at FROM index_batch_items i JOIN index_batches b ON b.id=i.batch_id WHERE b.engine='google'"
            " AND i.result='kota' AND i.at >= ?", (_days_ago(15),))}
        days = sorted(set(sent) | kota, reverse=True)[:14]
        return [{"day": d, "sent": sent.get(d, 0), "kota": d in kota} for d in days]

    def google_quota(self) -> dict[str, Any]:
        day = pacific_date()
        pcc_used = self._ledger_used("google", "google", day)
        panel = self.svc.legacy.cache_value(f"kota:dizine_ekle:{day}")
        try:
            panel_used = int(panel or 0)
        except (TypeError, ValueError):
            panel_used = 0
        latest = self.svc.legacy.latest()
        limit = int(self._setting("indexing.google_daily_limit"))
        remaining = max(0, limit - pcc_used - panel_used)
        sched = self.db.one("SELECT next_run_at FROM schedules WHERE key='indexing.google_quota_tick' AND enabled=1")
        return {"pacific_date": day, "limit": limit, "pcc_used": pcc_used, "gsc_panel_used": panel_used,
                "remaining": remaining,
                "gsc_panel_copy_at": latest["created_at"] if latest else None,
                "kota_at": self._google_kota_at(self._google_day_start()),
                "next_attempt": {**self._google_next_attempt(remaining),
                                 "check_at": sched["next_run_at"] if sched else None,
                                 "day_start_at": _next_pacific_midnight()},
                "history": self._google_history()}

    def quota(self) -> dict[str, Any]:
        sites = self.db.query(
            "SELECT es.engine, es.site, es.project_id, p.name AS project_name, es.daily_quota, es.quota_checked_at"
            " FROM engine_sites es LEFT JOIN projects p ON p.id=es.project_id WHERE es.engine IN ('bing', 'yandex')"
            " AND es.project_id IS NOT NULL ORDER BY es.engine, p.name COLLATE TR")
        day = utcnow().date().isoformat()
        cap = int(self._setting("indexing.engine_daily_limit"))
        for s in sites:
            s["pcc_used_today"] = self._ledger_used(s["engine"], s["site"], day)
            s["pcc_cap"] = cap
        return {"google": self.google_quota(), "engines": sites}

    def status(self) -> dict[str, Any]:
        bing = []
        for label in self.bing_labels():
            try:
                meta = self.svc.credentials.describe(label)["meta"]
            except Exception:
                meta = {}
            n = int(self.db.scalar("SELECT count(*) FROM engine_sites WHERE engine='bing' AND credential_label=?",
                                   (label,)) or 0)
            bing.append({"label": label, "source": meta.get("source"), "sites": n})
        ymeta = self.yandex_meta()
        return {
            "google": self.google.status(),
            "chrome": self.chrome_status(),
            "bing": {"keys": bing},
            "yandex": {"connected": ymeta is not None, "user_id": (ymeta or {}).get("user_id"),
                       "source": (ymeta or {}).get("source"), "tested_with_real_api": False},
            "gsc_panel": self.gsc_panel_sources(),
            "sites": self.db.query(
                "SELECT es.engine, es.site, es.project_id, p.name AS project_name, es.last_sync_at, es.last_error"
                " FROM engine_sites es LEFT JOIN projects p ON p.id=es.project_id ORDER BY es.engine, es.site"),
            "quota": self.quota(),
        }

    # ==== motor eşitlemesi ===================================================================================
    def _upsert_site(self, engine: str, site: str, project_id: int | None, *, label: str | None = None) -> None:
        with self.db.tx() as c:
            c.execute("INSERT INTO engine_sites(engine, site, project_id, credential_label, last_sync_at)"
                      " VALUES (?, ?, ?, ?, ?) ON CONFLICT(engine, site) DO UPDATE SET"
                      " project_id=coalesce(excluded.project_id, project_id),"
                      " credential_label=coalesce(excluded.credential_label, credential_label),"
                      " last_sync_at=excluded.last_sync_at", (engine, site, project_id, label, now_iso()))

    def _site_error(self, engine: str, site: str, error: str | None) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE engine_sites SET last_error=?, last_sync_at=? WHERE engine=? AND site=?",
                      (error, now_iso(), engine, site))

    def store_engine_sitemaps(self, project_id: int, engine: str, rows: list[dict[str, Any]]) -> int:
        now = now_iso()
        paths = [r["path"] for r in rows if r.get("path")]
        with self.db.tx() as c:
            for r in rows:
                if not r.get("path"):
                    continue
                c.execute(
                    "INSERT INTO engine_sitemaps(project_id, engine, path, type, last_submitted, last_downloaded,"
                    " pending, errors, warnings, url_count, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(project_id, engine, path) DO UPDATE SET type=excluded.type,"
                    " last_submitted=excluded.last_submitted, last_downloaded=excluded.last_downloaded,"
                    " pending=excluded.pending, errors=excluded.errors, warnings=excluded.warnings,"
                    " url_count=excluded.url_count, fetched_at=excluded.fetched_at",
                    (project_id, engine, r["path"], r.get("type"), r.get("last_submitted"), r.get("last_downloaded"),
                     1 if r.get("pending") else 0, int(r.get("errors") or 0), int(r.get("warnings") or 0),
                     r.get("url_count"), now))
            if paths:
                c.execute(f"DELETE FROM engine_sitemaps WHERE project_id=? AND engine=? AND path NOT IN"  # noqa: S608
                          f" ({','.join('?' * len(paths))})", (project_id, engine, *paths))
            else:
                c.execute("DELETE FROM engine_sitemaps WHERE project_id=? AND engine=?", (project_id, engine))
        return len(paths)

    @staticmethod
    def google_sitemap_rows(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{"path": s.get("path"), "type": s.get("type"), "last_submitted": s.get("lastSubmitted"),
                 "last_downloaded": s.get("lastDownloaded"), "pending": bool(s.get("isPending")),
                 "errors": int(s.get("errors") or 0), "warnings": int(s.get("warnings") or 0),
                 "url_count": sum(int(x.get("submitted") or 0) for x in s.get("contents") or []
                                  if x.get("type") == "web")} for s in items]

    def _store_stats(self, project_id: int, engine: str, rows: list[tuple[str, Any, Any, dict[str, Any]]]) -> None:
        if not rows:
            return
        now = now_iso()
        dates = [r[0] for r in rows]
        marks = ",".join("?" * len(dates))
        prev = self.db.one(
            f"SELECT date, in_index FROM engine_index_stats WHERE project_id=? AND engine=?"  # noqa: S608
            f" AND date NOT IN ({marks}) ORDER BY date DESC LIMIT 1", (project_id, engine, *dates))
        with self.db.tx() as c:
            for date, in_index, excluded, extra in rows:
                c.execute("INSERT INTO engine_index_stats(project_id, engine, date, in_index, excluded, extra_json,"
                          " fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, engine, date) DO UPDATE"
                          " SET in_index=excluded.in_index, excluded=excluded.excluded,"
                          " extra_json=excluded.extra_json, fetched_at=excluded.fetched_at",
                          (project_id, engine, date, in_index, excluded, json.dumps(extra, ensure_ascii=False), now))
        latest_date, latest_value = max(((d, v) for d, v, *_ in rows), key=lambda x: x[0])
        self._notify_index_drop(project_id, engine, prev, latest_date, latest_value)

    def store_traffic(self, project_id: int, engine: str, site: str, rows: list[tuple[str, int, int]], *,
                      source: str = "pcc") -> int:
        """Bing/Yandex günlük (tarih, tıklama, gösterim). PCC'nin kendi çağrısı her zaman yazar (gsc-panel'den
        aktarılmış günün de üzerine); gsc-panel aktarımı (`source='gsc-panel'`) yalnız boş güne yazar."""
        if not rows:
            return 0
        now = now_iso()
        conflict = ("DO UPDATE SET clicks=excluded.clicks, impressions=excluded.impressions, source=excluded.source,"
                    " fetched_at=excluded.fetched_at") if source == "pcc" else "DO NOTHING"
        with self.db.tx() as c:
            c.executemany(
                "INSERT INTO engine_traffic_daily(project_id, engine, site, date, clicks, impressions, source,"  # noqa: S608
                f" fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, engine, site, date) {conflict}",
                [(project_id, engine, site, d, int(cl), int(im), source, now) for d, cl, im in rows])
        return len(rows)

    def _notify_index_drop(self, project_id: int, engine: str, prev: dict[str, Any] | None,
                           date: str, value: Any) -> None:
        """Faz 26: motor dizin sayısı günden güne >=%10 VE >=5 sayfa düşerse bildirim. `in_index` bilinmiyorsa
        (None) ölçülmedi sayılır, düşüş hesaplanmaz (kural 6)."""
        if prev is None or prev["in_index"] is None or value is None:
            return
        drop = prev["in_index"] - int(value)
        if drop < _INDEX_DROP_MIN_PAGES or drop < prev["in_index"] * _INDEX_DROP_RATIO:
            return
        name = self.svc.projects.get(project_id)["name"]
        self.svc.notifications.create(
            "indexing.engine_index_drop",
            f"{name}: {model.ENGINE_TR.get(engine, engine)} dizininde düşüş"
            f" ({tr_int(prev['in_index'])} → {tr_int(int(value))})",
            severity="warning", project_id=project_id, entity_type="engine", entity_id=engine,
            dedupe_key=f"indexing.engine_index_drop:{project_id}:{engine}:{date}", dedupe_hours=20,
        )

    def sync_google(self, project_ids: list[int] | None = None, ctx: JobContext | None = None) -> dict[str, Any]:
        client = self.gsc_client()
        out: dict[str, Any] = {"sites": 0, "projects": 0, "sitemaps": 0, "errors": []}
        try:
            sites = client.list_sites()
        except GscError as exc:
            raise IndexingError(f"Google: {exc}") from exc
        projects = self._projects(project_ids)
        linked = {r["id"]: self._property(r["id"]) for r in projects}
        for s in sites:
            site = s.get("siteUrl")
            if not site:
                continue
            pid = next((p for p, prop in linked.items() if prop == site), None)
            if pid is None:
                if site.startswith("sc-domain:"):
                    host = site.removeprefix("sc-domain:")
                else:
                    host = urlsplit(site).hostname or ""
                pid = self._project_for_host(host)
            self._upsert_site("google", site, pid)
            out["sites"] += 1
        props = {r["id"]: self._property(r["id"]) for r in projects}
        for pid, prop in props.items():
            if not prop:
                continue
            try:
                n = self.store_engine_sitemaps(pid, "google", self.google_sitemap_rows(client.list_sitemaps(prop)))
                out["sitemaps"] += n
                out["projects"] += 1
                self._site_error("google", prop, None)
            except GscError as exc:
                out["errors"].append({"project_id": pid, "error_tr": str(exc)})
                self._site_error("google", prop, str(exc))
            if ctx:
                ctx.check_cancel()
        return out

    # ==== Search Console raporu (Faz 34) ====================================================================
    def read_google_reports(self, project_ids: list[int] | None = None,
                            ctx: JobContext | None = None) -> dict[str, Any]:
        """Search Console "Sayfa dizine ekleme" raporunu PCC'nin Chrome profiliyle okur (gsc-panel'in eski
        okuyucusunun taşınmış hâli, Faz 34). Yalnız sayfa okur; hiçbir düğmeye tıklamaz, hiçbir şeyi değiştirmez.
        Rapor tarihi, nedenler ve 90 günlük geçmiş `engine_index_stats`'a `source='pcc'` ile yazılır (aynı günün
        gsc-panel kaydının üzerine yazar — bkz. `_store_stats`). Okunamayan/yetkisiz mülkler
        `engine_sites.last_error`'a Türkçe yazılır; sayı uydurulmaz (kural 6)."""
        projects = self._projects(project_ids)
        sites = self.primary_sites("google")
        props: list[str] = []
        prop_to_pid: dict[str, int] = {}
        for p in projects:
            prop = sites.get(p["id"]) or self._property(p["id"])
            if prop:
                props.append(prop)
                prop_to_pid[prop] = p["id"]
        if not props:
            return {"read": [], "errors": []}
        # Mülk henüz motor eşitlemesinden geçmediyse engine_sites'ta satırı yok; _site_error'un yazabilmesi için
        # önce oluşturulur (bkz. sync_google._upsert_site).
        for prop, pid in prop_to_pid.items():
            self._upsert_site("google", prop, pid)
        accounts = {r["site"]: int(r["account_no"]) for r in self.db.query(
            "SELECT site, account_no FROM engine_sites WHERE engine='google' AND account_no IS NOT NULL")}
        read: list[int] = []
        errors: list[dict[str, Any]] = []
        done = {"n": 0}

        def on_result(prop: str, result: dict[str, Any]) -> None:
            pid = prop_to_pid.get(prop)
            done["n"] += 1
            if ctx is not None:
                ctx.progress(done["n"] / max(1, len(props)), f"{done['n']}/{len(props)} mülk okundu")
            if pid is None:
                return
            if result.get("hata"):
                msg = ("Bu mülke Chrome'daki Google hesaplarıyla erişilemiyor" if result["hata"] == "yetki"
                       else str(result["hata"]))
                self._site_error("google", prop, f"Sayfa dizine ekleme raporu: {msg}")
                errors.append({"project_id": pid, "error_tr": msg})
                return
            self._store_google_report(pid, prop, result)
            self._site_error("google", prop, None)
            read.append(pid)

        requester = self._requester()
        try:
            learned = requester.read_reports(props, accounts, on_result,
                                             stop=lambda: bool(ctx and ctx.cancelled()))
        except NotLoggedIn as exc:
            raise IndexingError(f"{exc}. İndeksleme → Bağlantılar → 'Chrome'u aç' ile Google'a bir kez giriş "
                                "yapın.") from exc
        for site, acc in learned.items():
            with self.db.tx() as c:
                c.execute("INSERT INTO engine_sites(engine, site, account_no, last_sync_at) VALUES ('google', ?, ?, ?)"
                          " ON CONFLICT(engine, site) DO UPDATE SET account_no=excluded.account_no",
                          (site, acc, now_iso()))
        # Faz 35: özet okunduktan sonra, ayarlıysa her nedenin ayrıntısı (ilk tespit, doğrulama durumu, örnek
        # adresler) da okunur. Özet okuması başarısız olan mülkler burada atlanır. Google'ın raporu günde en
        # fazla bir kez güncellendiği için aynı Türkiye takvim gününde zaten tam okunmuş (item_key bulunmuş,
        # doğrulama "başladı" durumunda olmayan) nedenler Chrome'a hiç gidilmeden atlanır (2026-10-20: "çok
        # yavaş" şikâyeti — her tetiklemede onlarca neden yeniden okunuyordu). "Başladı" durumundaki doğrulamalar
        # sonuçlanıp sonuçlanmadığını görmek için her zaman yeniden okunur.
        if self._setting("indexing.google_report_details") and read:
            examples_max = int(self._setting("indexing.reason_examples_max") or 1000)
            today_tr = tr_now().date().isoformat()
            project_names = {p["id"]: p["name"] for p in projects}
            targets: list[tuple[int, str, dict[str, Any]]] = []
            for pid in read:
                prop = next((p for p, v in prop_to_pid.items() if v == pid), None)
                if not prop:
                    continue
                reasons_rows = self.db.query(
                    "SELECT id, reason_key, reason_tr, item_key, updated_at, validation_state"
                    " FROM gsc_index_reasons WHERE project_id=? AND in_report=1", (pid,))
                targets.extend((pid, prop, dict(row)) for row in reasons_rows)
            total = len(targets)
            # Tüm nedenler tek Chrome oturumunda okunur (bkz. ChromeRequester.read_reasons).
            items: list[tuple[Any, str, str, str | None, int]] = []
            for i, (pid, prop, row) in enumerate(targets, start=1):
                fresh_today = bool(
                    row["item_key"] and row["validation_state"] != "basladi" and row["updated_at"]
                    and parse_iso(row["updated_at"]).astimezone(TR_TZ).date().isoformat() == today_tr)
                if fresh_today:
                    if ctx:
                        label = f"{project_names.get(pid, '?')}: {row['reason_tr']}"
                        ctx.progress(i / max(1, total),
                                     f"{i}/{total} neden ayrıntısı — {label} (bugün okundu, atlandı)")
                    continue
                items.append(((i, pid, prop, row), prop, row["reason_tr"], row["item_key"],
                              learned.get(prop, accounts.get(prop, 0))))

            def on_detail(key: Any, detail: dict[str, Any]) -> None:
                i, pid, prop, row = key
                if ctx:
                    ctx.progress(i / max(1, total),
                                 f"{i}/{total} neden ayrıntısı — {project_names.get(pid, '?')}: {row['reason_tr']}")
                if detail.get("hata"):
                    log.warning("GSC neden ayrıntısı okunamadı (%s/%s): %s", prop, row["reason_key"],
                               detail["hata"])
                    return
                self.svc.gsc_reasons.store_reason_detail(row["id"], detail)

            try:
                requester.read_reasons(items, examples_max, on_detail, stop=lambda: bool(ctx and ctx.cancelled()))
            except NotLoggedIn:
                raise
            except ChromeError as exc:
                log.warning("GSC neden ayrıntıları okunurken Chrome bağlantısı koptu: %s", exc)
        return {"read": read, "errors": errors}

    def _store_google_report(self, project_id: int, property_: str, result: dict[str, Any]) -> None:
        rdate = chrome_report_date(result.get("guncelleme"))
        today = rdate or utcnow().date().isoformat()
        reasons = [{"reason": x.get("neden"), "source": x.get("kaynak"), "count": x.get("adet")}
                   for x in result.get("nedenler") or []]
        self.svc.gsc_reasons.store(project_id, property_, {**result, "report_date": rdate})
        prev = self.db.one(
            "SELECT in_index, json_extract(extra_json, '$.report_date') AS report_date FROM engine_index_stats"
            " WHERE project_id=? AND engine='google' AND json_extract(extra_json, '$.source')='pcc'"
            " ORDER BY date DESC LIMIT 1", (project_id,))
        rows: list[tuple[str, Any, Any, dict[str, Any]]] = [
            (h["tarih"], h.get("indekste"), h.get("disinda"), {"source": "pcc"})
            for h in result.get("gecmis") or [] if h.get("tarih") != today
        ]
        rows.append((today, result.get("indekste"), result.get("disinda"),
                     {"source": "pcc", "reasons": reasons, "report_date": rdate, "read_at": now_iso()}))
        self._store_stats(project_id, "google", rows)
        value = result.get("indekste")
        if prev is None or prev["in_index"] is None or value is None or prev["report_date"] == rdate:
            return
        diff = int(value) - int(prev["in_index"])
        if diff == 0:
            return
        name = self.svc.projects.get(project_id)["name"]
        kind, verb = ("gsc.index_added", "dizine eklendi") if diff > 0 else ("gsc.index_dropped", "dizinden çıktı")
        self.svc.notifications.create(
            kind, f"{name}: Search Console raporunda Google'da {tr_int(abs(diff))} sayfa {verb}",
            severity="success" if diff > 0 else "warning", project_id=project_id, entity_type="engine",
            entity_id="google", dedupe_key=f"gsc.report:{project_id}:{rdate or today}", dedupe_hours=20)

    def sync_bing(self, project_ids: list[int] | None = None, ctx: JobContext | None = None) -> dict[str, Any]:
        keys = self._bing_keys()
        out: dict[str, Any] = {"sites": 0, "projects": 0, "errors": []}
        if not keys:
            return {**out, "skipped": "Bing anahtarı yok"}
        for label, key in keys.items():
            try:
                with self._bing(key) as b:
                    for s in b.user_sites():
                        if s.get("IsVerified") and s.get("Url"):
                            exists = self.db.one("SELECT credential_label FROM engine_sites WHERE engine='bing' AND"
                                                 " site=?", (s["Url"],))
                            # Aynı site iki hesapta görünebilir: ilk bulunan anahtar korunur.
                            keep = exists and exists["credential_label"] in keys
                            self._upsert_site("bing", s["Url"], self._project_for_host(urlsplit(s["Url"]).hostname
                                                                                      or ""),
                                              label=None if keep else label)
                            out["sites"] += 1
            except BingError as exc:
                out["errors"].append({"key": label, "error_tr": f"Bing: {exc}"})
        wanted = {r["id"] for r in self._projects(project_ids)}
        primary = self.primary_sites("bing")
        for row in self.db.query("SELECT site, project_id, credential_label FROM engine_sites WHERE engine='bing'"
                                 " AND project_id IS NOT NULL ORDER BY site"):
            if row["project_id"] not in wanted or row["credential_label"] not in keys:
                continue
            site, pid = row["site"], row["project_id"]
            # Faz 29: projenin sitemap/dizin kaydı yalnız asıl siteden yazılır (www'lu/www'suz iki site sırayla
            # birbirinin kaydını silmesin); diğer sitelerin yalnız kotası ve trafiği okunur.
            is_primary = primary.get(pid) == site
            try:
                with self._bing(keys[row["credential_label"]]) as b:
                    feeds = b.feeds(site) if is_primary else []
                    stats = b.crawl_stats(site) if is_primary else []
                    daily, _monthly = b.quota(site)
                    # Faz 29: günlük tıklama/gösterim (Trafik sayfasındaki Bing performansı). Ayrı denenir:
                    # trafik okunamazsa sitemap/dizin eşitlemesi yine kaydedilir.
                    try:
                        self.store_traffic(pid, "bing", site, b.traffic(site))
                    except BingError as exc:
                        out["errors"].append({"project_id": pid, "error_tr": f"Bing trafiği: {exc}"})
                if is_primary:
                    rows = []
                    for f in feeds:
                        st = str(f.get("Status") or "").lower()
                        rows.append({"path": f.get("Url"), "type": f.get("Type"), "last_submitted": iso_date(
                            f.get("Submitted")), "last_downloaded": iso_date(f.get("LastCrawled")),
                            "pending": st in ("pending", "processing", "submitted"),
                            "errors": int("error" in st or "fail" in st), "url_count": int(f.get("UrlCount") or 0)})
                    self.store_engine_sitemaps(pid, "bing", rows)
                    self._store_stats(pid, "bing", [
                        (r["date"], r.get("InIndex"), None,
                         {"crawled": r.get("CrawledPages"), "crawl_errors": r.get("CrawlErrors"),
                          "blocked_by_robots": r.get("BlockedByRobotsTxt"), "code_4xx": r.get("Code4xx"),
                          "code_5xx": r.get("Code5xx"), "inlinks": r.get("InLinks")}) for r in stats[-120:]])
                with self.db.tx() as c:
                    c.execute("UPDATE engine_sites SET daily_quota=?, quota_checked_at=?, last_error=NULL,"
                              " last_sync_at=? WHERE engine='bing' AND site=?", (daily, now_iso(), now_iso(), site))
                out["projects"] += 1
            except BingError as exc:
                out["errors"].append({"project_id": pid, "error_tr": f"Bing: {exc}"})
                self._site_error("bing", site, f"Bing: {exc}")
            if ctx:
                ctx.check_cancel()
        return out

    def refresh_bing_traffic(self) -> dict[str, Any]:
        """Faz 29 — saatlik hafif kontrol (gsc.refresh): yalnız asıl Bing sitelerinin günlük trafiği okunur; yeni
        günün gelip gelmediği buradan anlaşılır. Sitemap/dizin/kota günlük tam eşitlemede kalır."""
        keys = self._bing_keys()
        out: dict[str, Any] = {"sites": 0, "errors": []}
        if not keys:
            return {**out, "skipped": "Bing anahtarı yok"}
        active = {r["id"] for r in self._projects()}
        labels = {r["site"]: r["credential_label"] for r in self.db.query(
            "SELECT site, credential_label FROM engine_sites WHERE engine='bing'")}
        for pid, site in self.primary_sites("bing").items():
            if pid not in active or labels.get(site) not in keys:
                continue
            try:
                with self._bing(keys[labels[site]]) as b:
                    self.store_traffic(pid, "bing", site, b.traffic(site))
                out["sites"] += 1
            except BingError as exc:
                out["errors"].append({"project_id": pid, "error_tr": f"Bing trafiği: {exc}"})
        return out

    def sync_yandex(self, project_ids: list[int] | None = None, ctx: JobContext | None = None) -> dict[str, Any]:
        out: dict[str, Any] = {"sites": 0, "projects": 0, "errors": []}
        if self.yandex_meta() is None:
            return {**out, "skipped": "Yandex belirteci yok"}
        wanted = {r["id"] for r in self._projects(project_ids)}
        today = utcnow().date().isoformat()
        try:
            with self._yandex() as y:
                for h in y.hosts():
                    if h.get("verified") and h.get("host_id"):
                        self._upsert_site("yandex", h["host_id"], self._project_for_host(host_name(h["host_id"])))
                        out["sites"] += 1
                for row in self.db.query("SELECT site, project_id FROM engine_sites WHERE engine='yandex' AND"
                                         " project_id IS NOT NULL"):
                    if row["project_id"] not in wanted:
                        continue
                    host, pid = row["site"], row["project_id"]
                    try:
                        sm = y.sitemaps(host)
                        summary = y.summary(host)
                        daily, remainder = y.recrawl_quota(host)
                        self.store_engine_sitemaps(pid, "yandex", [
                            {"path": s.get("sitemap_url"), "type": s.get("sitemap_type"),
                             "last_downloaded": s.get("last_access_date"), "errors": int(s.get("errors_count") or 0),
                             "url_count": int(s.get("urls_count") or 0)} for s in sm])
                        self._store_stats(pid, "yandex", [(today, summary.get("searchable_pages_count"),
                                                           summary.get("excluded_pages_count"),
                                                           {"sqi": summary.get("sqi"), "daily_quota": daily})])
                        with self.db.tx() as c:
                            c.execute("UPDATE engine_sites SET daily_quota=?, quota_checked_at=?, last_error=NULL,"
                                      " last_sync_at=? WHERE engine='yandex' AND site=?",
                                      (remainder, now_iso(), now_iso(), host))
                        out["projects"] += 1
                    except YandexError as exc:
                        out["errors"].append({"project_id": pid, "error_tr": f"Yandex: {exc}"})
                        self._site_error("yandex", host, f"Yandex: {exc}")
                    if ctx:
                        ctx.check_cancel()
        except YandexError as exc:
            out["errors"].append({"error_tr": f"Yandex: {exc}"})
        return out

    def sync_engines(self, project_ids: list[int] | None = None, engines: list[str] | None = None,
                     ctx: JobContext | None = None) -> dict[str, Any]:
        engines = engines or list(model.ENGINES)
        out: dict[str, Any] = {}
        if "google" in engines:
            if self.google.connected():
                try:
                    out["google"] = self.sync_google(project_ids, ctx)
                except IndexingError as exc:
                    out["google"] = {"errors": [{"error_tr": str(exc)}]}
            else:
                out["google"] = {"skipped": "Google hesabı bağlı değil"}
            if ctx:
                ctx.progress(0.33, "Google eşitlendi", force=True)
        if "bing" in engines:
            out["bing"] = self.sync_bing(project_ids, ctx)
            if ctx:
                ctx.progress(0.66, "Bing eşitlendi", force=True)
        if "yandex" in engines:
            out["yandex"] = self.sync_yandex(project_ids, ctx)
        if ctx:
            for engine, res in out.items():
                ctx.log(model.engine_sync_line(engine, res), "warning" if res.get("errors") else "info")
                for err in res.get("errors") or []:
                    ctx.log(f"{model.ENGINE_TR.get(engine, engine)}: {err.get('error_tr') or err}", "warning")
        self.svc.audit.record("indexing.engine_sync", "Arama motoru eşitlemesi", details={
            k: {kk: vv for kk, vv in v.items() if kk != "errors"} | {"errors": len(v.get("errors", []))}
            for k, v in out.items()})
        return out

    # ==== URL Denetimi =======================================================================================
    def sync_legacy_inspections(self, project_id: int) -> int:
        """gsc-panel'in URL Denetimi sonuçlarını (kopyadan) `url_inspection_latest`e taşır. PCC'nin kendi
        sonucu daha yeniyse korunur; gsc-panel'in istek tarihi ve 'yeni' işareti her durumda güncellenir."""
        prop = self._property(project_id)
        if not prop:
            return 0
        ours = self._host_filter(project_id, str(prop))
        rows = []
        for r in self.svc.legacy.inspection_rows(str(prop)):
            raw = str(r.get("url") or "")
            if not raw or "#" in raw:
                continue
            if not ours((urlsplit(raw).hostname or "").lower()):
                continue
            url = normalize(raw)
            active = r.get("aktif") in (1, None)
            rows.append((project_id, url, str(prop), _legacy_time(r.get("son_denetim")), r.get("karar"),
                         r.get("kapsam"), r.get("indeksleme"), r.get("robots"), r.get("getirme"),
                         r.get("son_tarama"), r.get("google_canonical"), r.get("kullanici_canonical"),
                         _legacy_time(r.get("istek_tarihi")), 1 if r.get("yeni") else 0,
                         1 if (r.get("kaynak") == "sitemap" and active) else 0, 1 if active else 0,
                         _legacy_time(r.get("indeks_tarihi")), _legacy_time(r.get("dusus_tarihi"))))
        if not rows:
            return 0
        with self.db.tx() as c:
            # Faz 29: etkinlik (adres hâlâ gsc-panel listesinde mi) ve dizine giriş/çıkış anları da taşınır;
            # giriş/çıkış anında iki kaynaktan hangisi daha yeniyse o kalır.
            c.executemany(
                "INSERT INTO url_inspection_latest(project_id, url, property, source, inspected_at, verdict,"  # noqa: S608
                " coverage_state, indexing_state, robots_state, page_fetch_state, last_crawl_time, google_canonical,"
                " user_canonical, legacy_requested_at, legacy_new, legacy_in_sitemap, legacy_active, indexed_at,"
                " dropped_at) VALUES (?, ?, ?, 'gsc-panel', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(project_id, url) DO UPDATE SET"
                " legacy_requested_at=excluded.legacy_requested_at, legacy_new=excluded.legacy_new,"
                " legacy_in_sitemap=excluded.legacy_in_sitemap, legacy_active=excluded.legacy_active,"
                " indexed_at=nullif(max(coalesce(url_inspection_latest.indexed_at, ''),"
                "  coalesce(excluded.indexed_at, '')), ''),"
                " dropped_at=nullif(max(coalesce(url_inspection_latest.dropped_at, ''),"
                "  coalesce(excluded.dropped_at, '')), ''),"
                " source=CASE WHEN url_inspection_latest.source='pcc' AND coalesce(url_inspection_latest.inspected_at,"
                "  '') >= coalesce(excluded.inspected_at, '') THEN 'pcc' ELSE 'gsc-panel' END,"
                " inspected_at=CASE WHEN url_inspection_latest.source='pcc' AND"
                "  coalesce(url_inspection_latest.inspected_at, '') >= coalesce(excluded.inspected_at, '')"
                "  THEN url_inspection_latest.inspected_at ELSE excluded.inspected_at END,"
                + ",".join(
                    f" {f}=CASE WHEN url_inspection_latest.source='pcc' AND"
                    f" coalesce(url_inspection_latest.inspected_at, '') >= coalesce(excluded.inspected_at, '')"
                    f" THEN url_inspection_latest.{f} ELSE excluded.{f} END"
                    for f in _INSPECTION_FIELDS), rows)
        return len(rows)

    def _host_filter(self, project_id: int, prop: str) -> Callable[[str], bool]:
        """gsc-panel URL'sinin bu projeye ait olup olmadığı. Faz 30: projenin alan adlarının www'li/www'siz hâli de
        kabul edilir; alan adı mülkünde (`sc-domain:`) başka bir projenin alan adı olmayan alt alan adları da (ör.
        www5.) — aramadan bulunan bu adresler önceden aktarılmadan kalıyordu."""
        hosts = self._hosts(project_id)
        bare = {_bare(h) for h in hosts}
        domain = prop.removeprefix("sc-domain:").lower() if prop.startswith("sc-domain:") else None
        owner: dict[str, bool] = {}

        def ours(host: str) -> bool:
            if not hosts or host in hosts or _bare(host) in bare:
                return True
            if not domain or not (host == domain or host.endswith("." + domain)):
                return False
            if host not in owner:
                other = self._project_for_host(host)
                owner[host] = other is None or other == project_id
            return owner[host]
        return ours

    def store_inspection(self, project_id: int, prop: str, url: str, result: dict[str, Any]) -> dict[str, Any]:
        f = inspection_fields(result)
        now = now_iso()
        with self.db.tx() as c:
            prev = c.execute("SELECT " + ", ".join(_INSPECTION_FIELDS) + " FROM url_inspections WHERE project_id=?"  # noqa: S608
                             " AND url=? ORDER BY id DESC LIMIT 1", (project_id, url)).fetchone()
            if prev is None or any(prev[k] != f[k] for k in _INSPECTION_FIELDS):
                c.execute("INSERT INTO url_inspections(project_id, property, url, inspected_at, "  # noqa: S608
                          + ", ".join(_INSPECTION_FIELDS) + ", raw_json) VALUES (?, ?, ?, ?, "
                          + ", ".join("?" * len(_INSPECTION_FIELDS)) + ", ?)",
                          (project_id, prop, url, now, *(f[k] for k in _INSPECTION_FIELDS),
                           json.dumps(_isr(result), ensure_ascii=False)[:20000]))
            # Faz 29: karar PASS'e geçtiyse dizine giriş, PASS'ten çıktıysa dizinden çıkış anı (gsc-panel'in
            # indeks_tarihi/dusus_tarihi karşılığı). İlk denetim bir geçiş sayılmaz (önceki durum bilinmiyor).
            old = c.execute("SELECT verdict FROM url_inspection_latest WHERE project_id=? AND url=?",
                            (project_id, url)).fetchone()
            was = old["verdict"] if old else None
            indexed_at = now if (old is not None and was is not None and was != "PASS"
                                 and f["verdict"] == "PASS") else None
            dropped_at = now if (was == "PASS" and f["verdict"] not in (None, "PASS")) else None
            c.execute("INSERT INTO url_inspection_latest(project_id, url, property, source, inspected_at, "  # noqa: S608
                      + ", ".join(_INSPECTION_FIELDS) + ") VALUES (?, ?, ?, 'pcc', ?, "
                      + ", ".join("?" * len(_INSPECTION_FIELDS)) + ") ON CONFLICT(project_id, url) DO UPDATE SET"
                      " source='pcc', property=excluded.property, inspected_at=excluded.inspected_at, "
                      + ", ".join(f"{k}=excluded.{k}" for k in _INSPECTION_FIELDS),
                      (project_id, url, prop, now, *(f[k] for k in _INSPECTION_FIELDS)))
            if indexed_at or dropped_at:
                c.execute("UPDATE url_inspection_latest SET indexed_at=coalesce(?, indexed_at),"
                          " dropped_at=coalesce(?, dropped_at) WHERE project_id=? AND url=?",
                          (indexed_at, dropped_at, project_id, url))
        return {"url": url, "inspected_at": now, **f, "indexed_now": bool(indexed_at), "dropped_now": bool(dropped_at)}

    def _has_pcc_sitemap(self, project_id: int) -> bool:
        return self.db.scalar("SELECT 1 FROM pages WHERE project_id=? AND in_sitemap=1 LIMIT 1", (project_id,)) \
            is not None

    def inspection_targets(self, project_id: int, limit: int) -> list[str]:
        """Denetlenecek sitemap adresleri: hiç denetlenmemiş → dizinde olmayan → en eski (yenileme süresini aşmış)."""
        stale = _days_ago(int(self._setting("indexing.inspect_refresh_days")))
        if self._has_pcc_sitemap(project_id):
            rows = self.db.query(
                "SELECT p.url FROM pages p LEFT JOIN url_inspection_latest l ON l.project_id=p.project_id AND"
                " l.url=p.url WHERE p.project_id=? AND p.in_sitemap=1 AND p.state IN ('ok', 'new')"
                " AND (l.inspected_at IS NULL OR l.inspected_at < ?)"
                " ORDER BY l.inspected_at IS NOT NULL, coalesce(l.verdict, '')='PASS', l.inspected_at, p.first_seen_at"
                " DESC LIMIT ?", (project_id, stale, limit))
        else:
            rows = self.db.query(
                "SELECT url FROM url_inspection_latest WHERE project_id=? AND legacy_in_sitemap=1"
                " AND (inspected_at IS NULL OR inspected_at < ?)"
                " ORDER BY inspected_at IS NOT NULL, coalesce(verdict, '')='PASS', inspected_at LIMIT ?",
                (project_id, stale, limit))
        return [r["url"] for r in rows]

    def inspect_urls(self, project_id: int, urls: list[str] | None = None, *, limit: int = 200,
                     ctx: JobContext | None = None) -> dict[str, Any]:
        prop = self._require_property(project_id)
        if not self.google.connected():
            raise IndexingError("Google hesabı bağlı değil; URL Denetimi yapılamaz")
        client = self.gsc_client()
        self.sync_legacy_inspections(project_id)
        if urls:
            hosts = self._hosts(project_id)
            targets = [normalize(u) for u in urls if (urlsplit(u).hostname or "").lower() in hosts]
            if not targets:
                raise IndexingError("Adresler bu projenin alan adlarına ait değil")
        else:
            targets = self.inspection_targets(project_id, max(1, min(limit, 2000)))
        stats = {"requested": len(targets), "inspected": 0, "indexed": 0, "not_indexed": 0, "errors": 0,
                 "stopped_tr": None}
        stop = threading.Event()
        lock = threading.Lock()
        added: list[str] = []      # bu turda dizine giren / dizinden çıkan adresler (Faz 29 bildirimleri)
        dropped: list[str] = []

        def one(url: str) -> None:
            if stop.is_set() or (ctx is not None and ctx.cancelled()):
                stop.set()
                return
            for _ in range(15):    # dakikalık sınırda biraz bekleyip dene (en çok ~75 sn)
                try:
                    gsc_quota.reserve(self.db, prop)
                    break
                except gsc_quota.QuotaExceeded as exc:
                    if "Günlük" in str(exc):
                        with lock:
                            stats["stopped_tr"] = str(exc)
                        stop.set()
                        return
                    stop.wait(5)
            else:
                stop.set()
                return
            try:
                result = client.inspect_url(prop, url)
            except (GscQuotaError, GscAuthError) as exc:
                with lock:
                    stats["stopped_tr"] = str(exc)
                    stats["errors"] += 1
                stop.set()
                return
            except GscError as exc:
                log.info("URL Denetimi hatası %s: %s", url, exc)
                with lock:
                    stats["errors"] += 1
                return
            row = self.store_inspection(project_id, prop, url, result)
            with lock:
                stats["inspected"] += 1
                stats["indexed" if row["verdict"] == "PASS" else "not_indexed"] += 1
                if row.get("indexed_now"):
                    added.append(url)
                if row.get("dropped_now"):
                    dropped.append(url)
                done = stats["inspected"] + stats["errors"]
            if ctx is not None:
                ctx.progress(done / max(1, len(targets)), f"URL Denetimi {done}/{len(targets)}")

        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="gsc-inspect") as pool:
            list(pool.map(one, targets))
        stats["newly_indexed"], stats["dropped"] = len(added), len(dropped)
        self._notify_index_changes(project_id, sorted(added), sorted(dropped))
        self.svc.audit.record("gsc.inspect", f"URL Denetimi: {stats['inspected']}/{len(targets)} adres",
                              entity_type="project", entity_id=project_id, project_id=project_id,
                              details=stats)
        return {"project_id": project_id, "property": prop, **stats}

    def _notify_index_changes(self, project_id: int, added: list[str], dropped: list[str]) -> None:
        """Faz 29 — gsc-panel'in "Google'da N sayfa dizine eklendi / dizinden çıktı" olaylarının karşılığı: bir
        denetim turunda karar değiştiren adresler için proje başına en çok iki bildirim (yollarıyla)."""
        if not added and not dropped:
            return
        name = self.svc.projects.get(project_id)["name"]

        def paths(urls: list[str]) -> str:
            short = ["/" + (u.split("://", 1)[-1].split("/", 1)[1] if "/" in u.split("://", 1)[-1] else "")
                     for u in urls[:3]]
            return ", ".join(short) + (f" +{tr_int(len(urls) - 3)}" if len(urls) > 3 else "")

        if added:
            self.svc.notifications.create(
                "gsc.index_added", f"{name}: Google'da {tr_int(len(added))} sayfa dizine eklendi",
                severity="success", body_tr=paths(added), project_id=project_id, entity_type="engine",
                entity_id="google")
        if dropped:
            self.svc.notifications.create(
                "gsc.index_dropped", f"{name}: Google'da {tr_int(len(dropped))} sayfa dizinden çıktı",
                severity="warning", body_tr=paths(dropped), project_id=project_id, entity_type="engine",
                entity_id="google")

    def inspection_summary(self, project_id: int) -> dict[str, Any]:
        rows = self.db.query(
            "SELECT coalesce(verdict, 'BİLİNMİYOR') AS verdict, coalesce(coverage_state, '') AS coverage, source,"
            " count(*) AS n FROM url_inspection_latest WHERE project_id=? GROUP BY 1, 2, 3 ORDER BY n DESC",
            (project_id,))
        total = sum(r["n"] for r in rows)
        indexed = sum(r["n"] for r in rows if r["verdict"] == "PASS")
        sitemap_total = int(self.db.scalar("SELECT count(*) FROM pages WHERE project_id=? AND in_sitemap=1",
                                           (project_id,)) or 0)
        never = int(self.db.scalar(
            "SELECT count(*) FROM pages p LEFT JOIN url_inspection_latest l ON l.project_id=p.project_id AND"
            " l.url=p.url WHERE p.project_id=? AND p.in_sitemap=1 AND l.inspected_at IS NULL", (project_id,)) or 0)
        from pcc.gsc.panel import sitemap_page_counts  # dizin sayısı tanımı tek yerde (Faz 55)

        inspected = int(self.db.scalar("SELECT count(*) FROM url_inspection_latest WHERE project_id=? AND"
                                       " inspected_at IS NOT NULL", (project_id,)) or 0)
        # Kapsam (Faz 55): `total`/`indexed`/`not_indexed` tüm denetim kayıtlarıdır (eski/etkin olmayan adresler ve
        # henüz denetlenmeyenler dahil; `not_indexed` = total - indexed). Resmî sayı `sitemap`'tir.
        return {"total": total, "indexed": indexed, "not_indexed": total - indexed, "inspected": inspected,
                "sitemap": sitemap_page_counts(self.db).get(project_id), "sitemap_pages": sitemap_total,
                "sitemap_never_inspected": never, "breakdown": rows[:30],
                "last_inspected_at": self.db.scalar("SELECT max(inspected_at) FROM url_inspection_latest WHERE"
                                                    " project_id=? AND source='pcc'", (project_id,))}

    def list_inspections(self, project_id: int, *, verdict: str | None = None, q: str | None = None,
                         limit: int = 200) -> list[dict[str, Any]]:
        where, params = ["project_id=?"], [project_id]
        if verdict == "PASS":
            where.append("verdict='PASS'")
        elif verdict == "NOT_PASS":
            where.append("coalesce(verdict, '')<>'PASS'")
        if q:
            where.append("url LIKE ?")
            params.append(f"%{q}%")
        return self.db.query(
            f"SELECT * FROM url_inspection_latest WHERE {' AND '.join(where)}"  # noqa: S608
            " ORDER BY inspected_at DESC LIMIT ?", (*params, max(1, min(limit, 1000))))

    # ==== proje özeti ===========================================================================================
    def project_overview(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        prop = self._property(project_id)
        if prop:
            self.sync_legacy_inspections(project_id)
        own = self.db.query("SELECT id, url, kind, status, url_count, fetched_at, source FROM sitemaps WHERE"
                            " project_id=? ORDER BY parent_id IS NOT NULL, url", (project_id,))
        engine_sm = self.db.query("SELECT * FROM engine_sitemaps WHERE project_id=? ORDER BY engine, path",
                                  (project_id,))
        stats = {}
        for engine in model.ENGINES:
            row = self.db.one("SELECT * FROM engine_index_stats WHERE project_id=? AND engine=? ORDER BY date DESC"
                              " LIMIT 1", (project_id, engine))
            if row:
                row["extra"] = json.loads(row.pop("extra_json"))
            stats[engine] = row
        sites = self.db.query("SELECT engine, site, daily_quota, quota_checked_at, last_sync_at, last_error FROM"
                              " engine_sites WHERE project_id=? ORDER BY engine", (project_id,))
        return {"project_id": project_id, "property": prop, "own_sitemaps": own, "engine_sitemaps": engine_sm,
                "engine_stats": stats, "engine_sites": sites,
                "inspection": self.inspection_summary(project_id) if prop else None}

    # ==== gönderim partileri ===================================================================================
    def _open_batch_urls(self, engine: str) -> set[str]:
        return {r["url"] for r in self.db.query(
            "SELECT i.url FROM index_batch_items i JOIN index_batches b ON b.id=i.batch_id WHERE b.engine=? AND"
            " b.status IN ('pending_approval', 'approved', 'running')", (engine,))}

    def _recent_requests(self, engine: str, since: str) -> set[str]:
        return {r["url"] for r in self.db.query(
            "SELECT i.url FROM index_batch_items i JOIN index_batches b ON b.id=i.batch_id WHERE b.engine=? AND"
            " i.result IN ('gonderildi', 'reddedildi', 'kuyrukta') AND i.at >= ?", (engine, since))}

    def google_candidates(self, project_id: int, limit: int) -> list[dict[str, Any]]:
        days = int(self._setting("indexing.rerequest_days"))
        since = _days_ago(days)
        new_since = _days_ago(14)
        cov = " OR ".join("l.coverage_state LIKE ?" for _ in model.COVERAGE_PATTERNS)
        low = " OR ".join("l.url LIKE ?" for _ in model.LOW_PRIORITY_PATHS)
        # Google'ın eski 404/noindex/5xx kaydı duran ama artık açık olan sayfa: Google kendiliğinden geç döner.
        rec = " OR ".join("l.coverage_state LIKE ?" for _ in model.RECOVERED_PATTERNS)
        recovered = (f"coalesce(({rec}) AND p.in_sitemap=1 AND p.state='ok' AND p.last_status IN (200, 304)"
                     " AND substr(p.last_checked_at, 1, 19) > substr(l.last_crawl_time, 1, 19), 0)")
        if self._has_pcc_sitemap(project_id):
            sm = f"p.in_sitemap=1 AND p.state NOT IN ({','.join('?' * len(_BAD_STATES))})"
            sm_params: tuple[Any, ...] = _BAD_STATES
        else:
            sm = (f"l.legacy_in_sitemap=1 AND (p.id IS NULL OR p.state NOT IN ({','.join('?' * len(_BAD_STATES))}))")
            sm_params = _BAD_STATES
        rows = self.db.query(
            "SELECT l.project_id, l.property, l.url, l.verdict, l.coverage_state, l.inspected_at, l.source,"  # noqa: S608
            f" {recovered} AS recovered, s.fields_json,"
            " l.legacy_requested_at, (l.legacy_new=1 OR coalesce(p.first_seen_at, '') >= ?) AS is_new,"
            " (SELECT max(i.at) FROM index_batch_items i JOIN index_batches b ON b.id=i.batch_id WHERE"
            "  b.engine='google' AND i.url=l.url AND i.result IN ('gonderildi', 'reddedildi')) AS pcc_requested_at"
            " FROM url_inspection_latest l LEFT JOIN pages p ON p.project_id=l.project_id AND p.url=l.url"
            " LEFT JOIN page_snapshots s ON s.id=p.current_snapshot_id"
            " WHERE l.project_id=? AND l.inspected_at IS NOT NULL AND coalesce(l.verdict, '')<>'PASS'"
            f" AND ((({cov}) AND coalesce(l.indexing_state, '') NOT LIKE 'BLOCKED%') OR {recovered})"
            " AND coalesce(l.robots_state, '')<>'DISALLOWED'"
            f" AND {sm}"
            " AND (l.legacy_requested_at IS NULL OR l.legacy_requested_at < ?)"
            f" ORDER BY recovered DESC, is_new DESC, (l.legacy_requested_at IS NOT NULL) , ({low}),"
            " coalesce(p.first_seen_at, '') DESC, l.url LIMIT ?",
            (*model.RECOVERED_PATTERNS, new_since, project_id, *model.COVERAGE_PATTERNS, *model.RECOVERED_PATTERNS,
             *sm_params, since, *model.LOW_PRIORITY_PATHS, limit * 3 + 50))
        # Faz 63: son günlerde "hata" veren adres (Search Console sonucu gelmedi vb.) bir süre sıraya girmez —
        # yoksa aynı birkaç adres her partinin başında üç ardışık hatayla gönderimi durduruyordu (4–5 Kasım 2026).
        failed = {r["url"] for r in self.db.query(
            "SELECT i.url FROM index_batch_items i JOIN index_batches b ON b.id=i.batch_id WHERE b.engine='google'"
            " AND i.result='hata' AND i.at >= ?", (_days_ago(model.GOOGLE_ERROR_COOLDOWN_DAYS),))}
        recent = self._recent_requests("google", since) | self._open_batch_urls("google") | failed
        out = []
        for r in rows:
            fields = json.loads(r.pop("fields_json") or "{}")
            if r.pop("recovered") and (not fields or is_noindex(fields.get("robots"))
                                       or is_noindex(fields.get("x_robots"))):
                continue
            if r["url"] in recent or (r["pcc_requested_at"] and r["pcc_requested_at"] >= since):
                continue
            out.append(r)
            if len(out) >= limit:
                break
        return out

    def _sitemap_urls(self, project_id: int) -> list[dict[str, Any]]:
        if self._has_pcc_sitemap(project_id):
            return self.db.query("SELECT url, first_seen_at FROM pages WHERE project_id=? AND in_sitemap=1 AND state IN"
                                 " ('ok', 'new') ORDER BY first_seen_at DESC, url", (project_id,))
        return self.db.query("SELECT url, NULL AS first_seen_at FROM url_inspection_latest WHERE project_id=? AND"
                             " legacy_in_sitemap=1 ORDER BY legacy_new DESC, url", (project_id,))

    def engine_candidates(self, engine: str, project_id: int,
                          limit: int) -> tuple[str, list[dict[str, Any]], str | None]:
        """Bing/Yandex adayları: sitemap adresleri, yakında gönderilmemiş (PCC + gsc-panel), aramada olmayan."""
        primary = self.primary_sites(engine).get(project_id)
        site_row = self.db.one("SELECT site, credential_label FROM engine_sites WHERE engine=? AND site=?",
                               (engine, primary)) if primary else None
        if site_row is None:
            raise IndexingError(f"{model.ENGINE_TR[engine]}: bu proje için doğrulanmış site bulunamadı (önce eşitle)")
        site = site_row["site"]
        days = int(self._setting("indexing.rerequest_days"))
        since = _days_ago(days)
        skip = self._recent_requests(engine, since) | self._open_batch_urls(engine)
        for r in self.svc.legacy.engine_requests(engine):
            t = _legacy_time(r.get("istek_tarihi"))
            if r.get("aramada") or (t and t >= since):
                skip.add(normalize(str(r["url"])))
        warning = None
        if engine == "bing" and site_row["credential_label"]:
            try:
                with self._bing(self.svc.credentials.get_secret(site_row["credential_label"])) as b:
                    for s in b.page_stats(site):
                        if (s.get("Impressions") or 0) > 0 and s.get("Query"):
                            skip.add(normalize(str(s["Query"])))
            except BingError as exc:
                warning = f"Bing aramadaki sayfalar okunamadı: {exc}"
        out = []
        for r in self._sitemap_urls(project_id):
            if r["url"] in skip:
                continue
            out.append({"url": r["url"], "project_id": project_id, "site": site, "reason_tr": "Sitemap adresi"})
            if len(out) >= limit:
                break
        return site, out, warning

    def prepare_batch(self, engine: str, *, project_ids: list[int] | None = None, limit: int | None = None,
                      actor: str = "kullanici") -> dict[str, Any]:
        if engine not in model.ENGINES:
            raise IndexingError("Geçersiz arama motoru")
        warnings: list[str] = []
        if engine == "google":
            if self.requester is None:
                self.require_chrome_automation()
            self.refresh_legacy_if_stale()
            q = self.google_quota()
            target = q["remaining"]
            want = int(limit) if limit else target + model.SPARE_CANDIDATES
            want = max(1, min(want, 200))
            if target <= 0:
                warnings.append("Bugünkü Google hakkı dolu; parti hazırlanır ama onaylanınca"
                                " gönderim yapılmaz")
            projects = [p for p in self._projects(project_ids) if self._property(p["id"])]
            if not projects:
                raise IndexingError("Search Console mülkü bağlı proje yok")
            queues: dict[int, list[dict[str, Any]]] = {}
            for p in projects:
                self.sync_legacy_inspections(p["id"])
                queues[p["id"]] = self.google_candidates(p["id"], want)
                never = int(self.db.scalar(
                    "SELECT count(*) FROM pages pg LEFT JOIN url_inspection_latest l ON l.project_id=pg.project_id"
                    " AND l.url=pg.url WHERE pg.project_id=? AND pg.in_sitemap=1 AND l.inspected_at IS NULL",
                    (p["id"],)) or 0)
                if never:
                    warnings.append(f"{p['name']}: {never} sitemap adresi hiç denetlenmedi (önce 'Denetle')")
            items: list[dict[str, Any]] = []
            seen: set[str] = set()
            for layer in (1, 0):        # önce yeni sayfalar, siteler arasında sırayla
                lanes = {pid: [r for r in q if bool(r["is_new"]) == bool(layer)] for pid, q in queues.items()}
                while len(items) < want and any(lanes.values()):
                    for pid in list(lanes):
                        if lanes[pid] and len(items) < want:
                            r = lanes[pid].pop(0)
                            if r["url"] not in seen:
                                seen.add(r["url"])
                                items.append({"url": r["url"], "project_id": pid, "site": r["property"],
                                              "reason_tr": r["coverage_state"]})
            batch_project = projects[0]["id"] if len(projects) == 1 else None
            batch_target = target
        else:
            if not project_ids or len(project_ids) != 1:
                raise IndexingError(f"{model.ENGINE_TR[engine]} partisi tek proje için hazırlanır")
            pid = project_ids[0]
            self.svc.projects.get(pid)
            cap = int(self._setting("indexing.engine_daily_limit"))
            primary = self.primary_sites(engine).get(pid)
            site_row = self.db.one("SELECT site, daily_quota FROM engine_sites WHERE engine=? AND site=?",
                                   (engine, primary)) if primary else None
            used = self._ledger_used(engine, site_row["site"], utcnow().date().isoformat()) if site_row else 0
            remote = site_row["daily_quota"] if site_row and site_row["daily_quota"] is not None else cap
            batch_target = max(0, min(cap - used, remote))
            want = max(1, min(int(limit) if limit else max(batch_target, 1), 500))
            _site, items, warning = self.engine_candidates(engine, pid, want)
            if warning:
                warnings.append(warning)
            if batch_target <= 0:
                warnings.append("Bugünkü gönderim hakkı dolu; onaylanınca gönderim yapılmaz")
            batch_project = pid
        if not items:
            raise IndexingError("Gönderilecek uygun adres bulunamadı" + (f" ({'; '.join(warnings)})" if warnings
                                                                          else ""))
        now = now_iso()
        with self.db.tx() as c:
            bid = c.execute(
                "INSERT INTO index_batches(engine, project_id, status, created_at, created_by, url_count, target,"
                " summary_json) VALUES (?, ?, 'pending_approval', ?, ?, ?, ?, ?)",
                (engine, batch_project, now, resolve_actor(actor), len(items), batch_target,
                 json.dumps({"warnings": warnings}, ensure_ascii=False))).lastrowid
            c.executemany("INSERT INTO index_batch_items(batch_id, project_id, site, url, position, reason_tr)"
                          " VALUES (?, ?, ?, ?, ?, ?)",
                          [(bid, it["project_id"], it["site"], it["url"], i, it.get("reason_tr"))
                           for i, it in enumerate(items)])
        self.svc.audit.record("indexing.batch_prepare",
                              f"{model.ENGINE_TR[engine]} gönderim partisi hazırlandı ({len(items)} adres)",
                              actor_type="user", actor=actor, entity_type="index_batch", entity_id=bid,
                              project_id=batch_project, risk="B",
                              details={"engine": engine, "url_count": len(items), "target": batch_target})
        return self.get_batch(int(bid))

    def _decorate_batch(self, b: dict[str, Any]) -> dict[str, Any]:
        b["status_tr"] = model.BATCH_STATUS_TR.get(b["status"], b["status"])
        b["engine_tr"] = model.ENGINE_TR.get(b["engine"], b["engine"])
        b["summary"] = json.loads(b.pop("summary_json") or "{}")
        return b

    def get_batch(self, batch_id: int) -> dict[str, Any]:
        b = self.db.one("SELECT b.*, p.name AS project_name FROM index_batches b LEFT JOIN projects p ON"
                        " p.id=b.project_id WHERE b.id=?", (batch_id,))
        if b is None:
            raise IndexingError("Gönderim partisi bulunamadı")
        items = self.db.query("SELECT i.*, p.name AS project_name FROM index_batch_items i LEFT JOIN projects p ON"
                              " p.id=i.project_id WHERE i.batch_id=? ORDER BY i.position", (batch_id,))
        for it in items:
            it["result_tr"] = model.RESULT_TR.get(it["result"], None) if it["result"] else None
        return {**self._decorate_batch(b), "items": items}

    def list_batches(self, *, engine: str | None = None, project_id: int | None = None,
                     limit: int = 50) -> list[dict[str, Any]]:
        where, params = ["1=1"], []
        if engine:
            where.append("b.engine=?")
            params.append(engine)
        if project_id:
            where.append("(b.project_id=? OR EXISTS (SELECT 1 FROM index_batch_items i WHERE i.batch_id=b.id AND"
                         " i.project_id=?))")
            params += [project_id, project_id]
        rows = self.db.query(
            "SELECT b.*, p.name AS project_name,"  # noqa: S608
            " (SELECT count(*) FROM index_batch_items i WHERE i.batch_id=b.id AND i.result='gonderildi') AS n_sent,"
            " (SELECT count(*) FROM index_batch_items i WHERE i.batch_id=b.id AND i.result='dizinde') AS n_indexed,"
            " (SELECT count(*) FROM index_batch_items i WHERE i.batch_id=b.id AND i.result IN ('hata', 'yetki',"
            "  'reddedildi')) AS n_failed"
            f" FROM index_batches b LEFT JOIN projects p ON p.id=b.project_id WHERE {' AND '.join(where)}"
            " ORDER BY b.id DESC LIMIT ?", (*params, max(1, min(limit, 200))))
        return [self._decorate_batch(r) for r in rows]

    def decide_batch(self, batch_id: int, approve: bool, *, actor: str = "kullanici",
                     note_tr: str | None = None) -> dict[str, Any]:
        now = now_iso()
        with self.db.tx() as c:
            row = c.execute("SELECT id, status, engine, project_id, url_count FROM index_batches WHERE id=?",
                            (batch_id,)).fetchone()
            if row is None:
                raise IndexingError("Gönderim partisi bulunamadı")
            if row["status"] != "pending_approval":
                raise IndexingError("Bu parti zaten karara bağlanmış")
            c.execute("UPDATE index_batches SET status=?, decided_at=?, decided_by=?, note_tr=? WHERE id=?",
                      ("approved" if approve else "rejected", now, resolve_actor(actor), note_tr, batch_id))
        engine_tr = model.ENGINE_TR[row["engine"]]
        self.svc.audit.record("indexing.batch_decide",
                              f"{engine_tr} gönderim partisi {'onaylandı' if approve else 'reddedildi'}"
                              f" ({row['url_count']} adres)", actor_type="user", actor=actor,
                              entity_type="index_batch", entity_id=batch_id, project_id=row["project_id"],
                              risk="B", details={"approve": approve, "engine": row["engine"]})
        if approve:
            job_id, _ = self.svc.queue.enqueue("indexing.send", payload={"batch_id": batch_id},
                                               project_id=row["project_id"], dedupe_key=f"indexing.send:{batch_id}",
                                               title_tr=f"{engine_tr} gönderimi (parti #{batch_id})")
            with self.db.tx() as c:
                c.execute("UPDATE index_batches SET job_id=? WHERE id=?", (job_id, batch_id))
        return self.get_batch(batch_id)

    # --- gönderim ----------------------------------------------------------------------------------------------
    def _set_item(self, item_id: int, result: str, message: str | None) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE index_batch_items SET result=?, message=?, at=? WHERE id=?",
                      (result, (message or None) and str(message)[:500], now_iso(), item_id))

    def _finish_batch(self, batch_id: int, status: str, error_tr: str | None = None,
                      extra: dict[str, Any] | None = None) -> dict[str, Any]:
        with self.db.tx() as c:
            c.execute("UPDATE index_batch_items SET result='atlandi', message=coalesce(message, ?), at=? WHERE"
                      " batch_id=? AND result IS NULL",
                      ("Gönderilmedi (hak doldu, durduruldu ya da hedefe ulaşıldı)", now_iso(), batch_id))
            counts = {r["result"]: r["n"] for r in c.execute(
                "SELECT result, count(*) AS n FROM index_batch_items WHERE batch_id=? GROUP BY result", (batch_id,))}
            summary = json.loads(c.execute("SELECT summary_json FROM index_batches WHERE id=?",
                                           (batch_id,)).fetchone()["summary_json"] or "{}")
            summary.update({"results": counts, **(extra or {})})
            c.execute("UPDATE index_batches SET status=?, finished_at=?, error_tr=?, sent_count=?, summary_json=?"
                      " WHERE id=?", (status, now_iso(), error_tr, counts.get("gonderildi", 0),
                                      json.dumps(summary, ensure_ascii=False), batch_id))
        b = self.get_batch(batch_id)
        engine_tr = b["engine_tr"]
        sent = counts.get("gonderildi", 0)
        self.svc.audit.record("indexing.batch_send", f"{engine_tr} gönderimi bitti: {sent} gönderildi",
                              entity_type="index_batch", entity_id=batch_id, project_id=b["project_id"],
                              risk="B", result="ok" if status == "done" else "error",
                              details={"results": counts, "error_tr": error_tr})
        errors = counts.get("hata", 0)
        if status == "done" and not sent and not errors and not counts.get("kota"):
            return b   # hiçbir şey denenmedi (hak dolu, adayların hepsi dizinde): her turda "0 gönderildi" yazılmaz
        title = f"{engine_tr} dizine ekleme: {tr_int(sent)} adres gönderildi"
        dedupe_key = None
        body = error_tr or ("Google kotası doldu; kalan adresler gönderilmedi" if counts.get("kota") else None)
        if not sent and errors and status == "done":
            # Otomatik parti ~1,5 saatte bir yeniden dener; aynı hata gün boyu tek bildirimde kalır, nedeniyle.
            reason = self.db.scalar("SELECT message FROM index_batch_items WHERE batch_id=? AND result='hata'"
                                    " GROUP BY message ORDER BY count(*) DESC LIMIT 1", (batch_id,))
            title = f"{engine_tr} dizine ekleme: gönderilemedi ({tr_int(errors)} adres hata verdi)"
            body = f"{reason or 'Hata'} — sonraki turda yeniden denenir (parti #{batch_id})."
            dedupe_key = f"indexing.batch_failed:{b['engine']}:{now_iso()[:10]}"
        self.svc.notifications.create(
            "indexing.batch_done", title,
            severity="warning" if status == "failed" or counts.get("kota") or (errors and not sent) else "info",
            body_tr=body, project_id=b["project_id"], entity_type="index_batch", entity_id=batch_id,
            dedupe_key=dedupe_key, dedupe_hours=20)
        return b

    def send_batch(self, batch_id: int, ctx: JobContext | None = None) -> dict[str, Any]:
        b = self.db.one("SELECT * FROM index_batches WHERE id=?", (batch_id,))
        if b is None:
            raise IndexingError("Gönderim partisi bulunamadı")
        if b["status"] != "approved":
            raise IndexingError("Parti onaylı değil (yalnızca onaylanmış partiler gönderilir)")
        with self.db.tx() as c:
            c.execute("UPDATE index_batches SET status='running', started_at=? WHERE id=?", (now_iso(), batch_id))
        try:
            if b["engine"] == "google":
                return self._send_google(batch_id, ctx)
            return self._send_engine(b["engine"], batch_id, ctx)
        except (IndexingError, ChromeError, BingError, YandexError, GscError) as exc:
            return self._finish_batch(batch_id, "failed", str(exc))
        except Exception:
            log.exception("Gönderim partisi hatası")
            self._finish_batch(batch_id, "failed", "Beklenmeyen hata; ayrıntılar log dosyasında")
            raise

    def _pending_items(self, batch_id: int) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM index_batch_items WHERE batch_id=? AND result IS NULL ORDER BY position",
                             (batch_id,))

    def _send_google(self, batch_id: int, ctx: JobContext | None) -> dict[str, Any]:
        self.refresh_legacy_if_stale()
        q = self.google_quota()
        day = q["pacific_date"]
        target = q["remaining"]
        if target <= 0:
            return self._finish_batch(batch_id, "done", None, {"quota": q, "note_tr": "Bugünkü Google hakkı dolu"})
        # Denetimi eski adaylar göndermeden önce yeniden denetlenir (API bağlıysa); dizinde çıkan atlanır.
        if self.google.connected():
            stale = _days_ago(model.STALE_INSPECTION_DAYS)
            client = self.gsc_client()
            for it in self._pending_items(batch_id):
                last = self.db.scalar("SELECT inspected_at FROM url_inspection_latest WHERE project_id=? AND url=?",
                                      (it["project_id"], it["url"]))
                if last and last >= stale:
                    continue
                try:
                    gsc_quota.reserve(self.db, it["site"])
                    row = self.store_inspection(it["project_id"], it["site"], it["url"],
                                                client.inspect_url(it["site"], it["url"]))
                except (gsc_quota.QuotaExceeded, GscError):
                    break
                if row["verdict"] == "PASS":
                    self._set_item(it["id"], "dizinde", "URL Denetimi: zaten dizinde")
        items = self._pending_items(batch_id)
        by_key = {(it["site"], it["url"]): it for it in items}
        accounts = {r["site"]: int(r["account_no"]) for r in self.db.query(
            "SELECT site, account_no FROM engine_sites WHERE engine='google' AND account_no IS NOT NULL")}
        done = {"n": 0}

        def on_result(site: str, url: str, result: str, message: str | None) -> None:
            it = by_key.get((site, url))
            if it is None:
                return
            self._set_item(it["id"], result, message)
            if result == "gonderildi":
                self._ledger_add("google", "google", day)
            done["n"] += 1
            if ctx is not None:
                ctx.progress(done["n"] / max(1, len(items)), f"{done['n']}/{len(items)} adres işlendi")

        requester = self._requester()
        try:
            learned = requester.request([(it["site"], it["url"]) for it in items], on_result, target=target,
                                        accounts=accounts, stop=lambda: bool(ctx and ctx.cancelled()))
        except NotLoggedIn as exc:
            return self._finish_batch(batch_id, "failed", f"{exc}. İndeksleme → Bağlantılar → 'Chrome'u aç' ile"
                                                          " Google'a bir kez giriş yapın.")
        for site, acc in learned.items():
            with self.db.tx() as c:
                c.execute("INSERT INTO engine_sites(engine, site, account_no, last_sync_at) VALUES ('google', ?, ?, ?)"
                          " ON CONFLICT(engine, site) DO UPDATE SET account_no=excluded.account_no",
                          (site, acc, now_iso()))
        return self._finish_batch(batch_id, "done", None, {"quota_before": q})

    def _send_engine(self, engine: str, batch_id: int, ctx: JobContext | None) -> dict[str, Any]:
        items = self._pending_items(batch_id)
        if not items:
            return self._finish_batch(batch_id, "done")
        site = items[0]["site"]
        row = self.db.one("SELECT credential_label FROM engine_sites WHERE engine=? AND site=?", (engine, site))
        day = utcnow().date().isoformat()
        cap = int(self._setting("indexing.engine_daily_limit"))
        allowance = max(0, cap - self._ledger_used(engine, site, day))
        if engine == "bing":
            label = row["credential_label"] if row else None
            if not label:
                raise IndexingError("Bu Bing sitesi için anahtar bulunamadı (önce eşitle)")
            with self._bing(self.svc.credentials.get_secret(label)) as b:
                daily, _ = b.quota(site)
                allowance = min(allowance, daily)
                send = items[:allowance]
                if send:
                    try:
                        b.submit(site, [it["url"] for it in send])
                    except BingError as exc:
                        result = "kota" if exc.quota else "hata"
                        for it in send:
                            self._set_item(it["id"], result, f"Bing: {exc}")
                        return self._finish_batch(batch_id, "done" if exc.quota else "failed", f"Bing: {exc}")
                    for it in send:
                        self._set_item(it["id"], "gonderildi", None)
                    self._ledger_add("bing", site, day, len(send))
            return self._finish_batch(batch_id, "done", None, {"daily_quota_before": daily})
        with self._yandex() as y:
            _daily, remainder = y.recrawl_quota(site)
            allowance = min(allowance, remainder)
            sent = 0
            for n, it in enumerate(items):
                if sent >= allowance or (ctx is not None and ctx.cancelled()):
                    break
                try:
                    y.recrawl(site, it["url"])
                    self._set_item(it["id"], "gonderildi", None)
                    self._ledger_add("yandex", site, day)
                    sent += 1
                except YandexError as exc:
                    if exc.already_added:
                        self._set_item(it["id"], "kuyrukta", "Yandex: zaten yeniden tarama kuyruğunda")
                        continue
                    self._set_item(it["id"], "kota" if exc.quota else "hata", f"Yandex: {exc}")
                    if exc.quota or exc.auth:
                        break
                if ctx is not None:
                    ctx.progress((n + 1) / len(items), f"{n + 1}/{len(items)} adres işlendi")
        return self._finish_batch(batch_id, "done", None, {"quota_remainder_before": remainder})


# --- işler ----------------------------------------------------------------------------------------------------
def inspect_job(ctx: JobContext) -> dict[str, Any]:
    p = ctx.payload
    return ctx.svc.indexing.inspect_urls(int(p["project_id"]), p.get("urls"), limit=int(p.get("limit", 200)), ctx=ctx)


def send_job(ctx: JobContext) -> dict[str, Any]:
    b = ctx.svc.indexing.send_batch(int(ctx.payload["batch_id"]), ctx)
    return {"batch_id": b["id"], "status": b["status"], "sent": b["sent_count"], "error_tr": b["error_tr"]}


def engine_sync_job(ctx: JobContext) -> dict[str, Any]:
    p = ctx.payload
    pids = [int(p["project_id"])] if p.get("project_id") else None
    out = ctx.svc.indexing.sync_engines(pids, p.get("engines"), ctx)
    # Faz 29: Bing'in yeni günü bu senkronla geldiyse Trafik → Veri gelişi'ne yazılır ve bildirilir.
    ctx.svc.gsc.detect_arrivals(["bing"])
    return out


def google_report_job(ctx: JobContext) -> dict[str, Any]:
    """Faz 34: günlük — Search Console "Sayfa dizine ekleme" raporunu PCC kendisi okur (bkz.
    Indexing.read_google_reports). `indexing.google_report_enabled` ayarı kapalıyken zamanlayıcı bu işi hiç
    tetiklemez; elle 'şimdi çalıştır' (`payload.manual`) her durumda çalışır."""
    svc = ctx.svc
    manual = bool((getattr(ctx, "payload", None) or {}).get("manual"))
    if not manual and not svc.settings.get("indexing.google_report_enabled"):
        return {"skipped_tr": "Search Console raporu okuma ayarlardan kapalı"}
    p = ctx.payload
    pids = [int(x) for x in p["project_ids"]] if p.get("project_ids") else None
    out = svc.indexing.read_google_reports(pids, ctx)
    for pid in out.get("read") or []:
        svc.gsc_reasons.diagnose(pid)
    return out


def auto_index_job(ctx: JobContext) -> dict[str, Any]:
    """Tam otomatik dizine ekleme (Faz 26): her motor için parti hazırlanır ve hemen kendi onayı verilir
    (`decide_batch(approve=True)`) — gönderim, onaylı partilerde zaten olduğu gibi `indexing.send` işine
    devam eder (bu çağrı `_finish_batch` üzerinden kendi `indexing.batch_done` bildirimini otomatik üretir,
    burada ekstra bildirim gerekmez). `indexing.auto_approve` kapalıyken zamanlayıcı bu işi hiç tetiklemez
    (bkz. scheduler.SETTING_SCHEDULES); elle 'şimdi çalıştır' ile tetiklenirse de burada ikinci kez kontrol
    edilir. Google hesap başına tek kota olduğundan tüm projeler bir çağrıda; Bing/Yandex site başına kota
    olduğundan doğrulanmış her site için ayrı çağrı — birinin `IndexingError`ı (kota dolu, aday yok, bağlı
    site yok...) diğerlerini durdurmaz.

    Faz 29: Trafik → Dizin'deki "Eksik sayfaları şimdi dizine ekle" düğmesi aynı işi `payload.manual` ile kuyruğa
    alır; düğmeye basmak onay sayıldığından otomatik onay ayarı kapalı olsa da çalışır (işlem kullanıcıya yazılır).

    Faz 63: zamanlanmış (elle değil) çağrıda Google için `google_daily_tick` çağrılır — önceki parti "kota" ya da
    hatayla yeni bittiyse bekleme süresine uyar. Elle "şimdi gönder" denilirse (payload.manual) beklenmeden
    kalan hakkın tamamı tek seferde gönderilir."""
    svc = ctx.svc
    manual = bool((getattr(ctx, "payload", None) or {}).get("manual"))
    if not manual and not svc.settings.get("indexing.auto_approve"):
        return {"skipped_tr": "Otomatik onay ayarlardan kapalı"}
    actor = "kullanici" if manual else "otomasyon"
    idx = svc.indexing
    prepared: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    if not manual:
        tick = idx.google_daily_tick()
        if "batch_id" in tick:
            prepared.append({"engine": "google", "batch_id": tick["batch_id"],
                             "url_count": idx.get_batch(tick["batch_id"])["url_count"]})
        else:
            skipped.append({"engine": "google", "skipped_tr": tick["skipped_tr"]})
    else:
        try:
            batch = idx.prepare_batch("google", actor=actor)
            idx.decide_batch(batch["id"], True, actor=actor)
            prepared.append({"engine": "google", "batch_id": batch["id"], "url_count": batch["url_count"]})
        except IndexingError as exc:
            skipped.append({"engine": "google", "skipped_tr": str(exc)})
            ctx.log(f"Google: {exc}", "info")
    for engine in ("bing", "yandex"):
        for row in svc.db.query("SELECT DISTINCT project_id FROM engine_sites WHERE engine=? AND"
                                " project_id IS NOT NULL", (engine,)):
            pid = row["project_id"]
            try:
                batch = idx.prepare_batch(engine, project_ids=[pid], actor=actor)
                idx.decide_batch(batch["id"], True, actor=actor)
                prepared.append({"engine": engine, "project_id": pid, "batch_id": batch["id"],
                                 "url_count": batch["url_count"]})
            except IndexingError as exc:
                skipped.append({"engine": engine, "project_id": pid, "skipped_tr": str(exc)})
                ctx.log(f"{model.ENGINE_TR.get(engine, engine)} (proje {pid}): {exc}", "info")
    return {"prepared": prepared, "skipped": skipped}


def google_quota_tick_job(ctx: JobContext) -> dict[str, Any]:
    """Faz 63: zamanlayıcı 30 dakikada bir çağırır (bkz. scheduler.py); günlük hak dolmadıysa ve bekleme süresi
    geçtiyse Google partisi hazırlayıp onaylar (`google_daily_tick`)."""
    return ctx.svc.indexing.google_daily_tick()
