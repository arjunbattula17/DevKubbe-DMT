# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Claude CLI'yi gerçekten çalıştıran katman (Faz 36, Faz 39'da görünür/etkileşimli terminale geçildi).
`claude`, dosya düzenlemeye ve yalnızca izinli derleme/kontrol komutlarına açık, commit/push/silme/dal
değişikliğine tamamen kapalı bir oturum olarak, kullanıcının görüp devam ettirebileceği ayrı bir konsol
penceresinde başlatılır (bkz. `run_interactive`).

Güvenlik üç katmanlıdır (hepsi birlikte):
1. `--tools` ile yalnız Read/Edit/Write/Glob/Grep/Bash açılır (NotebookEdit, WebFetch, Agent yok). Faz 51b:
   takvimin canlı kontrolünde (`profile="check"`) ayrıca WebFetch/WebSearch ve tarayıcı MCP'sinin okuyan araçları
   (`tool_lists`). Faz 64: Kontrol Kuyruğu incelemesinde (`profile="inspect"`) Edit/Write/Bash hiç açılmaz.
2. `--allowedTools`/`--disallowedTools` ile Bash yalnızca derleme/kontrol ve salt-okunur git komutlarına
   izin verir; git commit/push/reset/checkout/switch/restore/stash ve rm açıkça yasaklanır — bunlar Claude
   tarafından önerilse de sorulmadan REDDEDİLİR (disallowedTools), kullanıcının onayına hiç düşmez.
3. Oturum varsayılan izin kipinde (`--permission-mode default`) açılır: listede olmayan her araç
   kullanımını Claude CLI kendi penceresinde kullanıcıya sorar, kullanıcı kendi gözüyle görüp onaylar/
   reddeder — `--dangerously-skip-permissions` KULLANILMAZ, otomatik kabul de yoktur.
   İstisna (kullanıcı kararı): Kontrol Takvimi oturumları (`auto=True`) `--permission-mode auto` ile
   açılır — listede olmayan araçlara Claude'un güvenlik sınıflandırıcısı karar verir; yasak liste (1. ve 2.
   katman) aynen geçerlidir, `bypassPermissions` yine kullanılmaz. Bu oturumlar yeni bir oturum kimliğiyle
   (`--session-id`, önceki konuşma taşınmaz) başlar ve Claude turu son satırda `DONE_MARKER` ile bitirince PCC
   pencereyi kapatır (`_StopHookListener`), böylece sıradaki takvim oturumu açılabilir.
Ayrıca çağıran taraf (fix_service.py) HEAD'i ve git status'u öncesi/sonrası karşılaştırır; commit asla
olmaz ama olursa da hata olarak işaretlenir (savunma derinliği).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import secrets
import shutil
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Protocol

from pcc.claude import policy

log = logging.getLogger("pcc.claude.runner")

ALLOWED_TOOLS: tuple[str, ...] = (
    "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git branch --show-current:*)",
    "Bash(npm run build:*)", "Bash(npm run lint:*)", "Bash(npm run typecheck:*)", "Bash(npx tsc:*)",
    "Bash(pnpm build:*)", "Bash(pnpm run build:*)", "Bash(pnpm lint:*)", "Bash(pnpm exec tsc:*)",
    "Bash(pnpm typecheck:*)", "Bash(yarn build:*)", "Bash(yarn lint:*)", "Bash(ruff check:*)",
    "Bash(uv run pytest:*)", "Bash(uv run ruff:*)",
)
# Web araçlı profillerde (check) yalnız bunlar sorulmadan çalışır. Derleme/test komutları (npm run build, uv run
# pytest…) deponun package.json/conftest.py'sindeki her şeyi çalıştırır; web sayfası/haber metni dış girdidir ve
# Claude'u "build betiğini değiştir, sonra çalıştır" yönünde kandırabilir (istem enjeksiyonu → komut çalıştırma).
READONLY_ALLOWED_TOOLS: tuple[str, ...] = (
    "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git branch --show-current:*)",
)
DISALLOWED_TOOLS: tuple[str, ...] = (
    "Bash(git diff --output:*)", "Bash(git log --output:*)",
    "Bash(git commit:*)", "Bash(git push:*)", "Bash(git reset:*)", "Bash(git checkout:*)",
    "Bash(git switch:*)", "Bash(git restore:*)", "Bash(git stash:*)", "Bash(git branch:*)",
    "Bash(git rebase:*)", "Bash(git merge:*)", "Bash(git clean:*)", "Bash(git tag:*)",
    # Alt komuttan önce gelen genel seçenekler yukarıdaki kalıpları atlatır (`git -C . push`).
    "Bash(git -C:*)", "Bash(git -c:*)", "Bash(git --git-dir:*)", "Bash(git --work-tree:*)",
    "Bash(rm:*)", "Bash(rd:*)", "Bash(del:*)", "Bash(Remove-Item:*)",
)
# ToolSearch her listede olmalı: `--tools` ToolSearch'ü dışlarsa Claude CLI bağlı tüm MCP araçlarının (claude.ai
# bağlayıcıları dahil) tanımını her çağrıda bağlama yükler. Çok araçlı tek bir bağlayıcı bile bağlamı doldurur; bağlam
# sıkıştırılamaz ("Autocompact is thrashing") ve oturum iş yapmadan maliyet üretir. ToolSearch yalnız araç
# tanımı arar; izin listesinde olmayan MCP aracı yine sorulur (-p kipinde reddedilir).
TOOLS: tuple[str, ...] = ("Read", "Edit", "Write", "Glob", "Grep", "Bash", "ToolSearch")

# Faz 51b: Kontrol Takvimi'nin canlı kontrol maddeleri için "check" profili. Claude canlı siteyi kendisi kontrol
# eder: WebFetch/WebSearch ve kullanıcının Claude ayarlarındaki tarayıcı MCP sunucularının (brave-canli,
# chrome-devtools) yalnız okuyan araçları sorulmadan çalışır. Tıklama, form doldurma, betik çalıştırma gibi sayfayı
# değiştirebilecek araçlar izin listesinde yoktur; kullanılırsa Claude CLI pencerede kullanıcıya sorar.
PROFILES: tuple[str, ...] = ("fix", "check", "inspect")
WEB_TOOLS: tuple[str, ...] = ("WebFetch", "WebSearch")
BROWSER_MCP_SERVERS: tuple[str, ...] = ("brave-canli", "chrome-devtools")
BROWSER_READ_TOOLS: tuple[str, ...] = tuple(
    f"mcp__{server}__{tool}" for server in BROWSER_MCP_SERVERS
    for tool in ("navigate_page", "new_page", "list_pages", "select_page", "take_snapshot", "wait_for",
                 "list_console_messages", "list_network_requests", "get_network_request", "take_screenshot"))

# Faz 64: Kontrol Kuyruğu'nda "Claude'a incelet" için "inspect" profili. Claude sayfayı yalnız tarayıcıda inceler:
# yerleşik araçlardan yalnız okuyanlar açılır (Edit/Write/Bash YOK — dosya değiştiremez), tarayıcının okuyan araçlarına
# ek olarak görüntü alanı/tema öykünmesi (`emulate`, `resize_page`) sorulmadan çalışır. Tıklama, form, betik
# (`evaluate_script`) izin listesinde yoktur.
INSPECT_TOOLS: tuple[str, ...] = ("Read", "Glob", "Grep", "ToolSearch", *WEB_TOOLS)
BROWSER_VIEW_TOOLS: tuple[str, ...] = tuple(
    f"mcp__{server}__{tool}" for server in BROWSER_MCP_SERVERS for tool in ("emulate", "resize_page"))

# Otomatik kapanan oturumlarda (takvim) Claude'un işi bitirince yazdığı son satır. Yalnız turu bitiren asistan
# mesajında (Stop hook'unun `last_assistant_message`'ı) aranır: istemde ve ara mesajlarda geçmesi pencereyi kapatmaz.
DONE_MARKER = "[PCC-GOREV-BITTI]"
DONE_GRACE_S = 3.0  # işaret görüldükten sonra kayıt/hook'ların bitmesi için beklenen süre


def tool_lists(profile: str = "fix") -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(--tools, --allowedTools). Yasak liste (DISALLOWED_TOOLS) her profilde aynıdır."""
    if profile not in PROFILES:
        raise ClaudeRunError(f"Bilinmeyen araç profili: {profile}")
    if profile == "check":
        return TOOLS + WEB_TOOLS, READONLY_ALLOWED_TOOLS + WEB_TOOLS + BROWSER_READ_TOOLS
    if profile == "inspect":
        return INSPECT_TOOLS, ("Read", "Glob", "Grep", *WEB_TOOLS, *BROWSER_READ_TOOLS, *BROWSER_VIEW_TOOLS)
    return TOOLS, ALLOWED_TOOLS


class ClaudeRunError(ValueError):
    pass


class ClaudeRunTimeout(ClaudeRunError):
    pass


class ClaudeRunCancelled(ClaudeRunError):
    pass


class ClaudeRunner(Protocol):
    def run(self, repo_path: Path, prompt: str, *, timeout_s: int,
            check_cancel: Any = None) -> dict[str, Any]: ...


def build_command(claude_exe: str, prompt: str) -> list[str]:
    """`prompt` ilk pozisyonel argüman olmalı: `--allowedTools`/`--tools` değişken sayıda değer alır,
    prompt onlardan SONRA gelirse bu listelere yutulur (`--print` o zaman prompt'u bulamaz)."""
    cmd = [claude_exe, "-p", prompt, "--output-format", "json",
          "--permission-mode", "acceptEdits", "--permission-prompts", "none",
          "--tools", ",".join(TOOLS)]
    cmd += ["--allowedTools", *ALLOWED_TOOLS]
    cmd += ["--disallowedTools", *DISALLOWED_TOOLS]
    return cmd


def build_ask_command(claude_exe: str, *, model: str, system_prompt: str) -> list[str]:
    """Faz 69 (Gündem Radarı): araçsız, tek turluk değerlendirme. İstem stdin'den gider (Windows komut satırı 32K
    karakterle sınırlı). `--tools ""` hiçbir araç açmaz; `--strict-mcp-config` hiçbir MCP sunucusunu yüklemez — bu
    yüzden ToolSearch kuralının (bkz. TOOLS) gerekçesi burada yoktur: araç tanımı bağlama hiç girmez (sabit
    yük küçük kalır). `--setting-sources project` kullanıcının hook'larını (SessionStart vb.)
    çalıştırmaz; çalışma klasörü boş bir klasördür (proje ayarı da yok). Varsayılan sistem istemi yerine kısa bir
    editör istemi verilir; oturum diske yazılmaz."""
    return [claude_exe, "-p", "--output-format", "json", "--model", model, "--tools", "", "--strict-mcp-config",
            "--setting-sources", "project", "--no-session-persistence", "--disable-slash-commands",
            "--system-prompt", system_prompt]


def _settings_error(path: Path) -> str | None:
    """Claude ayar dosyası okunamıyorsa nedeni; dosya yoksa, boşsa ya da geçerliyse None."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        return "dosya okunamadı"
    if not text.strip():
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return f"satır {exc.lineno}, sütun {exc.colno}: geçersiz JSON"
    except RecursionError:
        return "geçersiz JSON"
    return None if isinstance(data, dict) else "geçersiz JSON"


def setting_sources(repo_path: Path) -> str | None:
    """Bozuk ayar dosyasında Claude CLI açılışta "Settings Error" sorusunu sorar ve cevap bekler; takvim oturumu
    orada asılı kalır, sıradakiler açılmaz. Yerel dosya (`settings.local.json`) bozuksa
    dönen `--setting-sources` değeri onu atlar ("Continue without these settings" ile aynı sonuç). Depodaki
    `settings.json` bozuksa atlanmaz, hata verilir: `project` kaynağı çıkarılırsa projenin CLAUDE.md'si de yüklenmez."""
    folder = repo_path / ".claude"
    if error := _settings_error(folder / "settings.json"):
        raise ClaudeRunError(f"Claude ayar dosyası bozuk, oturum açılmadı: {folder / 'settings.json'} ({error})")
    if error := _settings_error(folder / "settings.local.json"):
        log.warning("Bozuk Claude ayar dosyası atlandı: %s (%s)", folder / "settings.local.json", error)
        return "user,project"
    return None


def build_interactive_command(claude_exe: str, prompt: str, profile: str = "fix", *,
                              session_id: str | None = None, settings: str | None = None,
                              sources: str | None = None) -> list[str]:
    """Görünür/etkileşimli oturum: `-p`/`--output-format json` yok (TTY gerektirir, JSON sonuç olmaz),
    `--permission-mode`/`--permission-prompts` yok (varsayılan kip: kullanıcı kendi penceresinde onaylar).
    `prompt` yine ilk pozisyonel argüman — ilk mesaj olarak gönderilir, sonra oturum açık kalır.
    `session_id` verilirse (takvim) oturum o kimlikle, auto izin kipinde açılır; `settings` bitişi bildiren
    Stop hook'udur (bkz. modül docstring'i, `_StopHookListener`)."""
    tools, allowed = tool_lists(profile)
    cmd = [claude_exe, prompt]
    if session_id:
        cmd += ["--session-id", session_id, "--permission-mode", "auto"]
    if settings:
        cmd += ["--settings", settings]
    if sources:
        cmd += ["--setting-sources", sources]
    cmd += ["--tools", ",".join(tools)]
    cmd += ["--allowedTools", *allowed]
    cmd += ["--disallowedTools", *DISALLOWED_TOOLS]
    return cmd


class CliClaudeRunner:
    """Gerçek `claude` sürecini çalıştırır. `shutil.which("claude")` yoksa `start()` çağrılmadan önce
    `svc.claude_fix.start()` tarafından engellenir (bkz. fix_service.py ön koşulları)."""

    def run(self, repo_path: Path, prompt: str, *, timeout_s: int, check_cancel: Any = None) -> dict[str, Any]:
        exe = shutil.which("claude")
        if not exe:
            raise ClaudeRunError("Claude CLI bulunamadı (PATH'te 'claude' yok)")
        cmd = build_command(exe, prompt)
        env = policy.stripped_environment(dict(os.environ))
        proc = subprocess.Popen(cmd, cwd=str(repo_path), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW",
                                                                                       0))
        deadline = time.monotonic() + timeout_s
        try:
            while True:
                try:
                    out, err = proc.communicate(timeout=2)
                    break
                except subprocess.TimeoutExpired:
                    if check_cancel is not None and check_cancel():
                        _kill_tree(proc)
                        raise ClaudeRunCancelled("İş iptal edildi") from None
                    if time.monotonic() >= deadline:
                        _kill_tree(proc)
                        raise ClaudeRunTimeout(f"Claude {timeout_s} sn içinde bitmedi, durduruldu") from None
        except (ClaudeRunCancelled, ClaudeRunTimeout):
            raise
        except Exception:
            _kill_tree(proc)
            raise
        text = out.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            raise ClaudeRunError(f"Claude CLI çıkış kodu {proc.returncode}: "
                                 f"{err.decode('utf-8', errors='replace').strip()[:500] or text[:500]}")
        return _parse_result(text)

    def ask(self, work_dir: Path, prompt: str, *, model: str, system_prompt: str, timeout_s: int,
            check_cancel: Any = None) -> dict[str, Any]:
        """Araçsız tek tur (bkz. `build_ask_command`). Dönüş `run` ile aynı biçimde; `result_tr` modelin metnidir."""
        exe = shutil.which("claude")
        if not exe:
            raise ClaudeRunError("Claude CLI bulunamadı (PATH'te 'claude' yok)")
        work_dir.mkdir(parents=True, exist_ok=True)
        cmd = build_ask_command(exe, model=model, system_prompt=system_prompt)
        env = policy.stripped_environment(dict(os.environ))
        proc = subprocess.Popen(cmd, cwd=str(work_dir), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.monotonic() + timeout_s
        data: bytes | None = prompt.encode("utf-8")
        try:
            while True:
                try:
                    out, err = proc.communicate(input=data, timeout=2)
                    break
                except subprocess.TimeoutExpired:
                    data = None  # istem ilk çağrıda gönderildi; yeniden denemede bir daha yazılmaz
                    if check_cancel is not None and check_cancel():
                        _kill_tree(proc)
                        raise ClaudeRunCancelled("İş iptal edildi") from None
                    if time.monotonic() >= deadline:
                        _kill_tree(proc)
                        raise ClaudeRunTimeout(f"Claude {timeout_s} sn içinde bitmedi, durduruldu") from None
        except (ClaudeRunCancelled, ClaudeRunTimeout):
            raise
        except Exception:
            _kill_tree(proc)
            raise
        text = out.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            raise ClaudeRunError(f"Claude CLI çıkış kodu {proc.returncode}: "
                                 f"{err.decode('utf-8', errors='replace').strip()[:500] or text[:500]}")
        return _parse_result(text)

    def run_interactive(self, repo_path: Path, prompt: str, *, timeout_s: int,
                        check_cancel: Any = None, profile: str = "fix", auto: bool = False) -> dict[str, Any]:
        """Ayrı, görünür bir konsol penceresinde açar: kullanıcı oturumu izleyebilir, izin isteklerini
        kendisi onaylar/reddeder, görev bitmeden ek talimat yazabilir. Pencere kullanıcı `/exit` yazınca ya
        da pencereyi kapatınca biter; stdin/stdout burada PIPE'lanmaz (`CREATE_NEW_CONSOLE` kendi stdin'ini
        ayırır — bu, `her zaman stdin=DEVNULL` kuralının istisnasıdır: çekirdeğin kendi kabuk kontrol
        kanalı hiç miras alınmaz, yeni konsolun kendi tazesi kullanılır).
        `auto` (takvim): yeni oturum kimliği + auto izin kipi; Claude turu `DONE_MARKER` ile bitirince pencere
        PCC tarafından kapatılır ve Claude'un son mesajı `result_tr` olarak döner."""
        exe = shutil.which("claude")
        if not exe:
            raise ClaudeRunError("Claude CLI bulunamadı (PATH'te 'claude' yok)")
        session_id = str(uuid.uuid4()) if auto else None
        sources = setting_sources(repo_path) if auto else None
        watcher = _StopHookListener(session_id, grace_s=DONE_GRACE_S) if session_id else None
        try:
            cmd = build_interactive_command(exe, prompt, profile, session_id=session_id,
                                            settings=watcher.settings_json() if watcher else None, sources=sources)
            env = policy.stripped_environment(dict(os.environ))
            start = time.monotonic()
            proc = subprocess.Popen(cmd, cwd=str(repo_path), env=env,
                                    creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            log.info("Etkileşimli Claude konsolu açıldı (pid=%s, depo=%s, oturum=%s)", proc.pid, repo_path,
                     session_id)
            deadline = start + timeout_s
            closed_by_pcc = False
            while True:
                try:
                    proc.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    if check_cancel is not None and check_cancel():
                        _kill_tree(proc)
                        raise ClaudeRunCancelled("İş iptal edildi") from None
                    if time.monotonic() >= deadline:
                        _kill_tree(proc)
                        raise ClaudeRunTimeout(f"Claude {timeout_s} sn içinde bitmedi, durduruldu") from None
                    if watcher is not None and watcher.done():
                        log.info("Claude işi bitirdi (%s); pencere kapatılıyor (pid=%s)", DONE_MARKER, proc.pid)
                        closed_by_pcc = True
                        _kill_tree(proc)
                        break
        finally:
            if watcher is not None:
                watcher.close()
        duration_ms = int((time.monotonic() - start) * 1000)
        log.info("Etkileşimli Claude konsolu kapandı (pid=%s, çıkış kodu=%s, süre=%s ms)",
                proc.pid, proc.returncode, duration_ms)
        # Kullanıcı pencereyi işaretten sonra (bekleme süresi dolmadan) kendisi kapattıysa da son mesaj sonuçtur.
        final_text = watcher.final_text if watcher is not None else None
        if proc.returncode and not closed_by_pcc and not final_text:
            # Pencere stdin/stdout'u PIPE'lanmadığı için (gerçek TTY olması gerekiyor) burada stderr/stdout
            # yakalanamıyor; en azından sıfır olmayan çıkış kodunu gizlemeden hata say (önceden burada hiç
            # kontrol yoktu — pencere anında kapanıp görev sessizce "başarılı" sayılıyordu).
            raise ClaudeRunError(
                f"Claude CLI penceresi {duration_ms} ms içinde çıkış kodu {proc.returncode} ile kapandı;"
                " oturum gerçekleşmemiş olabilir (ilk kullanımda depo güven onayı istenmiş ve"
                " cevaplanmamış olabilir — projeyi önce normal bir terminalde 'claude' ile açıp güven"
                " onayını bir kez verin)")
        return {"result_tr": final_text, "is_error": False, "session_id": session_id, "cost_usd": None,
               "duration_ms": duration_ms, "permission_denials": []}


class _StopHookListener:
    """Claude CLI'nin HTTP Stop hook'unu (`--settings` ile oturuma eklenir) yalnız 127.0.0.1'de, rastgele portta
    ve tahmin edilemez bir yolda dinler. Claude her turu bitirdiğinde CLI buraya oturum kimliği ve son asistan
    mesajını (`last_assistant_message`) POST eder. Oturum kaydı (jsonl) izlenmez: CLI 2.1.280'de etkileşimli
    oturumun kaydı diske yazılmıyor, hook her sürümde aynı sözleşmeyle gelir ve kabuktan/
    Python kurulumundan bağımsızdır (diğer bilgisayarlardaki ajanlar dahil).
    `done()`: son tur `DONE_MARKER` ile bitti ve `grace_s` geçti. İşaretsiz biten tur (Claude bir şey sordu)
    beklemeye döndürür; pencere kullanıcıya açık kalır. `final_text`: işaret çıkarılmış son mesaj."""

    MAX_BODY = 2_000_000

    def __init__(self, session_id: str, *, grace_s: float = DONE_GRACE_S) -> None:
        self.session_id = session_id
        self.grace_s = grace_s
        self.final_text: str | None = None
        self.marker_at: float | None = None
        self._lock = threading.Lock()
        self._path = f"/pcc-stop/{secrets.token_urlsafe(24)}"
        listener = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                ok = False
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if self.path == listener._path and 0 < size <= listener.MAX_BODY:
                        payload = json.loads(self.rfile.read(size))
                        ok = isinstance(payload, dict) and listener.feed(payload)
                except (ValueError, OSError):
                    ok = False
                self.send_response(200 if ok else 404)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, format: str, *args: Any) -> None:
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, name="claude-stop-hook", daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}{self._path}"

    def settings_json(self) -> str:
        """`--settings` değeri: kullanıcının kendi hook'larına ek olarak yalnız bu oturumun Stop hook'u."""
        return json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "http", "url": self.url, "timeout": 10}]}]}})

    def feed(self, payload: dict[str, Any]) -> bool:
        if payload.get("session_id") != self.session_id:
            return False
        text = str(payload.get("last_assistant_message") or "")
        with self._lock:
            if DONE_MARKER in text:
                self.final_text = text.replace(DONE_MARKER, "").strip() or None
                self.marker_at = time.monotonic()
            else:
                self.marker_at = None
        return True

    def done(self) -> bool:
        with self._lock:
            return self.marker_at is not None and time.monotonic() - self.marker_at >= self.grace_s

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=15, check=False,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        log.warning("taskkill başarısız (pid=%s)", proc.pid, exc_info=True)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=5)


def _parse_result(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ClaudeRunError(f"Claude çıktısı JSON değil: {text[:300]}") from exc
    return {
        "result_tr": data.get("result") or "", "is_error": bool(data.get("is_error")),
        "session_id": data.get("session_id"), "cost_usd": data.get("total_cost_usd"),
        "duration_ms": data.get("duration_ms"),
        "permission_denials": [d.get("tool_name") for d in (data.get("permission_denials") or [])],
    }


class FakeClaudeRunner:
    """Testler için: gerçek Chrome/claude'a çıkmaz. `edits`: repo_path'e göre bağıl yol -> yazılacak metin.
    `raise_error`/`sleep_s`/`result_tr` ile farklı senaryolar denenebilir."""

    def __init__(self, *, edits: dict[str, str] | None = None, result_tr: str = "Düzeltme tamamlandı.",
                is_error: bool = False, raise_error: Exception | None = None, sleep_s: float = 0.0) -> None:
        self.edits = edits or {}
        self.result_tr = result_tr
        self.is_error = is_error
        self.raise_error = raise_error
        self.sleep_s = sleep_s
        self.calls: list[dict[str, Any]] = []

    def run(self, repo_path: Path, prompt: str, *, timeout_s: int, check_cancel: Any = None) -> dict[str, Any]:
        self.calls.append({"repo_path": repo_path, "prompt": prompt, "timeout_s": timeout_s, "profile": "fix"})
        if self.sleep_s:
            deadline = time.monotonic() + self.sleep_s
            while time.monotonic() < deadline:
                if check_cancel is not None and check_cancel():
                    raise ClaudeRunCancelled("İş iptal edildi")
                time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
        if self.raise_error is not None:
            raise self.raise_error
        for rel, content in self.edits.items():
            path = repo_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return {"result_tr": self.result_tr, "is_error": self.is_error, "session_id": "sahte-oturum",
               "cost_usd": 0.01, "duration_ms": int(self.sleep_s * 1000), "permission_denials": []}

    def ask(self, work_dir: Path, prompt: str, *, model: str, system_prompt: str, timeout_s: int,
            check_cancel: Any = None) -> dict[str, Any]:
        """Araçsız tek tur (Gündem Radarı). `ask_reply` verilmişse (metin ya da istemi alan fonksiyon) o döner."""
        self.calls.append({"kind": "ask", "prompt": prompt, "model": model, "system_prompt": system_prompt,
                           "timeout_s": timeout_s})
        if self.raise_error is not None:
            raise self.raise_error
        reply = getattr(self, "ask_reply", None)
        text = reply(prompt) if callable(reply) else (reply if reply is not None else self.result_tr)
        return {"result_tr": text, "is_error": self.is_error, "session_id": "sahte-oturum", "cost_usd": 0.001,
                "duration_ms": 0, "permission_denials": []}

    def run_interactive(self, repo_path: Path, prompt: str, *, timeout_s: int,
                        check_cancel: Any = None, profile: str = "fix", auto: bool = False) -> dict[str, Any]:
        """Testlerde gerçek konsol açmaz; `run` ile aynı davranışı sahteler (bkz. sınıf docstring'i). Araç profili
        ve otomatik kip `calls` kaydına yazılır (alt sınıflar `run`'ı eski imzayla ezebilir)."""
        n = len(self.calls)
        try:
            return self.run(repo_path, prompt, timeout_s=timeout_s, check_cancel=check_cancel)
        finally:
            if len(self.calls) > n:
                self.calls[-1]["profile"] = profile
                self.calls[-1]["auto"] = auto


__all__ = ["ALLOWED_TOOLS", "BROWSER_READ_TOOLS", "BROWSER_VIEW_TOOLS", "DISALLOWED_TOOLS", "DONE_MARKER",
           "INSPECT_TOOLS", "PROFILES", "TOOLS", "WEB_TOOLS", "ClaudeRunCancelled", "ClaudeRunError",
          "ClaudeRunTimeout", "ClaudeRunner", "CliClaudeRunner", "FakeClaudeRunner", "build_ask_command",
          "build_command", "build_interactive_command", "tool_lists"]
