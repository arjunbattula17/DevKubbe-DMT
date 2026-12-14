# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""UI Testleri servisi: proje bazlı yapılandırma (dark mode yöntemi, cihazlar), çalıştırma ve geçmiş.

`run()` varsayılan olarak kurulu Edge/Chrome'u görünmez kipte kullanır (bkz. pcc.uitest.browser). Tarayıcı
yoksa ya da başlatılamazsa çalıştırma "başarısız" kaydedilir ve iş Türkçe hatayla biter; hiçbir sonuç "geçti"
sayılmaz. Ekran görüntüleri `data/screenshots/uitest/<sha256>.jpg` (aynı görüntü bir kez saklanır).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.agents.hub import AgentUnavailable
from pcc.timeutil import now_iso
from pcc.uitest.model import (
    DARK_MODE_METHODS,
    DEFAULT_DARK_MODE_METHOD,
    DEVICE_LABELS,
    DEVICES,
    THEME_LABELS,
    THEMES,
    UI_PAGE_LIMIT,
)
from pcc.uitest.runner import BrowserUnavailable, UiTestError, default_runner, real_ui_test_enabled

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services


class UiTestServiceError(ValueError):
    pass


class UiTests:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- yapılandırma ----------------------------------------------------------------------------------
    def get_config(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        row = self.db.one("SELECT * FROM ui_test_configs WHERE project_id=?", (project_id,))
        if row is None:
            return {"project_id": project_id, "dark_mode_method": DEFAULT_DARK_MODE_METHOD,
                    "dark_mode_selector": None, "devices": list(DEVICES), "updated_at": None}
        row = dict(row)
        row["devices"] = json.loads(row.pop("devices_json")) or list(DEVICES)
        return row

    def set_config(self, project_id: int, *, dark_mode_method: str, dark_mode_selector: str | None = None,
                  devices: list[str] | None = None) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        if dark_mode_method not in DARK_MODE_METHODS:
            raise UiTestServiceError(f"Bilinmeyen dark mode yöntemi: {dark_mode_method}")
        chosen = devices or list(DEVICES)
        unknown = [d for d in chosen if d not in DEVICES]
        if unknown:
            raise UiTestServiceError(f"Bilinmeyen cihaz: {', '.join(unknown)}")
        before = self.get_config(project_id)
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO ui_test_configs(project_id, dark_mode_method, dark_mode_selector, devices_json,"
                " updated_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET"
                " dark_mode_method=excluded.dark_mode_method, dark_mode_selector=excluded.dark_mode_selector,"
                " devices_json=excluded.devices_json, updated_at=excluded.updated_at",
                (project_id, dark_mode_method, dark_mode_selector, json.dumps(chosen, ensure_ascii=False), now))
        self.svc.audit.record("uitest.config.update", "UI testi yapılandırması güncellendi",
                              actor_type="user", actor="kullanici", project_id=project_id,
                              details={"dark_mode_method": dark_mode_method, "devices": chosen})
        if set(before["devices"]) != set(chosen):
            self.svc.uicoverage.mark_config_changed(project_id)
        return self.get_config(project_id)

    # --- çalıştırma --------------------------------------------------------------------------------------
    def pages(self, project_id: int) -> list[str]:
        """Test edilecek adresler: sayfa tipi başına bir temsilci + trafiği en yüksek sayfalar (en çok
        UI_PAGE_LIMIT). Henüz taranmamış projede yalnız ana sayfa."""
        p = self.svc.projects.get(project_id)
        urls: list[str] = []
        for r in self.svc.performance.representative_pages(project_id):
            if r["url"] not in urls:
                urls.append(r["url"])
        if not urls:
            host = p.get("primary_domain") or next((h["host"] for h in p.get("hosts", [])), None)
            if host:
                urls.append(f"https://{host}/")
        return urls[:UI_PAGE_LIMIT]

    def _runner(self, cfg: dict[str, Any]) -> Any:
        if self.svc.cfg.server:
            # Faz 44: sunucuda tarayıcı yok; her denetim "UI testi" yetkili bir ajanın tarayıcısında yapılır.
            from pcc.agents.proxies import AgentUiTestRunner

            return AgentUiTestRunner(self.svc, cfg)
        return default_runner(cfg, work_dir=self.svc.paths.cache / "uitest")

    def engine_enabled(self) -> bool:
        """Gerçek UI testi yapılabilir mi: masaüstünde Edge/Chrome kurulu mu; sunucuda UI testi yapabilen bir ajan
        çevrimiçi mi (çevrimdışıyken "kapalı" gösterilir, iş açılırsa ajanı bekler)."""
        if self.svc.cfg.server:
            from pcc.agents import caps

            return self.svc.hub.can_serve((caps.UITEST,))
        return real_ui_test_enabled()

    def screenshot_path(self, digest: str) -> Path:
        return self.svc.paths.screenshots / "uitest" / f"{digest}.jpg"

    def run(self, project_id: int, *, urls: list[str] | None = None, ctx: JobContext | None = None,
           runner: Any = None) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        cfg = self.get_config(project_id)
        pages = urls or self.pages(project_id)
        if not pages:
            raise UiTestServiceError("Test edilecek adres yok; projeye bir alan adı ekleyin")
        now = now_iso()
        with self.db.tx() as c:
            run_id = int(c.execute(
                "INSERT INTO ui_test_runs(project_id, started_at, status) VALUES (?, ?, 'running')",
                (project_id, now)).lastrowid)
        active_runner = runner or self._runner(cfg)
        ok = fail = error = 0
        combos = [(u, d, t) for u in pages for d in cfg["devices"] for t in THEMES]
        try:
            for i, (url, device, theme) in enumerate(combos):
                if ctx is not None:
                    ctx.check_cancel()
                    ctx.progress(i / max(len(combos), 1),
                                 f"{i + 1}/{len(combos)} · {url} · {DEVICE_LABELS.get(device, device)}"
                                 f" · {THEME_LABELS.get(theme, theme)}")
                try:
                    result = active_runner.run(url, device, theme)
                except BrowserUnavailable as exc:
                    # Tarayıcı yoksa ya da açılamıyorsa kalan bileşimler denenmez; çalıştırma başarısızdır.
                    with self.db.tx() as c:
                        c.execute("UPDATE ui_test_runs SET finished_at=?, status='failed', note_tr=? WHERE id=?",
                                 (now_iso(), str(exc), run_id))
                    raise UiTestServiceError(str(exc)) from exc
                except UiTestError as exc:
                    self._store_result(run_id, project_id, url, device, theme, status="error",
                                       error_tr=str(exc))
                    error += 1
                    continue
                status = "fail" if result.has_overflow or result.contrast_issues or result.console_errors else "ok"
                digest = result.screenshot_hash or None
                if result.screenshot and digest:
                    path = self.screenshot_path(digest)
                    if not path.exists():
                        path.parent.mkdir(parents=True, exist_ok=True)
                        tmp = path.with_suffix(".pcc-tmp")
                        tmp.write_bytes(result.screenshot)
                        tmp.replace(path)
                self._store_result(run_id, project_id, url, device, theme, status=status,
                                   screenshot_hash=digest, has_overflow=result.has_overflow,
                                   contrast_issues=result.contrast_issues, console_errors=result.console_errors,
                                   details=result.details)
                ok += 1 if status == "ok" else 0
                fail += 1 if status == "fail" else 0
            final_status = "failed" if not combos or error == len(combos) else "done"
            note = None if final_status == "done" else "Hiçbir sayfa açılamadı"
            with self.db.tx() as c:
                c.execute("UPDATE ui_test_runs SET finished_at=?, status=?, note_tr=? WHERE id=?",
                         (now_iso(), final_status, note, run_id))
        except UiTestServiceError:
            raise
        except AgentUnavailable as exc:
            # Faz 44: ajan çalıştırma sırasında çevrimdışı oldu — iş "ajan bekleniyor" olarak kuyruğa döner.
            with self.db.tx() as c:
                c.execute("UPDATE ui_test_runs SET finished_at=?, status='failed', note_tr=? WHERE id=?",
                         (now_iso(), f"Yarıda kaldı: {exc}", run_id))
            raise
        except Exception as exc:
            with self.db.tx() as c:
                c.execute("UPDATE ui_test_runs SET finished_at=?, status='failed', note_tr=? WHERE id=?",
                         (now_iso(), f"Beklenmeyen hata: {type(exc).__name__}", run_id))
            raise
        finally:
            close = getattr(active_runner, "close", None)
            if callable(close):
                close()
        self.svc.uicoverage.record_run(run_id)
        summary = {"run_id": run_id, "project_id": project_id, "ok": ok, "fail": fail, "error": error,
                   "checked": len(combos), "pages": len(pages)}
        self.svc.audit.record("uitest.run",
                              f"UI testi: {len(pages)} sayfa, {ok} sorunsuz, {fail} sorunlu, {error} açılamadı",
                              actor_type="system", actor="uitest", project_id=project_id,
                              entity_type="ui_test_run", entity_id=run_id, details=summary)
        return summary

    def _store_result(self, run_id: int, project_id: int, url: str, device: str, theme: str, *, status: str,
                      screenshot_hash: str | None = None, has_overflow: bool | None = None,
                      contrast_issues: list[str] | None = None, console_errors: list[str] | None = None,
                      error_tr: str | None = None, details: dict[str, Any] | None = None) -> None:
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO ui_test_results(run_id, project_id, url, device, theme, status, screenshot_hash,"
                " has_overflow, contrast_issues_json, console_errors_json, error_tr, details_json, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, project_id, url, device, theme, status, screenshot_hash,
                 None if has_overflow is None else int(has_overflow),
                 json.dumps(contrast_issues or [], ensure_ascii=False),
                 json.dumps(console_errors or [], ensure_ascii=False), error_tr,
                 json.dumps(details or {}, ensure_ascii=False), now_iso()))

    # --- okuma ----------------------------------------------------------------------------------------
    def list_runs(self, project_id: int, limit: int = 20) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        rows = self.db.query(
            "SELECT * FROM ui_test_runs WHERE project_id=? ORDER BY started_at DESC LIMIT ?",
            (project_id, limit))
        return {"project_id": project_id, "runs": rows}

    def run_results(self, project_id: int, run_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        run = self.db.one("SELECT * FROM ui_test_runs WHERE id=? AND project_id=?", (run_id, project_id))
        if run is None:
            raise UiTestServiceError(f"Çalıştırma bulunamadı: {run_id}")
        rows = self.db.query("SELECT * FROM ui_test_results WHERE run_id=? ORDER BY url, device, theme", (run_id,))
        for r in rows:
            r["contrast_issues"] = json.loads(r.pop("contrast_issues_json"))
            r["console_errors"] = json.loads(r.pop("console_errors_json"))
            r["details"] = json.loads(r.pop("details_json"))
            r["has_screenshot"] = bool(r["screenshot_hash"]) and self.screenshot_path(r["screenshot_hash"]).exists()
        return {"run": run, "results": rows}

    def screenshot(self, project_id: int, result_id: int) -> bytes | None:
        row = self.db.one("SELECT screenshot_hash FROM ui_test_results WHERE id=? AND project_id=?",
                          (result_id, project_id))
        digest = (row or {}).get("screenshot_hash")
        if not digest or not all(ch in "0123456789abcdef" for ch in digest):
            return None
        path = self.screenshot_path(digest)
        return path.read_bytes() if path.exists() else None

    def latest(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        run = self.db.one(
            "SELECT * FROM ui_test_runs WHERE project_id=? AND status != 'running' ORDER BY started_at DESC LIMIT 1",
            (project_id,))
        running = self.db.one(
            "SELECT id, started_at FROM ui_test_runs WHERE project_id=? AND status='running'"
            " ORDER BY started_at DESC LIMIT 1", (project_id,))
        if run is None:
            return {"project_id": project_id, "run": None, "results": [], "running": running}
        return {"project_id": project_id, **self.run_results(project_id, run["id"]), "running": running}
