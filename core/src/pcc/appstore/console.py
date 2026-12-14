# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Play Console okuyucusu (Faz 48b): inceleme/ret ve politika durumu — Chrome DevTools Protokolü ile SALT-OKUNUR.

Google Play'in resmi API'si (Faz 48) "incelemede / reddedildi / politika ihlali" bilgisini vermiyor. Kullanıcı
onayıyla PCC bunu Play Console sayfalarından okur: Search Console okuyucusuyla (`indexing/chrome.py`, Faz 34) aynı
ortak Chrome profili, aynı port ve aynı `_gsc_panel_busy` kilidi. Yalnız Play Console adreslerine gidilir
(`Page.navigate`) ve sayfa metni/bağlantıları okunur (`Runtime.evaluate`); hiçbir şeye tıklanmaz, hiçbir alana
yazılmaz, klavye olayı gönderilmez. Ayrıştırma `console_parse` içindeki saf fonksiyonlardadır.

Okunan sayfalar (her Android uygulaması için):
- Uygulama listesi (`/developers/<id>/app-list`): paket adı → Play Console uygulama kimliği + satırdaki durum
- Yayın özeti (`/app/<id>/publishing`): incelemedeki / yayınlanmaya hazır / reddedilen değişiklikler
- Politika durumu (`/app/<id>/policy-center`): sorun başlığı, durum, son tarih

Sunucu kipinde (Faz 44) Chrome adımı `chrome-gsc` yetkili ajanda yürür (`agents/proxies.AgentPlayConsoleReader`).
Testlerde her zaman `FakePlayConsoleReader` kullanılır; gerçek Chrome'a çıkılmaz.
"""

from __future__ import annotations

import contextlib
import json
import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol

from pcc.appstore.console_parse import (
    BAD_STATES,
    decide_status,
    describe_console,
    developer_ids,
    page_state,
    parse_app_list,
    parse_console_url,
    parse_policy,
    parse_publishing,
)
from pcc.context import actor_name
from pcc.indexing.chrome import ACCOUNTS, Cdp, ChromeError, ChromeRequester, NotLoggedIn, _new_tab
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.appstore.console")

LOGIN_MSG = ("Chrome profilinde Play Console'a giriş yapılmamış. İndeksleme → Bağlantılar → \"Chrome'u aç\" ile "
             "açılan pencerede play.google.com/console adresine bir kez giriş yapın (Play Console'a erişimi olan "
             "Google hesabıyla); DevKubbe sonraki okumada kendiliğinden devam eder.")
NOT_FOUND_MSG = ("Uygulama Chrome'daki Google hesaplarının Play Console uygulama listesinde bulunamadı. Hesabın bu "
                 "uygulamaya erişimi olduğundan emin olun ya da uygulamanın Play Console adresini DevKubbe'ye girin.")
NO_ACCESS_MSG = "Bu uygulamaya Chrome'daki Google hesabıyla Play Console'da erişilemiyor"
_HATA_TR = {"bulunamadi": NOT_FOUND_MSG, "yetki": NO_ACCESS_MSG, "okunamadi": "Play Console sayfası okunamadı",
            "giris": LOGIN_MSG}
SEVERITY_RANK = {"resolved": 0, "info": 1, "unknown": 2, "warning": 3, "error": 4}
_NOTIFY_SEVERITY = {"error": "error", "warning": "warning", "unknown": "warning", "info": "info"}

OnAppResult = Callable[[str, dict[str, Any]], None]


class PlayConsoleReader(Protocol):
    def read_apps(self, packages: list[str], known: dict[str, dict[str, Any]], on_result: OnAppResult,
                  stop: Callable[[], bool]) -> None:
        """Her paket adı için on_result(paket, sonuç). Sonuç `app_result` biçiminde ya da {'hata': ...}.
        `known`: önceki okumalardan öğrenilen ya da elle girilen kimlikler (account, developer_id, app_id, manual).
        Giriş yoksa NotLoggedIn."""
        ...


# --- adresler ------------------------------------------------------------------------------------------------------
def list_url(account: int, developer_id: str | None = None) -> str:
    base = f"https://play.google.com/console/u/{account}/developers"
    return f"{base}/{developer_id}/app-list" if developer_id else base


def publishing_url(account: int, developer_id: str, app_id: str) -> str:
    return f"https://play.google.com/console/u/{account}/developers/{developer_id}/app/{app_id}/publishing"


def policy_url(account: int, developer_id: str, app_id: str) -> str:
    return f"https://play.google.com/console/u/{account}/developers/{developer_id}/app/{app_id}/policy-center"


def app_result(info: dict[str, Any], publishing_page: dict[str, Any] | None,
               policy_page: dict[str, Any] | None) -> dict[str, Any]:
    """Okunan iki sayfadan (ya da okunamadıysa None/{'hata'}) tek uygulama sonucu. Saf: testte HTML/metin
    örnekleriyle denenir."""
    def part(page: dict[str, Any] | None, parse: Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
        if not page or page.get("hata"):
            code = (page or {}).get("hata") or "okunamadi"
            return {"measured": False, "hata": _HATA_TR.get(str(code), str(code))}
        state = page_state(page.get("url"), page.get("text"))
        if state != "tamam":
            return {"measured": False, "hata": _HATA_TR[state]}
        return parse(page)

    return {
        "hesap": int(info.get("hesap") or 0), "developer_id": info.get("developer_id"), "app_id": info.get("app_id"),
        "link_source": info.get("link_source") or "list",
        "app_status": info.get("app_status"), "app_status_text": info.get("app_status_text"),
        "publishing": part(publishing_page, lambda p: parse_publishing(p.get("text"))),
        "policy": part(policy_page, lambda p: parse_policy(p.get("text"), p.get("rows"))),
    }


# --- sayfa betiği: yalnız okur ----------------------------------------------------------------------------------
# Sayfa yüklenip metin durulana (art arda 3 yoklamada aynı) ve beklenen ifade görünene kadar bekler (en çok ~30 sn);
# sonra metni, Play Console bağlantılarını (satırlarıyla) ve tablo satırlarını döndürür. Tıklama/yazma yoktur.
PAGE_JS = r"""
(async () => {
  const bekle = (ms) => new Promise((r) => setTimeout(r, ms));
  const BEKLENEN = __WAIT__;
  let onceki = "", sabit = 0;
  for (let i = 0; i < 60; i++) {
    if (location.host.startsWith("accounts.")) return { hata: "giris", url: location.href };
    const metin = document.body ? document.body.innerText : "";
    if (document.readyState === "complete" && metin.length > 40 && metin === onceki) sabit++;
    else sabit = 0;
    onceki = metin;
    if (sabit >= 2 && (BEKLENEN === null || BEKLENEN.test(metin) || i >= 40)) break;
    await bekle(500);
  }
  const satirOf = (el) => {
    const r = el.closest("[role=row], tr, [role=listitem], li");
    return ((r || el.parentElement || el).innerText || "").trim().slice(0, 1500);
  };
  const links = [...document.querySelectorAll("a[href]")]
    .filter((a) => /\/console\/(u\/\d+\/)?developers\/\d+/.test(a.href))
    .slice(0, 800)
    .map((a) => ({ href: a.href, text: (a.innerText || "").trim().slice(0, 300), row: satirOf(a) }));
  const rows = [...document.querySelectorAll("[role=row], tr")].slice(0, 500).map((r) => ({
    header: !!r.querySelector("th, [role=columnheader]"),
    cells: [...r.querySelectorAll("[role=gridcell], [role=cell], [role=columnheader], td, th")]
      .map((c) => (c.innerText || "").trim()).filter(Boolean).slice(0, 12).map((c) => c.slice(0, 600)),
    text: (r.innerText || "").trim().slice(0, 2000),
  })).filter((r) => r.text);
  return { url: location.href, title: document.title, text: (document.body ? document.body.innerText : "")
    .slice(0, 300000), links, rows };
})()
"""
WAIT_LIST = r"/\b[a-z][a-z0-9_]*(\.[a-z0-9_]+)+\b/"
WAIT_PUBLISHING = r"/yayın özeti|yayınlama özeti|publishing overview|değişiklik|changes/i"
WAIT_POLICY = r"/politika|policy/i"


def _wait_play(t: Cdp, session: str, timeout: float = 45) -> str:
    """Gezinme bitene kadar bekler: 'giris' (Google giriş sayfasına yönlendi) ya da 'tamam'."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = str(t.js(session, "location.href + '|' + document.readyState", timeout=10) or "")
        except ChromeError:
            v = ""
        if "accounts.google." in v:
            return "giris"
        if "play.google.com/console" in v and not v.endswith("|loading"):
            return "tamam"
        time.sleep(0.5)
    raise ChromeError("Play Console sayfası yüklenmedi")


def read_page(t: Cdp, session: str, url: str, wait: str | None) -> dict[str, Any]:
    t.cmd("Page.navigate", {"url": url}, session)
    if _wait_play(t, session) == "giris":
        return {"hata": "giris", "url": url}
    res = t.cmd("Runtime.evaluate", {"expression": PAGE_JS.replace("__WAIT__", wait or "null"),
                                     "awaitPromise": True, "returnByValue": True}, session, timeout=90)
    return res.get("result", {}).get("value") or {"hata": "okunamadi"}


class ChromePlayConsoleReader(ChromeRequester):
    """Ortak Chrome profiliyle Play Console'u okur (bağlanma/açma/kapatma `ChromeRequester` ile aynı)."""

    def _app_list(self, t: Cdp, session: str, packages: list[str], known: dict[str, dict[str, Any]],
                  stop: Callable[[], bool]) -> dict[str, dict[str, Any]]:
        order = [int(k["account"]) for k in known.values() if k.get("account") is not None]
        accounts = list(dict.fromkeys([*order, *ACCOUNTS]))
        found: dict[str, dict[str, Any]] = {}
        logged_in = False
        for acc in accounts:
            if stop() or all(p in found for p in packages):
                break
            page = read_page(t, session, list_url(acc), WAIT_LIST)
            state = page.get("hata") or page_state(page.get("url"), page.get("text"))
            if state == "giris":
                continue  # bu sırada Google hesabı yok (hiçbirinde yoksa döngü sonunda NotLoggedIn)
            logged_in = True
            if state != "tamam":
                continue
            wanted = [p for p in packages if p not in found]
            hits = parse_app_list(page.get("links") or [], wanted)
            if not hits:
                # Birden çok geliştirici hesabı: hesap seçimi sayfası. Her birinin listesi ayrı açılır (en çok 5).
                for dev in developer_ids(page.get("links") or [])[:5]:
                    sub = read_page(t, session, list_url(acc, dev), WAIT_LIST)
                    if sub.get("hata"):
                        continue
                    hits.update(parse_app_list(sub.get("links") or [], [p for p in wanted if p not in hits]))
            for pkg, info in hits.items():
                found[pkg] = {**info, "hesap": acc, "link_source": "list"}
        if not logged_in and not stop():
            raise NotLoggedIn(LOGIN_MSG)
        return found

    def read_apps(self, packages: list[str], known: dict[str, dict[str, Any]], on_result: OnAppResult,
                  stop: Callable[[], bool]) -> None:
        if not packages:
            return
        opened, t = self._connect()
        tab = None
        try:
            tab, session = _new_tab(t)
            mapping = self._app_list(t, session, packages, known, stop)
            for pkg in packages:
                if stop():
                    break
                info = _link_info(pkg, mapping.get(pkg), known.get(pkg))
                if info is None:
                    on_result(pkg, {"hata": "bulunamadi"})
                    continue
                acc, dev, app = int(info["hesap"]), str(info["developer_id"]), str(info["app_id"])
                try:
                    pub = read_page(t, session, publishing_url(acc, dev, app), WAIT_PUBLISHING)
                    pol = read_page(t, session, policy_url(acc, dev, app), WAIT_POLICY)
                except ChromeError as exc:
                    on_result(pkg, {"hata": str(exc)})
                    with contextlib.suppress(Exception):
                        t.cmd("Target.closeTarget", {"targetId": tab}, timeout=10)
                    tab = None
                    tab, session = _new_tab(t)
                    continue
                if pub.get("hata") == "giris" and pol.get("hata") == "giris":
                    raise NotLoggedIn(LOGIN_MSG)
                on_result(pkg, app_result(info, pub, pol))
        finally:
            self._finish(t, tab, opened)


def _link_info(pkg: str, listed: dict[str, Any] | None, known: dict[str, Any] | None) -> dict[str, Any] | None:
    """Uygulama kimliği: elle girilen adres > bu okumada listede bulunan > önceki okumada öğrenilen."""
    k = known or {}
    if k.get("manual") and k.get("app_id") and k.get("developer_id"):
        return {**(listed or {}), "hesap": int(k.get("account") or 0), "developer_id": k["developer_id"],
                "app_id": k["app_id"], "link_source": "manual"}
    if listed is not None:
        return listed
    if k.get("app_id") and k.get("developer_id"):
        return {"hesap": int(k.get("account") or 0), "developer_id": k["developer_id"], "app_id": k["app_id"],
                "link_source": "list", "app_status": None, "app_status_text": None}
    return None


class FakePlayConsoleReader:
    """Testler için: önceden belirlenmiş sonuçları döner; ağ ya da Chrome kullanmaz."""

    def __init__(self, results: dict[str, dict[str, Any]] | None = None, logged_in: bool = True) -> None:
        self.results = results or {}
        self.logged_in = logged_in
        self.calls: list[str] = []
        self.known: list[dict[str, dict[str, Any]]] = []

    def read_apps(self, packages: list[str], known: dict[str, dict[str, Any]], on_result: OnAppResult,
                  stop: Callable[[], bool]) -> None:
        if not self.logged_in:
            raise NotLoggedIn(LOGIN_MSG)
        self.known.append(dict(known))
        for pkg in packages:
            if stop():
                break
            self.calls.append(pkg)
            on_result(pkg, dict(self.results.get(pkg, {"hata": "bulunamadi"})))


# --- hizmet: okuma, saklama, bildirim -----------------------------------------------------------------------------
class PlayConsole:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self.reader: PlayConsoleReader | None = None  # testlerde FakePlayConsoleReader

    def _reader(self) -> PlayConsoleReader:
        if self.reader is not None:
            return self.reader
        self.svc.indexing.require_chrome_automation()
        if self.svc.cfg.server:
            from pcc.agents.proxies import AgentPlayConsoleReader

            return AgentPlayConsoleReader(self.svc)
        idx = self.svc.indexing
        idx._gsc_panel_busy()  # gsc-panel ortak profili kullanıyorsa dokunulmaz (IndexingError)
        if not idx.chrome_profile_dir().is_dir():
            raise NotLoggedIn(LOGIN_MSG)  # profil hiç kurulmamış: Chrome boşuna açılmasın
        return ChromePlayConsoleReader(int(self.svc.settings.get("indexing.chrome_port")), idx.chrome_profile_dir(),
                                       idx.chrome_profile_name())

    def _listings(self, listing_ids: list[int] | None) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT l.id, l.project_id, l.store_id, l.label, p.name AS project_name FROM app_store_listings l"
            " JOIN projects p ON p.id=l.project_id WHERE l.platform='android' AND l.archived_at IS NULL"
            " AND l.enabled=1 ORDER BY l.id")
        if listing_ids:
            wanted = {int(i) for i in listing_ids}
            rows = [r for r in rows if r["id"] in wanted]
        for r in rows:
            r["_name"] = self.svc.appstore.sync._name_of(r)
        return rows

    def _state(self, listing_id: int) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM play_console_state WHERE listing_id=?", (listing_id,))

    def _upsert(self, listing_id: int, **cols: Any) -> None:
        names = list(cols)
        sets = ", ".join(f"{n}=excluded.{n}" for n in names)
        with self.db.tx() as c:
            c.execute(f"INSERT INTO play_console_state(listing_id, {', '.join(names)}) VALUES"  # noqa: S608
                      f" (?, {', '.join('?' * len(names))}) ON CONFLICT(listing_id) DO UPDATE SET {sets}",
                      (listing_id, *cols.values()))

    def known(self, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            st = self._state(r["id"])
            if st and st["app_id"]:
                out.setdefault(r["store_id"], {"account": st["account_no"], "developer_id": st["developer_id"],
                                               "app_id": st["app_id"], "manual": st["link_source"] == "manual"})
        return out

    # --- giriş noktası --------------------------------------------------------------------------------------------
    def read_all(self, listing_ids: list[int] | None = None, *, ctx: JobContext | None = None) -> dict[str, Any]:
        rows = self._listings(listing_ids)
        if not rows:
            return {"apps": 0, "read": 0, "skipped_tr": "İzlenen Android uygulaması yok"}
        by_pkg: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_pkg.setdefault(r["store_id"], []).append(r)
        packages = list(by_pkg)
        done: set[str] = set()
        stats = {"read": 0, "failed": 0, "issues_new": 0}

        def on_result(pkg: str, result: dict[str, Any]) -> None:
            if pkg not in by_pkg or pkg in done:
                return
            done.add(pkg)
            if ctx is not None:
                ctx.progress(len(done) / len(packages), f"{len(done)}/{len(packages)}: {pkg}")
            for listing in by_pkg[pkg]:
                out = self._store(listing, result)
                stats["read" if out["ok"] else "failed"] += 1
                stats["issues_new"] += out.get("issues_new", 0)

        error: str | None = None
        try:
            self._reader().read_apps(packages, self.known(rows), on_result,
                                     stop=lambda: bool(ctx and ctx.cancelled()))
        except NotLoggedIn:
            error = LOGIN_MSG
        except Exception as exc:  # Chrome/ajan/gsc-panel kilidi: Türkçe iletiyle kaydedilir, iş çökmez
            from pcc.agents.hub import AgentCallError, AgentUnavailable
            from pcc.indexing.service import IndexingError

            if not isinstance(exc, (ChromeError, IndexingError, AgentUnavailable, AgentCallError)):
                raise
            error = f"Play Console okunamadı: {exc}"
        if error:
            for pkg in packages:
                if pkg not in done:
                    for listing in by_pkg[pkg]:
                        self._upsert(listing["id"], last_attempt_at=now_iso(), last_error=error)
                        stats["failed"] += 1
            if error == LOGIN_MSG:
                self.svc.notifications.create("appstore.console", "Play Console okunamadı: giriş gerekli",
                                              severity="warning", body_tr=LOGIN_MSG,
                                              dedupe_key="appstore.console:login", dedupe_hours=24)
        who = actor_name()
        self.svc.audit.record(
            "appstore.console.read", f"Play Console okundu (salt-okunur): {stats['read']}/{len(rows)} uygulama"
            + (f" — {error}" if error else ""), actor_type="user" if who else "system", actor=who or "pcc",
            entity_type="app_store_listing", risk="A", result="error" if error and not stats["read"] else "ok",
            details={"apps": len(rows), **stats, "error": error})
        return {"apps": len(rows), **stats, **({"error_tr": error} if error else {})}

    # --- saklama ------------------------------------------------------------------------------------------------
    def _event(self, c: Any, listing_id: int, now: str, kind: str, frm: str | None, to: str | None,
               text: str | None) -> int:
        cur = c.execute("INSERT INTO play_console_events(listing_id, at, kind, from_value, to_value, text) VALUES"
                        " (?, ?, ?, ?, ?, ?)", (listing_id, now, kind, frm, to, (text or "")[:500] or None))
        return int(cur.lastrowid)

    def _store(self, listing: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        now = now_iso()
        lid = int(listing["id"])
        state = self._state(lid) or {}
        if result.get("hata"):
            code = str(result["hata"])
            self._upsert(lid, last_attempt_at=now, last_error=_HATA_TR.get(code, f"Play Console okunamadı: {code}"))
            return {"ok": False}
        errors: list[str] = []
        self._upsert(lid, account_no=int(result.get("hesap") or 0), developer_id=result.get("developer_id"),
                     app_id=result.get("app_id"), link_source=result.get("link_source") or "list",
                     last_attempt_at=now)
        pub = result.get("publishing") or {}
        code = decide_status(result.get("app_status"), pub)
        if code is None:
            errors.append(f"Yayın durumu okunamadı ({pub.get('hata') or 'beklenen bilgi bulunamadı'})")
        else:
            self._store_status(listing, state, code, result, pub, now)
        pol = result.get("policy") or {}
        issues_new = 0
        if pol.get("measured"):
            issues_new = self._store_issues(listing, list(pol.get("issues") or []), now)
            self._upsert(lid, policy_read_at=now)
        else:
            errors.append(f"Politika durumu okunamadı ({pol.get('hata') or pol.get('reason') or 'sayfa tanınmadı'})")
        self._upsert(lid, last_error="; ".join(errors) or None)
        self.svc.bus.publish("appstore.synced", {"listing_id": lid, "project_id": listing["project_id"]})
        return {"ok": not errors or code is not None or bool(pol.get("measured")), "issues_new": issues_new}

    def _store_status(self, listing: dict[str, Any], state: dict[str, Any], code: str, result: dict[str, Any],
                      pub: dict[str, Any], now: str) -> None:
        lid = int(listing["id"])
        prev = state.get("status_code")
        review = {k: pub.get(k) or [] for k in ("in_review", "ready", "not_sent", "rejected")}
        text = result.get("app_status_text") or next(iter(review["rejected"]), None)
        self._upsert(lid, status_code=code, status_text=text, review_json=json.dumps(review, ensure_ascii=False),
                     status_read_at=now)
        if prev == code:
            return
        with self.db.tx() as c:
            event_id = self._event(c, lid, now, "status", prev, code, text)
        info = describe_console(code)
        # Ret/askı/kaldırma ilk okumada da bildirilir (eyleme geçilmesi gereken durum); diğer geçişler yalnız
        # önceki okumadan farklıysa (ilk okuma geçmişi "yeni" saymaz — Faz 48 ile aynı).
        if info["notify"] and (code in BAD_STATES or prev is not None):
            body = "\n".join([*review["rejected"], *review["in_review"]][:5]) or text
            self.svc.notifications.create(
                "appstore.status", f"{listing['_name']}: Play Console — {info['status_tr']}", severity=info["notify"],
                body_tr=(body or None) and str(body)[:500], project_id=listing["project_id"],
                entity_type="app_store_listing", entity_id=lid, dedupe_key=f"appstore.console:{event_id}",
                dedupe_hours=24 * 30)

    def _store_issues(self, listing: dict[str, Any], issues: list[dict[str, Any]], now: str) -> int:
        lid = int(listing["id"])
        notify: list[tuple[int, dict[str, Any], str]] = []
        seen: set[str] = set()
        new = 0
        with self.db.tx() as c:
            for it in issues:
                key = str(it.get("key") or "")[:200]
                if not key or key in seen:
                    continue
                seen.add(key)
                severity = it.get("severity") if it.get("severity") in SEVERITY_RANK else "unknown"
                vals = (str(it.get("title") or key)[:300], it.get("status_code"), it.get("status_text"), severity,
                        it.get("deadline"), it.get("deadline_text"), it.get("detail"))
                old = c.execute("SELECT id, severity, present, status_code FROM play_console_issues WHERE"
                                " listing_id=? AND issue_key=?", (lid, key)).fetchone()
                if old is None:
                    cur = c.execute(
                        "INSERT INTO play_console_issues(listing_id, issue_key, title, status_code, status_text,"
                        " severity, deadline, deadline_text, detail, first_seen_at, last_seen_at) VALUES"
                        " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (lid, key, *vals, now, now))
                    iid = int(cur.lastrowid)
                    self._event(c, lid, now, "issue_new", None, severity, vals[0])
                    new += 1
                    if severity != "resolved":
                        notify.append((iid, it, severity))
                    continue
                iid, old_sev, present, old_code = int(old[0]), old[1], int(old[2]), old[3]
                c.execute("UPDATE play_console_issues SET title=?, status_code=?, status_text=?, severity=?,"
                          " deadline=?, deadline_text=?, detail=?, last_seen_at=?, present=1, gone_at=NULL"
                          " WHERE id=?", (*vals, now, iid))
                if not present or old_code != it.get("status_code") or old_sev != severity:
                    self._event(c, lid, now, "issue_changed", old_sev, severity, vals[0])
                    worse = SEVERITY_RANK[severity] > SEVERITY_RANK.get(old_sev, 0)
                    if severity != "resolved" and (worse or not present):
                        notify.append((iid, it, severity))
            marks = ",".join("?" * len(seen)) or "''"
            gone = c.execute(f"SELECT id, title, severity FROM play_console_issues WHERE listing_id=? AND"  # noqa: S608
                             f" present=1 AND issue_key NOT IN ({marks})", (lid, *seen)).fetchall()
            for g in gone:
                c.execute("UPDATE play_console_issues SET present=0, gone_at=? WHERE id=?", (now, g[0]))
                self._event(c, lid, now, "issue_gone", g[2], None, g[1])
        for iid, it, severity in notify:
            body = " · ".join(x for x in (it.get("status_text") or it.get("status_tr"),
                                          f"son tarih {it['deadline_text']}" if it.get("deadline_text") else None,
                                          it.get("detail")) if x)
            self.svc.notifications.create(
                "appstore.policy", f"{listing['_name']}: Play Console politika sorunu — {it.get('title')}"[:300],
                severity=_NOTIFY_SEVERITY.get(severity, "warning"), body_tr=body[:500] or None,
                project_id=listing["project_id"], entity_type="app_store_listing", entity_id=lid,
                dedupe_key=f"appstore.policy:{iid}:{it.get('status_code')}:{severity}", dedupe_hours=24 * 30)
        return new

    # --- elle bağlama -------------------------------------------------------------------------------------------
    def link(self, listing_id: int, url: str | None) -> dict[str, Any]:
        """Uygulamanın Play Console adresini elle bağlar (listede bulunamayan uygulama için) ya da kaldırır."""
        row = self.db.one("SELECT platform FROM app_store_listings WHERE id=? AND archived_at IS NULL", (listing_id,))
        if row is None or row["platform"] != "android":
            raise ConsoleError("Play Console bağlantısı yalnız Android uygulamalarında var")
        if not url or not url.strip():
            self._upsert(listing_id, link_source=None, app_id=None, developer_id=None)
            return {"linked": False}
        parsed = parse_console_url(url)
        if parsed is None:
            raise ConsoleError("Adres tanınmadı. Play Console'da uygulamayı açıp adres çubuğundaki "
                               "https://play.google.com/console/u/0/developers/…/app/… adresini yapıştırın.")
        self._upsert(listing_id, account_no=parsed["account"], developer_id=parsed["developer_id"],
                     app_id=parsed["app_id"], link_source="manual")
        return {"linked": True, **parsed}

    # --- ekran -----------------------------------------------------------------------------------------------------
    def summary(self, listing: dict[str, Any]) -> dict[str, Any] | None:
        """Liste satırı için kısa durum (yalnız Android). Okunmamış her değer None (kural 6)."""
        if listing.get("platform") != "android":
            return None
        st = self._state(int(listing["id"])) or {}
        code = st.get("status_code")
        info = describe_console(code)
        active = None
        worst = None
        if st.get("policy_read_at"):
            rows = self.db.query("SELECT severity FROM play_console_issues WHERE listing_id=? AND present=1 AND"
                                 " severity<>'resolved'", (listing["id"],))
            active = len(rows)
            worst = max((r["severity"] for r in rows), key=lambda s: SEVERITY_RANK.get(s, 0), default=None)
        return {"status_code": code, "status_tr": info["status_tr"], "tone": info["tone"],
                "status_text": st.get("status_text"), "status_read_at": st.get("status_read_at"),
                "policy_read_at": st.get("policy_read_at"), "active_issues": active, "worst": worst,
                "last_attempt_at": st.get("last_attempt_at"), "last_error": st.get("last_error"),
                "linked": bool(st.get("app_id")), "link_source": st.get("link_source")}

    def detail(self, listing: dict[str, Any]) -> dict[str, Any] | None:
        base = self.summary(listing)
        if base is None:
            return None
        st = self._state(int(listing["id"])) or {}
        try:
            review = json.loads(st.get("review_json") or "{}")
        except ValueError:
            review = {}
        issues = self.db.query(
            "SELECT id, title, status_code, status_text, severity, deadline, deadline_text, detail, first_seen_at,"
            " last_seen_at, present, gone_at FROM play_console_issues WHERE listing_id=? ORDER BY present DESC,"
            " CASE severity WHEN 'error' THEN 0 WHEN 'warning' THEN 1 WHEN 'unknown' THEN 2 WHEN 'info' THEN 3"
            " ELSE 4 END, COALESCE(deadline, '9999'), id LIMIT 200", (listing["id"],))
        for it in issues:
            it["present"] = bool(it["present"])
        events = self.db.query("SELECT at, kind, from_value, to_value, text FROM play_console_events WHERE"
                               " listing_id=? ORDER BY at DESC, id DESC LIMIT 100", (listing["id"],))
        for e in events:
            if e["kind"] == "status":
                e["from_tr"] = describe_console(e["from_value"])["status_tr"] if e["from_value"] else None
                e["to_tr"] = describe_console(e["to_value"])["status_tr"]
                e["tone"] = describe_console(e["to_value"])["tone"]
        url = None
        if st.get("app_id") and st.get("developer_id"):
            url = publishing_url(int(st.get("account_no") or 0), str(st["developer_id"]), str(st["app_id"]))
        sections = ("in_review", "ready", "not_sent", "rejected")
        return {**base, "review": {k: list(review.get(k) or []) for k in sections}, "issues": issues,
                "events": events, "console_url": url}


class ConsoleError(ValueError):
    pass
