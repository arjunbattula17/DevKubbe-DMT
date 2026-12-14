# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sunucu kipinde (Faz 44/45) yerel kaynak isteyen çalıştırıcıların ajan vekilleri.

Sunucudaki iş kodu (UI testi, Search Console okuma/gönderme, Play Console okuma) değişmeden kalır: tarayıcı adımı
yerine bu vekiller kullanılır, adım uygun ajanda yürütülür ve sonuç/olaylar burada aynı geri çağrılarla yeniden
oynatılır.
"""

from __future__ import annotations

import base64
import secrets
from collections.abc import Callable
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from pcc.agents import caps
from pcc.agents.hub import AgentCallError
from pcc.indexing.chrome import ChromeError, NotLoggedIn
from pcc.uitest.runner import BrowserUnavailable, UiCheckResult, UiTestError

if TYPE_CHECKING:
    from pcc.services import Services


class AgentUiTestRunner:
    """`UiTestRunner`: her (adres, cihaz, tema) bir ajan çağrısı; tarayıcı ajanda oturum boyunca açık kalır."""

    def __init__(self, svc: Services, cfg: dict[str, Any]) -> None:
        self.svc = svc
        self.cfg = cfg
        self.session = secrets.token_hex(8)
        self.agent_id: int | None = None  # ilk çağrıyı alan ajan; oturum (açık tarayıcı) onda

    def run(self, url: str, device: str, theme: str) -> UiCheckResult:
        info: dict[str, Any] = {}
        try:
            out = self.svc.hub.call(
                "uitest.check", {"session": self.session, "url": url, "device": device, "theme": theme,
                                 "dark_method": self.cfg.get("dark_mode_method"),
                                 "dark_selector": self.cfg.get("dark_mode_selector")},
                needs=(caps.UITEST,), agent_id=self.agent_id, title_tr="UI testi", timeout=180, claim_wait=30,
                on_claimed=info.update)
        except AgentCallError as exc:
            raise UiTestError(f"Ajan: {exc}") from exc
        self.agent_id = self.agent_id or info.get("agent_id")
        if out.get("error_kind") == "browser":
            raise BrowserUnavailable(str(out.get("error")))
        if out.get("error_kind"):
            raise UiTestError(str(out.get("error")))
        shot = out.get("screenshot_b64")
        return UiCheckResult(str(out.get("screenshot_hash") or ""), bool(out.get("has_overflow")),
                             list(out.get("contrast_issues") or []), list(out.get("console_errors") or []),
                             screenshot=base64.b64decode(shot) if shot else None, details=out.get("details") or {})

    def close(self) -> None:
        if self.agent_id is None:
            return
        # Kapatma hatası çalıştırma sonucunu değiştirmez; ajan boşta kalan oturumu kendisi de kapatır.
        with suppress(Exception):
            self.svc.hub.call("uitest.close", {"session": self.session}, needs=(caps.UITEST,),
                              agent_id=self.agent_id, title_tr="UI testi: tarayıcıyı kapat", timeout=30,
                              claim_wait=10)


def _raise_chrome(out: Any) -> Any:
    if isinstance(out, dict) and out.get("_error"):
        if out["_error"] == "not_logged_in":
            raise NotLoggedIn(str(out.get("message") or "Chrome'da Google'a giriş yapılmamış"))
        raise ChromeError(str(out.get("message") or "Chrome hatası"))
    return out


class AgentChromeRequester:
    """`IndexRequester`: Search Console'a giriş yapılmış Chrome profili `chrome-gsc` yetkili ajandadır (Faz 45).
    Ajan yalnız okur; "Düzeltmeyi doğrula" tıklaması da yalnız onaylı işte, sunucunun isteğiyle bir kez yapılır."""

    def __init__(self, svc: Services) -> None:
        self.svc = svc

    def _call(self, method: str, args: dict[str, Any], *, title: str, timeout: float = 3600,
              on_event: Callable[[dict[str, Any]], None] | None = None,
              stop: Callable[[], bool] | None = None) -> Any:
        try:
            out = self.svc.hub.call(method, args, needs=(caps.CHROME_GSC,), title_tr=title, timeout=timeout,
                                    claim_wait=30, on_event=on_event, check_cancel=stop)
        except AgentCallError as exc:
            raise ChromeError(f"Ajan: {exc}") from exc
        return _raise_chrome(out)

    def check_login(self) -> dict[str, Any]:
        return self._call("chrome.check", {}, title="Chrome: Google girişi kontrolü", timeout=120)

    def request(self, items: list[tuple[str, str]], on_result: Callable[[str, str, str, str | None], None], *,
                target: int, accounts: dict[str, int], stop: Callable[[], bool]) -> dict[str, int]:
        def on_event(evt: dict[str, Any]) -> None:
            if evt.get("type") == "result":
                on_result(str(evt["prop"]), str(evt["url"]), str(evt["result"]), evt.get("message"))

        out = self._call("chrome.request", {"items": [list(i) for i in items], "target": target,
                                            "accounts": accounts}, title="Search Console: dizine ekleme isteği",
                         on_event=on_event, stop=stop)
        return {str(k): int(v) for k, v in (out.get("accounts") or {}).items()}

    def read_reports(self, props: list[str], accounts: dict[str, int],
                     on_result: Callable[[str, dict[str, Any]], None], stop: Callable[[], bool]) -> dict[str, int]:
        def on_event(evt: dict[str, Any]) -> None:
            if evt.get("type") == "report":
                on_result(str(evt["prop"]), dict(evt.get("result") or {}))

        out = self._call("chrome.read_reports", {"props": props, "accounts": accounts},
                         title="Search Console: sayfa dizine ekleme raporu", on_event=on_event, stop=stop)
        return {str(k): int(v) for k, v in (out.get("accounts") or {}).items()}

    def read_reason(self, prop: str, reason_tr: str, item_key: str | None, account: int,
                    examples_max: int) -> dict[str, Any]:
        return self._call("chrome.read_reason", {"prop": prop, "reason_tr": reason_tr, "item_key": item_key,
                                                 "account": account, "examples_max": examples_max},
                          title="Search Console: neden ayrıntısı", timeout=600)

    def read_reasons(self, items: list[tuple[Any, str, str, str | None, int]], examples_max: int,
                     on_result: Callable[[Any, dict[str, Any]], None], stop: Callable[[], bool]) -> None:
        keys = [it[0] for it in items]

        def on_event(evt: dict[str, Any]) -> None:
            i = evt.get("i")
            if evt.get("type") == "reason" and isinstance(i, int) and 0 <= i < len(keys):
                on_result(keys[i], dict(evt.get("result") or {}))

        self._call("chrome.read_reasons", {"items": [[i, *it[1:]] for i, it in enumerate(items)],
                                           "examples_max": examples_max},
                   title="Search Console: neden ayrıntıları", on_event=on_event, stop=stop)

    def validate_fix(self, prop: str, item_key: str | None, account: int,
                     reason_tr: str | None = None) -> dict[str, Any]:
        return self._call("chrome.validate_fix", {"prop": prop, "item_key": item_key, "account": account,
                                                  "reason_tr": reason_tr},
                          title="Search Console: Düzeltmeyi doğrula", timeout=600)


class AgentPlayConsoleReader:
    """`PlayConsoleReader` (Faz 48b): Play Console'a giriş yapılmış ortak Chrome profili `chrome-gsc` yetkili
    ajandadır. Ajan yalnız okur (gezinme + sayfa metni); her uygulamanın sonucu olay olarak gelir, saklama, bildirim
    ve denetim kaydı sunucuda yapılır."""

    def __init__(self, svc: Services) -> None:
        self.svc = svc

    def read_apps(self, packages: list[str], known: dict[str, dict[str, Any]],
                  on_result: Callable[[str, dict[str, Any]], None], stop: Callable[[], bool]) -> None:
        def on_event(evt: dict[str, Any]) -> None:
            if evt.get("type") == "app" and isinstance(evt.get("package"), str):
                on_result(evt["package"], dict(evt.get("result") or {}))

        try:
            out = self.svc.hub.call("playconsole.read", {"packages": packages, "known": known},
                                    needs=(caps.CHROME_GSC,), title_tr="Play Console: inceleme ve politika durumu",
                                    timeout=3600, claim_wait=30, on_event=on_event, check_cancel=stop)
        except AgentCallError as exc:
            raise ChromeError(f"Ajan: {exc}") from exc
        _raise_chrome(out)
