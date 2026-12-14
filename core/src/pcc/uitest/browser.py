# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gerçek UI testi: bilgisayarda kurulu Microsoft Edge (yoksa Google Chrome) görünmez kipte, CDP ile sürülür.

Ek paket ya da indirilen tarayıcı yoktur (Playwright yerine `pcc.indexing.chrome.Cdp`). Her çalıştırma kendi
geçici profilini kullanır (kullanıcının tarayıcı profiline, çerezine dokunulmaz) ve bitince profil silinir.

Siteye etkisi: yalnız GET (sayfa ve kaynakları, normal bir ziyaret gibi), sayfalar sırayla açılır ve iki sayfa
açılışı arasında en az `PAGE_GAP_S` beklenir. User-Agent tarayıcınınkine "ProjectControlCenter (UI testi)"
eklenmiş hâlidir. Form gönderilmez, bağlantıya tıklanmaz.

Ölçülenler (sayfa yüklendikten sonra, ilk ekran ve aşağı doğru en çok `CONTRAST_SCREENS` ekran):
- yatay taşma: sayfa genişliği görüntü alanını aşıyor mu, taşan öğeler hangileri;
- kontrast: görünür metin rengi ile gerçekte arkasında kalan zemin (WCAG 2.x oranı; görsel/gradyan üstündeki
  metin ölçülemez, sayılmaz);
- konsol: JavaScript hataları, console.error ve yüklenemeyen kaynaklar;
- ilk ekranın JPEG görüntüsü.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from pcc import __version__
from pcc.indexing.chrome import Cdp, ChromeError, reachable
from pcc.uitest.runner import BrowserUnavailable, UiCheckResult, UiTestError

log = logging.getLogger("pcc.uitest")

PAGE_GAP_S = 1.0          # iki sayfa açılışı arasında en az bekleme (tarama bütçesiyle aynı)
LOAD_TIMEOUT_S = 30.0     # sayfanın "complete" olması için en çok bekleme
SETTLE_S = 1.5            # yüklendikten sonra geç gelen içerik/hatalar için bekleme
THEME_SETTLE_S = 0.6      # tema değiştikten sonra bekleme
CONTRAST_SCREENS = 4      # kontrast için taranan ekran sayısı (ilk ekran + 3 aşağı)
MAX_ITEMS = 10            # sonuç başına en çok kontrast/konsol/taşma kaydı

# Cihaz ön ayarları: genişlik, yükseklik, piksel oranı, mobil (dokunmatik + mobil görüntü alanı).
DEVICES: dict[str, tuple[int, int, float, bool]] = {
    "mobile": (390, 844, 3.0, True),
    "mobile-landscape": (844, 390, 3.0, True),
    "tablet": (820, 1180, 2.0, True),
    "desktop": (1440, 900, 1.0, False),
}


def browser_path() -> str | None:
    """Edge öncelikli (Windows'ta her zaman kurulu), yoksa Chrome. PCC_UITEST_BROWSER ile değiştirilebilir."""
    override = os.environ.get("PCC_UITEST_BROWSER")
    if override:
        return override if os.path.exists(override) else None
    roots = [os.environ.get(k) for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    for sub in (("Microsoft", "Edge", "Application", "msedge.exe"), ("Google", "Chrome", "Application", "chrome.exe")):
        for root in roots:
            if root:
                cand = os.path.join(root, *sub)
                if os.path.exists(cand):
                    return cand
    for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


# --- sayfa betikleri --------------------------------------------------------------------------------------
_DESCRIBE = r"""
const describe = (el) => {
  let s = el.tagName.toLowerCase();
  if (el.id) s += "#" + el.id;
  const cls = typeof el.className === "string" ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 2) : [];
  if (cls.length) s += "." + cls.join(".");
  return s.slice(0, 80);
};
"""

OVERFLOW_JS = "(() => {" + _DESCRIBE + r"""
  const de = document.documentElement, body = document.body;
  if (!body) return { overflow: false, items: [] };
  const vw = de.clientWidth;
  const sw = Math.max(de.scrollWidth, body.scrollWidth);
  const clip = (el) => ["hidden", "clip"].includes(getComputedStyle(el).overflowX);
  if (sw <= vw + 1 || clip(de) || clip(body)) return { overflow: false, width: sw, viewport: vw, items: [] };
  const clipped = (el) => {
    for (let p = el.parentElement; p && p !== body && p !== de; p = p.parentElement) {
      if (getComputedStyle(p).overflowX !== "visible") return true;
    }
    return false;
  };
  const items = [];
  const all = body.querySelectorAll("*");
  for (let i = 0; i < all.length && i < 5000 && items.length < __MAX__; i++) {
    const el = all[i];
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    if (r.right <= vw + 1 && r.left >= -1) continue;
    if (clipped(el)) continue;
    const p = el.parentElement;
    if (p && p !== body) {
      const pr = p.getBoundingClientRect();
      if (pr.right > vw + 1 || pr.left < -1) continue;   // yalnız taşmayı başlatan en dış öğe
    }
    items.push(describe(el) + " (" + Math.round(Math.max(r.right - vw, -r.left)) + " px)");
  }
  return { overflow: true, width: sw, viewport: vw, items };
})()
""".replace("__MAX__", str(MAX_ITEMS))

CONTRAST_JS = "(() => {" + _DESCRIBE + r"""
  const cv = document.createElement("canvas"); cv.width = cv.height = 1;
  const cx = cv.getContext("2d", { willReadFrequently: true });
  const rgba = (c) => {
    cx.clearRect(0, 0, 1, 1); cx.fillStyle = "#000"; cx.fillStyle = c; cx.fillRect(0, 0, 1, 1);
    const d = cx.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255];
  };
  const over = (top, bottom) => {
    const a = top[3] + bottom[3] * (1 - top[3]);
    if (!a) return [0, 0, 0, 0];
    return [0, 1, 2].map((i) => (top[i] * top[3] + bottom[i] * bottom[3] * (1 - top[3])) / a).concat([a]);
  };
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
  };
  const hex = (c) => "#" + c.slice(0, 3).map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
  const scheme = getComputedStyle(document.documentElement).colorScheme || "";
  const darkCanvas = scheme.trim() === "dark"
    || (scheme.includes("dark") && matchMedia("(prefers-color-scheme: dark)").matches);
  const canvasColor = darkCanvas ? [18, 18, 18, 1] : [255, 255, 255, 1];
  const MEDIA = new Set(["IMG", "VIDEO", "CANVAS", "PICTURE", "SVG", "IFRAME", "OBJECT", "EMBED"]);
  const CLIP = new Set(["hidden", "clip", "scroll", "auto"]);
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  let n, checked = 0;
  while ((n = walker.nextNode()) && checked < 4000) {
    const text = n.nodeValue.replace(/\s+/g, " ").trim();
    if (text.length < 2) continue;
    const el = n.parentElement;
    if (!el || seen.has(el) || ["SCRIPT", "STYLE", "NOSCRIPT", "OPTION"].includes(el.tagName)) continue;
    seen.add(el);
    if (el.closest("[aria-hidden='true']")) continue;   // süs metni: ekran okuyucudan da gizli
    const range = document.createRange(); range.selectNodeContents(n);
    const r = range.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    // Üstteki atalardan biri kırpıyorsa (overflow: hidden/clip/scroll/auto) görünür alanı onunla kesiştir;
    // kapalı akordiyon (grid-rows-[0fr] + overflow-hidden) gibi sıfıra inen alan elenir.
    let vLeft = 0, vTop = 0, vRight = innerWidth, vBottom = innerHeight;
    for (let a = el; a && a !== document.documentElement; a = a.parentElement) {
      const as = getComputedStyle(a);
      if (CLIP.has(as.overflowX) || CLIP.has(as.overflowY)) {
        const ar = a.getBoundingClientRect();
        vLeft = Math.max(vLeft, ar.left); vTop = Math.max(vTop, ar.top);
        vRight = Math.min(vRight, ar.right); vBottom = Math.min(vBottom, ar.bottom);
      }
    }
    const cLeft = Math.max(r.left, vLeft), cTop = Math.max(r.top, vTop);
    const cRight = Math.min(r.right, vRight), cBottom = Math.min(r.bottom, vBottom);
    if (cRight - cLeft < 2 || cBottom - cTop < 2) continue;   // kırpılmış, görünmüyor
    if (cBottom <= 0 || cTop >= innerHeight || cRight <= 0 || cLeft >= innerWidth) continue;   // ekran dışı
    if (el.checkVisibility && !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const cs = getComputedStyle(el);
    if (parseFloat(cs.opacity) < 0.1 || cs.textShadow !== "none") continue;
    checked++;
    const x = Math.min(Math.max(cLeft + Math.min(cRight - cLeft, 40) / 2, 0), innerWidth - 1);
    const y = Math.min(Math.max(cTop + (cBottom - cTop) / 2, 0), innerHeight - 1);
    const stack = document.elementsFromPoint(x, y);
    const idx = stack.findIndex((e) => e === el || el.contains(e) || e.contains(el));
    if (idx !== 0) continue;   // ölçülemiyor ya da üstünü başka öğe (çerez bandı, kaplama) örtüyor
    // Zemin, o noktadaki yığından değil metni içeren en yakın OPAK atadan hesaplanır: kardeş bir etiket
    // hapı (.blog-callout-label gibi) ya da pointer-events:none bulanık kaplama yığına girip yanlış zemin
    // vermesin; aranan tek şey metnin GERÇEKTEN üzerinde durduğu katmandır.
    const layers = [];
    let unknown = false, solid = false;
    for (let a = el; a; a = a.parentElement) {
      const s = a === el ? cs : getComputedStyle(a);
      if (a !== el && MEDIA.has(a.tagName.toUpperCase())) { unknown = true; break; }
      if (s.backgroundImage && s.backgroundImage !== "none") { unknown = true; break; }
      if (s.backdropFilter && s.backdropFilter !== "none") { unknown = true; break; }
      const bg = rgba(s.backgroundColor);
      if (bg[3] > 0) { layers.push(bg); if (bg[3] >= 0.999) { solid = true; break; } }
    }
    if (unknown) continue;
    let bg = solid ? [0, 0, 0, 0] : canvasColor;
    for (let i = layers.length - 1; i >= 0; i--) bg = over(layers[i], bg);
    const fg = over(rgba(cs.color), bg);
    const l1 = lum(fg), l2 = lum(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const size = parseFloat(cs.fontSize), weight = parseInt(cs.fontWeight, 10) || 400;
    const need = size >= 24 || (size >= 18.66 && weight >= 700) ? 3 : 4.5;
    if (ratio + 0.005 < need) {
      out.push({ text: text.slice(0, 40), ratio: Math.round(ratio * 100) / 100, need,
                 fg: hex(fg), bg: hex(bg), el: describe(el) });
    }
  }
  return { checked, issues: out };
})()
"""

CONSOLE_SOURCES_IGNORED = ("violation", "intervention")


def _console_errors(events: list[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    for ev in events:
        method, p = ev.get("method"), ev.get("params", {})
        text = ""
        if method == "Runtime.exceptionThrown":
            d = p.get("exceptionDetails", {})
            text = (d.get("exception", {}).get("description") or d.get("text") or "").split("\n")[0]
        elif method == "Runtime.consoleAPICalled" and p.get("type") == "error":
            parts = []
            for a in p.get("args", []):
                v = a.get("value", a.get("description", ""))
                parts.append(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
            text = " ".join(parts).split("\n")[0]
        elif method == "Log.entryAdded":
            e = p.get("entry", {})
            if e.get("level") != "error" or e.get("source") in CONSOLE_SOURCES_IGNORED:
                continue
            text = e.get("text", "")
            if e.get("url") and e["url"] not in text:
                text = f"{text} — {e['url']}"
        if text and text.strip():
            text = text.strip()[:240]
            if text not in out:
                out.append(text)
    return out[:MAX_ITEMS]


class EdgeUiTestRunner:
    """Bir çalıştırma boyunca tek tarayıcı; `close()` ile kapanır. Aynı adres + cihazda tema değişirken sayfa
    yeniden yüklenmez (siteye istek yarıya iner)."""

    def __init__(self, *, dark_method: str = "prefers-color-scheme", dark_selector: str | None = None,
                 work_dir: Path | None = None, exe: str | None = None) -> None:
        self.exe = exe or browser_path()
        if not self.exe:
            raise BrowserUnavailable("UI testi için Microsoft Edge ya da Google Chrome bulunamadı")
        self.dark_method = dark_method
        self.dark_selector = (dark_selector or "").strip() or "html.dark"
        self.work_dir = work_dir
        self._proc: subprocess.Popen[bytes] | None = None
        self._profile: str | None = None
        self._cdp: Cdp | None = None
        self._session: str | None = None
        self._loaded: tuple[str, str] | None = None
        self._last_load = 0.0
        self._base_ua = ""
        self._doc_status: int | None = None
        # Açılamayan adres + cihaz: koyu tema için aynı sayfa yeniden istenmez, aynı hata yazılır.
        self._failed: dict[tuple[str, str], str] = {}
        # Son sayfa açılışında gelen olaylar: konsol hataları sayfanındır, aynı açılıştaki her temaya yazılır.
        self._load_events: list[dict[str, Any]] = []

    # --- yaşam döngüsü --------------------------------------------------------------------------------
    def _start(self) -> None:
        if self._cdp is not None:
            return
        port = _free_port()
        if self.work_dir is not None:
            self.work_dir.mkdir(parents=True, exist_ok=True)
        self._profile = tempfile.mkdtemp(prefix="uitest-", dir=self.work_dir)
        args = [self.exe, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={self._profile}",
                "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
                "--disable-background-networking", "--disable-component-update", "--mute-audio",
                "--hide-scrollbars", "--disable-features=Translate,msEdgeSidebarV2,EdgeCollections",
                "about:blank"]
        kwargs: dict[str, Any] = {"close_fds": True}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
        self._proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, **kwargs)
        end = time.time() + 30
        while not reachable(port):
            if self._proc.poll() is not None or time.time() > end:
                self.close()
                raise BrowserUnavailable("Tarayıcı görünmez kipte başlatılamadı")
            time.sleep(0.3)
        try:
            cdp = Cdp(port)
            self._cdp = cdp
            self._base_ua = str(cdp.cmd("Browser.getVersion").get("userAgent", "")).replace("HeadlessChrome", "Chrome")
            target = cdp.cmd("Target.createTarget", {"url": "about:blank"})["targetId"]
            self._session = cdp.cmd("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            for domain in ("Page", "Runtime", "Log", "Network"):
                cdp.cmd(f"{domain}.enable", session=self._session)
            cdp.events = []
        except ChromeError as exc:
            self.close()
            raise BrowserUnavailable(f"Tarayıcıya bağlanılamadı: {exc}") from exc

    def close(self) -> None:
        if self._cdp is not None:
            with contextlib.suppress(Exception):
                self._cdp.cmd("Browser.close", timeout=5)
            self._cdp.close()
            self._cdp = None
        if self._proc is not None:
            with contextlib.suppress(Exception):
                self._proc.wait(timeout=10)
            if self._proc.poll() is None:
                self._proc.kill()
                with contextlib.suppress(Exception):
                    self._proc.wait(timeout=5)
            self._proc = None
        if self._profile:
            # Yalnız bu çalıştırmanın geçici profili silinir; tarayıcı geç bırakırsa sonraki temizlikte gider.
            shutil.rmtree(self._profile, ignore_errors=True)
            self._profile = None

    # --- yardımcılar --------------------------------------------------------------------------------
    def _cmd(self, method: str, params: dict[str, Any] | None = None, timeout: float = 30) -> dict[str, Any]:
        assert self._cdp is not None
        try:
            return self._cdp.cmd(method, params, self._session, timeout=timeout)
        except ChromeError as exc:
            raise UiTestError(f"Tarayıcı komutu başarısız ({method}): {exc}") from exc

    def _js(self, expression: str, timeout: float = 30) -> Any:
        r = self._cmd("Runtime.evaluate", {"expression": expression, "returnByValue": True}, timeout=timeout)
        if "exceptionDetails" in r:
            raise UiTestError("Sayfa içi ölçüm betiği çalışmadı")
        return r.get("result", {}).get("value")

    def _ua(self, device: str) -> str:
        base = self._base_ua or "Mozilla/5.0"
        if device in ("mobile", "mobile-landscape"):
            base = (base.replace("(Windows NT 10.0; Win64; x64)", "(Linux; Android 14; K)")
                    .replace(" Safari/", " Mobile Safari/"))
        elif device == "tablet":
            base = base.replace("(Windows NT 10.0; Win64; x64)", "(Linux; Android 14; K)")
        return f"{base} ProjectControlCenter/{__version__} (UI testi)"

    def _apply_theme(self, theme: str) -> None:
        dark = theme == "dark"
        self._cmd("Emulation.setEmulatedMedia",
                  {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})
        if self.dark_method == "class-localstorage":
            tag, _, classes = self.dark_selector.partition(".")
            names = [c for c in classes.split(".") if c] or ["dark"]
            target = json.dumps(tag or "html")
            self._js(f"(() => {{ const el = document.querySelector({target}) || document.documentElement;"
                     f" for (const c of {json.dumps(names)}) el.classList.toggle(c, {json.dumps(dark)}); }})()")

    def _load(self, url: str, device: str, theme: str) -> None:
        assert self._cdp is not None and self._cdp.events is not None
        width, height, dpr, mobile = DEVICES[device]
        wait = PAGE_GAP_S - (time.time() - self._last_load)
        if wait > 0:
            time.sleep(wait)
        self._cmd("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": dpr, "mobile": mobile,
            "screenOrientation": {"type": "landscapePrimary" if width > height else "portraitPrimary",
                                  "angle": 90 if width > height else 0}})
        self._cmd("Emulation.setTouchEmulationEnabled", {"enabled": mobile})
        self._cmd("Emulation.setUserAgentOverride", {"userAgent": self._ua(device), "acceptLanguage": "tr-TR,tr;q=0.9"})
        self._cmd("Emulation.setEmulatedMedia",
                  {"features": [{"name": "prefers-color-scheme", "value": "dark" if theme == "dark" else "light"}]})
        self._cdp.events.clear()
        self._loaded = None
        self._last_load = time.time()
        nav = self._cmd("Page.navigate", {"url": url}, timeout=LOAD_TIMEOUT_S)
        if nav.get("errorText"):
            raise UiTestError(f"Sayfa açılamadı: {nav['errorText']}")
        end = time.time() + LOAD_TIMEOUT_S
        while True:
            try:
                state = self._js("document.readyState", timeout=10)
            except UiTestError:
                state = None
            if state == "complete":
                break
            if time.time() > end:
                raise UiTestError(f"Sayfa {int(LOAD_TIMEOUT_S)} sn içinde yüklenmedi")
            self._cdp.drain(0.4)
        self._cdp.drain(SETTLE_S)
        self._doc_status = None
        for ev in self._cdp.events:
            p = ev.get("params", {})
            if ev.get("method") == "Network.responseReceived" and p.get("type") == "Document":
                self._doc_status = int(p.get("response", {}).get("status") or 0) or None
                break
        if self._doc_status is not None and self._doc_status >= 400:
            raise UiTestError(f"Sayfa HTTP {self._doc_status} döndü")
        self._loaded = (url, device)

    def _contrast(self) -> tuple[list[str], int]:
        issues: dict[str, str] = {}
        checked = 0
        total_h = int(self._js("Math.max(document.documentElement.scrollHeight,"
                               " document.body ? document.body.scrollHeight : 0)") or 0)
        view_h = int(self._js("innerHeight") or 1)
        for i in range(CONTRAST_SCREENS):
            if i and i * view_h >= total_h:
                break
            self._js(f"window.scrollTo({{top: {i * view_h}, behavior: 'instant'}})")
            assert self._cdp is not None
            self._cdp.drain(0.25)
            res = self._js(CONTRAST_JS) or {}
            checked += int(res.get("checked") or 0)
            for it in res.get("issues", []):
                key = f"{it['el']}|{it['fg']}|{it['bg']}"
                if key not in issues:
                    ratio = f"{it['ratio']:.2f}".replace(".", ",")
                    need = str(it["need"]).replace(".", ",")
                    issues[key] = (f"\u201c{it['text']}\u201d {ratio}:1 < {need}:1"
                                   f" ({it['fg']} / {it['bg']}) · {it['el']}")
        self._js("window.scrollTo({top: 0, behavior: 'instant'})")
        return list(issues.values())[:MAX_ITEMS], checked

    # --- UiTestRunner -------------------------------------------------------------------------------
    def run(self, url: str, device: str, theme: str) -> UiCheckResult:
        if device not in DEVICES:
            raise UiTestError(f"Bilinmeyen cihaz: {device}")
        self._start()
        assert self._cdp is not None and self._cdp.events is not None
        if (url, device) in self._failed:
            raise UiTestError(self._failed[(url, device)])
        if self._loaded == (url, device):
            self._cdp.events.clear()
            self._apply_theme(theme)
            self._cdp.drain(THEME_SETTLE_S)
        else:
            try:
                self._load(url, device, theme)
            except UiTestError as exc:
                self._failed[(url, device)] = str(exc)
                raise
            if self.dark_method == "class-localstorage":
                self._apply_theme(theme)
                self._cdp.drain(THEME_SETTLE_S)
            self._load_events = list(self._cdp.events)
            self._cdp.events.clear()
        events = self._load_events + list(self._cdp.events)
        overflow = self._js(OVERFLOW_JS) or {}
        contrast, checked = self._contrast()
        shot = self._cmd("Page.captureScreenshot", {"format": "jpeg", "quality": 60}, timeout=30).get("data")
        image = base64.b64decode(shot) if shot else None
        return UiCheckResult(
            screenshot_hash=hashlib.sha256(image).hexdigest() if image else "",
            has_overflow=bool(overflow.get("overflow")),
            contrast_issues=contrast,
            console_errors=_console_errors(events),
            screenshot=image,
            details={"overflow_items": overflow.get("items", []), "page_width": overflow.get("width"),
                     "viewport_width": overflow.get("viewport"), "text_checked": checked,
                     "http_status": self._doc_status},
        )
