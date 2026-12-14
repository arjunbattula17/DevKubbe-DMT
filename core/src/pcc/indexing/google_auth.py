# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Google OAuth (masaüstü/"installed" istemci) — Search Console okuma + sitemap gönderme yetkisi.

- İstemci dosyası (client_secret.json, "installed" türü) gsc-panel'den kopyalanır ya da elle yapıştırılır;
  kimlik deposunda `google-oauth-client` etiketiyle şifreli durur.
- Giriş: PKCE'li yerel geri dönüş (127.0.0.1:<rastgele port>) akışı, arka plan iş parçacığında, 300 sn zaman
  aşımıyla. Belirteç (refresh_token dahil) `google-oauth-token` etiketiyle şifreli saklanır; erişim belirteci
  süresi dolunca kendiliğinden yenilenir.
- Ağ istekleri yalnızca Google'ın OAuth uç noktalarına gider; testlerde `transport` (httpx2.MockTransport) verilir.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import secrets
import threading
import time
import webbrowser
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlencode, urlsplit

from pcc.logsetup import register_secret
from pcc.timeutil import iso, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from collections.abc import Callable

    from pcc.services import Services

log = logging.getLogger("pcc.google")

CLIENT_LABEL = "google-oauth-client"
TOKEN_LABEL = "google-oauth-token"  # noqa: S105 — kimlik bilgisi etiketi, gizli değer değil
SCOPES = ("https://www.googleapis.com/auth/webmasters", "openid", "email")
MISSING_SCOPE_TR = ("Google izin ekranında Search Console izni verilmedi. Yeniden \"Google'a bağlan\" deyin ve "
                    "Search Console izin kutusunu işaretleyip devam edin")
AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105 — adres, gizli değer değil
LOGIN_TIMEOUT = 300.0


class GoogleAuthError(RuntimeError):
    pass


def parse_client_secret(text: str) -> dict[str, Any]:
    """client_secret.json içeriğini doğrular; yalnızca masaüstü ("installed") istemcisi kabul edilir."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise GoogleAuthError("İstemci dosyası JSON değil") from exc
    if not isinstance(data, dict):
        raise GoogleAuthError("İstemci dosyası tanınmadı")
    if data.get("type") == "service_account":
        raise GoogleAuthError("Bu bir hizmet hesabı dosyası; masaüstü OAuth istemcisi (installed) gerekiyor")
    if "web" in data:
        raise GoogleAuthError("Bu bir 'web' istemcisi; Google Cloud'da 'Masaüstü uygulaması' türünde istemci "
                              "oluşturulmalı")
    inst = data.get("installed")
    if not isinstance(inst, dict) or not inst.get("client_id") or not inst.get("client_secret"):
        raise GoogleAuthError("İstemci dosyasında 'installed.client_id' ve 'client_secret' bulunamadı")
    return {"client_id": str(inst["client_id"]), "client_secret": str(inst["client_secret"]),
            "project_id": inst.get("project_id")}


def _jwt_email(id_token: str | None) -> str | None:
    """Belirteç uç noktasından TLS ile doğrudan gelen id_token'ın e-posta alanı (imza doğrulaması gerekmez)."""
    if not id_token or id_token.count(".") < 2:
        return None
    payload = id_token.split(".")[1]
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (ValueError, TypeError):
        return None
    email = data.get("email")
    return str(email) if email else None


class GoogleAuth:
    def __init__(self, svc: Services, *, transport: Any = None,
                 open_browser: Callable[[str], Any] | None = None) -> None:
        self.svc = svc
        self.transport = transport
        self.open_browser = open_browser or webbrowser.open
        self._lock = threading.Lock()
        self._login: dict[str, Any] = {"state": "idle"}
        self._server: HTTPServer | None = None
        self._cache: dict[str, Any] | None = None   # çözülmüş belirteç (bellek içi)

    # --- istemci dosyası -------------------------------------------------------------------------------
    def client_configured(self) -> bool:
        return self.svc.db.one("SELECT 1 FROM credentials WHERE label=?", (CLIENT_LABEL,)) is not None

    def set_client_secret(self, text: str, *, source: str = "elle", actor: str = "kullanici") -> dict[str, Any]:
        info = parse_client_secret(text)
        self.svc.credentials.put(CLIENT_LABEL, "google_oauth_client",
                                 json.dumps({"client_id": info["client_id"], "client_secret": info["client_secret"]}),
                                 {"project_id": info["project_id"], "source": source})
        self.svc.audit.record("google.client_secret", f"Google OAuth istemcisi kaydedildi ({source})",
                              actor_type="user", actor=actor, entity_type="credential", entity_id=CLIENT_LABEL,
                              risk="B", details={"project_id": info["project_id"], "source": source})
        return {"project_id": info["project_id"]}

    def client_id(self) -> str | None:
        return self._client().get("client_id") if self.client_configured() else None

    def _client(self) -> dict[str, str]:
        if not self.client_configured():
            raise GoogleAuthError("Google OAuth istemci dosyası girilmemiş (gsc-panel'den aktar ya da yapıştır)")
        return json.loads(self.svc.credentials.get_secret(CLIENT_LABEL))

    # --- belirteç -----------------------------------------------------------------------------------
    def connected(self) -> bool:
        return self.svc.db.one("SELECT 1 FROM credentials WHERE label=?", (TOKEN_LABEL,)) is not None

    def _http(self):
        import httpx2

        return httpx2.Client(transport=self.transport, timeout=httpx2.Timeout(30.0, connect=10.0),
                             headers={"User-Agent": "PCC/1.0 (Search Console)"})

    def _token_request(self, form: dict[str, str]) -> dict[str, Any]:
        try:
            with self._http() as h:
                r = h.post(TOKEN_URI, data=form)
        except Exception as exc:
            raise GoogleAuthError(f"Google'a ulaşılamadı ({type(exc).__name__})") from exc
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code >= 400:
            err = data.get("error") if isinstance(data, dict) else None
            if err == "invalid_grant":
                raise GoogleAuthError("Google oturumu geçersiz ya da iptal edilmiş; yeniden giriş yapın")
            raise GoogleAuthError(f"Google belirteç isteğini reddetti ({err or f'HTTP {r.status_code}'})")
        return data

    def _store_token(self, data: dict[str, Any], previous: dict[str, Any] | None = None) -> dict[str, Any]:
        token = {
            "access_token": data["access_token"],
            "refresh_token": data.get("refresh_token") or (previous or {}).get("refresh_token"),
            "expiry": iso(utcnow() + timedelta(seconds=int(data.get("expires_in", 3600)) - 60)),
            "scope": data.get("scope") or (previous or {}).get("scope") or " ".join(SCOPES),
            "email": _jwt_email(data.get("id_token")) or (previous or {}).get("email"),
        }
        register_secret(token["access_token"])
        if token["refresh_token"]:
            register_secret(token["refresh_token"])
        self.svc.credentials.put(TOKEN_LABEL, "google_oauth_token", json.dumps(token),
                                 {"email": token["email"], "scope": token["scope"]})
        self._cache = token
        return token

    def _token(self) -> dict[str, Any]:
        if self._cache is None:
            if not self.connected():
                raise GoogleAuthError("Google hesabı bağlı değil (İndeksleme → Bağlantılar → Google'a giriş)")
            self._cache = json.loads(self.svc.credentials.get_secret(TOKEN_LABEL))
        return self._cache

    def access_token(self) -> str:
        """Geçerli erişim belirteci; süresi dolmuşsa refresh_token ile yeniler."""
        with self._lock:
            tok = self._token()
            if parse_iso(tok["expiry"]) > utcnow():
                return tok["access_token"]
            if not tok.get("refresh_token"):
                raise GoogleAuthError("Yenileme belirteci yok; yeniden giriş yapın")
            client = self._client()
            data = self._token_request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
                                        "client_id": client["client_id"], "client_secret": client["client_secret"]})
            return self._store_token(data, tok)["access_token"]

    def invalidate(self) -> None:
        """Erişim belirteci API'de 401 aldıysa bir sonraki çağrıda yenilensin."""
        with self._lock:
            if self._cache is not None:
                self._cache = {**self._cache, "expiry": iso(utcnow() - timedelta(seconds=1))}

    def has_write_scope(self) -> bool:
        try:
            scope = self._token().get("scope") or ""
        except GoogleAuthError:
            return False
        return "auth/webmasters " in f"{scope} " or scope.endswith("auth/webmasters")

    # --- giriş akışı ----------------------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        meta: dict[str, Any] = {}
        if self.connected():
            try:
                meta = self.svc.credentials.describe(TOKEN_LABEL)["meta"]
            except Exception:
                meta = {}
        login = {k: v for k, v in self._login.items() if k != "verifier"}
        return {"client_configured": self.client_configured(), "connected": self.connected(),
                "email": meta.get("email"), "scope": meta.get("scope"), "can_submit_sitemaps": self.has_write_scope(),
                "login": login}

    def start_login(self, *, actor: str = "kullanici", timeout: float = LOGIN_TIMEOUT) -> dict[str, Any]:
        """Masaüstünde giriş bu bilgisayarın tarayıcısında yapılır. Sunucu kipinde (Faz 45) aynı akış girişi
        başlatan yöneticinin bağlı bilgisayarında (yerel ajan) yürür: PKCE doğrulayıcısı, `state` ve istemci gizli
        değeri sunucuda kalır; ajan yalnız 127.0.0.1 geri dönüşünü dinleyip yetki kodunu döndürür, belirteç
        değişimini sunucu yapar."""
        from pcc.context import resolve_actor

        client = self._client()
        actor = resolve_actor(actor) or actor  # giriş arka planda biter; kişi istek bağlamındayken belirlenir
        agent_user: int | None = None
        if self.svc.cfg.server:
            from pcc.agents.hub import user_id_of

            agent_user = user_id_of(self.svc, actor)
            if agent_user is None or not self.svc.hub.can_serve((), user_id=agent_user):
                raise GoogleAuthError("Google girişi sizin bilgisayarınızın tarayıcısında yapılır: DevKubbe masaüstü "
                                      "uygulamasını açıp bu bilgisayarı sunucuya bağlayın (Ayarlar → Yerel ajan)")
        with self._lock:
            if self._login.get("state") == "waiting":
                return self.status()["login"]
            verifier = secrets.token_urlsafe(64)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            state = secrets.token_urlsafe(24)
            params = {"client_id": client["client_id"], "response_type": "code", "scope": " ".join(SCOPES),
                      "access_type": "offline", "prompt": "consent", "code_challenge": challenge,
                      "code_challenge_method": "S256", "state": state}
            self._login = {"state": "waiting", "started_at": now_iso(), "auth_url": None, "error_tr": None,
                           "where": "agent" if agent_user is not None else "local"}

        opened = threading.Event()

        def on_url(url: str) -> None:
            with self._lock:
                self._login = {**self._login, "auth_url": url}

        def open_browser(url: str) -> Any:
            try:
                return self.open_browser(url)
            finally:
                opened.set()

        def run() -> None:
            try:
                if agent_user is None:
                    got = loopback_code(params, timeout=timeout, open_browser=open_browser, on_url=on_url)
                else:
                    from pcc.agents.hub import AgentCallError, AgentUnavailable

                    def on_event(evt: dict[str, Any]) -> None:
                        if evt.get("type") == "auth_url" and str(evt.get("url", "")).startswith(AUTH_URI + "?"):
                            on_url(str(evt["url"]))

                    def on_claimed(info: dict[str, Any]) -> None:
                        with self._lock:
                            self._login = {**self._login, "agent": info.get("name")}

                    try:
                        got = self.svc.hub.call("oauth.loopback", {"params": params, "timeout": timeout},
                                                user_id=agent_user, title_tr="Google girişi", timeout=timeout + 60,
                                                claim_wait=30, on_event=on_event, on_claimed=on_claimed)
                    except (AgentUnavailable, AgentCallError) as exc:
                        raise GoogleAuthError(f"Google girişi bilgisayarınızda başlatılamadı: {exc}") from exc
                    got = {**got, "agent_name": self._login.get("agent")} if isinstance(got, dict) else {}
                self._complete(got, state=state, verifier=verifier, client=client, actor=actor)
            except GoogleAuthError as exc:
                self._finish("error", str(exc))
            except Exception:
                log.exception("Google girişi beklenmeyen hata")
                self._finish("error", "Beklenmeyen hata; ayrıntılar log dosyasında")

        threading.Thread(target=run, name="google-login", daemon=True).start()
        if agent_user is None:
            opened.wait(5.0)  # dinleyici açılıp tarayıcı çağrılınca yanıt dönsün (adres arayüzde de görünür)
        return self.status()["login"]

    def _complete(self, got: dict[str, Any], *, state: str, verifier: str, client: dict[str, str],
                  actor: str) -> None:
        """Yetki kodunu (yerel dinleyiciden ya da ajandan) belirteçle değiştirir."""
        if got.get("timeout"):
            raise GoogleAuthError("Giriş 5 dakika içinde tamamlanmadı; yeniden deneyin")
        if got.get("cancelled"):
            raise GoogleAuthError("Google girişi iptal edildi")
        if got.get("error"):
            raise GoogleAuthError(f"Google girişi iptal edildi ya da reddedildi ({str(got['error'])[:80]})")
        redirect = str(got.get("redirect_uri") or "")
        if got.get("state") != state or not got.get("code") or not _LOOPBACK.fullmatch(redirect):
            raise GoogleAuthError("Güvenlik denetimi başarısız (state uyuşmuyor); yeniden deneyin")
        data = self._token_request({"grant_type": "authorization_code", "code": str(got["code"]),
                                    "client_id": client["client_id"], "client_secret": client["client_secret"],
                                    "redirect_uri": redirect, "code_verifier": verifier})
        granted = str(data.get("scope") or "")
        if granted and "auth/webmasters" not in granted:
            # Google'ın izin ekranında Search Console kutusu ayrı işaretlenir; boş geçilirse belirteç yalnız e-posta
            # iznini taşır ve her API çağrısı 403 döner. Böyle bir belirteç saklanmaz.
            raise GoogleAuthError(MISSING_SCOPE_TR)
        tok = self._store_token(data)
        self.svc.audit.record("google.login", f"Google hesabı bağlandı ({tok.get('email') or '?'})",
                              actor_type="user", actor=actor, entity_type="credential", entity_id=TOKEN_LABEL,
                              risk="B", details={"scope": tok["scope"], "agent": got.get("agent_name")})
        self._finish("done", None)

    def _finish(self, state: str, error: str | None) -> None:
        with self._lock:
            self._login = {**self._login, "state": state, "error_tr": error, "finished_at": now_iso()}
            if state == "done":
                self._login.pop("auth_url", None)
            self._server = None

    def logout(self, *, actor: str = "kullanici") -> dict[str, Any]:
        with self._lock:
            self.svc.credentials.delete(TOKEN_LABEL)
            self._cache = None
            self._login = {"state": "idle"}
        self.svc.audit.record("google.logout", "Google hesabı bağlantısı kaldırıldı", actor_type="user", actor=actor,
                              entity_type="credential", entity_id=TOKEN_LABEL, risk="B")
        return self.status()


_LOOPBACK = re.compile(r"http://127\.0\.0\.1:\d{2,5}/")
_DONE_OK = "Google bağlantısı tamamlandı. Bu sekmeyi kapatıp DevKubbe'ye dönebilirsiniz."
_DONE_FAIL = "Google girişi tamamlanamadı. DevKubbe'ye dönüp yeniden deneyin."


def loopback_code(params: dict[str, str], *, timeout: float = LOGIN_TIMEOUT,
                  cancelled: Callable[[], bool] | None = None, open_browser: Callable[[str], Any] | None = None,
                  on_url: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Bu bilgisayarda geçici 127.0.0.1 dinleyicisi açar, izin adresini (`params` + bu dinleyicinin adresi)
    tarayıcıda açar ve Google'ın geri dönüşünü bekler. Dönüş: `{code, state, redirect_uri}` ya da
    `{error}` / `{timeout: True}` / `{cancelled: True}`. Belirteç değişimi burada yapılmaz (istemci gizli değeri
    ve PKCE doğrulayıcısı bu işlevi çağırana aittir)."""
    result: dict[str, str] = {}
    done = threading.Event()
    state = params.get("state", "")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            q = parse_qs(urlsplit(self.path).query)
            if "code" not in q and "error" not in q:
                self.send_response(404)
                self.end_headers()
                return
            result.update({k: v[0] for k, v in q.items()})
            ok = q.get("state", [""])[0] == state and "code" in q
            body = ("<html><meta charset='utf-8'><body style='font-family:sans-serif'><h2>"
                    + (_DONE_OK if ok else _DONE_FAIL) + "</h2></body></html>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

        def log_message(self, *args: Any) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 1.0
    redirect = f"http://127.0.0.1:{server.server_address[1]}/"
    allowed = {"client_id", "response_type", "scope", "access_type", "prompt", "code_challenge",
               "code_challenge_method", "state", "login_hint"}
    url = AUTH_URI + "?" + urlencode({**{k: str(v) for k, v in params.items() if k in allowed},
                                      "redirect_uri": redirect})
    try:
        if on_url is not None:
            on_url(url)
        try:
            (open_browser or webbrowser.open)(url)
        except Exception:
            log.warning("Tarayıcı açılamadı; adres arayüzde gösteriliyor")
        end = time.monotonic() + timeout
        while not done.is_set() and time.monotonic() < end:
            if cancelled is not None and cancelled():
                return {"cancelled": True}
            server.handle_request()
    finally:
        server.server_close()
    if not done.is_set():
        return {"timeout": True}
    if result.get("error"):
        return {"error": result["error"][:80]}
    return {"code": result.get("code", ""), "state": result.get("state", ""), "redirect_uri": redirect}
