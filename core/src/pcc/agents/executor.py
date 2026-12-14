# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ajan yürütücüsü (masaüstü çekirdeğinde, Faz 44/45): sunucudan gelen çağrıyı bu bilgisayarda yürütür.

Yalnız bu bilgisayarda yapılabilen adımlar burada: çalışma kopyasında git, blog dosyasında taslak işareti,
Claude CLI, tarayıcıyla UI testi, Search Console'a (Faz 48b'den beri Play Console'a da) giriş yapılmış Chrome.
İş mantığı (görev geçişi, denetim kaydı, bildirim) sunucudadır. Her çağrı yerel denetim kaydına da yazılır;
gizli değer dönmez.

Depo yolları bu bilgisayara özeldir (`agent.repo_paths` + bu bilgisayardaki PCC projelerinin klasörleri);
sunucuya yol değil yalnız "şu projenin deposu bende" bilgisi (`repo:<kısa-ad>`) gider.
"""

from __future__ import annotations

import base64
import logging
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from pcc import __version__
from pcc.agents import caps

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.agent.executor")
UI_SESSION_IDLE = 300.0     # sunucu "kapat" demese de boşta kalan UI testi tarayıcısı bu süre sonra kapanır
MAX_PATCH_CHARS = 4_000_000


class Reporter(Protocol):
    def event(self, evt: dict[str, Any]) -> None: ...
    def cancelled(self) -> bool: ...


class AgentMethodError(RuntimeError):
    """Çağrı yürütülemedi; ileti Türkçe, sunucuda kullanıcıya gösterilir."""


class AgentExecutor:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._ui: dict[str, tuple[Any, float]] = {}
        self._ui_lock = threading.Lock()
        self.claude_available: Callable[[], bool] = lambda: shutil.which("claude") is not None
        self.ollama_transport: Any = None  # testlerde httpx2.MockTransport

    # ==== yetenekler ===========================================================================================
    def capabilities(self) -> list[str]:
        out = [caps.repo_cap(s) for s in self.svc.localrepo.agent_repos()]
        if self.claude_available():
            out.append(caps.CLAUDE)
        try:
            from pcc.uitest.runner import real_ui_test_enabled

            if real_ui_test_enabled():
                out.append(caps.UITEST)
        except Exception:
            log.debug("UI testi algılanamadı", exc_info=True)
        try:
            from pcc.indexing.chrome import chrome_path

            if self.svc.indexing.requester is not None or (
                    chrome_path() is not None and self.svc.indexing.chrome_profile_dir().is_dir()):
                out.append(caps.CHROME_GSC)
        except Exception:
            log.debug("Chrome profili algılanamadı", exc_info=True)
        try:
            if self.svc.legacy.source_path().is_file():
                out.append(caps.LEGACY_GSC)
        except Exception:
            log.debug("eski GSC yolu okunamadı", exc_info=True)
        try:
            from pcc.radar.translate import ready

            if ready(self.svc, transport=self.ollama_transport):
                out.append(caps.OLLAMA)
        except Exception:
            log.debug("Ollama algılanamadı", exc_info=True)
        return caps.clean(out)

    # ==== yürütme ==============================================================================================
    def execute(self, method: str, args: dict[str, Any], rep: Reporter) -> Any:
        handler = _METHODS.get(method)
        if handler is None:
            raise AgentMethodError(f"Bu ajan sürümü '{method}' çağrısını tanımıyor (DevKubbe'yi güncelleyin)")
        return handler(self, args, rep)

    def _project(self, slug: str) -> dict[str, Any]:
        from pcc.projects import ProjectError

        try:
            return self.svc.localrepo.agent_project(str(slug))
        except ProjectError as exc:
            raise AgentMethodError(str(exc)) from exc

    def _record(self, kind: str, summary: str, **details: Any) -> None:
        self.svc.audit.record(f"agent.{kind}", f"Ajan: {summary}", actor_type="agent", actor="pcc-ajan",
                              entity_type="agent_client", details=details, risk="A")

    # --- depo ----------------------------------------------------------------------------------------------------
    def _ping(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        return {"version": __version__, "capabilities": self.capabilities()}

    def _repo_pending(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        repos = self.svc.localrepo.agent_repos()
        projects = []
        for i, slug in enumerate(str(s) for s in args.get("slugs") or []):
            if slug in repos:
                projects.append({"id": i, "slug": slug, "name": slug, "local_repo_path": str(repos[slug])})
        rows = self.svc.localrepo.pending_of(projects, fetch=bool(args.get("fetch")))
        return {"repos": rows}

    def _repo_pull(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        p = self._project(args["slug"])
        out = self.svc.localrepo.pull_at(p)
        self._record("repo.pull", f"{p['slug']}: pull ({'tamam' if out.get('ok') else 'başarısız'})",
                     slug=p["slug"], error=out.get("error"))
        return out

    def _repo_commit_push(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        p = self._project(args["slug"])
        message = str(args.get("message") or "DevKubbe: otomatik commit")[:200]
        out = self.svc.localrepo.commit_push_at(p, message=message)
        self._record("repo.commit_push", f"{p['slug']}: commit + push ({'tamam' if out.get('ok') else 'başarısız'})",
                     slug=p["slug"], error=out.get("error"))
        return out

    def _repo_commit_detail(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        from pcc.localrepo import commit_detail_at

        p = self._project(args["slug"])
        return commit_detail_at(Path(p["local_repo_path"]), str(args.get("sha") or ""))

    def _repo_inspect(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        from pcc.localrepo import inspect_folder
        from pcc.projects import ProjectError

        try:
            return inspect_folder(Path(str(args.get("path") or "").strip().strip('"')))
        except ProjectError as exc:
            raise AgentMethodError(str(exc)) from exc

    def _repo_map(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        from pcc.projects import ProjectError

        try:
            return self.svc.localrepo.map_agent_repo(str(args["slug"]), str(args.get("path") or ""))
        except ProjectError as exc:
            raise AgentMethodError(str(exc)) from exc

    def _repo_unmap(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        from pcc.projects import ProjectError

        slug = str(args["slug"])
        try:
            self.svc.localrepo.map_agent_repo(slug, None)
        except ProjectError as exc:
            raise AgentMethodError(str(exc)) from exc
        if slug in self.svc.localrepo.agent_repos():
            return {"ok": False,
                    "error": "Bu klasör bu bilgisayardaki DevKubbe projesinde tanımlı; bağı oradan kaldırın"}
        return {"ok": True}

    def _blog_publish(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        from pcc.blog.service import publish_local
        from pcc.projects import ProjectError

        p = self._project(args["slug"])
        slugs = [str(s) for s in args.get("slugs") or []][:200]
        try:
            out = publish_local(Path(p["local_repo_path"]), str(args["adapter"]), dict(args.get("config") or {}),
                                slugs, str(args["today"]), confirm=bool(args.get("confirm")),
                                allow_no_image=bool(args.get("allow_no_image")))
        except ProjectError as exc:
            raise AgentMethodError(str(exc)) from exc
        if out.get("applied"):
            self._record("blog.publish", f"{p['slug']}: {len(out['publishable'])} yazı yayına alındı (push bekliyor)",
                         slug=p["slug"], slugs=out["publishable"])
        return out

    def _blog_put_image(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        """Faz 70: taslağın kapak görseli bu bilgisayardaki çalışma kopyasına yazılır (commit/push yok)."""
        import base64
        import binascii

        from pcc.blog import images

        p = self._project(args["slug"])
        try:
            data = base64.b64decode(str(args.get("data") or ""), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise AgentMethodError("Görsel okunamadı") from exc
        try:
            out = images.put_image_local(Path(p["local_repo_path"]), str(args["adapter"]),
                                         dict(args.get("config") or {}), str(args["post"]), data,
                                         backup_dir=self.svc.paths.data / "blog-image-backups" / p["slug"])
        except images.ImageError as exc:
            raise AgentMethodError(str(exc)) from exc
        self._record("blog.image", f"{p['slug']}: {args['post']} taslağına kapak görseli yazıldı (push bekliyor)",
                     slug=p["slug"], post=str(args["post"]), path=out["path"], bytes=out["bytes"])
        return out

    def _blog_write_strategy(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        """Faz 70: MAKALE-STRATEJISI.md bu bilgisayardaki çalışma kopyasına yazılır (commit/push yok)."""
        from pcc.blog import strategy

        p = self._project(args["slug"])
        try:
            out = strategy.write_local(Path(p["local_repo_path"]), str(args.get("content") or ""),
                                       backup_dir=self.svc.paths.data / "strategy-backups" / p["slug"])
        except strategy.StrategyError as exc:
            raise AgentMethodError(str(exc)) from exc
        self._record("blog.strategy", f"{p['slug']}: makale stratejisi yazıldı (push bekliyor)", slug=p["slug"],
                     changed=out["changed"])
        return out

    # --- Claude ----------------------------------------------------------------------------------------------
    def _claude_fix(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        from pcc.claude.fix_service import execute_local

        if not self.claude_available():
            raise AgentMethodError("Claude CLI bu bilgisayarda kurulu değil")
        p = self._project(args["slug"])
        rep.event({"type": "progress", "progress": None,
                   "text": "Claude bu bilgisayarda çalışıyor (terminal penceresinde izleyebilirsiniz)"})
        timeout_s = max(60, min(int(args.get("timeout_s") or 1800), 4 * 3600))
        profile = str(args.get("profile") or "fix")  # Faz 51b: takvimin canlı kontrolü "check"
        out = execute_local(self.svc.claude_fix.runner, Path(p["local_repo_path"]), str(args["prompt"]),
                            timeout_s=timeout_s, check_cancel=rep.cancelled, team=True, profile=profile,
                            auto=bool(args.get("auto")),  # takvim: auto kip, iş bitince pencere kapanır
                            dirty_ok=bool(args.get("dirty_ok")))  # Faz 77: takvim kirli kopyada da çalışır
        self._record("claude.fix", f"{p['slug']}: Claude düzeltmesi ({out.get('status')})", slug=p["slug"],
                     files=len(out.get("changed_files") or []))
        return out

    def _claude_ask(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        """Faz 69: Gündem Radarı değerlendirmesi — araçsız, tek tur (dosya/depo yok; boş çalışma klasöründe)."""
        from pcc.radar.evaluate import ask_local

        if not self.claude_available():
            raise AgentMethodError("Claude CLI bu bilgisayarda kurulu değil")
        rep.event({"type": "progress", "progress": None, "text": "Claude konuları değerlendiriyor"})
        timeout_s = max(60, min(int(args.get("timeout_s") or 900), 3600))
        out = ask_local(self.svc, str(args["prompt"]), model=str(args.get("model") or "sonnet"), timeout_s=timeout_s,
                        check_cancel=rep.cancelled)
        self._record("claude.ask", "Gündem Radarı: Claude değerlendirmesi", topics=args.get("topics"))
        return out

    def _ollama_translate(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        """Faz 69d: Gündem Radarı başlık çevirisi bu bilgisayarın Ollama'sıyla (yalnız başlık metni gider)."""
        from pcc.radar import translate

        titles = [{"id": int(t["id"]), "title": str(t["title"])[:500]}
                  for t in (args.get("titles") or [])[:200] if isinstance(t, dict) and t.get("title")]
        model_name = str(args.get("model") or "qwen3.5:9b")[:100]
        rep.event({"type": "progress", "progress": None, "text": f"Qwen {len(titles)} başlığı çeviriyor"})
        try:
            got = translate.ask_local(self.svc, titles, model_name=model_name, transport=self.ollama_transport,
                                      check_cancel=rep.cancelled)
        except RuntimeError as exc:
            raise AgentMethodError(str(exc)) from exc
        self._record("ollama.translate", f"Gündem Radarı: {len(got)} başlık çevrildi ({model_name})",
                     titles=len(titles), translated=len(got))
        return {"titles": {str(k): v for k, v in got.items()}}

    def _claude_revert(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        from pcc.claude.fix_service import revert_local

        p = self._project(args["slug"])
        run_id = int(args["run_id"])
        patch = self.svc.paths.data / "claude-runs" / f"ajan-{run_id}.patch"
        reverted, skipped = revert_local(Path(p["local_repo_path"]), [str(x) for x in args.get("paths") or []],
                                         patch)
        text = patch.read_text(encoding="utf-8") if patch.is_file() else ""
        self._record("claude.revert", f"{p['slug']}: Claude değişiklikleri geri alındı ({len(reverted)} dosya)",
                     slug=p["slug"], run_id=run_id, patch=str(patch))
        return {"reverted": reverted, "skipped": skipped, "patch": text[:MAX_PATCH_CHARS]}

    def _growth_revert_patch(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        """Faz 80: zararlı büyüme deneyinin değişikliği bu bilgisayardaki çalışma kopyasında ters uygulanır (yalnız
        yazının dosyası; commit/push yok). Önce dosyanın mevcut hâli yedeklenir."""
        from pcc.growth.service import revert_patch_local

        p = self._project(args["slug"])
        exp_id = int(args.get("experiment_id") or 0)
        backup = self.svc.paths.data / "growth" / p["slug"] / f"{exp_id}-geri-alma-oncesi.bak"
        out = revert_patch_local(Path(p["local_repo_path"]), str(args["path"]), str(args.get("diff") or ""), backup)
        self._record("growth.revert", f"{p['slug']}: büyüme deneyi #{exp_id} geri alındı"
                     f" ({'tamam' if out.get('ok') else 'yapılamadı'})", slug=p["slug"], experiment_id=exp_id,
                     path=str(args["path"]), ok=bool(out.get("ok")))
        return out

    # --- UI testi --------------------------------------------------------------------------------------------
    def _ui_close_idle(self) -> None:
        now = time.monotonic()
        with self._ui_lock:
            idle = [k for k, (_, used) in self._ui.items() if now - used > UI_SESSION_IDLE]
            runners = [self._ui.pop(k)[0] for k in idle]
        for r in runners:
            _close(r)

    def _uitest_check(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        from pcc.uitest.runner import BrowserUnavailable, UiTestError, default_runner

        self._ui_close_idle()
        session = str(args.get("session") or "")[:40]
        with self._ui_lock:
            runner = self._ui.get(session, (None, 0.0))[0]
            if runner is None:
                runner = default_runner({"dark_mode_method": args.get("dark_method"),
                                         "dark_mode_selector": args.get("dark_selector")},
                                        work_dir=self.svc.paths.cache / "uitest")
            self._ui[session] = (runner, time.monotonic())
        try:
            r = runner.run(str(args["url"]), str(args["device"]), str(args["theme"]))
        except BrowserUnavailable as exc:
            return {"error_kind": "browser", "error": str(exc)}
        except UiTestError as exc:
            return {"error_kind": "page", "error": str(exc)}
        finally:
            with self._ui_lock:
                if session in self._ui:
                    self._ui[session] = (runner, time.monotonic())
        return {"screenshot_hash": r.screenshot_hash, "has_overflow": r.has_overflow,
                "contrast_issues": r.contrast_issues, "console_errors": r.console_errors, "details": r.details,
                "screenshot_b64": base64.b64encode(r.screenshot).decode("ascii") if r.screenshot else None}

    def _uitest_close(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        with self._ui_lock:
            item = self._ui.pop(str(args.get("session") or ""), None)
        if item is not None:
            _close(item[0])
        return {"ok": True}

    def close_all(self) -> None:
        with self._ui_lock:
            runners = [r for r, _ in self._ui.values()]
            self._ui.clear()
        for r in runners:
            _close(r)

    # --- Chrome (Search Console) ------------------------------------------------------------------------------
    def _chrome(self, fn: Callable[[Any], Any], get: Callable[[], Any] | None = None) -> Any:
        """Chrome adımı: giriş yoksa ya da Chrome hatasında Türkçe ileti sonuç olarak döner (sunucu aynı hata
        türünü yeniden üretir). `get` verilmezse Search Console okuyucusu kullanılır."""
        from pcc.indexing.chrome import ChromeError, NotLoggedIn
        from pcc.indexing.service import IndexingError

        try:
            return fn((get or self.svc.indexing._requester)())
        except NotLoggedIn as exc:
            return {"_error": "not_logged_in", "message": str(exc)}
        except (ChromeError, IndexingError) as exc:
            return {"_error": "chrome", "message": str(exc)}

    def _chrome_check(self, args: dict[str, Any], rep: Reporter) -> Any:
        return self._chrome(lambda r: r.check_login())

    def _chrome_open(self, args: dict[str, Any], rep: Reporter) -> Any:
        from pcc.indexing.service import IndexingError

        try:
            out = self.svc.indexing.chrome_open(actor="pcc-ajan")
        except IndexingError as exc:
            return {"_error": "chrome", "message": str(exc)}
        return {"already_running": bool(out.get("already_running"))}

    def _chrome_request(self, args: dict[str, Any], rep: Reporter) -> Any:
        items = [(str(a), str(b)) for a, b in args.get("items") or []]

        def on_result(prop: str, url: str, result: str, message: str | None) -> None:
            rep.event({"type": "result", "prop": prop, "url": url, "result": result, "message": message})

        out = self._chrome(lambda r: r.request(items, on_result, target=int(args.get("target") or 0),
                                               accounts=dict(args.get("accounts") or {}), stop=rep.cancelled))
        self._record("chrome.request", f"Search Console: {len(items)} adres için dizine ekleme istendi")
        return out if isinstance(out, dict) and out.get("_error") else {"accounts": out}

    def _chrome_read_reports(self, args: dict[str, Any], rep: Reporter) -> Any:
        props = [str(p) for p in args.get("props") or []]

        def on_result(prop: str, result: dict[str, Any]) -> None:
            rep.event({"type": "report", "prop": prop, "result": result})

        out = self._chrome(lambda r: r.read_reports(props, dict(args.get("accounts") or {}), on_result,
                                                    stop=rep.cancelled))
        return out if isinstance(out, dict) and out.get("_error") else {"accounts": out}

    def _chrome_read_reason(self, args: dict[str, Any], rep: Reporter) -> Any:
        return self._chrome(lambda r: r.read_reason(str(args["prop"]), str(args["reason_tr"]), args.get("item_key"),
                                                    int(args.get("account") or 0), int(args.get("examples_max") or 0)))

    def _chrome_read_reasons(self, args: dict[str, Any], rep: Reporter) -> Any:
        items = [(int(i), str(prop), str(reason), key, int(acc or 0))
                 for i, prop, reason, key, acc in args.get("items") or []]

        def on_result(i: Any, result: dict[str, Any]) -> None:
            rep.event({"type": "reason", "i": i, "result": result})

        out = self._chrome(lambda r: r.read_reasons(items, int(args.get("examples_max") or 0), on_result,
                                                    stop=rep.cancelled))
        return out if isinstance(out, dict) and out.get("_error") else {"ok": True}

    def _chrome_validate_fix(self, args: dict[str, Any], rep: Reporter) -> Any:
        out = self._chrome(lambda r: r.validate_fix(str(args["prop"]), args.get("item_key"),
                                                    int(args.get("account") or 0), args.get("reason_tr")))
        self._record("chrome.validate_fix", f"Search Console: 'Düzeltmeyi doğrula' ({args.get('prop')})",
                     result=(out or {}).get("durum") if isinstance(out, dict) else None)
        return out

    # --- Play Console (Faz 48b) ----------------------------------------------------------------------------
    def _playconsole_read(self, args: dict[str, Any], rep: Reporter) -> Any:
        """Play Console sayfalarını bu bilgisayarın ortak Chrome profiliyle OKUR (tıklama/yazma yok); her uygulamanın
        ayrıştırılmış sonucu olay olarak sunucuya gider."""
        packages = [str(p) for p in args.get("packages") or []][:200]
        known = {str(k): dict(v) for k, v in (args.get("known") or {}).items() if isinstance(v, dict)}
        count = {"n": 0}

        def on_result(pkg: str, result: dict[str, Any]) -> None:
            count["n"] += 1
            rep.event({"type": "app", "package": pkg, "result": result})

        out = self._chrome(lambda r: r.read_apps(packages, known, on_result, stop=rep.cancelled),
                           get=self.svc.appstore.console._reader)
        self._record("playconsole.read", f"Play Console okundu (salt-okunur): {count['n']}/{len(packages)} uygulama",
                     packages=packages)
        return out if isinstance(out, dict) and out.get("_error") else {"ok": True, "read": count["n"]}

    # --- Google OAuth (Faz 45) -------------------------------------------------------------------------------
    def _oauth_loopback(self, args: dict[str, Any], rep: Reporter) -> dict[str, Any]:
        """Google girişi bu bilgisayarın tarayıcısında: geçici 127.0.0.1 dinleyicisi açılır, sunucunun hazırladığı
        izin adresi (PKCE + state sunucuda) bu bilgisayarın adresiyle tamamlanır, dönen yetki kodu sunucuya verilir.
        İstemci gizli değeri ve belirteçler buraya hiç gelmez."""
        from pcc.indexing.google_auth import loopback_code

        params = args.get("params")
        if not isinstance(params, dict) or not params.get("state") or not params.get("client_id"):
            raise AgentMethodError("Google giriş bilgileri eksik")
        return loopback_code({str(k): str(v) for k, v in params.items()},
                             timeout=min(float(args.get("timeout") or 300), 600.0), cancelled=rep.cancelled,
                             open_browser=self.svc.indexing.google.open_browser,
                             on_url=lambda url: rep.event({"type": "auth_url", "url": url}))


def _close(runner: Any) -> None:
    close = getattr(runner, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            log.debug("UI testi tarayıcısı kapatılamadı", exc_info=True)


_METHODS: dict[str, Callable[[AgentExecutor, dict[str, Any], Reporter], Any]] = {
    "ping": AgentExecutor._ping,
    "repo.pending": AgentExecutor._repo_pending,
    "repo.pull": AgentExecutor._repo_pull,
    "repo.commit_push": AgentExecutor._repo_commit_push,
    "repo.commit_detail": AgentExecutor._repo_commit_detail,
    "repo.inspect": AgentExecutor._repo_inspect,
    "repo.map": AgentExecutor._repo_map,
    "repo.unmap": AgentExecutor._repo_unmap,
    "blog.publish": AgentExecutor._blog_publish,
    "blog.put_image": AgentExecutor._blog_put_image,
    "blog.write_strategy": AgentExecutor._blog_write_strategy,
    "claude.fix": AgentExecutor._claude_fix,
    "claude.ask": AgentExecutor._claude_ask,
    "claude.revert": AgentExecutor._claude_revert,
    "growth.revert_patch": AgentExecutor._growth_revert_patch,
    "ollama.translate": AgentExecutor._ollama_translate,
    "uitest.check": AgentExecutor._uitest_check,
    "uitest.close": AgentExecutor._uitest_close,
    "chrome.check": AgentExecutor._chrome_check,
    "chrome.open": AgentExecutor._chrome_open,
    "chrome.request": AgentExecutor._chrome_request,
    "chrome.read_reports": AgentExecutor._chrome_read_reports,
    "chrome.read_reason": AgentExecutor._chrome_read_reason,
    "chrome.read_reasons": AgentExecutor._chrome_read_reasons,
    "chrome.validate_fix": AgentExecutor._chrome_validate_fix,
    "playconsole.read": AgentExecutor._playconsole_read,
    "oauth.loopback": AgentExecutor._oauth_loopback,
}
