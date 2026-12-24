# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sunucu kipi koruması (saf ASGI ara katmanı; SSE uyumlu).

1. Host başlığı yalnızca yapılandırılmış alan adı (PCC_PUBLIC_URL) ve konteyner içi sağlık kontrolü için localhost.
2. Origin varsa yalnızca kendi alan adı ve masaüstü uygulaması (Tauri) kabul edilir.
3. /api/* isteği oturum ister: tarayıcıda HttpOnly çerez, masaüstünde Bearer belirteci.
   Çerezle gelen değiştirici isteklerde 'X-PCC-Request: 1' başlığı zorunludur (CSRF koruması).
4. 2FA kurulumu bitmemiş oturum yalnızca 2FA kurulum uç noktalarına erişir; parolası sıfırlanmış (geçici parolalı)
   kullanıcı parolasını değiştirene kadar yalnızca parola değiştirme uç noktasına erişir.
5. Roller: izleyici yalnızca okur; düzenleyici yalnız EDITOR_WRITE listesindekileri değiştirir (varsayılan ret);
   yönetici her şeyi. ADMIN_ONLY yolları okuma dahil yalnız yöneticiye açıktır.
6. /api/agent/* yalnızca yerel ajan belirteciyle (agt_…).
7. Her yanıta güvenlik başlıkları (arama motoruna kapalı: X-Robots-Tag + robots.txt); arayüz sayfalarına sıkı CSP.
8. Tarayıcı erişimi kapalıysa (varsayılan) çerez okunmaz; yalnız masaüstü uygulamasının Bearer belirteci geçer.
9. Yakalanmamış hata (bu katmanda ya da uç noktada) izinli kökene CORS başlıklı JSON 500 olarak döner; başlıksız
   500'ü masaüstü penceresi okuyamaz ve "DevKubbe sunucusuna ulaşılamadı" (ağ hatası) gösterirdi.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from http.cookies import SimpleCookie
from typing import TYPE_CHECKING

import anyio

from pcc.context import current_agent, current_user
from pcc.i18n import translate
from pcc.security import TAURI_ORIGINS, UNEXPECTED_TR
from pcc.team import access
from pcc.updates import MAX_PACKAGE

if TYPE_CHECKING:
    from pcc.services import Services

SESSION_COOKIE = "pcc_session"
log = logging.getLogger("pcc.app")
PUBLIC_API = {
    ("GET", "/api/health/live"),
    ("GET", "/api/auth/status"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/login/totp"),
}
ENROLL_ALLOWED = ("/api/auth/me", "/api/auth/2fa/", "/api/auth/logout")
PASSWORD_CHANGE_ALLOWED = ("/api/auth/me", "/api/auth/password", "/api/auth/logout")
# Okuması da yalnız yöneticiye açık olanlar (taşıma paketi parola özetleri içerir, yedek tüm veritabanıdır).
ADMIN_ONLY = ("/api/users", "/api/agents/", "/api/transfer", "/api/backups", "/api/credentials",
              "/api/appstore/accounts",  # Faz 48: mağaza geliştirici hesapları (dış hesap)
              "/api/hosting",  # Faz 83: hosting/reseller panel bağlantıları — reseller listesi başkalarının alan adları
              "/api/setup/assistant",  # yapay zekâ ile kurulum: proje ekler, yardımcı başlatır
              "/api/terminal")  # Terminal: sunucuda kabuk açılmaz (servis ayrıca 400 döner)
# Düzenleyici varsayılan olarak hiçbir şeyi değiştiremez; yalnız bu listedeki yollar (tam eşleşme) açıktır.
# Yeni uç nokta eklenince buraya bilinçli olarak eklenmedikçe yalnız yönetici kullanır (güvenlik denetimi
# 2026-10-21: yasak listesi Coolify anahtarının, Google/Bing gönderimlerinin ve taşıma paketinin düzenleyiciye
# açık kalmasına yol açmıştı).
EDITOR_WRITE = tuple(re.compile(p) for p in (
    r"/api/projects/\d+/(crawl|findings/scan|security/scan|geo/scan|report|images/fetch|page-types/classify)",
    r"/api/projects/\d+/page-types/[^/]+",
    r"/api/projects/\d+/indexing/reasons/solve",
    # Faz 44: Claude düzeltmesi kişinin kendi bilgisayarında (ajan) çalışır; geri alma yalnız o bilgisayarın sahibi.
    r"/api/claude/projects/\d+/fix-runs", r"/api/claude/fix-runs/\d+/(review|revert)",
    # Faz 50: Yayın Merkezi'nde başarısız deploy için "Sorunu çöz" — aynı ajan/onay akışı.
    r"/api/claude/apps/\d+/deploy-fix-runs",
    # Faz 51: Kontrol Takvimi'nde "Görevi yap" — aynı ajan/onay akışı.
    r"/api/claude/calendar-items/\d+/fix-runs", r"/api/claude/calendar/run-all",
    r"/api/tasks/\d+/(assign|claim|release|comments)",  # Faz 42: ekip iş akışı
    r"/api/task-comments/\d+",
    r"/api/projects/\d+/uitest/coverage/(run|retest|approve|unapprove)",
    r"/api/findings/.+",
    r"/api/tasks/\d+/(transition|package|verify)",
    r"/api/calendar/.+",
    r"/api/blog/.+",
    r"/api/blog-strategies/\d+",  # Faz 70: makale stratejisi kaydedenin kendi bilgisayarındaki kopyaya yazılır
    r"/api/localrepo/.+",
    r"/api/strategies/.+", r"/api/strategy-assignments(/\d+)?", r"/api/strategy-setup",
    r"/api/rules/.+", r"/api/rule-engine/suite",
    r"/api/gsc/opportunities/\d+/transition",
    r"/api/impact/calendar",
    # Faz 56: SEO Çalışmaları — not ve çizelge (dış etki yok). Arşivleme (/archive) yalnız yönetici.
    r"/api/seo-works", r"/api/seo-works/\d+", r"/api/seo-works/\d+/projects/\d+",
    # Faz 56b: yayın yerleri (yalnız kayıt; dış siteye istek atılmaz) ve takip.csv içe aktarma.
    r"/api/seo-works/\d+/projects/\d+/links(/import)?", r"/api/seo-works/\d+/links/\d+",
    r"/api/notifications/read",
    # Faz 59: Gelen Mesajlar — mesajın durumu/notu (yalnız DevKubbe'de; siteye yazılmaz) ve şimdi çek (anahtarlı GET).
    # Bağlantı ekleme/anahtar değiştirme ve sınama (/api/inbox/sources) yalnız yönetici.
    r"/api/inbox/messages/\d+", r"/api/inbox/mark-read", r"/api/inbox/poll",
    # Faz 69: Gündem Radarı — konu kararı/notu (yalnız DevKubbe'de), "Makale yazdır" (işi başlatanın kendi ajanında,
    # taslak yazar; commit/push yok) ve kaynakları şimdi oku (robots'a uyan GET). Kaynak ekleme/düzenleme/sınama,
    # proje ayarları ve "şimdi değerlendir" (Claude maliyeti) yalnız yönetici. Faz 75: "Yazıyı bağla"/bağlantıyı
    # kaldır da yalnız DevKubbe kaydıdır (depoya/siteye yazılmaz).
    r"/api/radar/topics/\d+/(status|article|dismiss|posts|posts/remove)", r"/api/radar/fetch",
    # Faz 64: Kontrol Kuyruğu — kayıt ekleme, hücre/durum/not (yalnız DevKubbe'de; siteye yazılmaz), UI testi ve
    # "Claude'a incelet" (salt-okunur tarayıcı oturumu, işi başlatanın kendi ajanında; takvimdeki gibi). Proje başına
    # otomatik besleme kipi (/api/review/settings/<id>) yalnız gürültü süzgecidir, dış etkisi yoktur.
    r"/api/review/items", r"/api/review/items/\d+/(status|cells|note|uitest)", r"/api/review/bulk",
    r"/api/review/inspect", r"/api/review/settings/\d+", r"/api/review/templates/complete",
    r"/api/jobs",  # iş türü ayrıca denetlenir (routes.create_job: EDITOR_JOB_KINDS)
    # Faz 47: Uygulama Mağazası İzleme — yalnız Play/App Store'un halka açık uçlarına GET, hesap/ağ etkisi yok.
    r"/api/projects/\d+/appstore", r"/api/appstore/\d+", r"/api/appstore/\d+/check",
    # Faz 48: bağlı hesaptan elle eşitleme (yalnız okuma). Hesap bağlama/ayırma ve Apple analitik isteği yöneticide.
    r"/api/apps", r"/api/apps/\d+/sync",  # hesap seçimi (account_id) uç noktada yöneticiye sınırlı
    # Faz 48b: Play Console okuma (/api/apps/console/read, /api/apps/<id>/console/read) ve elle bağlama
    # (/api/apps/<id>/console-link) bilinçli olarak burada YOK: ortak Chrome profili / dış hesap → yalnız yönetici.
))
_MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
_SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=()"),
    # Sunucu adresi arama motorlarında görünmesin (ret yanıtları dahil her yanıtta)
    (b"x-robots-tag", b"noindex, nofollow, noarchive, nosnippet"),
]
_ROBOTS = b"User-agent: *\nDisallow: /\n"
# İstek gövdesi sınırı (bayt). Giriş uçları küçük; ajanın eski GSC yüklemesi kendi 300 MB sınırını uygular.
_BODY_LIMIT_AUTH = 64 * 1024
_BODY_LIMIT_DEFAULT = 4 * 1024 * 1024
_BODY_UNLIMITED = re.compile(r"/api/agent/jobs/\d+/legacy-gsc")
# Ajan çağrı sonucu: UI testi ekran görüntüsü (base64) ve Claude düzeltmesinin farkı büyük olabilir (Faz 44).
_BODY_LIMIT_AGENT_RESULT = 24 * 1024 * 1024
_AGENT_RESULT = re.compile(r"/api/agent/calls/\d+/complete")
# Faz 52: yöneticinin yüklediği masaüstü kurulum paketi (yalnız yönetici; boyut `updates.MAX_PACKAGE`).
_UPDATE_UPLOAD = re.compile(r"/api/updates/upload/[^/]+")


class _BodyTooLarge(Exception):
    pass


def body_limit(path: str) -> int | None:
    if _BODY_UNLIMITED.fullmatch(path):
        return None
    if _AGENT_RESULT.fullmatch(path):
        return _BODY_LIMIT_AGENT_RESULT
    if _UPDATE_UPLOAD.fullmatch(path):
        return MAX_PACKAGE
    return _BODY_LIMIT_AUTH if path.startswith("/api/auth/") else _BODY_LIMIT_DEFAULT
_UI_CSP = (b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
           b"font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; "
           b"object-src 'none'")
_CORS = [
    (b"access-control-allow-headers", b"authorization, content-type, x-pcc-request"),
    (b"access-control-allow-methods", b"GET, POST, PUT, PATCH, DELETE, OPTIONS"),
    (b"access-control-max-age", b"600"),
    (b"vary", b"Origin"),
]


def permitted(role: str, method: str, path: str) -> bool:
    if path.startswith("/api/auth/"):
        return True  # kendi oturumu, parolası ve 2FA'sı
    if role == "admin":
        return True
    if path.startswith(ADMIN_ONLY):
        return False
    if method in ("GET", "HEAD"):
        return True
    return role == "editor" and any(p.fullmatch(path) for p in EDITOR_WRITE)


class ServerGuard:
    def __init__(self, app: Callable[..., Awaitable[None]], *, svc: Services, allowed_hosts: frozenset[str],
                 allowed_origins: frozenset[str], hsts: bool, cookies: bool = True) -> None:
        self.app = app
        self.svc = svc
        self.allowed_hosts = allowed_hosts
        self.origins = allowed_origins | TAURI_ORIGINS
        self.hsts = hsts
        self.cookies = cookies  # tarayıcı erişimi kapalıysa çerezli oturum hiç okunmaz (yalnız Bearer)

    async def __call__(self, scope: dict, receive, send) -> None:
        if scope["type"] != "http":
            await self._handle(scope, receive, send)
            return
        started = False

        async def tracking_send(message: dict) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self._handle(scope, receive, tracking_send)
        except Exception:
            # Ör. iş parçacığı açılamadı (RuntimeError: can't start new thread), veritabanı hatası.
            if started:
                raise
            log.exception("Beklenmeyen hata")
            origin = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k.lower() == b"origin"), None)
            cors = [(b"access-control-allow-origin", origin.encode()), *_CORS] if origin in self.origins else []
            await _reject(send, scope, 500, UNEXPECTED_TR, cors)

    async def _handle(self, scope: dict, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        host = headers.get("host", "").lower()
        if host.split(":")[0] not in self.allowed_hosts and host not in self.allowed_hosts:
            await _reject(send, scope, 421, "Geçersiz Host başlığı")
            return
        origin = headers.get("origin")
        if origin is not None and origin not in self.origins:
            await _reject(send, scope, 403, "İzin verilmeyen kaynak (Origin)")
            return
        method = scope.get("method", "GET")
        path: str = scope.get("path", "")
        # İzinli bir kökenden (ör. masaüstü uygulaması) gelen isteğe verilen ret yanıtı da CORS başlığı taşımalı;
        # yoksa tarayıcı motoru 401'i okuyamaz, ağ hatası sanır ve arayüz giriş ekranına dönemez.
        cors = [(b"access-control-allow-origin", origin.encode()), *_CORS] if origin else []
        if scope["type"] == "http" and method == "OPTIONS" and origin:
            await send({"type": "http.response.start", "status": 204, "headers": cors})
            await send({"type": "http.response.body", "body": b""})
            return
        if scope["type"] == "http" and method in ("GET", "HEAD") and path == "/robots.txt":
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-type", b"text/plain; charset=utf-8"), *_SECURITY_HEADERS]})
            await send({"type": "http.response.body", "body": _ROBOTS if method == "GET" else b""})
            return

        user_token = agent_token = None
        is_api = path.startswith("/api/")
        if is_api and (method, path) not in PUBLIC_API:
            auth = headers.get("authorization", "")
            bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            if path.startswith("/api/agent/"):
                agent = await anyio.to_thread.run_sync(self.svc.auth.authenticate_agent, bearer) if bearer else None
                if agent is None:
                    await _reject(send, scope, 401, "Geçersiz ya da kapatılmış ajan belirteci", cors)
                    return
                agent_token = current_agent.set(agent)
            else:
                cookie_token = _cookie(headers.get("cookie", "")) if self.cookies else ""
                token = bearer or cookie_token
                if cookie_token and not bearer and method in _MUTATING and headers.get("x-pcc-request") != "1":
                    await _reject(send, scope, 403, "İstek doğrulanamadı (CSRF koruması)", cors)
                    return
                info = await anyio.to_thread.run_sync(self.svc.auth.authenticate, token) if token else None
                if info is None:
                    await _reject(send, scope, 401, "Oturum açmanız gerekiyor", cors)
                    return
                if info.scope == "enroll" and not path.startswith(ENROLL_ALLOWED):
                    await _reject(send, scope, 403, "Devam etmek için iki adımlı doğrulamayı (2FA) kurun", cors)
                    return
                if info.scope == "full" and info.must_change_password and not path.startswith(PASSWORD_CHANGE_ALLOWED):
                    await _reject(send, scope, 403, "Devam etmek için parolanızı değiştirin", cors)
                    return
                if not permitted(info.role, method, path):
                    await _reject(send, scope, 403, "Bu işlem için yetkiniz yok", cors)
                    return
                if info.role != "admin" and (wanted := access.requested_projects(path, scope.get("query_string", b""))):
                    allowed = await anyio.to_thread.run_sync(access.visible_projects_for, self.svc.db, info.user_id,
                                                             info.role)
                    if allowed is not None and not wanted <= allowed:
                        await _reject(send, scope, 404, "Proje bulunamadı ya da bu projenin üyesi değilsiniz", cors)
                        return
                user_token = current_user.set(info)

        limit = body_limit(path) if scope["type"] == "http" else None
        if limit is not None:
            length = headers.get("content-length", "")
            if length.isdigit() and int(length) > limit:
                await _reject(send, scope, 413, "İstek çok büyük", cors)
                return
            receive = _limited(receive, limit)
        started = False

        async def send_wrapper(message: dict) -> None:
            nonlocal started
            if getattr(receive, "exceeded", False):
                # FastAPI gövde okuma hatasını kendi 400'üne çevirir; yerine Türkçe 413 gönderilir
                if message["type"] == "http.response.start":
                    started = True
                    await _reject(send, scope, 413, "İstek çok büyük", cors)
                return
            if message["type"] == "http.response.start":
                started = True
                extra = list(_SECURITY_HEADERS)
                if is_api:
                    extra.append((b"cache-control", b"no-store"))
                else:
                    extra.append((b"content-security-policy", _UI_CSP))
                if self.hsts:
                    extra.append((b"strict-transport-security", b"max-age=31536000"))
                if origin:
                    extra += [(b"access-control-allow-origin", origin.encode()), *_CORS]
                message = {**message, "headers": [*message.get("headers", []), *extra]}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper if scope["type"] == "http" else send)
        except _BodyTooLarge:
            if not started:
                await _reject(send, scope, 413, "İstek çok büyük", cors)
        finally:
            if user_token is not None:
                current_user.reset(user_token)
            if agent_token is not None:
                current_agent.reset(agent_token)


def _limited(receive, limit: int):
    """Content-Length'siz (parçalı) gövdeleri de sayar; sınır aşılınca uygulama okumayı bırakır (413)."""
    total = 0

    async def wrapped() -> dict:
        nonlocal total
        message = await receive()
        if message["type"] == "http.request":
            total += len(message.get("body", b""))
            if total > limit:
                wrapped.exceeded = True  # type: ignore[attr-defined]
                raise _BodyTooLarge
        return message

    wrapped.exceeded = False  # type: ignore[attr-defined]
    return wrapped


def _cookie(header: str) -> str:
    if not header:
        return ""
    jar = SimpleCookie()
    try:
        jar.load(header)
    except Exception:
        return ""
    morsel = jar.get(SESSION_COOKIE)
    return morsel.value if morsel else ""


async def _reject(send, scope: dict, status: int, detail: str, extra: list | None = None) -> None:
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 4401 if status == 401 else 4403})
        return
    body = json.dumps({"detail": translate(detail)}, ensure_ascii=False).encode("utf-8")  # Faz 92: seçili dil
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json; charset=utf-8"), (b"cache-control", b"no-store"),
                            *_SECURITY_HEADERS, *(extra or [])]})
    await send({"type": "http.response.body", "body": body})
