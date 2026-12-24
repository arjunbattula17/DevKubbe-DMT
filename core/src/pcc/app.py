# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""FastAPI uygulama fabrikası."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException, RequestValidationError

from pcc.agent_client import AgentClientError
from pcc.api.localized import LangMiddleware
from pcc.api.localized import LocalizedJSONResponse as JSONResponse
from pcc.api.routes import router
from pcc.api.routes_appstore import router as appstore_router
from pcc.api.routes_auth import router as auth_router
from pcc.api.routes_blog import router as blog_router
from pcc.api.routes_calendar import router as calendar_router
from pcc.api.routes_claude import router as claude_router
from pcc.api.routes_coolify import router as coolify_router
from pcc.api.routes_crawl import router as crawl_router
from pcc.api.routes_findings import router as findings_router
from pcc.api.routes_geo import router as geo_router
from pcc.api.routes_growth import router as growth_router
from pcc.api.routes_gsc import router as gsc_router
from pcc.api.routes_hosting import router as hosting_router
from pcc.api.routes_images import router as images_router
from pcc.api.routes_impact import router as impact_router
from pcc.api.routes_inbox import router as inbox_router
from pcc.api.routes_indexing import router as indexing_router
from pcc.api.routes_localrepo import router as localrepo_router
from pcc.api.routes_overview import router as overview_router
from pcc.api.routes_performance import router as performance_router
from pcc.api.routes_radar import router as radar_router
from pcc.api.routes_reports import router as reports_router
from pcc.api.routes_review import router as review_router
from pcc.api.routes_rules import router as rules_router
from pcc.api.routes_security import router as security_router
from pcc.api.routes_seowork import router as seowork_router
from pcc.api.routes_setup import router as setup_router
from pcc.api.routes_sitemaps import router as sitemaps_router
from pcc.api.routes_strategy import router as strategy_router
from pcc.api.routes_tasks import router as tasks_router
from pcc.api.routes_team import router as team_router
from pcc.api.routes_terminal import router as terminal_router
from pcc.api.routes_transfer import router as transfer_router
from pcc.api.routes_uitest import router as uitest_router
from pcc.api.routes_updates import router as updates_router
from pcc.appstore.accounts import AccountError
from pcc.appstore.console import ConsoleError
from pcc.appstore.service import AppStoreError
from pcc.auth import AuthError, AuthInputError, RateLimited
from pcc.backup import BackupError
from pcc.claude.service import ClaudeError
from pcc.coolify import CoolifyError
from pcc.credentials import CredentialError
from pcc.findings.model import InvalidTransition
from pcc.findings.service import FindingNotFound, FindingsError
from pcc.gsc.panel import PanelError
from pcc.gsc.service import GscServiceError
from pcc.i18n import error_message, error_path
from pcc.indexing.google_auth import GoogleAuthError
from pcc.indexing.service import IndexingError
from pcc.legacy_gsc import LegacyError
from pcc.projects import ProjectError, ProjectNotFound
from pcc.rules.service import SelfTestGateError
from pcc.security import UNEXPECTED_TR, LocalGuard
from pcc.server_guard import ServerGuard
from pcc.services import Services
from pcc.settings import SettingsError
from pcc.setup_assistant import SetupPlanChanged, SetupPlanInvalid
from pcc.strategy.pagetypes import PageTypeError
from pcc.strategy.schema import PATTERN_HINTS, StrategyValidationError
from pcc.strategy.service import StrategyError, StrategyNotFound
from pcc.tasks.model import ApprovalRequired
from pcc.tasks.model import InvalidTransition as TaskInvalidTransition
from pcc.tasks.service import TaskNotFound, TasksError
from pcc.terminal.service import TerminalError
from pcc.transfer import TransferError
from pcc.verification.service import VerificationError

log = logging.getLogger("pcc.app")

_USER_ERRORS = (ProjectError, SettingsError, BackupError, CredentialError, LegacyError, StrategyError, PageTypeError,
                AuthInputError, AgentClientError, TransferError, FindingsError, InvalidTransition, TasksError,
                TaskInvalidTransition, ClaudeError, GscServiceError, CoolifyError, IndexingError, GoogleAuthError,
                PanelError, AppStoreError, AccountError, ConsoleError, TerminalError)
_NOT_FOUND = (ProjectNotFound, StrategyNotFound, FindingNotFound, TaskNotFound, VerificationError)


def create_app(svc: Services, *, start_background: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        svc.bus.bind_loop(asyncio.get_running_loop())
        if start_background:
            recovered = svc.start_background()
            if recovered["retried"] or recovered["interrupted"]:
                log.info("Önceki açılıştan kalan işler: %s", recovered)
        try:
            yield
        finally:
            svc.stop_background()

    # Gizlilik: yerel uygulama hiçbir telemetri verisini dışarı aktarmaz.
    # (FastAPI'nin yerleşik OpenTelemetry katmanı; ortam değişkenleri tanımlansa bile kapalı kalır.)
    os.environ["OTEL_SDK_DISABLED"] = "true"
    app = FastAPI(
        title="DevKubbe Çekirdeği",
        version=svc.cfg.version,
        docs_url="/docs" if svc.cfg.dev else None,
        redoc_url=None,
        openapi_url="/openapi.json" if svc.cfg.dev else None,
        lifespan=lifespan,
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
        default_response_class=JSONResponse,
    )
    app.state.svc = svc
    app.include_router(router)
    app.include_router(appstore_router)
    app.include_router(strategy_router)
    app.include_router(rules_router)
    app.include_router(auth_router)
    app.include_router(crawl_router)
    app.include_router(findings_router)
    app.include_router(gsc_router)
    app.include_router(sitemaps_router)
    app.include_router(indexing_router)
    app.include_router(images_router)
    app.include_router(performance_router)
    app.include_router(uitest_router)
    app.include_router(security_router)
    app.include_router(seowork_router)
    app.include_router(inbox_router)
    app.include_router(radar_router)
    app.include_router(review_router)
    app.include_router(geo_router)
    app.include_router(impact_router)
    app.include_router(growth_router)
    app.include_router(reports_router)
    app.include_router(overview_router)
    app.include_router(tasks_router)
    app.include_router(team_router)
    app.include_router(transfer_router)
    app.include_router(claude_router)
    app.include_router(localrepo_router)
    app.include_router(blog_router)
    app.include_router(calendar_router)
    app.include_router(coolify_router)
    app.include_router(updates_router)
    app.include_router(setup_router)
    app.include_router(hosting_router)
    app.include_router(terminal_router)

    async def user_error(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=400)

    async def not_found(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    async def invalid_strategy(_: Request, exc: Exception) -> JSONResponse:
        errors = getattr(exc, "errors", [])
        return JSONResponse({"detail": "Strateji belgesi geçersiz",
                             "problems": [f"{e['path']}: {e['message']}" for e in errors], "errors": errors},
                            status_code=422)

    for error_class in _USER_ERRORS:
        app.add_exception_handler(error_class, user_error)
    for error_class in _NOT_FOUND:
        app.add_exception_handler(error_class, not_found)
    app.add_exception_handler(StrategyValidationError, invalid_strategy)

    async def invalid_setup_plan(_: Request, exc: Exception) -> JSONResponse:
        errors = getattr(exc, "errors", [])
        return JSONResponse({"detail": str(exc), "problems": [f"{e['path']}: {e['message']}" for e in errors],
                             "errors": errors}, status_code=422)

    async def setup_plan_changed(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    app.add_exception_handler(SetupPlanInvalid, invalid_setup_plan)
    app.add_exception_handler(SetupPlanChanged, setup_plan_changed)

    async def selftest_gate(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc), "problems": getattr(exc, "problems", [])}, status_code=422)

    app.add_exception_handler(SelfTestGateError, selftest_gate)

    async def auth_error(_: Request, exc: Exception) -> JSONResponse:
        status = getattr(exc, "status", 401)
        headers = {"Retry-After": str(exc.retry_after)} if isinstance(exc, RateLimited) else None
        return JSONResponse({"detail": str(exc)}, status_code=status, headers=headers)

    app.add_exception_handler(AuthError, auth_error)

    async def agent_forbidden(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=403)

    app.add_exception_handler(PermissionError, agent_forbidden)
    app.add_exception_handler(ApprovalRequired, agent_forbidden)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Konumun ilk öğesi (body/query/path) gösterilmez; pydantic'in İngilizce mesajları Türkçeye çevrilir.
        # Bozuk JSON'da konum karakter sırasıdır; alan adı gibi gösterilmez.
        def problem(e: dict) -> str:
            loc = () if e.get("type") == "json_invalid" else tuple(e.get("loc", ()))[1:]
            return f"{error_path(loc, root='(istek)')}: {error_message(e, PATTERN_HINTS)}"

        return JSONResponse({"detail": "Geçersiz istek", "problems": [problem(e) for e in exc.errors()]},
                            status_code=422)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        # FastAPI'nin varsayılan işleyicisi yerine: metin seçili dile çevrilsin (Faz 92).
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("Beklenmeyen hata")
        return JSONResponse({"detail": UNEXPECTED_TR}, status_code=500)

    if svc.cfg.server:
        _server_mode(app, svc)
        app.add_middleware(LangMiddleware)
        return app

    def allowed_hosts() -> set[str]:
        if svc.cfg.allowed_hosts:
            return svc.cfg.allowed_hosts
        return {f"127.0.0.1:{svc.cfg.port}", f"localhost:{svc.cfg.port}"}

    app.add_middleware(LocalGuard, token=svc.cfg.token, allowed_hosts=allowed_hosts,
                       allow_dev_origins=svc.cfg.dev)
    app.add_middleware(LangMiddleware)
    return app


def _server_mode(app: FastAPI, svc: Services) -> None:
    """Sunucu kipi: oturum/rol koruması ve (tarayıcı erişimi açıksa) web arayüzünün aynı adresten sunulması.
    Tarayıcı erişimi kapalıyken (varsayılan) kendi alan adı köken sayılmaz ve çerezli oturum kabul edilmez."""
    public = urlsplit(svc.cfg.public_url or "")
    hosts = {"localhost", "127.0.0.1"} | ({public.hostname} if public.hostname else set()) | set(svc.cfg.allowed_hosts)
    origins = set(svc.cfg.extra_origins)
    if svc.cfg.browser_access and public.netloc:
        origins.add(f"{public.scheme}://{public.netloc}")
    web = Path(svc.cfg.web_dir) if svc.cfg.web_dir and svc.cfg.browser_access else None
    if web and (web / "index.html").is_file():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    elif web:
        log.warning("Web arayüzü klasörü bulunamadı: %s (yalnızca API sunuluyor)", web)
    app.add_middleware(ServerGuard, svc=svc, allowed_hosts=frozenset(h.lower() for h in hosts),
                       allowed_origins=frozenset(origins), hsts=public.scheme == "https",
                       cookies=svc.cfg.browser_access)
